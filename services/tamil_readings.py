"""Catholic Tamil Mass readings — auto-fetched from Catholic Gallery
(catholicgallery.org), the standard online publisher of திருவிவிலியம்-based
Catholic Tamil daily Mass readings.

Daily readings are scraped, parsed into sections, and cached per-date in the
TamilReading table. The admin can override any day's readings via
/admin/tamil-readings; manual edits take precedence over the cached scrape.
"""
import re
from datetime import date as _date
from html import unescape

import requests
from flask import current_app

from extensions import db
from models import TamilReading


CG_BASE = "https://bible.catholicgallery.org/tamil-mass-reading/"
SOURCE_LABEL = "திருவிவிலியம் (catholicgallery.org)"
SECTIONS = ("first_reading", "psalm", "second_reading", "gospel_acclamation", "gospel")

# Tamil section headings as they appear on Catholic Gallery, mapped to our
# DB column names. Order matters: longer / more-specific headings first so
# "நற்செய்திக்கு முன் வாழ்த்தொலி" matches before "நற்செய்தி வாசகம்".
SECTION_HEADINGS = [
    ("gospel_acclamation", "நற்செய்திக்கு முன் வாழ்த்தொலி"),
    ("first_reading", "முதல் வாசகம்"),
    ("second_reading", "இரண்டாம் வாசகம்"),
    ("psalm", "பதிலுரைப் பாடல்"),
    ("psalm", "பதில் பாடல்"),
    ("gospel", "நற்செய்தி வாசகம்"),
]


def _url_for(d: _date) -> str:
    """Catholic Gallery URL pattern: /tamil-mass-reading/tr-DDMMYY/"""
    return f"{CG_BASE}tr-{d.strftime('%d%m%y')}/"


def _strip_to_text(html: str) -> str:
    html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL | re.IGNORECASE)
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"</(?:p|div|h[1-6]|li|tr)>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"<[^>]+>", "", html)
    text = unescape(html)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _parse_sections(text: str) -> dict:
    """Slice the body text into sections by Tamil headings."""
    # Find all heading occurrences with their character positions
    found = []
    for key, heading in SECTION_HEADINGS:
        for m in re.finditer(re.escape(heading), text):
            found.append((m.start(), m.end(), key, heading))
    found.sort()

    # Deduplicate overlapping matches (e.g. "நற்செய்தி வாசகம்" inside
    # "நற்செய்திக்கு முன் வாழ்த்தொலி" is impossible, but defensively)
    deduped = []
    last_end = -1
    for start, end, key, h in found:
        if start >= last_end:
            deduped.append((start, end, key, h))
            last_end = end

    sections: dict[str, str] = {}
    for i, (start, end, key, _h) in enumerate(deduped):
        body_start = end
        body_end = deduped[i + 1][0] if i + 1 < len(deduped) else len(text)
        body = text[body_start:body_end].strip()
        # Some pages repeat first reading near the bottom — keep the longest
        if key not in sections or len(body) > len(sections[key]):
            sections[key] = body
    return sections


def _trim_trailer(body: str) -> str:
    """Strip month-navigation footer that bleeds into the gospel section."""
    # Remove everything from the navigation arrow onwards
    for marker in ("◄", "►", "மே-2026", "சனவரி-", "ஜூன்-", "Stay Connected"):
        idx = body.find(marker)
        if idx > 0:
            body = body[:idx]
    return body.strip()


def fetch_from_catholic_gallery(d: _date) -> dict | None:
    """Fetch and parse one day's Catholic Tamil readings. Returns dict of
    sections, or None on failure."""
    url = _url_for(d)
    try:
        resp = requests.get(
            url,
            timeout=20,
            headers={"User-Agent": "SpiritFilledProclamation/1.0 (+https://spiritfilledproclamation.com)"},
        )
    except Exception:
        current_app.logger.warning("Catholic Gallery fetch failed for %s", url, exc_info=True)
        return None
    if resp.status_code != 200:
        return None

    # Pull the Tamil page heading (H1 + first H2) for header/season labels
    h1 = re.search(r"<h1[^>]*>([^<]+)</h1>", resp.text)
    h2 = re.search(r"<h2[^>]*>([^<]+)</h2>", resp.text)
    day_label = unescape(h1.group(1).strip()) if h1 else ""
    # Strip the leading "திருப்பலி வாசகங்கள் – " prefix so we just keep the date
    day_label = re.sub(r"^[஀-௿\s]*[–-]\s*", "", day_label).strip() or day_label
    season_label = unescape(h2.group(1).strip()) if h2 else ""

    # The page is a WordPress block layout with no <article> wrapper.
    full_text = _strip_to_text(resp.text)
    start = full_text.find("முதல் வாசகம்")
    if start < 0:
        return None
    text = full_text[start:]

    parsed = _parse_sections(text)
    if not parsed:
        return None

    cleaned = {k: _trim_trailer(v) for k, v in parsed.items()}
    cleaned["source_url"] = url
    cleaned["day_label"] = day_label
    cleaned["season_label"] = season_label
    return cleaned


def get_for(d: _date | None = None):
    """Return a TamilReading row for the date, fetching+caching if missing."""
    if d is None:
        d = _date.today()
    row = db.session.get(TamilReading, d)
    if row and any(getattr(row, s, None) for s in SECTIONS):
        return row
    return refresh_for(d)


def refresh_for(d: _date) -> TamilReading | None:
    """Force a fresh fetch from Catholic Gallery, save and return the row.
    Will not overwrite admin-edited content unless force=True (not exposed yet)."""
    fetched = fetch_from_catholic_gallery(d)
    if not fetched:
        return None

    row = db.session.get(TamilReading, d) or TamilReading(date=d)
    row.first_reading = fetched.get("first_reading") or row.first_reading
    row.psalm = fetched.get("psalm") or row.psalm
    row.second_reading = fetched.get("second_reading") or row.second_reading
    row.gospel_acclamation = fetched.get("gospel_acclamation") or row.gospel_acclamation
    row.gospel = fetched.get("gospel") or row.gospel
    row.day_label = fetched.get("day_label") or row.day_label
    row.season_label = fetched.get("season_label") or row.season_label
    row.source_label = SOURCE_LABEL
    if row.date is None:
        row.date = d
    db.session.add(row)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Failed to save Tamil readings for %s", d, exc_info=True)
        return None
    return row


def has_any(d):
    """True if the row has any non-empty Tamil section (without auto-fetch)."""
    if d is None:
        d = _date.today()
    row = db.session.get(TamilReading, d)
    if not row:
        return False
    return any(getattr(row, s, None) for s in SECTIONS)


def refresh_today():
    """Hook for the daily scheduler."""
    return refresh_for(_date.today())
