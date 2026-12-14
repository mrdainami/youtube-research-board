"""Persist a research result, its chosen source, and editable original pitches."""
from uuid import uuid4
import hashlib
import json
import channel
import store


def snapshot(video):
    keys = (
        "id",
        "title",
        "handle",
        "duration",
        "published",
        "views",
        "score",
        "score_raw",
        "method",
        "score_issue",
        "kind",
        "evidence_day",
        "baseline",
        "peers",
        "reason",
    )
    return {key: video.get(key) for key in keys}


def find_matches(rows, p, watched):
    return [
        v
        for v in rows
        if (not p.get("topic") or p["topic"] in v["topics"])
        and (not p.get("watchlist") or v["handle"] in watched)
        and (not p["days"] or (v["age"] is not None and v["age"] <= p["days"]))
        and (not p["min_score"] or (v.get("score_raw") or 0) >= p["min_score"])
        and (
            not p.get("age_matched") or v.get("method") in ("similar_age", "historical")
        )
        and (
            not p.get("format") or p["format"] == "all" or v.get("kind") == p["format"]
        )
        and (not p["min_seconds"] or (v.get("duration") or 0) >= p["min_seconds"])
        and (
            not p["max_seconds"]
            or (v.get("duration") is not None and v["duration"] <= p["max_seconds"])
        )
    ]


def record_search(db, params, matches, related=(), warnings=()):
    run = {
        "id": uuid4().hex,
        "at": store.now(),
        "filters": params,
        "results": [snapshot(v) for v in matches],
        "pick": None,
        "related": [snapshot(v) for v in related],
        "warnings": list(warnings),
    }
    store.put(db, "search", run["id"], run)
    store.put(db, "config", "latest", run["id"])
    return run


def latest(db):
    return store.get(db, "search", store.get(db, "config", "latest", ""))


def source(db, vid, run_id):
    if run_id:
        run = store.get(db, "search", run_id)
        if run:
            for v in run["results"] + run.get("related", []):
                if v["id"] == vid:
                    return v
        raise ValueError("That video is outside this search.")
    for v in store.ranked(db):
        if v["id"] == vid:
            return snapshot(v)
    raise ValueError("Video not found.")


def resolved(run, by_id):
    if run is None:
        return None
    result = dict(run, results=[], related=[])
    for original in run["results"] + run.get("related", []):
        current = by_id.get(original["id"])
        item = snapshot(current) if current else dict(original)
        item["at_search"] = original
        result["related" if item["score"] is None else "results"].append(item)
    return result


def context(db, vid, run_id, context_id=None, *, explore=False, topic=None):
    if context_id:
        ctx = store.get(db, "pitch-context", context_id)
        if not ctx or ctx["source"]["id"] != vid:
            raise ValueError("Open the workspace named in the copied prompt.")
        return ctx
    rows = store.ranked(db)
    current = next((snapshot(r) for r in rows if r["id"] == vid), None)
    if topic:
        current = {"id": vid, "kind": "topic", "title": topic}
    if not current:
        raise ValueError("Source video is missing from this workspace.")
    brand = store.get(db, "config", "brand", {})
    own = channel.reference(rows, brand.get("handle"), current["title"], vid)
    workspace = store.get(db, "config", "workspace")
    if not workspace:
        workspace = uuid4().hex
        store.put(db, "config", "workspace", workspace)
    ctx = dict(
        workspace=workspace,
        request_id=workspace + "-" + (uuid4().hex if explore else vid),
        source=current,
        at_search=source(db, vid, run_id) if run_id else None,
        run=run_id,
        brand={
            k: brand.get(k)
            for k in (
                "handle",
                "audience",
                "goal",
                "topics",
                "formats",
                "style",
                "revision",
                "confirmed",
                "evidence",
                "source_pages",
            )
        },
        own_video=snapshot(own) if own else None,
    )
    ctx["context_id"] = hashlib.sha256(
        json.dumps(ctx, sort_keys=True).encode()
    ).hexdigest()[:24]
    store.put(db, "pitch-context", ctx["context_id"], ctx)
    return ctx


def create(db, params):
    ctx = context(db, params["id"], params.get("run"), params.get("context_id"))
    if params.get("request_id") != ctx["request_id"]:
        raise ValueError("Use the request ID and workspace from the copied prompt.")
    legacy = ctx["request_id"] == ctx["workspace"] + "-" + params["id"]
    existing = next((i for i in all_drafts(db)
                     if i.get("provenance", {}).get("request_id") == ctx["request_id"]
                     or (legacy and i["source"]["id"] == params["id"])), None)
    if existing and existing["status"] != "awaiting_pitch":
        return activate(db, existing)
    item = {
        **(existing or {}),
        **fields(params),
        "source": ctx["source"],
        "run": ctx["run"],
        "id": existing["id"] if existing else uuid4().hex,
        "revision": (existing or {}).get("revision", 0) + 1,
        "created": (existing or {}).get("created") or store.now(),
        "status": "ready",
        "provenance": ctx,
    }
    store.put(db, "idea", item["id"], item)
    return activate(db, item)


def pick(db, vid, run_id):
    source(db, vid, run_id)
    run = store.get(db, "search", run_id)
    run["pick"] = vid
    store.put(db, "search", run_id, run)
    fragment = "#run/" + run_id + "/" + vid
    return {"source": vid, "board": store.get(db, "config", "board_url", "") + fragment}


def with_link(db, item):
    url = store.get(db, "config", "board_url", "")
    return {"status": "ready", **item, "board": url + "#ideas/" + item["id"]}


def activate(db, item):
    choice = {key: item[key] for key in ("id", "source", "run")}
    store.put(db, "config", "selection", choice)
    return with_link(db, item)


def new_draft(db, choice):
    item = {
        **choice,
        "status": "awaiting_pitch",
        "created": store.now(),
        "revision": 1,
        "title": "",
        "hook": "",
        "demo": "",
    }
    store.put(db, "idea", item["id"], item)
    return item


def all_drafts(db):
    items = [{"status": "ready", **item} for item in store.all_items(db, "idea")]
    for item in items:
        revision = item.get("revision", 1)
        if type(revision) is not int or revision < 1:
            raise ValueError("A saved idea has an invalid revision.")
        item["revision"] = revision
    return items


def current(db):
    choice = store.get(db, "config", "selection")
    if not choice:
        return None
    item = store.get(db, "idea", choice["id"])
    if item:
        return {"status": "ready", **item}
    # Older boards could select a source without creating its draft.
    for item in all_drafts(db):
        if item["source"]["id"] == choice["source"]["id"]:
            activate(db, item)
            return item
    return new_draft(db, choice)


def select(db, vid, run_id):
    evidence = source(db, vid, run_id)
    active = current(db)
    if active and active["source"]["id"] == vid:
        return with_link(db, active)
    for item in all_drafts(db):
        if item["source"]["id"] == vid:
            return activate(db, item)
    item = new_draft(db, {"id": uuid4().hex, "source": evidence, "run": run_id})
    return activate(db, item)


def open_idea(db, identifier):
    current(db)
    item = store.get(db, "idea", identifier)
    if not item:
        raise ValueError("This draft is no longer on the board.")
    return activate(db, item)


def draft(db, params):
    item = current(db)
    if not item or item["id"] != params.get("id"):
        raise ValueError("The active draft changed. Read selection again.")
    if item.get("status") == "awaiting_pitch":
        return change(db, "edit-idea", {**params, "revision": item["revision"]})
    return with_link(db, item)


def fields(params):
    result = {}
    for key, limit in (("title", 200), ("hook", 1200), ("demo", 2000)):
        value = str(params.get(key) or "").strip()
        if not value or len(value) > limit:
            raise ValueError(f"Enter a {key} of 1 to {limit} characters.")
        result[key] = value
    return result


def change(db, name, params):
    item = store.get(db, "idea", params["id"])
    if not item or item["revision"] != params.get("revision"):
        raise ValueError("The draft has changed. Reopen it to see the latest version.")
    if name == "discard-idea":
        store.drop(db, "idea", item["id"])
        if (store.get(db, "config", "selection", {}) or {}).get("id") == item["id"]:
            store.drop(db, "config", "selection")
        return {}
    item.update(fields(params), status="ready", revision=item["revision"] + 1)
    store.put(db, "idea", item["id"], item)
    return with_link(db, item)
