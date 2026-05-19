"""YouTube integration — live-status detection + sermon auto-import.

LIVE STATUS
-----------
YouTube Data API's only "is this channel live right now" call is
`search.list?eventType=live`, which costs **100 quota units** (free tier =
10,000/day). Polling that every 5 min = 28,800 units/day → quota blown by
mid-morning.

So the primary detector here is a **zero-quota HTML probe**: we fetch
`https://www.youtube.com/channel/<id>/live` (a normal web request, no API
key, no quota) and parse the embedded player JSON for `"isLive":true`. The
Data API `search.list` is kept only as a rare fallback when the probe is
inconclusive, and is itself rate-limited.

SERMON IMPORT
-------------
`playlistItems.list` on the channel's uploads playlist costs just **1 unit**,
so importing the latest videos as Sermon rows is essentially free.
"""
import re
import time
import json

import requests
from flask import current_app

_LIVE_CACHE = {"checked_at": 0, "is_live": False, "video_id": "", "title": ""}
_CACHE_TTL = 90  # seconds — how long get_live_status() trusts the cache
_API_FALLBACK_MIN_INTERVAL = 900  # don't spend API quota more than once / 15 min
_last_api_fallback_at = 0

_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


# ----------------------------------------------------- zero-quota live probe
def _check_live_via_scrape(channel_id: str):
    """Return {is_live,video_id,title} by reading the channel's /live page.

    Zero API quota. Returns None if the request fails (caller may fall back).
    """
    url = f"https://www.youtube.com/channel/{channel_id}/live"
    try:
        r = requests.get(
            url,
            headers={"User-Agent": _UA, "Accept-Language": "en-US,en;q=0.9"},
            timeout=8,
        )
        if r.status_code != 200:
            return None
        html = r.text
    except Exception:
        current_app.logger.warning("YouTube /live scrape failed", exc_info=True)
        return None

    # ytInitialPlayerResponse holds the authoritative live flag
    m = re.search(r"ytInitialPlayerResponse\s*=\s*(\{.+?\})\s*;</script>", html, re.DOTALL)
    if not m:
        m = re.search(r"ytInitialPlayerResponse\s*=\s*(\{.+?\})\s*;\s*var ", html, re.DOTALL)
    if m:
        try:
            data = json.loads(m.group(1))
            vd = data.get("videoDetails") or {}
            is_live = bool(vd.get("isLive") or vd.get("isLiveContent") and vd.get("isLive"))
            # isLiveContent is true for VODs of past streams too — require isLive
            is_live = bool(vd.get("isLive"))
            if is_live:
                return {
                    "is_live": True,
                    "video_id": vd.get("videoId", ""),
                    "title": vd.get("title", ""),
                }
        except Exception:
            pass

    # Heuristic backup: a live channel's /live canonical points to a watch URL
    canon = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', html)
    if canon and ('"isLive":true' in html or '"style":"LIVE"' in html):
        title = ""
        tm = re.search(r'<meta name="title" content="([^"]+)"', html)
        if tm:
            title = tm.group(1)
        return {"is_live": True, "video_id": canon.group(1), "title": title}

    return {"is_live": False, "video_id": "", "title": ""}


# ------------------------------------------------- API fallback (100 units)
def _check_live_via_api(channel_id: str, api_key: str):
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "channelId": channel_id,
                "eventType": "live",
                "type": "video",
                "key": api_key,
                "maxResults": 1,
            },
            timeout=8,
        )
        data = resp.json()
        if "error" in data:
            current_app.logger.warning("YouTube API error: %s", data["error"].get("message"))
            return None
        items = data.get("items") or []
        if items:
            it = items[0]
            return {
                "is_live": True,
                "video_id": (it.get("id") or {}).get("videoId", ""),
                "title": (it.get("snippet") or {}).get("title", ""),
            }
        return {"is_live": False, "video_id": "", "title": ""}
    except Exception:
        current_app.logger.warning("YouTube API live poll failed", exc_info=True)
        return None


def refresh_live_status():
    """Re-probe and update the module cache. Scrape first; API only as a
    last resort and at most once every 15 min to protect the quota."""
    global _last_api_fallback_at
    channel = current_app.config.get("YOUTUBE_CHANNEL_ID")
    if not channel:
        return _LIVE_CACHE

    result = _check_live_via_scrape(channel)

    if result is None:
        # Scrape failed entirely — fall back to API, rate-limited
        api_key = current_app.config.get("YOUTUBE_API_KEY")
        now = time.time()
        if api_key and (now - _last_api_fallback_at) > _API_FALLBACK_MIN_INTERVAL:
            _last_api_fallback_at = now
            result = _check_live_via_api(channel, api_key)

    if result is not None:
        _LIVE_CACHE.update({
            "checked_at": time.time(),
            "is_live": result["is_live"],
            "video_id": result["video_id"],
            "title": result["title"],
        })
    else:
        _LIVE_CACHE["checked_at"] = time.time()  # avoid hammering on persistent failure
    return _LIVE_CACHE


def get_live_status():
    if time.time() - _LIVE_CACHE["checked_at"] > _CACHE_TTL:
        return refresh_live_status()
    return _LIVE_CACHE


# ===================================================================
#  Sermon auto-import — pull latest channel uploads as Sermon rows
# ===================================================================

# A video is treated as a "Short" if it's <= this many seconds.
# YouTube's own Shorts ceiling is 180s; this cleanly separates the
# channel's worship-clip Shorts from full sermons / Masses.
SHORT_MAX_SECONDS = 180

_ISO_DUR = re.compile(
    r"P(?:(?P<d>\d+)D)?T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?"
)


def _iso_duration_to_seconds(iso: str) -> int:
    """'PT1H2M10S' → 3730. Returns 0 on parse failure."""
    if not iso:
        return 0
    m = _ISO_DUR.fullmatch(iso)
    if not m:
        return 0
    d = int(m.group("d") or 0)
    h = int(m.group("h") or 0)
    mi = int(m.group("m") or 0)
    s = int(m.group("s") or 0)
    return d * 86400 + h * 3600 + mi * 60 + s


def fetch_durations(video_ids: list[str]) -> dict[str, int]:
    """Map {video_id: duration_seconds} via videos.list (1 unit / 50 ids)."""
    api_key = current_app.config.get("YOUTUBE_API_KEY")
    if not (api_key and video_ids):
        return {}
    out: dict[str, int] = {}
    # videos.list accepts up to 50 ids per call
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={
                    "part": "contentDetails",
                    "id": ",".join(batch),
                    "key": api_key,
                    "maxResults": 50,
                },
                timeout=10,
            )
            data = r.json()
            if "error" in data:
                current_app.logger.warning("YouTube videos.list error: %s", data["error"].get("message"))
                continue
            for it in data.get("items", []):
                vid = it.get("id", "")
                dur = (it.get("contentDetails") or {}).get("duration", "")
                if vid:
                    out[vid] = _iso_duration_to_seconds(dur)
        except Exception:
            current_app.logger.warning("YouTube durations fetch failed", exc_info=True)
    return out


def _uploads_playlist_id(channel_id: str) -> str:
    """The uploads playlist is the channel id with the UC→UU prefix swap."""
    if channel_id.startswith("UC"):
        return "UU" + channel_id[2:]
    return ""


def fetch_recent_uploads(max_results: int = 25) -> list[dict]:
    """Return recent uploads as [{video_id,title,description,published_at,thumbnail}].
    Costs 1 quota unit per 50 items via playlistItems.list."""
    api_key = current_app.config.get("YOUTUBE_API_KEY")
    channel = current_app.config.get("YOUTUBE_CHANNEL_ID")
    if not (api_key and channel):
        return []
    playlist = _uploads_playlist_id(channel)
    if not playlist:
        return []
    try:
        r = requests.get(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={
                "part": "snippet,contentDetails",
                "playlistId": playlist,
                "maxResults": min(max_results, 50),
                "key": api_key,
            },
            timeout=10,
        )
        data = r.json()
        if "error" in data:
            current_app.logger.warning("YouTube playlistItems error: %s", data["error"].get("message"))
            return []
        out = []
        for it in data.get("items", []):
            sn = it.get("snippet", {})
            cd = it.get("contentDetails", {})
            vid = cd.get("videoId") or (sn.get("resourceId") or {}).get("videoId", "")
            if not vid:
                continue
            thumbs = sn.get("thumbnails", {})
            thumb = (
                (thumbs.get("maxres") or thumbs.get("standard") or
                 thumbs.get("high") or thumbs.get("medium") or {}).get("url", "")
            )
            out.append({
                "video_id": vid,
                "title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "published_at": cd.get("videoPublishedAt") or sn.get("publishedAt", ""),
                "thumbnail": thumb,
            })
        return out
    except Exception:
        current_app.logger.warning("YouTube uploads fetch failed", exc_info=True)
        return []


def import_new_sermons(max_results: int = 25) -> int:
    """Create Sermon rows for any uploads not already in the DB.
    Returns the number of new sermons added."""
    from datetime import datetime
    from extensions import db
    from models import Sermon

    uploads = fetch_recent_uploads(max_results)
    if not uploads:
        return 0

    # One cheap videos.list call classifies every upload as Short vs Video
    durations = fetch_durations([u["video_id"] for u in uploads])

    added = 0
    for u in uploads:
        vid = u["video_id"]
        secs = durations.get(vid, 0)
        is_short = 0 < secs <= SHORT_MAX_SECONDS
        # Shorts get the /shorts/ URL so the embed/player behaves correctly
        url = (f"https://www.youtube.com/shorts/{vid}"
               if is_short else f"https://www.youtube.com/watch?v={vid}")
        exists = Sermon.query.filter(Sermon.youtube_url.like(f"%{vid}%")).first()
        if exists:
            # keep existing rows fresh on duration/classification
            if exists.duration_seconds != secs or exists.is_short != is_short:
                exists.duration_seconds = secs
                exists.is_short = is_short
                exists.youtube_url = url
            continue
        published = None
        if u["published_at"]:
            try:
                published = datetime.fromisoformat(u["published_at"].replace("Z", "+00:00"))
            except Exception:
                published = None
        sermon = Sermon(
            title_en=(u["title"][:255] or "Untitled"),
            title_ta="",
            youtube_url=url,
            thumbnail_url=u["thumbnail"],
            description_en=u["description"][:2000],
            description_ta="",
            published_at=published or datetime.utcnow(),
            is_short=is_short,
            duration_seconds=secs,
        )
        db.session.add(sermon)
        added += 1

    db.session.commit()
    if added:
        current_app.logger.info("Imported %d new YouTube items", added)
    return added


def backfill_classification(limit: int = 200) -> int:
    """Classify existing Sermon rows that have no duration yet.
    Returns count updated. Cheap: 1 quota unit per 50 rows."""
    from extensions import db
    from models import Sermon

    rows = Sermon.query.filter(Sermon.duration_seconds == 0).limit(limit).all()
    if not rows:
        return 0
    id_to_row = {}
    for r in rows:
        vid = r.video_id
        if vid:
            id_to_row[vid] = r
    durations = fetch_durations(list(id_to_row.keys()))
    updated = 0
    for vid, secs in durations.items():
        r = id_to_row.get(vid)
        if not r:
            continue
        r.duration_seconds = secs
        r.is_short = 0 < secs <= SHORT_MAX_SECONDS
        if r.is_short and "/shorts/" not in (r.youtube_url or ""):
            r.youtube_url = f"https://www.youtube.com/shorts/{vid}"
        updated += 1
    db.session.commit()
    current_app.logger.info("Backfilled classification for %d sermons", updated)
    return updated


# ===================================================================
#  Full-channel import + auto-categorisation
# ===================================================================

# Title/description signals that a video is actual preaching.
_SERMON_KW = (
    # English
    "sermon", "homily", "homilies", "preaching", "message", "reflection",
    "word of god", "gospel reflection", "bible study", "retreat message",
    "convention message", "teaching", "spiritual talk", "lenten message",
    "sunday message", "daily reflection", "meditation message",
    # Tamil
    "மறையுரை", "பிரசங்கம்", "தியானம்", "கருத்துரை", "மறைக்கல்வி",
    "நற்செய்தி விளக்கம்", "வார்த்தை", "செய்தி", "உரை", "சிந்தனை",
    "ஞாயிறு மறையுரை", "தவக்கால சிந்தனை",
)

# Strong signals it is a song / Mass / event → keep as "video", not a sermon.
_NON_SERMON_KW = (
    "song", "songs", "geethangal", "geetham", "hymn", "worship", "music",
    "instrumental", "cover", "lyric", "album", "track",
    "பாடல்", "பாடல்கள்", "கீதம்", "கீதங்கள்", "இசை", "பாடிய",
    "திருப்பலி", "holy mass", "first holy communion", "first mass",
    "ordination", "festival", "விழா", "திருவிழா", "பவனி",
    "trailer", "promo", "teaser", "shorts",
)


def _guess_is_sermon(title: str, description: str = "") -> bool:
    """Heuristic pre-classification. Priest can always override in admin."""
    blob = f"{title} {description}".lower()
    if any(k in blob for k in _NON_SERMON_KW):
        return False
    return any(k in blob for k in _SERMON_KW)


def fetch_all_uploads(max_pages: int = 40) -> list[dict]:
    """Paginate the ENTIRE uploads playlist. ~1 quota unit per 50 videos.
    max_pages caps the spend (40 pages = up to 2000 videos = 40 units)."""
    api_key = current_app.config.get("YOUTUBE_API_KEY")
    channel = current_app.config.get("YOUTUBE_CHANNEL_ID")
    if not (api_key and channel):
        return []
    playlist = _uploads_playlist_id(channel)
    if not playlist:
        return []

    out: list[dict] = []
    page_token = None
    pages = 0
    while pages < max_pages:
        params = {
            "part": "snippet,contentDetails",
            "playlistId": playlist,
            "maxResults": 50,
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/playlistItems",
                params=params, timeout=15,
            )
            data = r.json()
        except Exception:
            current_app.logger.warning("YouTube full uploads page failed", exc_info=True)
            break
        if "error" in data:
            current_app.logger.warning("YouTube playlistItems error: %s", data["error"].get("message"))
            break
        for it in data.get("items", []):
            sn = it.get("snippet", {})
            cd = it.get("contentDetails", {})
            vid = cd.get("videoId") or (sn.get("resourceId") or {}).get("videoId", "")
            if not vid:
                continue
            thumbs = sn.get("thumbnails", {})
            thumb = (
                (thumbs.get("maxres") or thumbs.get("standard") or
                 thumbs.get("high") or thumbs.get("medium") or {}).get("url", "")
            )
            out.append({
                "video_id": vid,
                "title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "published_at": cd.get("videoPublishedAt") or sn.get("publishedAt", ""),
                "thumbnail": thumb,
            })
        pages += 1
        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return out


def import_all_videos(auto_classify: bool = True, max_pages: int = 40) -> dict:
    """Import EVERY video on the channel, classify Short/Sermon/Video.

    - Shorts: auto by duration (<= SHORT_MAX_SECONDS)
    - Sermon: keyword heuristic when auto_classify=True (priest overrides in admin)
    - Existing rows: duration/short refreshed; is_sermon left ALONE so manual
      curation is never clobbered.
    Returns {added, updated, total, sermons, videos, shorts}.
    """
    from datetime import datetime
    from extensions import db
    from models import Sermon

    uploads = fetch_all_uploads(max_pages=max_pages)
    if not uploads:
        return {"added": 0, "updated": 0, "total": 0, "sermons": 0, "videos": 0, "shorts": 0}

    # Batch durations (50 ids/call)
    ids = [u["video_id"] for u in uploads]
    durations: dict[str, int] = {}
    for i in range(0, len(ids), 50):
        durations.update(fetch_durations(ids[i:i + 50]))

    # Pre-load existing rows by video id (one query, not N)
    existing = {}
    for s in Sermon.query.all():
        v = s.video_id
        if v:
            existing[v] = s

    added = updated = 0
    for u in uploads:
        vid = u["video_id"]
        secs = durations.get(vid, 0)
        is_short = 0 < secs <= SHORT_MAX_SECONDS
        url = (f"https://www.youtube.com/shorts/{vid}"
               if is_short else f"https://www.youtube.com/watch?v={vid}")

        row = existing.get(vid)
        if row:
            changed = False
            if row.duration_seconds != secs:
                row.duration_seconds = secs; changed = True
            if row.is_short != is_short:
                row.is_short = is_short; changed = True
                row.youtube_url = url
            if changed:
                updated += 1
            continue

        published = None
        if u["published_at"]:
            try:
                published = datetime.fromisoformat(u["published_at"].replace("Z", "+00:00"))
            except Exception:
                published = None

        guess_sermon = (
            (not is_short) and auto_classify
            and _guess_is_sermon(u["title"], u["description"])
        )
        db.session.add(Sermon(
            title_en=(u["title"][:255] or "Untitled"),
            title_ta="",
            youtube_url=url,
            thumbnail_url=u["thumbnail"],
            description_en=(u["description"] or "")[:2000],
            description_ta="",
            published_at=published or datetime.utcnow(),
            is_short=is_short,
            is_sermon=bool(guess_sermon),
            duration_seconds=secs,
        ))
        added += 1

    db.session.commit()

    sermons = Sermon.query.filter(Sermon.is_sermon.is_(True), Sermon.is_short.is_(False)).count()
    videos = Sermon.query.filter(Sermon.is_sermon.is_(False), Sermon.is_short.is_(False)).count()
    shorts = Sermon.query.filter(Sermon.is_short.is_(True)).count()
    total = Sermon.query.count()

    # Record the sync so the admin page can show "last synced X ago"
    try:
        from models import SiteSetting
        from datetime import datetime as _dt
        SiteSetting.set("youtube_last_sync", _dt.utcnow().isoformat())
        SiteSetting.set(
            "youtube_last_sync_summary",
            f"+{added} new, {updated} updated · {total} total "
            f"({sermons} sermons / {videos} videos / {shorts} shorts)",
        )
        db.session.commit()
    except Exception:
        current_app.logger.warning("Could not record youtube_last_sync", exc_info=True)

    current_app.logger.info(
        "Full import: +%d new, %d updated → %d total (%d sermons, %d videos, %d shorts)",
        added, updated, total, sermons, videos, shorts,
    )
    return {"added": added, "updated": updated, "total": total,
            "sermons": sermons, "videos": videos, "shorts": shorts}
