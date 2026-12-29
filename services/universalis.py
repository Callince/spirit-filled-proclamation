"""Mass readings + Saint of the Day fetcher.

Universalis offers public JSON-P endpoints. We cache the result for 24h in DB
so we don't hammer them and so the site works offline-ish.
"""
import json
import re
from datetime import date, datetime
from html import unescape
from urllib.parse import urljoin

import requests
from flask import current_app

from extensions import db
from models import ReadingsCache


READING_KEYS = ["Mass_R1", "Mass_Ps", "Mass_R2", "Mass_GA", "Mass_G"]


def _fetch(d: date):
    base = current_app.config.get("UNIVERSALIS_BASE", "https://universalis.com/India/")
    if not base.endswith("/"):
        base += "/"
    yyyymmdd = d.strftime("%Y%m%d")
    candidates = [
        urljoin(base, f"{yyyymmdd}/jsonpmass.js"),
        f"https://universalis.com/India/{yyyymmdd}/jsonpmass.js",
        f"https://universalis.com/{yyyymmdd}/jsonpmass.js",
    ]
    for url in candidates:
        try:
            resp = requests.get(
                url, timeout=10,
                headers={"User-Agent": "SpiritFilledProclamation/1.0 (+https://spiritfilledproclamation.com)"},
            )
            if resp.status_code != 200:
                continue
            text = resp.text.strip()
            m = re.match(r"^[\w\$]+\((.*)\)\s*;?\s*$", text, re.DOTALL)
            if m:
                text = m.group(1)
            return json.loads(text)
        except Exception:
            current_app.logger.warning("Universalis fetch failed: %s", url, exc_info=True)
    return None


def refresh_today():
    today = date.today()
    payload = _fetch(today)
    if not payload:
        return None
    cache = db.session.get(ReadingsCache, today)
    if cache:
        cache.payload = json.dumps(payload)
        cache.fetched_at = datetime.utcnow()
    else:
        cache = ReadingsCache(date=today, payload=json.dumps(payload))
        db.session.add(cache)
    db.session.commit()
    return payload


def get_for(d: date | None = None):
    d = d or date.today()
    cache = db.session.get(ReadingsCache, d)
    if cache:
        try:
            return json.loads(cache.payload)
        except Exception:
            pass
    # No fetch on the request path: Universalis now scrambles its feed, so the
    # server parse always fails, uncached, ~2.4s on EVERY page view. Pages fall
    # back to loading the feed in the browser (static/js/universalis.js).
    return None


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def _strip_html(html_str: str) -> str:
    if not html_str:
        return ""
    text = unescape(html_str)
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def _normalize_section(section):
    """Normalize a Universalis reading dict (Mass_R1/Ps/G/etc.) into a stable shape."""
    if not isinstance(section, dict):
        return None
    return {
        "heading": unescape(section.get("heading", "") or ""),
        "source": unescape(section.get("source", "") or ""),
        "text_html": section.get("text", "") or "",
        "text_plain": _strip_html(section.get("text", "")),
    }


def full_for(d: date | None = None):
    """Return the entire readings payload, cleanly normalized for templates."""
    raw = get_for(d)
    if not raw:
        return {"available": False, "date": (d or date.today()).isoformat()}

    cr = raw.get("copyright")
    if isinstance(cr, dict):
        cr = cr.get("text", "") or cr.get("html", "") or ""
    out = {
        "available": True,
        "date": (d or date.today()).isoformat(),
        "day": _strip_html(raw.get("day", "")),
        "date_label": raw.get("date", ""),
        "copyright": cr or "",
    }
    for key in READING_KEYS:
        out[key] = _normalize_section(raw.get(key))
    return out


def summary_for(d: date | None = None):
    """Compact summary for the home-page card."""
    full = full_for(d)
    if not full.get("available"):
        return full

    r1 = full.get("Mass_R1") or {}
    g = full.get("Mass_G") or {}

    excerpt = r1.get("text_plain", "")
    if len(excerpt) > 220:
        excerpt = excerpt[:220].rsplit(" ", 1)[0] + "…"

    gospel_text = g.get("text_plain", "")
    if len(gospel_text) > 280:
        gospel_text = gospel_text[:280].rsplit(" ", 1)[0] + "…"

    return {
        "available": True,
        "date": full["date"],
        "day": full.get("day", ""),
        "saint": "",  # Universalis Mass payload doesn't include saint of day; OK to leave blank
        "first_reading_ref": r1.get("source", ""),
        "first_reading_excerpt": excerpt,
        "gospel_ref": g.get("source", ""),
        "gospel_excerpt": gospel_text,
        "gospel_heading": g.get("heading", ""),
    }
