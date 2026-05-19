"""Lightweight site search across DailyPrayer + Sermon (LIKE-based).

We deliberately use LIKE rather than FTS5 so the SQLite migration stays simple.
For a small ministry site this is more than fast enough; swap in FTS later if
the corpus grows past a few hundred prayers.
"""
from sqlalchemy import or_

from extensions import db
from models import DailyPrayer, Sermon


def latest_search_query():
    return ""


def search(q: str, lang: str = "en", limit: int = 30):
    q = (q or "").strip()
    if not q:
        return {"prayers": [], "sermons": []}
    pattern = f"%{q}%"

    prayers = (
        DailyPrayer.query.filter(
            or_(
                DailyPrayer.title_en.ilike(pattern),
                DailyPrayer.title_ta.ilike(pattern),
                DailyPrayer.body_en.ilike(pattern),
                DailyPrayer.body_ta.ilike(pattern),
                DailyPrayer.scripture_ref.ilike(pattern),
            )
        )
        .order_by(DailyPrayer.date.desc())
        .limit(limit)
        .all()
    )

    sermons = (
        Sermon.query.filter(
            or_(
                Sermon.title_en.ilike(pattern),
                Sermon.title_ta.ilike(pattern),
                Sermon.description_en.ilike(pattern),
                Sermon.description_ta.ilike(pattern),
            )
        )
        .order_by(Sermon.published_at.desc())
        .limit(limit)
        .all()
    )

    return {"prayers": prayers, "sermons": sermons}


def snippet(text: str, q: str, length: int = 180):
    if not text:
        return ""
    lower_t = text.lower()
    lower_q = (q or "").lower()
    idx = lower_t.find(lower_q) if lower_q else -1
    if idx < 0:
        return (text[:length] + "…") if len(text) > length else text
    start = max(0, idx - length // 3)
    end = min(len(text), start + length)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return prefix + text[start:end] + suffix
