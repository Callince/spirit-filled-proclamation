"""mycatholic.life saint-of-the-day source.

Scrapes the "Saints of the Liturgical Year" index once a week, builds a
{(month, day) -> [url, ...]} map, and on demand fetches the individual saint
page (name + reflection bio + image + quote).

Used as the *primary* source in services/saint_of_day.py — falls back to
catholic.org if mycatholic.life has no page for the date.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date as _date, datetime, timedelta
from pathlib import Path
from typing import Optional

import requests
from flask import current_app, url_for


INDEX_URL = "https://mycatholic.life/saints/saints-of-the-liturgical-year/"
USER_AGENT = "Mozilla/5.0 SpiritFilledProclamation/1.0"
INDEX_TTL = timedelta(days=7)

# Map English month names → number (handles both "may" and "may-")
_MONTH_NUMS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}

# Map for parsing URL slugs — matches both:
#   may-12-saint-pancras-martyr            (month-first)
#   12-may-saint-pancras-martyr            (day-first)
#   21-may-saint-christopher-magallanes-...
_RE_MONTH_FIRST = re.compile(
    r"^(january|february|march|april|may|june|july|august|september|october|november|december)-+(\d{1,2})\b",
    re.IGNORECASE,
)
_RE_DAY_FIRST = re.compile(
    r"^(\d{1,2})-+(january|february|march|april|may|june|july|august|september|october|november|december)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- URL parsing
def _parse_url_for_date(url: str) -> Optional[tuple[int, int]]:
    """Extract (month, day) from a saint-page URL slug.

    Returns None if the slug doesn't match the date pattern.
    """
    slug = url.rstrip("/").rsplit("/", 1)[-1].lower()
    m = _RE_MONTH_FIRST.match(slug)
    if m:
        return (_MONTH_NUMS[m.group(1).lower()], int(m.group(2)))
    m = _RE_DAY_FIRST.match(slug)
    if m:
        return (_MONTH_NUMS[m.group(2).lower()], int(m.group(1)))
    return None


# ----------------------------------------------------------------- Index cache
def _index_path() -> Path:
    p = Path(current_app.instance_path) / "mcl_index.json"
    return p


def _fetch_index_raw() -> dict[str, list[str]]:
    """Fetch the index page and return {'MM-DD': [url, ...]}."""
    try:
        r = requests.get(INDEX_URL, timeout=20, headers={"User-Agent": USER_AGENT})
        if r.status_code != 200:
            return {}
    except Exception:
        current_app.logger.warning("mycatholic.life index fetch failed", exc_info=True)
        return {}

    r.encoding = "utf-8"
    links = re.findall(
        r'href="(https://mycatholic\.life/saints/saints-of-the-liturgical-year/[^"#]+)"',
        r.text,
    )
    seen: set[str] = set()
    by_date: dict[str, list[str]] = {}
    for url in links:
        url = url.rstrip("/")
        if url in seen:
            continue
        seen.add(url)
        md = _parse_url_for_date(url)
        if not md:
            continue
        key = f"{md[0]:02d}-{md[1]:02d}"
        by_date.setdefault(key, []).append(url)
    return by_date


def _get_index_cached() -> dict[str, list[str]]:
    """Return the date→URL map, refreshing weekly."""
    cache_file = _index_path()
    if cache_file.exists():
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            fetched_at = datetime.fromisoformat(data.get("fetched_at", "1970-01-01T00:00:00"))
            if datetime.utcnow() - fetched_at < INDEX_TTL and data.get("by_date"):
                return data["by_date"]
        except Exception:
            pass

    by_date = _fetch_index_raw()
    if by_date:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(
                json.dumps({"fetched_at": datetime.utcnow().isoformat(), "by_date": by_date}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
    return by_date


# ----------------------------------------------------------- Page parsing
_RE_ENTRY_TITLE = re.compile(r'<h1[^>]*class="entry-title"[^>]*>(.+?)</h1>', re.DOTALL)
_RE_ENTRY_OPEN = re.compile(r'<div[^>]*class="entry-content"[^>]*>')
_RE_ENTRY_END = re.compile(r'<footer[^>]*class="entry-meta"|</article>')
_RE_IMG_SRC = re.compile(r'<img[^>]+src="([^"]+)"')
_RE_PARA = re.compile(r"<p[^>]*>(.+?)</p>", re.DOTALL)
_RE_TAG = re.compile(r"<[^>]+>")
_RE_WS = re.compile(r"\s+")
_RE_NL = re.compile(r"\n{3,}")


def _strip_html(s: str) -> str:
    s = _RE_TAG.sub("", s)
    # Decode common entities
    s = (
        s.replace("&amp;", "&")
        .replace("&nbsp;", " ")
        .replace("&#8211;", "—")
        .replace("&#8212;", "—")
        .replace("&#8217;", "’")
        .replace("&#8216;", "‘")
        .replace("&#8220;", "“")
        .replace("&#8221;", "”")
        .replace("&#8230;", "…")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    s = _RE_WS.sub(" ", s).strip()
    return s


def _classify_type(slug: str, name: str) -> str:
    s = (slug + " " + name).lower()
    if "solemnity" in s:
        return "SOLEMNITY"
    if "feast" in s:
        return "FEAST"
    if "optional-memorial" in s or "optional memorial" in s:
        return "OPT_MEMORIAL"
    if "memorial" in s:
        return "MEMORIAL"
    return "MEMORIAL"


def fetch_saint_page(url: str) -> Optional[dict]:
    """Fetch one saint page and parse it into a normalized dict.

    Returns None if the page cannot be parsed.
    """
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": USER_AGENT})
        if r.status_code != 200:
            return None
    except Exception:
        current_app.logger.warning("mycatholic.life saint fetch failed: %s", url, exc_info=True)
        return None

    # The site serves UTF-8 but doesn't always advertise it correctly in headers
    r.encoding = "utf-8"
    html = r.text

    # Title
    m = _RE_ENTRY_TITLE.search(html)
    if not m:
        return None
    name = _strip_html(m.group(1))

    # Content block
    start_m = _RE_ENTRY_OPEN.search(html)
    if not start_m:
        return None
    content_start = start_m.end()
    end_m = _RE_ENTRY_END.search(html, content_start)
    content = html[content_start : (end_m.start() if end_m else len(html))]

    # First content image — skip the "Saints and Feasts" book-promo image
    image = ""
    for src in _RE_IMG_SRC.findall(content):
        low = src.lower()
        if "saints-and-feasts" in low or "books" in low:
            continue
        if low.endswith(".gif"):
            continue
        image = src
        break

    # Walk paragraphs, looking for Quote: / Reflection: prefixes
    quote = ""
    reflection_parts: list[str] = []
    in_reflection = False
    intro_parts: list[str] = []
    intro_done = False

    for raw in _RE_PARA.findall(content):
        txt = _strip_html(raw)
        if not txt:
            continue
        low = txt.lower()

        # Skip caption/credit lines
        if low.startswith("image:") or low.startswith("photo:") or low.startswith("podcast"):
            continue

        if low.startswith("quote:"):
            quote = txt[len("Quote:"):].strip(" —–-")
            intro_done = True
            continue

        if low.startswith("reflection:"):
            in_reflection = True
            after = txt[len("Reflection:"):].strip()
            if after:
                reflection_parts.append(after)
            intro_done = True
            continue

        if in_reflection:
            # Stop at common closing markers
            if (
                low.startswith("prayer:")
                or low.startswith("further reading")
                or low.startswith("audio version")
                or low.startswith("download")
                or low.startswith("books available")
            ):
                break
            reflection_parts.append(txt)
            continue

        # Pre-Quote text: lifespan, patronage, etc. — kept as fallback intro
        if not intro_done and len(txt) < 600:
            intro_parts.append(txt)

    description = "\n\n".join(reflection_parts).strip()
    if not description and intro_parts:
        description = "\n\n".join(intro_parts).strip()

    description = _RE_NL.sub("\n\n", description)

    slug = url.rstrip("/").rsplit("/", 1)[-1]
    return {
        "name": name,
        "description": description,
        "image": image,
        "quote": quote,
        "source_url": url,
        "type": _classify_type(slug, name),
    }


# ----------------------------------------------------------- Image cache
_IMG_EXT_MAP = {
    "image/jpeg": ".jpg",
    "image/jpg":  ".jpg",
    "image/png":  ".png",
    "image/webp": ".webp",
    "image/gif":  ".gif",
}


def _saints_image_dir() -> Path:
    """Where we cache downloaded saint images on disk."""
    static_root = Path(current_app.root_path) / "static"
    d = static_root / "uploads" / "saints"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_image(source_url: str) -> Optional[str]:
    """Download `source_url` once and return the **/static/uploads/saints/<file>**
    path. Idempotent — subsequent calls just check disk.

    Returns None if the URL cannot be fetched / is not an image.
    """
    if not source_url:
        return None

    # Deterministic filename from URL (same source → same file → no re-download)
    sha = hashlib.sha1(source_url.encode("utf-8")).hexdigest()[:16]
    cache_dir = _saints_image_dir()

    # Fast path: any cached file already matches the hash?
    for existing in cache_dir.glob(f"{sha}.*"):
        return f"/static/uploads/saints/{existing.name}"

    # Slow path: download
    try:
        r = requests.get(source_url, timeout=20, headers={"User-Agent": USER_AGENT}, stream=True)
        if r.status_code != 200:
            return None
        ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        # Reject anything that isn't a real image (catholic.org returns
        # text/html "Not readable file" stubs for missing images)
        if not ctype.startswith("image/"):
            return None
        ext = _IMG_EXT_MAP.get(ctype)
        if not ext:
            url_ext = os.path.splitext(source_url.split("?")[0])[1].lower()
            ext = url_ext if url_ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"} else ".jpg"
        dest = cache_dir / f"{sha}{ext}"
        total = 0
        with open(dest, "wb") as fh:
            for chunk in r.iter_content(8192):
                fh.write(chunk)
                total += len(chunk)
        # Reject suspiciously small files (likely error pages/stubs)
        if total < 1024:
            try:
                dest.unlink()
            except Exception:
                pass
            return None
    except Exception:
        current_app.logger.warning("Saint image download failed: %s", source_url, exc_info=True)
        return None

    return f"/static/uploads/saints/{dest.name}"


# ----------------------------------------------------------- Public entry point
def fetch_for_date(d: _date) -> Optional[dict]:
    """Return the day's saint from mycatholic.life, or None if no page exists."""
    by_date = _get_index_cached()
    key = f"{d.month:02d}-{d.day:02d}"
    urls = by_date.get(key) or []
    if not urls:
        return None

    # If multiple saints share a date, prefer SOLEMNITY > FEAST > MEMORIAL > OPT_MEMORIAL
    # We can rank by URL slug since the slug encodes the type
    def rank(url: str) -> int:
        s = url.lower()
        if "solemnity" in s:
            return 0
        if "--feast" in s or "-feast" in s.split("/")[-1][-10:]:
            return 1
        if "optional-memorial" in s:
            return 3
        if "memorial" in s:
            return 2
        return 4

    urls_sorted = sorted(urls, key=rank)
    for url in urls_sorted:
        result = fetch_saint_page(url)
        if result and result.get("name"):
            return result
    return None
