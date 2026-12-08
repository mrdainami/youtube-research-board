"""One SQLite workspace shared by the browser and command-line clients."""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from statistics import median

DATA = Path(os.environ.get("RESEARCH_BOARD_DATA", Path(__file__).parent / "data"))
DB = DATA / "research.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS items (kind TEXT, id TEXT, body TEXT NOT NULL, PRIMARY KEY(kind,id));
CREATE TABLE IF NOT EXISTS topics (topic TEXT, video TEXT, PRIMARY KEY(topic,video));
CREATE TABLE IF NOT EXISTS samples (video TEXT, day TEXT, views INTEGER, PRIMARY KEY(video,day));
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        if DATA == Path(__file__).parent / "data":
            if DATA.is_symlink():
                raise ValueError("Keep the board data directory inside the workspace.")
            DATA.chmod(0o700)
        fd = os.open(DB, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
    db = sqlite3.connect(DB, timeout=20)
    try:
        db.executescript(SCHEMA)
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def get(db, kind, identifier, default=None):
    row = db.execute(
        "SELECT body FROM items WHERE kind=? AND id=?", (kind, identifier)
    ).fetchone()
    return json.loads(row[0]) if row else default


def all_items(db, kind):
    return [
        json.loads(row[0])
        for row in db.execute(
            "SELECT body FROM items WHERE kind=? ORDER BY id", (kind,)
        )
    ]


def put(db, kind, identifier, body):
    db.execute(
        "INSERT OR REPLACE INTO items VALUES(?,?,?)",
        (kind, identifier, json.dumps(body)),
    )


def drop(db, kind, identifier):
    db.execute("DELETE FROM items WHERE kind=? AND id=?", (kind, identifier))


def record(db, video, topic=""):
    old = get(db, "video", video["id"], {})
    new = {k: v for k, v in video.items() if v is not None}
    if old.get("exact_date") and not video.get("exact_date"):
        new.pop("published", None)
        new.pop("exact_date", None)
    old.update(new)
    old["checked"] = now()
    put(db, "video", old["id"], old)
    if old.get("views") is not None and video.get("views") is not None:
        db.execute(
            "INSERT OR REPLACE INTO samples VALUES(?,?,?)",
            (old["id"], date.today().isoformat(), old["views"]),
        )
    if topic:
        db.execute("INSERT OR IGNORE INTO topics VALUES(?,?)", (topic, old["id"]))


def days_old(value):
    try:
        return max(0, (date.today() - date.fromisoformat(value)).days)
    except (ValueError, TypeError):
        return None


def packaging_note(title):
    lower = title.lower()
    if " vs " in lower or " vs. " in lower or " versus " in lower:
        return "The title frames a choice. Study how the thumbnail distinguishes the two options."
    if re.search(r"\bhow (to|i|we)\b", lower):
        return "The title promises a specific result. Check how quickly the opening demonstrates it."
    if "?" in title or lower.startswith(("why ", "what ")):
        return "The title poses a question. Compare the opening with the answer a viewer would expect."
    if re.search(r"\b\d+[%$x×]?\b", lower):
        return "The number gives the viewer a concrete expectation. Look for its payoff in the opening."
    return (
        "Compare the thumbnail’s promise with the opening before borrowing this idea."
    )


def comparison(video, peers, history):
    own = history.get(video["id"], [])
    day = own[-1][0] if own else date.today()
    published = video.get("published")
    target = max(0, (day - date.fromisoformat(published)).days) if published else None
    current, observed = [], []
    if target is not None:
        window = max(3, target / 2)
        for peer in peers:
            if not peer.get("published"):
                continue
            start = date.fromisoformat(peer["published"])
            samples = history.get(peer["id"], [])
            last = samples[-1][0] if samples else day
            if abs((last - start).days - target) <= window:
                current.append(peer["views"])
            candidates = [
                (abs((when - start).days - target), when, views)
                for when, views in samples
                if start <= when <= day and abs((when - start).days - target) <= window
            ]
            if candidates:
                _, when, views = min(candidates)
                observed.append((views, when < last))
    if len(observed) >= 3 and any(older for _, older in observed):
        method, values = "historical", [views for views, _ in observed]
    elif len(current) >= 3:
        method, values = "similar_age", current
    else:
        recent = sorted(
            peers,
            key=lambda p: (p.get("published") or "", p.get("checked") or ""),
            reverse=True,
        )
        method, values = "estimate", [p["views"] for p in recent[:20]]
    return score_evidence(
        video, median(values) if values else None, len(values), method, day
    )


def score_evidence(video, baseline, count, method, day):
    views = video.get("views")
    ratio = (
        views / baseline if views is not None and baseline and baseline > 0 else None
    )
    issue = (
        "Missing video views"
        if views is None
        else "No same-format peers"
        if not count
        else "Zero peer median"
        if not baseline
        else ""
    )
    return dict(
        method=method,
        peers=count,
        baseline=baseline,
        score_raw=ratio,
        score=round(ratio, 2) if ratio is not None else None,
        evidence_day=day.isoformat(),
        score_issue=issue,
    )


def ranked(db):
    vids = all_items(db, "video")
    groups = {}
    for v in vids:
        v["age"] = days_old(v.get("published"))
        if v["age"] is None:
            v["published"] = None
            v["exact_date"] = False
        groups.setdefault((v.get("handle"), v.get("kind")), []).append(v)
    saved = {s["id"]: s for s in all_items(db, "saved")}
    labels = {}
    for topic, vid in db.execute("SELECT topic,video FROM topics ORDER BY topic"):
        labels.setdefault(vid, []).append(topic)
    history = {}
    for vid, day, views in db.execute(
        "SELECT video,day,views FROM samples ORDER BY day"
    ):
        try:
            sample_day = date.fromisoformat(day)
        except (ValueError, TypeError):
            continue
        history.setdefault(vid, []).append((sample_day, views))
    owner = get(db, "config", "brand", {}).get("handle")
    # Removing one element leaves at most three distinct medians per format.
    owner_evidence = {}
    for (handle, kind), group in groups.items():
        if not owner or handle != owner:
            continue
        ordered = sorted(
            (p["views"], p["id"]) for p in group if p.get("views") is not None
        )
        size = len(ordered) - 1
        for index, (_, vid) in enumerate(ordered):
            middle = [(size - 1) // 2, size // 2]
            baseline = (
                median(ordered[i + (index <= i)][0] for i in middle) if size else None
            )
            owner_evidence[vid] = (baseline, size)
    for v in vids:
        group = groups[(v.get("handle"), v.get("kind"))]
        if owner and v.get("handle") == owner:
            baseline, count = owner_evidence.get(v["id"], (None, 0))
            evidence = score_evidence(
                v,
                baseline,
                count,
                "channel_median",
                history[v["id"]][-1][0] if history.get(v["id"]) else date.today(),
            )
        else:
            others = [
                p for p in group if p["id"] != v["id"] and p.get("views") is not None
            ]
            evidence = comparison(v, others, history)
        baseline = evidence["baseline"]
        score = evidence["score"]
        v.update(
            **evidence,
            url="https://www.youtube.com/watch?v=" + v["id"],
            thumbnail="https://i.ytimg.com/vi/" + v["id"] + "/hqdefault.jpg",
            saved=saved.get(v["id"]),
            topics=labels.get(v["id"], []),
        )
        if v.get("analysis"):
            reason = v["analysis"]
        elif score and score > 1:
            reason = packaging_note(v["title"])
        elif baseline:
            reason = "Compare its opening with the stronger performers on this channel."
        else:
            reason = "More comparable uploads are needed to judge performance."
        v["reason"] = reason
    return sorted(
        vids,
        key=lambda v: (
            v["score"] is not None,
            v["score_raw"] or 0,
            v.get("published") or "",
        ),
        reverse=True,
    )


def save(db, vid, note=None):
    existing = get(db, "saved", vid)
    if not existing:
        v = next((v for v in ranked(db) if v["id"] == vid), None)
        if not v:
            raise ValueError("Video not found.")
        existing = {
            "id": vid,
            "date": now(),
            "views": v.get("views"),
            "score": v["score"],
            "note": "",
        }
    if note is not None:
        existing["note"] = note
    put(db, "saved", vid, existing)
    return existing
