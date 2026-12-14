"""Decodo Web Data API transport and normalization for public YouTube sources."""
import codecs
import base64
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from contextvars import ContextVar
from contextlib import contextmanager
from threading import Lock


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RefreshLimit(Exception):
    pass


_budget = ContextVar("decodo_budget", default=None)


@contextmanager
def request_budget(limit):
    remaining = iter(range(limit))
    lock = Lock()

    def reserve():
        with lock:
            if next(remaining, None) is None:
                raise RefreshLimit(f"Stopped after {limit} Decodo requests. Earlier results were saved.")

    token = _budget.set(reserve)
    try:
        yield
    finally:
        _budget.reset(token)


API = "https://data.decodo.com/v1/"
CONFIG = (
    Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "research-board"
)
PROFILE = Path(__file__).resolve().with_name(".research-board-profile")
KEYFILE = PROFILE.with_name(".env")
LEGACY = CONFIG / "decodo.key"
ISOLATED = PROFILE.is_file()
if ISOLATED:
    profile_id = PROFILE.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{32}", profile_id):
        raise ValueError("Invalid Research Board credential profile.")
    LEGACY = CONFIG / "profiles" / profile_id / "decodo.key"


def environment_key():
    return "" if ISOLATED else os.getenv("DECODO_API_KEY", "").strip()


ENV_LINE = re.compile(r"^\s*(?:export\s+)?DECODO_API_KEY\s*=\s*(.*?)\s*$")


def saved_key():
    if KEYFILE.is_file():
        for line in reversed(KEYFILE.read_text(encoding="utf-8").splitlines()):
            match = ENV_LINE.match(line)
            if match:
                return match[1].strip().strip("'\"")
        return ""
    # Older boards saved keys in user config. Only reuse one paired with this workspace.
    if not LEGACY.is_file():
        return ""
    if ISOLATED:
        return LEGACY.read_text().strip()
    import store

    if not store.DB.is_file():
        return ""
    with sqlite3.connect(store.DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        auth = store.get(db, "config", "auth", {})
    value = LEGACY.read_text().strip()
    return (
        value if auth.get("token") == hashlib.sha256(value.encode()).hexdigest() else ""
    )


def key():
    return environment_key() or saved_key()


def save_key(value):
    value = value.strip()
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,2048}", value):
        raise ValueError("Enter the Web Data API key copied from Decodo.")
    if environment_key():
        raise ValueError(
            "This session uses DECODO_API_KEY. Update that environment variable to change keys."
        )
    existing = (
        KEYFILE.read_text(encoding="utf-8").splitlines() if KEYFILE.is_file() else []
    )
    lines = [line for line in existing if not ENV_LINE.match(line)]
    lines.append("DECODO_API_KEY=" + value)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=KEYFILE.parent, delete=False
    ) as f:
        temp = Path(f.name)
        try:
            f.write("\n".join(lines) + "\n")
            f.flush()
            f.close()
            os.replace(temp, KEYFILE)
        finally:
            temp.unlink(missing_ok=True)


def request(path, body=None):
    token = key()
    if not token:
        raise ValueError("Connect Decodo in Settings first.")
    req = Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        reserve = _budget.get()
        if reserve is not None:
            reserve()
        with build_opener(NoRedirects()).open(req, timeout=45) as response:
            limit = 16 * 1024 * 1024
            payload = response.read(limit + 1)
            if len(payload) > limit:
                raise ValueError("Decodo response exceeds the 16 MiB import limit.")
            return json.loads(payload)
    except HTTPError as error:
        if error.code in (401, 403):
            raise PermissionError(
                "Decodo denied this request. Check the API key and plan access."
            ) from None
        if error.code == 429:
            raise ValueError("Decodo rate limit reached. Try again later.") from None
        raise ValueError(
            f"Decodo returned HTTP {error.code} for {path.split('?')[0]}."
        ) from None
    except (TimeoutError, URLError, json.JSONDecodeError) as error:
        raise ValueError(
            "Decodo did not return a usable response. Try again later."
        ) from error


def content(response):
    rows = response.get("results", [])
    if not isinstance(rows, list) or not rows:
        raise ValueError("Decodo returned no result envelope.")
    row = rows[0]
    if int(row.get("status_code") or 200) in range(400, 600):
        raise ValueError("The source page could not be fetched.")
    obj = row.get("content")
    if isinstance(obj, str):
        obj = json.loads(obj)
    if isinstance(obj, dict) and obj.get("errors"):
        raise ValueError("Decodo could not parse the source page.")
    return obj.get("results", obj) if isinstance(obj, dict) else obj


def scrape(target, query, **options):
    return content(request("scrape", {"target": target, "query": query, **options}))


def handle(value):
    value = unquote(value.strip())
    if "/" in value:
        url = urlsplit(value if "://" in value else "https://" + value)
        if url.hostname not in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            raise ValueError("Use a YouTube @handle or a youtube.com/@handle URL.")
        value = url.path.strip("/").split("/")[0]
        if not value.startswith("@"):
            raise ValueError("Use the channel’s @handle URL.")
    if not re.fullmatch(r"@?[\w.\-·]{1,60}", value):
        raise ValueError("Enter a valid YouTube @handle.")
    return "@" + value.lstrip("@").lower()


def video_id(value):
    url = urlsplit(str(value))
    candidate = parse_qs(url.query).get("v", [url.path.split("/")[-1]])[0]
    return candidate if re.fullmatch(r"[A-Za-z0-9_-]{11}", candidate) else ""


def number(value):
    if str(value).strip().lower() == "no views":
        return 0
    match = re.search(r"([\d,.]+)\s*([kmb]?)", str(value or ""), re.I)
    if match:
        return int(
            float(match[1].replace(",", ""))
            * {"": 1, "k": 1000, "m": 10**6, "b": 10**9}[match[2].lower()]
        )
    return 0 if value == 0 else None


def published(raw):
    raw = str(raw or "")
    if re.fullmatch(r"\d{8}", raw):
        raw = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"
    if re.fullmatch(r"\d{4}-\d\d-\d\d", raw):
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            return None
    match = re.search(
        r"\b(\d+|an?|one)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h|days?|d|weeks?|wks?|w|months?|mos?|years?|yrs?|y)\b",
        raw.lower(),
    )
    if match:
        unit = match[2]
        days = (
            30
            if unit.startswith("mo")
            else {"s": 0, "m": 0, "h": 0, "d": 1, "w": 7, "y": 365}[unit[0]]
        )
        if len(match[1]) > 7:
            return None
        magnitude = int(match[1]) if match[1].isdigit() else 1
        if magnitude * days >= date.today().toordinal():
            return None
        return (date.today() - timedelta(days=magnitude * days)).isoformat()
    return None


def duration(value):
    if isinstance(value, int):
        return value
    if re.fullmatch(r"\d+(?::\d{2}){1,2}", str(value or "")):
        total = 0
        for part in value.split(":"):
            total = total * 60 + int(part)
        return total
    return None


def yt_text(obj):
    return obj.get("simpleText") or "".join(
        r.get("text", "") for r in obj.get("runs", [])
    )


def channel_avatar(value):
    if isinstance(value, dict):
        value = value.get("url") or value.get("thumbnails")
    if isinstance(value, list):
        return next((url for item in value if (url := channel_avatar(item))), "")
    if isinstance(value, str) and re.fullmatch(
        r"https://(?:yt3\.googleusercontent\.com|yt3\.ggpht\.com)/[a-zA-Z0-9_=/.-]{1,1024}", value
    ):
        return value
    return ""


def public_avatar(channel_handle):
    # The channel's Open Graph image also works for older imports and API results without photos.
    from html.parser import HTMLParser
    from urllib.parse import quote

    class ImageMeta(HTMLParser):
        avatar = ""
        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag == "meta" and a.get("property") == "og:image":
                self.avatar = channel_avatar(a.get("content"))

    url = "https://www.youtube.com/" + quote(handle(channel_handle), safe="@")
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with build_opener(NoRedirects()).open(req, timeout=5) as response:
            parser = ImageMeta()
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            for _ in range(40):
                chunk = response.read(65536)
                if not chunk:
                    break
                parser.feed(decoder.decode(chunk))
                if parser.avatar:
                    break
            return parser.avatar
    except (OSError, ValueError):
        return ""


def channel(channel_handle, limit=20):
    obj = scrape("youtube_channel", channel_handle, parse=True, limit=limit)
    if not isinstance(obj, dict) or not isinstance(obj.get("videos"), list):
        raise ValueError(
            "Decodo did not return a channel video list. Check the handle."
        )
    videos = []
    for row in obj["videos"]:
        vid = video_id(row.get("url", ""))
        if vid:
            videos.append(
                dict(
                    id=vid,
                    title=row.get("title") or vid,
                    handle=channel_handle,
                    views=number(row.get("view_count")),
                    published=published(row.get("upload_date"))
                    or published(row.get("upload_date_relative")),
                    exact_date=bool(published(row.get("upload_date"))),
                    duration=duration(row.get("duration")),
                    kind="short" if "/shorts/" in row.get("url", "") else "video",
                )
            )
    return {
        "handle": channel_handle,
        "channel_id": obj.get("id"),
        "name": obj.get("name") or channel_handle,
        "description": obj.get("description", ""),
        "avatar": next((url for key in ("avatar", "avatar_url", "channel_avatar", "thumbnail", "thumbnails")
                        if (url := channel_avatar(obj.get(key)))), ""),
        "subscribers": number(obj.get("subscriber_count")),
        "views": number(obj.get("view_count")),
        "uploads": number(obj.get("video_count")),
    }, videos


def playlist_items(node):
    if isinstance(node, list):
        for item in node:
            yield from playlist_items(item)
    elif isinstance(node, dict):
        for key, item in node.items():
            if key in (
                "shortsLockupViewModel",
                "playlistVideoRenderer",
                "continuationItemRenderer",
            ):
                yield key, item
            elif isinstance(item, (dict, list)):
                yield from playlist_items(item)


class PlaylistPageLimit(ValueError):
    pass


def public_playlist(h, channel_id, prefix, pages):
    """Read only this channel's public playlist, including continuation pages."""

    def fetch(body):
        if next(pages, None) is None:
            raise PlaylistPageLimit(
                "Reached the channel import limit of 12 playlist pages."
            )
        return request("scrape", body)

    playlist = prefix + channel_id[2:]
    result = fetch(
        {
            "url": "https://www.youtube.com/playlist?list=" + playlist + "&hl=en",
            "geo": "United States",
        },
    )
    rows = result.get("results") or []
    html = rows[0].get("content", "") if rows else ""
    match = re.search(r'ytInitialData"?\]?\s*=\s*', html)
    if not match:
        raise ValueError("YouTube did not return the public playlist.")
    page = json.JSONDecoder().raw_decode(html[match.end() :])[0].get("contents", {})
    version = re.search(r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([^"]+)"', html)
    seen = set()
    while page:
        token = None
        for key, row in playlist_items(page):
            if key == "continuationItemRenderer":
                token = (
                    row.get("continuationEndpoint", {})
                    .get("continuationCommand", {})
                    .get("token")
                )
                continue
            if key == "shortsLockupViewModel":
                endpoint = (
                    row.get("onTap", {})
                    .get("innertubeCommand", {})
                    .get("reelWatchEndpoint", {})
                )
                if endpoint.get("playlistId") != playlist:
                    continue
                vid = video_id(endpoint.get("videoId", ""))
                info = row.get("overlayMetadata", {})
                title = info.get("primaryText", {}).get("content")
                views = number(info.get("secondaryText", {}).get("content"))
                kind = "short"
            else:
                owner = (row.get("shortBylineText", {}).get("runs") or [{}])[0]
                if (
                    owner.get("navigationEndpoint", {})
                    .get("browseEndpoint", {})
                    .get("browseId")
                    != channel_id
                ):
                    continue
                vid = video_id(row.get("videoId", ""))
                title = yt_text(row.get("title", {}))
                views = (
                    number(yt_text(row.get("videoInfo", {})).split("views")[0])
                    if "views" in yt_text(row.get("videoInfo", {}))
                    else None
                )
                kind = "short" if prefix == "UUSH" else "video"
            if vid and title:
                yield dict(id=vid, handle=h, title=title, views=views, kind=kind)
        if not token:
            return
        if token in seen or not version:
            raise ValueError("Could not read the next playlist page.")
        seen.add(token)
        payload = {
            "context": {
                "client": {"clientName": "WEB", "clientVersion": version[1], "hl": "en"}
            },
            "continuation": token,
        }
        page = content(
            fetch(
                {
                    "url": "https://www.youtube.com/youtubei/v1/browse",
                    "http_method": "POST",
                    "headers": {"Content-Type": "application/json"},
                    "force_headers": True,
                    "payload": base64.b64encode(json.dumps(payload).encode()).decode(),
                },
            )
        )


def metadata(vid):
    obj = scrape("youtube_metadata", vid)
    if not isinstance(obj, dict) or not obj.get("title"):
        raise ValueError("Video metadata was unavailable.")
    return dict(
        id=vid,
        title=obj["title"],
        views=number(obj.get("view_count")),
        duration=duration(obj.get("duration")),
        published=published(obj.get("upload_date")),
        exact_date=bool(published(obj.get("upload_date"))),
        handle=handle(obj["uploader_id"])
        if str(obj.get("uploader_id", "")).startswith("@")
        else None,
    )


def search(topic, days=30):
    options = {"type": "video"}
    if 0 < days <= 365:
        options["upload_date"] = (
            "this_week" if days <= 7 else "this_month" if days <= 30 else "this_year"
        )
    rows = scrape("youtube_search", topic, **options)
    if not isinstance(rows, list):
        raise ValueError("Unexpected YouTube search response.")
    result = []
    for row in rows:
        vid = video_id(row.get("videoId", ""))
        byline = row.get("ownerText") or row.get("longBylineText") or {}
        runs = byline.get("runs") or [{}]
        endpoint = runs[0].get("navigationEndpoint", {})
        path = endpoint.get("browseEndpoint", {}).get(
            "canonicalBaseUrl", ""
        ) or endpoint.get("commandMetadata", {}).get("webCommandMetadata", {}).get(
            "url", ""
        )
        if not vid or not path.startswith("/@"):
            continue
        result.append(
            dict(
                id=vid,
                handle=handle(path.strip("/").split("/")[0]),
                title=yt_text(row.get("title", {})) or vid,
                views=number(yt_text(row.get("viewCountText", {}))),
                published=published(yt_text(row.get("publishedTimeText", {}))),
                duration=duration(yt_text(row.get("lengthText", {}))),
                kind="short"
                if "/shorts/" in str(row.get("navigationEndpoint", {}))
                else "video",
            )
        )
    return result


def opening(vid):
    data = scrape("youtube_subtitles", vid)
    if not isinstance(data, dict):
        return ""
    for tracks in data.values():
        if not isinstance(tracks, dict):
            continue
        for lang in sorted(tracks, key=lambda language: not language.startswith("en")):
            track = tracks[lang]
            if not isinstance(track, dict):
                continue
            words = [
                seg.get("utf8", "")
                for ev in track.get("events", [])
                if ev.get("tStartMs", 0) < 15000
                for seg in ev.get("segs", [])
            ]
            if words:
                return " ".join(" ".join(words).split())[:600]
    return ""


def links(obj):
    if isinstance(obj, list):
        for item in obj:
            yield from links(item)
    elif isinstance(obj, dict):
        href = obj.get("url") or obj.get("link")
        if isinstance(href, str):
            yield href, obj.get("title") or href
        for item in obj.values():
            if isinstance(item, (dict, list)):
                yield from links(item)


def mapped_ids(h):
    result = request(
        "map", {"url": "https://www.youtube.com/" + h + "/videos", "sitemap": "skip"}
    )
    ids = []
    for url, _ in links(result):
        parsed = urlsplit(url)
        if parsed.hostname in (
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
        ) and parsed.path in ("/watch",):
            vid = video_id(url)
            if vid and vid not in ids:
                ids.append(vid)
    return ids


def web_creators(topic):
    response = request(
        "search", {"query": f"site:youtube.com/@ {topic} YouTube channels"}
    )
    found = []
    for href, title in links(response):
        try:
            if "/@" in href:
                found.append((handle(href), title))
        except ValueError:
            continue
    return found
