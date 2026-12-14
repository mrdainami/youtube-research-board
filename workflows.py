"""Shared actions for the board and the agent CLI."""
import hashlib
import ipaddress
import math
import re
from urllib.parse import urlsplit
import decodo
import store
import ideas
import channel
from contextvars import copy_context
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta


def field(params, name, required=False, limit=1000):
    value = str(params.get(name) or "").strip()
    if len(value) > limit or (required and not value):
        raise ValueError(f"Enter a valid {name} (up to {limit} characters).")
    return value


def fingerprint():
    return hashlib.sha256(decodo.key().encode()).hexdigest() if decodo.key() else ""


def api_call(fn, *args, **kwargs):
    token = fingerprint()
    try:
        result = fn(*args, **kwargs)
    except PermissionError:
        with store.connect() as db:
            store.put(
                db,
                "config",
                "auth",
                {"token": token, "state": "denied", "at": store.now()},
            )
        raise
    with store.connect() as db:
        store.put(
            db,
            "config",
            "auth",
            {"token": token, "state": "verified", "at": store.now()},
        )
    return result


def status():
    token = fingerprint()
    if not store.DB.exists():
        return {
            "connection": "untested" if token else "missing",
            "checked": None,
            "channels": 0,
            "videos": 0,
            "brand": False,
            "last_refresh": None,
            "daily": None,
        }
    with store.connect() as db:
        auth = store.get(db, "config", "auth", {})
        matched = bool(token and auth.get("token") == token)
        return {
            "connection": auth["state"]
            if matched
            else "untested"
            if token
            else "missing",
            "checked": auth.get("at") if matched else None,
            "channels": len(store.all_items(db, "watch")),
            "videos": db.execute(
                "SELECT count(*) FROM items WHERE kind='video'"
            ).fetchone()[0],
            "brand": bool(store.get(db, "config", "brand", {})),
            "last_refresh": store.get(db, "config", "refresh"),
            "refresh_errors": store.get(db, "config", "refresh_errors", []),
            "next_refresh": next_refresh(store.get(db, "config", "daily")),
            "daily": store.get(db, "config", "daily"),
        }


def next_refresh(clock):
    if not clock:
        return None
    now = datetime.now().astimezone()
    hour, minute = map(int, clock.split(":"))
    upcoming = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return (upcoming if upcoming > now else upcoming + timedelta(days=1)).isoformat()


def state():
    connection_status = status()
    with store.connect() as db:
        watching = [r["handle"] for r in store.all_items(db, "watch")]
        rows = store.ranked(db)
        by_id = {v["id"]: v for v in rows}
        brand = store.get(db, "config", "brand", {})
        runs = [ideas.resolved(r, by_id) for r in store.all_items(db, "search")]
        ideas.current(db)
        drafts = ideas.all_drafts(db)
        selected = store.get(db, "config", "selection")
        linked = {v["id"] for run in runs for v in run["results"] + run["related"]}
        linked.update(item["source"]["id"] for item in drafts)
        if selected:
            linked.add(selected["source"]["id"])
        watches = []
        for h in watching:
            item = {
                **store.get(db, "channel", h, {"handle": h}),
                **store.get(db, "watch", h, {}),
            }
            at_follow = item.get("evidence") or {}
            current = by_id.get(at_follow.get("id"))
            if current:
                item["current_evidence"] = ideas.snapshot(current)
            if not at_follow:
                example = next(
                    (
                        v
                        for v in rows
                        if v["handle"] == h and v["topics"] and v["score"] is not None
                    ),
                    None,
                )
                if example:
                    item["example_now"] = ideas.snapshot(example)
            watches.append(item)
        return {
            "runs": sorted(runs, key=lambda r: r["at"], reverse=True),
            "latest": store.get(db, "config", "latest"),
            "ideas": sorted(drafts, key=lambda d: d["created"], reverse=True),
            "selection": selected,
            "watch": watches,
            "videos": [
                v
                for v in rows
                if v.get("handle") in watching
                or v["handle"] == brand.get("handle")
                or v["topics"]
                or v["saved"]
                or v["id"] in linked
            ],
            "brand": brand,
            "channel_library": True,
            "suggestions": store.all_items(db, "suggestion"),
            "topics": store.all_items(db, "topic"),
            "status": connection_status,
        }


def fetch_channel(h, follow=False, details=False, full=False, photo=False):
    with store.connect() as db:
        previous = store.get(db, "channel", h, {})
    limit = max(20, previous.get("uploads") or 20) if full else 20
    profile, videos = api_call(decodo.channel, h, limit)
    total = profile.get("uploads") or 0
    if full and total > limit and len(videos) >= limit:
        profile, videos = api_call(decodo.channel, h, total)
    catalog = {v["id"]: v for v in videos}
    warnings = []
    cid = profile.get("channel_id") or ""
    if full and re.fullmatch(r"UC[\w-]{22}", cid):
        pages = iter(range(12))
        for prefix in ("UUSH", "UULV", "UULF"):
            if total and len(catalog) >= total:
                break
            try:
                for video in decodo.public_playlist(h, cid, prefix, pages):
                    if video["id"] not in catalog or video["kind"] == "short":
                        catalog[video["id"]] = {**catalog.get(video["id"], {}), **video}
            except decodo.PlaylistPageLimit as err:
                warnings.append(str(err))
                break
            except PermissionError:
                raise
            except (ValueError, OSError) as err:
                warnings.append(str(err))
    if (photo or follow) and not (
        profile.get("avatar") or previous.get("avatar")
    ):
        profile["avatar"] = decodo.public_avatar(h)
    videos = list(catalog.values())
    if full and total and len(videos) < total:
        warnings.append(f"Returned {len(videos)} of {total} reported uploads.")
    profile["warnings"] = warnings
    profile["date_schema"] = 2
    profile["checked"] = store.now()
    profile["imported"] = [v["id"] for v in videos]
    with store.connect() as db:
        profile["added"] = sum(not store.get(db, "video", vid) for vid in catalog)
        profile["avatar"] = profile.get("avatar") or previous.get("avatar", "")
        store.put(db, "channel", h, profile)
        if follow and not store.get(db, "watch", h):
            store.put(db, "watch", h, {"handle": h})
        for v in videos:
            store.record(db, v)
        missing = [
            v["id"]
            for v in videos
            if store.get(db, "video", v["id"]).get("duration") is None
        ]
    if details:
        for vid in missing:
            enriched = api_call(decodo.metadata, vid)
            store_enriched(vid, enriched)
    return profile


def store_enriched(vid, values):
    with store.connect() as db:
        if not store.get(db, "video", vid):
            raise ValueError("Video not found.")
        store.record(db, values)


def map_channel(h):
    ids = api_call(decodo.mapped_ids, h)
    with store.connect() as db:
        missing = [vid for vid in ids if not store.get(db, "video", vid)]
    added = 0
    for vid in missing[:5]:
        v = api_call(decodo.metadata, vid)
        if v.get("handle") == h:
            with store.connect() as db:
                store.record(db, {**v, "kind": "video"})
            added += 1
    return {
        "message": f"Mapped {len(ids)} video links and added {added} verified uploads."
    }


def parallel(items, fn):
    warnings = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [(item, pool.submit(copy_context().run, fn, item)) for item in items]
        for item, job in jobs:
            try:
                job.result()
            except PermissionError:
                raise
            except (OSError, ValueError) as err:
                warnings.append(f"{item}: {err}")
    return warnings


def fill_metadata(vid):
    values = api_call(decodo.metadata, vid)
    store_enriched(vid, {**values, "metadata_checked": store.now()})


def enrich(handles, candidates, criteria=None):
    today = store.now()[:10]
    criteria = criteria or {}
    handles = list(dict.fromkeys(handles))[:6]
    with store.connect() as db:
        profiles = {h: store.get(db, "channel", h, {}) for h in handles}
        needs = [
            h
            for h, profile in profiles.items()
            if profile.get("checked", "")[:10] != today
            or profile.get("date_schema") != 2
        ]
    warnings = parallel(needs, fetch_channel)
    with store.connect() as db:
        rows = store.ranked(db)
        by_id = {v["id"]: v for v in rows}
        plans = {}
        for h in handles:
            channel_ids = store.get(db, "channel", h, {}).get("imported", [])
            selected = [
                vid for vid in candidates if vid in by_id and by_id[vid]["handle"] == h
            ]
            peers = channel_ids or [v["id"] for v in rows if v["handle"] == h]
            ordered = dict.fromkeys(selected + peers)
            plans[h] = [
                vid
                for vid in ordered
                if vid in by_id
                and (
                    not by_id[vid].get("published")
                    or (
                        vid in selected
                        and (criteria.get("min_seconds") or criteria.get("max_seconds"))
                        and by_id[vid].get("duration") is None
                    )
                )
                and by_id[vid].get("metadata_checked", "")[:10] != today
            ][:6]
    for offset in (0, 3):
        with store.connect() as db:
            rows = store.ranked(db)
        eligible = [
            v
            for v in rows
            if v["id"] in candidates
            and v["method"] != "estimate"
            and v["score"] is not None
        ]
        if (
            criteria.get("limit")
            and len(ideas.find_matches(eligible, criteria, set(handles)))
            >= criteria["limit"]
        ):
            break
        batch = [vid for plan in plans.values() for vid in plan[offset : offset + 3]]
        warnings.extend(parallel(batch, fill_metadata))
    return warnings


def topic_search(topic, days, criteria=None):
    vids = api_call(decodo.search, topic, days)[:25]
    with store.connect() as db:
        saved = store.get(db, "topic", topic)
        if saved and saved.get("recurring"):
            store.put(db, "topic", topic, {**saved, "days": days, "checked": store.now()})
        for v in vids:
            store.record(db, v, topic)
    ids = [v["id"] for v in vids]
    targets = sorted(
        vids,
        key=lambda v: (
            not days
            or (
                v.get("published") is not None
                and store.days_old(v["published"]) <= days
            ),
            v.get("views") or 0,
        ),
        reverse=True,
    )
    warnings = enrich([v["handle"] for v in targets], ids, criteria)
    return {"topic": topic, "found": len(ids), "ids": ids, "warnings": warnings}


def suggest(topic):
    discovery = topic_search(topic, 365)
    with store.connect() as db:
        vids = [v for v in store.ranked(db) if v["id"] in discovery["ids"]]
    matches = {}
    for v in vids:
        if v["handle"] not in matches:
            matches[v["handle"]] = {
                "handle": v["handle"],
                "topic": topic,
                "example": v["title"],
                "video": v["id"],
            }
    for h, title in api_call(decodo.web_creators, topic):
        matches.setdefault(h, {"handle": h, "topic": topic, "example": title})
    with store.connect() as db:
        db.execute("DELETE FROM items WHERE kind='suggestion'")
        brand = store.get(db, "config", "brand", {})
        rows = [
            r
            for h, r in matches.items()
            if not store.get(db, "watch", h) and h != brand.get("handle")
        ][:12]
        own = store.ranked(db)
        for r in rows:
            ref = channel.reference(
                own, brand.get("handle"), r["example"] + " " + topic
            )
            r["own_video"] = ideas.snapshot(ref) if ref else None
            r["reason"] = (
                ("Shares subject matter with “" + ref["title"] + "”.")
                if ref
                else "Found for “" + topic + "”."
            )
            example = next((v for v in vids if v["handle"] == r["handle"]), None)
            r["evidence"] = ideas.snapshot(example) if example else None
            store.put(db, "suggestion", r["handle"], r)
    return rows


def refresh(details=False):
    try:
        with decodo.request_budget(40):
            return refresh_sources(details)
    except decodo.RefreshLimit as err:
        with store.connect() as db:
            store.put(db, "config", "refresh_errors", [str(err)])
        raise ValueError(str(err)) from None


def refresh_sources(details):
    with store.connect() as db:
        watches = store.all_items(db, "watch")
        topics = [t for t in store.all_items(db, "topic") if t.get("recurring")]
        brand = store.get(db, "config", "brand", {})
    if not watches and not topics and not brand.get("handle"):
        raise ValueError(
            "Follow a channel, add a saved topic, or connect your brand channel first."
        )
    errors = []
    for row in watches:
        try:
            fetch_channel(row["handle"], details=details)
        except ValueError as err:
            errors.append(f'{row["handle"]}: {err}')
    for row in topics:
        try:
            errors.extend(topic_search(row["name"], row["days"])["warnings"])
        except ValueError as err:
            errors.append(f'{row["name"]}: {err}')
    if brand.get("handle"):
        try:
            errors.extend(brand_sync(brand["handle"]).get("warnings", []))
        except ValueError as err:
            errors.append(str(err))
    with store.connect() as db:
        store.put(db, "config", "refresh_errors", errors)
    if errors:
        raise ValueError("Refresh partly completed. " + " · ".join(errors))
    with store.connect() as db:
        store.put(db, "config", "refresh", store.now())
    return {"message": "Research refreshed."}


def brand_sync(h):
    profile = fetch_channel(h, full=True)
    with store.connect() as db:
        brand = store.get(db, "config", "brand", {})
        brand.update(handle=h, profile=profile)
        store.put(db, "config", "brand", brand)
    warnings = profile["warnings"]
    return {
        **brand,
        "warnings": warnings,
        "message": f"Imported {len(profile['imported'])} uploads."
        + (" Some details remain unavailable." if warnings else ""),
    }


def website(value):
    url = urlsplit(value)
    host = url.hostname or ""
    if (
        url.scheme != "https"
        or "." not in host
        or url.username
        or url.password
        or host.endswith((".local", ".internal", ".localhost"))
    ):
        raise ValueError("Enter a public HTTPS website.")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return value
    if not addr.is_global:
        raise ValueError("Enter a public website.")
    return value


def brand_site(params):
    with store.connect() as db:
        brand = store.get(db, "config", "brand", {})
    if params.get("collect"):
        job = brand.get("crawl_id", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", job):
            raise ValueError("Start brand website research first.")
        report = api_call(decodo.request, "crawl/" + job + "/status")
        if report.get("status") != "done":
            return {
                "message": "Website research: " + str(report.get("status", "pending"))
            }
        source = api_call(decodo.request, "crawl/" + job + "?type=content")
        pages = []
        for item in source.get("url", []):
            body = item.get("content", "")
            if isinstance(body, dict):
                body = body.get("markdown") or body.get("content") or ""
            pages.append({"url": item.get("url", ""), "excerpt": str(body)[:3000]})
        update = {"pages": pages, "crawl_status": "done"}
    else:
        site = website(field(params, "site", True))
        mapped = api_call(decodo.request, "map", {"url": site})
        urls = [u for u, _ in decodo.links(mapped)][:25]
        crawl = api_call(
            decodo.request,
            "crawl",
            {"url": site, "limit": 3, "max_depth": 1, "output": "markdown"},
        )
        if not crawl.get("crawl_id"):
            raise ValueError("Decodo did not return a crawl ID.")
        update = {
            "site": site,
            "links": urls,
            "crawl_id": crawl["crawl_id"],
            "crawl_status": "pending",
            "pages": [],
        }
    with store.connect() as db:
        brand = store.get(db, "config", "brand", {})
        brand.update(update)
        store.put(db, "config", "brand", brand)
    return brand


def find_outliers(p, live=True):
    topic = field(p, "topic", limit=500)
    watching = bool(p.get("watchlist"))
    if live and not watching and not topic:
        with store.connect() as db:
            topic = store.get(db, "config", "brand", {}).get("topics", "")
        if not topic:
            raise ValueError("Enter a topic or save topics in Brand kit.")
    criteria = {
        "topic": topic,
        "age_matched": bool(p.get("age_matched")),
        "format": p.get("format", "all"),
        "watchlist": watching,
        "days": int(p.get("days", 30)),
        "min_score": float(p.get("min_score", 0)),
        "min_seconds": int(p.get("min_seconds", 0)),
        "max_seconds": int(p.get("max_seconds", 0)),
        "limit": int(p.get("limit", 0)),
    }
    if (
        not math.isfinite(criteria["min_score"])
        or (
            criteria["max_seconds"]
            and criteria["min_seconds"] > criteria["max_seconds"]
        )
        or not 0 <= criteria["days"] <= 3650
        or min(
            criteria[k] for k in ("min_score", "min_seconds", "max_seconds", "limit")
        )
        < 0
    ):
        raise ValueError("Choose 0–3650 days and nonnegative filters.")
    with store.connect() as db:
        watched = {r["handle"] for r in store.all_items(db, "watch")}
    warnings = []
    candidates = None
    if live and watching:
        warnings += parallel(sorted(watched), fetch_channel)
        with store.connect() as db:
            watched_ids = [
                v["id"] for v in store.all_items(db, "video") if v["handle"] in watched
            ]
        warnings += enrich(sorted(watched), watched_ids, criteria)
    elif live:
        discovery = topic_search(topic, criteria["days"], criteria)
        candidates = set(discovery["ids"])
        warnings += discovery["warnings"]
    with store.connect() as db:
        rows = store.ranked(db)
        if candidates is not None:
            rows = [v for v in rows if v["id"] in candidates]
        elif not watching:
            rows = [
                v for v in rows if v["handle"] in watched or v["topics"] or v["saved"]
            ]
        matches = ideas.find_matches(
            [v for v in rows if v["score"] is not None], criteria, watched
        )
        related = [
            v
            for v in rows
            if v["score"] is None
            and (not watching or v["handle"] in watched)
            and (not topic or topic in v["topics"])
            and (
                not criteria["days"] or v["age"] is None or v["age"] <= criteria["days"]
            )
        ]
        if criteria["limit"]:
            matches = matches[: criteria["limit"]]
        if live:
            run = ideas.record_search(db, criteria, matches, related, warnings)
            for v in matches:
                v["search_id"] = run["id"]
        return matches


def action(name, p):
    if name == "explore-topic":
        topic = field(p, "topic", True, 500)
        with store.connect() as db:
            return ideas.context(db, "topic", "", explore=True, topic=topic)
    if name in ("channel-report", "idea-context", "create-idea"):
        with store.connect() as db:
            if name == "channel-report":
                brand = store.get(db, "config", "brand", {})
                rows = store.ranked(db)
                handle = brand.get("handle")
                kind = p.get("format", "all")
                own = [v for v in rows if handle and v["handle"] == handle]
                selected = [v for v in own if kind == "all" or v["kind"] == kind]
                if p.get("days"):
                    selected = [
                        v
                        for v in selected
                        if v["age"] is not None and v["age"] < int(p["days"])
                    ]
                report = {
                    "handle": handle,
                    "imported": len(own),
                    "format": kind,
                    "profile": {
                        k: brand.get("profile", {}).get(k)
                        for k in (
                            "name",
                            "description",
                            "subscribers",
                            "views",
                            "checked",
                        )
                    },
                    "reported_uploads": brand.get("profile", {}).get("uploads"),
                    "formula": "Views divided by the median views of the other imported uploads of the same format. A score of 2 or higher is an outlier.",
                    "outliers": sum((v["score_raw"] or 0) >= 2 for v in selected),
                    "uploads": [
                        ideas.snapshot(v)
                        | {
                            "url": v["url"],
                            "kind": v["kind"],
                            "published": v.get("published"),
                            "analysis": v.get("analysis"),
                        }
                        for v in selected
                    ],
                }
                return report
            if name == "idea-context":
                return ideas.context(
                    db, field(p, "id", True), field(p, "run"), field(p, "context_id"),
                    explore=p.get("explore") is True
                )
            return ideas.create(db, p)
    if name in ("add-topic", "remove-topic"):
        topic = field(p, "topic", True, 500)
        with store.connect() as db:
            if name == "remove-topic":
                store.drop(db, "topic", topic)
            else:
                saved = store.get(db, "topic", topic, {"name": topic, "days": 30})
                store.put(db, "topic", topic, {**saved, "recurring": True})
        return {
            "message": "Topic removed." if name == "remove-topic" else "Topic saved."
        }
    if name == "topic":
        rows = find_outliers(p)
        return {"found": len(rows), "topic": p.get("topic") or ""}
    if name in {
        "latest",
        "pick",
        "select",
        "open-idea",
        "selection",
        "draft",
        "ideas",
        "edit-idea",
        "discard-idea",
    }:
        with store.connect() as db:
            if name == "latest":
                return ideas.resolved(
                    ideas.latest(db), {v["id"]: v for v in store.ranked(db)}
                )
            if name == "pick":
                return ideas.pick(db, field(p, "id", True), field(p, "run", True))
            if name == "select":
                return ideas.select(db, field(p, "id", True), field(p, "run"))
            if name == "open-idea":
                return ideas.open_idea(db, field(p, "id", True))
            if name == "selection":
                item = ideas.current(db)
                if not item:
                    return None
                vid = item["source"]["id"]
                return {
                    **ideas.with_link(db, item),
                    "video": store.get(db, "video", vid),
                    "reference": store.get(db, "saved", vid),
                    "brand": store.get(db, "config", "brand", {}),
                    "draft": item,
                }
            if name == "ideas":
                ideas.current(db)
                return ideas.all_drafts(db)
            if name == "draft":
                return ideas.draft(db, p)
            return ideas.change(db, name, p)
    if name == "key":
        decodo.save_key(field(p, "key", True, 2048))
        return status()
    if name == "follow":
        h = decodo.handle(field(p, "handle", True))
        with store.connect() as db:
            suggestion = store.get(db, "suggestion", h, {})
            vid = field(p, "id") or suggestion.get("video")
            evidence = next(
                (
                    ideas.snapshot(v)
                    for v in store.ranked(db)
                    if v["id"] == vid and v["handle"] == h
                ),
                None,
            )
            if vid and not evidence:
                raise ValueError("The source must belong to this creator.")
            profile = store.get(db, "channel", h, {})
            run = store.get(db, "search", field(p, "run"), {})
        if not profile:
            profile = fetch_channel(h, follow=True)
        elif not profile.get("avatar"):
            avatar = decodo.public_avatar(h)
            if avatar:
                with store.connect() as db:
                    profile = store.get(db, "channel", h)
                    profile["avatar"] = avatar
                    store.put(db, "channel", h, profile)
        with store.connect() as db:
            item = store.get(db, "watch", h, {"handle": h})
            if evidence and not item.get("evidence"):
                item.update(
                    evidence=evidence,
                    topic=run.get("filters", {}).get("topic")
                    or suggestion.get("topic")
                    or "",
                    reason=suggestion.get("reason") or "Added from this video.",
                    followed=store.now(),
                )
            store.put(db, "watch", h, item)
        return {**profile, **item}
    if name == "check-uploads":
        h = decodo.handle(field(p, "handle", True))
        with store.connect() as db:
            if not store.get(db, "watch", h):
                raise ValueError("Follow this creator first.")
        profile = fetch_channel(h, photo=True)
        count = profile["added"]
        return {"added": count, "message": (
            f"Added {count} new uploads from {h}." if count else
            f"{h} is up to date. No new uploads found in the latest check."
        )}
    if name == "map-channel":
        return map_channel(decodo.handle(field(p, "handle", True)))
    if name == "unfollow":
        with store.connect() as db:
            store.drop(db, "watch", decodo.handle(field(p, "handle", True)))
        return {}
    if name == "refresh":
        return refresh(bool(p.get("details")))
    if name == "suggest":
        with store.connect() as db:
            default = store.get(db, "config", "brand", {}).get("topics", "")
        topic = field(p, "topic", limit=500) or default
        if not topic:
            raise ValueError("Enter a topic or save topics in Brand kit.")
        return suggest(topic)
    if name in ("brand", "brand-proposal"):
        with store.connect() as db:
            brand = store.get(db, "config", "brand", {})
            if "revision" in p and int(p["revision"]) != brand.get("revision", 0):
                raise ValueError("Your brand kit changed. Reload the board before saving.")
            values = {
                k: field(p, k, limit=2000)
                for k in ("audience", "goal", "topics", "formats", "style")
                if k in p and (k != "goal" or name == "brand")
            }
            if "evidence" in p:
                ids = list(dict.fromkeys(field(p, "evidence").split()))
                if any(
                    store.get(db, "video", vid, {}).get("handle") != brand.get("handle")
                    for vid in ids
                ):
                    raise ValueError(
                        "Choose supporting uploads from your connected channel."
                    )
                values["evidence"] = ids
            if "pages" in p:
                pages = field(p, "pages", limit=4000).split()
                if not set(pages).issubset(
                    {row.get("url") for row in brand.get("pages", [])}
                ):
                    raise ValueError("Choose URLs from the researched brand website.")
                values["source_pages"] = pages
            if name == "brand-proposal":
                brand["proposal"] = values
            elif values:
                brand.update(
                    values, confirmed=True, revision=brand.get("revision", 0) + 1
                )
            store.put(db, "config", "brand", brand)
        return brand
    if name == "brand-sync":
        return brand_sync(decodo.handle(field(p, "handle", True)))
    if name == "site":
        return brand_site(p)
    if name == "schedule":
        from schedule import configure

        return configure(field(p, "time"), bool(p.get("off")))
    vid = field(p, "id", True)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
        raise ValueError("Invalid YouTube video ID.")
    with store.connect() as db:
        v = store.get(db, "video", vid)
        if not v:
            raise ValueError("Video not found.")
        if name == "save":
            return store.save(
                db, vid, field(p, "note", limit=3000) if "note" in p else None
            )
        if name == "unsave":
            store.drop(db, "saved", vid)
            return {}
        if name == "analyze":
            v["analysis"] = field(p, "text", True, 800)
            store.put(db, "video", vid, v)
            return {}
    if name == "research-stats":
        fill_metadata(vid)
        warnings = enrich([v["handle"]], [vid])
        return {"message": "Evidence checked." if not warnings else "; ".join(warnings)}
    if name == "detail":
        store_enriched(vid, api_call(decodo.metadata, vid))
    elif name == "hook":
        if v.get("hook_checked"):
            return v
        hook = api_call(decodo.opening, vid)
        with store.connect() as db:
            v = store.get(db, "video", vid)
            v.update(hook=hook, hook_checked=store.now())
            store.put(db, "video", vid, v)
    else:
        raise ValueError("Unknown action.")
    with store.connect() as db:
        return store.get(db, "video", vid)
