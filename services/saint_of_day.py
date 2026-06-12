"""Saint of the Day — fetches from catholic-readings-api (free, Wikipedia-
backed JSON). Caches per-date in DB."""
import json
from datetime import date as _date, datetime, timedelta

import requests
from flask import current_app

from extensions import db
from models import SaintCache


API_BASE = "https://cpbjr.github.io/catholic-readings-api/liturgical-calendar"
SAINT_TYPES = {"MEMORIAL", "OPT_MEMORIAL", "FEAST", "SOLEMNITY"}


# Hand-curated Tamil names for the most common saints. We deliberately keep
# this small and accurate — a misnamed saint is worse than an English one.
TAMIL_NAMES = {
    "saint joseph the worker": "உழைக்கும் புனித யோசேப்பு",
    "saint joseph": "புனித யோசேப்பு",
    "saint mary": "புனித மரியாள்",
    "blessed virgin mary": "ஆசீர்வதிக்கப்பட்ட கன்னி மரியாள்",
    "our lady of fatima": "ஃபாத்திமா மாதா",
    "our lady of lourdes": "லூர்து மாதா",
    "our lady of perpetual help": "நித்திய சகாய மாதா",
    "our lady of guadalupe": "குவாதலூப்பே மாதா",
    "saint anthony of padua": "பதுவை புனித அந்தோனியார்",
    "saint thérèse of lisieux": "லிசியோ சின்ன புனித தெரசா",
    "saint therese of lisieux": "லிசியோ சின்ன புனித தெரசா",
    "saint francis of assisi": "அசிசி புனித பிரான்சிஸ்",
    "saint dominic": "புனித டொமினிக்",
    "saint catherine of siena": "சியனா புனித காதரின்",
    "saint augustine": "புனித அகஸ்தீனர்",
    "saint thomas aquinas": "புனித தோமஸ் அக்வைனஸ்",
    "saint ignatius of loyola": "புனித இக்னேசியஸ்",
    "saint matthias": "புனித மத்தியா",
    "saint mark": "புனித மாற்கு",
    "saint matthew": "புனித மத்தேயு",
    "saint luke": "புனித லூக்கா",
    "saint john": "புனித யோவான்",
    "saint peter": "புனித பேதுரு",
    "saint paul": "புனித பவுல்",
    "saint james": "புனித யாக்கோபு",
    "saint andrew": "புனித அந்திரேயா",
    "saint thomas": "புனித தோமா",
    "saint michael": "புனித மிக்கேல்",
    "saint gabriel": "புனித கபிரியேல்",
    "saint raphael": "புனித இரபேல்",
    "saint john the baptist": "ஞானஸ்நானி புனித யோவான்",
    "saint stephen": "புனித ஸ்தேபன்",
    "saint patrick": "புனித பத்திரிசியார்",
    "saint nicholas": "புனித நிக்கோலாஸ்",
    "saint vincent de paul": "புனித வின்சென்ட் தே பால்",
    "saint john bosco": "புனித ஜான் போஸ்கோ",
    "saint pio of pietrelcina": "புனித பத்ரே பியோ",
    "saint padre pio": "புனித பத்ரே பியோ",
    "saint mother teresa": "மதர் தெரசா",
    "saint teresa of calcutta": "கல்கத்தா மதர் தெரசா",
    "saint john paul ii": "புனித இரண்டாம் ஜான் பால்",
    "saint pope john paul ii": "திருத்தந்தை புனித இரண்டாம் ஜான் பால்",
    "saint francis xavier": "புனித பிரான்சிஸ் சவேரியார்",
    "saint thomas the apostle": "திருத்தூதர் புனித தோமா",
    "saint jude": "புனித யூதா",
    "ascension of the lord": "ஆண்டவரின் விண்ணேற்றம்",
    "pentecost sunday": "பெந்தெகோஸ்தே ஞாயிறு",
    "trinity sunday": "திரித்துவ ஞாயிறு",
    "corpus christi": "கிறிஸ்துவின் திருச்சரீரம் & திருஇரத்தம்",
    "sacred heart of jesus": "இயேசுவின் திரு இருதயம்",
    "immaculate heart of mary": "மரியாளின் மாசற்ற இருதயம்",
    "all saints": "அனைத்து புனிதர்கள் திருநாள்",
    "all souls": "மறைந்த விசுவாசிகள் திருநாள்",
    "epiphany of the lord": "ஆண்டவரின் காட்சி",
    "baptism of the lord": "ஆண்டவரின் ஞானஸ்நானம்",
    "presentation of the lord": "ஆண்டவரின் காணிக்கைப் பண்டிகை",
    "annunciation of the lord": "ஆண்டவரின் திருமங்கள வார்த்தை",
}


def _fetch_raw(d: _date):
    url = f"{API_BASE}/{d.year}/{d.strftime('%m-%d')}.json"
    try:
        r = requests.get(url, timeout=10, headers={"User-Agent": "SpiritFilledProclamation/1.0"})
        if r.status_code == 200:
            return r.json()
    except Exception:
        current_app.logger.warning("Saint API fetch failed: %s", url, exc_info=True)
    return None


def _fetch_full_bio(saint_id: str) -> str:
    """Fetch the full biography from catholic.org's saint detail page."""
    import re

    url = f"https://www.catholic.org/saints/saint.php?saint_id={saint_id}"
    try:
        r = requests.get(
            url, timeout=15,
            headers={"User-Agent": "Mozilla/5.0 SpiritFilledProclamation/1.0"},
        )
        if r.status_code != 200:
            return ""
    except Exception:
        return ""

    html = r.text
    # The body starts with a <p>...biography... block right after the saint
    # image in the article column. Find the first <p> following the lazyload
    # saint image and grab everything up to the first </aside>, related-saints
    # block, copyright, or script.
    start_match = re.search(
        r'alt="Image of [^"]+"[^>]*/>\s*<p[^>]*>',
        html,
    )
    if not start_match:
        # Fallback: locate the first <p> after the article body marker
        start_match = re.search(r'<div\s+class="col-body"[^>]*>.*?<p[^>]*>', html, re.DOTALL)
    if not start_match:
        return ""

    start = start_match.end()
    body_html = html[start:]

    # End at the first non-content marker
    end_markers = [
        r"</div>\s*</div>\s*<aside",
        r"<aside",
        r'<div\s+class="(?:related|sidebar|more-|join-)',
        r"<script",
        r"<!-- AdSlot",
        r"<!-- ad ",
    ]
    end = len(body_html)
    for pat in end_markers:
        m = re.search(pat, body_html)
        if m and m.start() < end:
            end = m.start()
    body_html = body_html[:end]

    # Convert <p>/<br> to paragraph breaks and strip remaining tags
    body_html = re.sub(r"</p>", "\n\n", body_html, flags=re.IGNORECASE)
    body_html = re.sub(r"<br\s*/?>", "\n", body_html, flags=re.IGNORECASE)
    body_html = re.sub(r"<[^>]+>", "", body_html)
    text = re.sub(r"[ \t]+", " ", body_html)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _fetch_from_catholic_online(d: _date):
    """Fall-back: scrape catholic.org daily saint page when the API returns
    FERIA. catholic.org features a saint for every day of the year (drawn from
    the Roman Martyrology, not just the General Roman Calendar)."""
    import re

    url = f"https://www.catholic.org/saints/sofd.php?date={d.isoformat()}"
    try:
        r = requests.get(
            url, timeout=15,
            headers={"User-Agent": "Mozilla/5.0 SpiritFilledProclamation/1.0"},
        )
        if r.status_code != 200:
            return None
    except Exception:
        current_app.logger.warning("Catholic Online fetch failed: %s", url, exc_info=True)
        return None

    html = r.text
    block_match = re.search(r'<div\s+id="saintsSofd"[^>]*>(.+?)</div>', html, re.DOTALL)
    if not block_match:
        return None
    block = block_match.group(1)

    m = re.search(r'<a\s+href="(/saints/saint\.php\?saint_id=(\d+))"[^>]*>([^<]+)</a>', block)
    if not m:
        return None
    saint_path, saint_id, saint_name = m.group(1), m.group(2), m.group(3).strip()

    # Fetch the full biography from the saint detail page (more thorough than
    # the daily-page snippet)
    full_bio = _fetch_full_bio(saint_id)

    # Fallback to the daily-page snippet if full fetch failed
    if not full_bio:
        plain = re.sub(r"<[^>]+>", " ", block)
        plain = re.sub(r"\s+", " ", plain).strip()
        if plain.startswith(saint_name):
            plain = plain[len(saint_name):].strip()
        for marker in ("continue reading", "More Saints", "More articles"):
            idx = plain.lower().find(marker.lower())
            if idx > 0:
                plain = plain[:idx].rstrip(" .…")
                break
        full_bio = plain

    image = f"https://www.catholic.org/files/images/saints/{saint_id}.jpg"

    return {
        "name": saint_name,
        "description": full_bio,
        "image": image,
        "source_url": f"https://www.catholic.org{saint_path}",
        "type": "MEMORIAL",
    }


def _get_cached(d: _date):
    row = db.session.get(SaintCache, d)
    if row:
        try:
            return json.loads(row.payload)
        except Exception:
            return None
    return None


def _save_cache(d: _date, payload: dict):
    row = db.session.get(SaintCache, d) or SaintCache(date=d)
    row.payload = json.dumps(payload, ensure_ascii=False)
    row.fetched_at = datetime.utcnow()
    db.session.add(row)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()


def get_raw(d: _date | None = None):
    d = d or _date.today()
    cached = _get_cached(d)
    if cached:
        return cached
    data = _fetch_raw(d)
    if data:
        _save_cache(d, data)
    return data


def tamil_name_for(english_name: str) -> str:
    if not english_name:
        return ""
    key = english_name.strip().lower()
    if key in TAMIL_NAMES:
        return TAMIL_NAMES[key]
    # Try stripping trailing qualifiers
    for qual in [", virgin and doctor of the church", ", virgin", ", apostle", ", martyr",
                 ", priest and doctor of the church", ", priest", ", doctor of the church",
                 ", bishop and martyr", ", bishop", ", patron of europe", ", religious"]:
        if key.endswith(qual):
            return tamil_name_for(english_name[:-len(qual)])
    # Last resort: split on comma and try the head
    if "," in key:
        head = key.split(",", 1)[0].strip()
        if head in TAMIL_NAMES:
            return TAMIL_NAMES[head]
    return ""


def _enriched_cache_path(d: _date):
    from pathlib import Path
    cache_dir = Path(current_app.instance_path) / "saint_enriched"
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f"{d.isoformat()}.json"


def saint_for(d: _date | None = None) -> dict:
    """Return a normalized dict for the day's saint/celebration.

    Cache layers (fastest first):
      1. per-instance disk file (instance/saint_enriched/) — free, but on
         serverless /tmp it's wiped per cold start
      2. saint_cache.enriched column in the DB — shared by ALL instances,
         so only one ever pays the slow path per day
      3. slow path: mycatholic.life/Catholic Online fetch + Tamil translation
    """
    import json as _json
    d = d or _date.today()
    cache_file = _enriched_cache_path(d)

    # 1. Disk cache hit → instant return (skips all network calls)
    if cache_file.exists():
        try:
            return _json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    # 2. DB cache hit → one cheap query instead of fetch+translate
    row = None
    try:
        row = db.session.get(SaintCache, d)
        if row is not None and row.enriched:
            result = _json.loads(row.enriched)
            try:  # re-warm this instance's disk cache
                cache_file.write_text(row.enriched, encoding="utf-8")
            except Exception:
                pass
            return result
    except Exception:
        current_app.logger.warning("Enriched saint DB read failed", exc_info=True)

    # 3. Slow path
    result = _saint_for_uncached(d)
    blob = _json.dumps(result, ensure_ascii=False)

    try:
        cache_file.write_text(blob, encoding="utf-8")
    except Exception:
        pass
    try:
        if row is None:
            row = db.session.get(SaintCache, d)
        if row is None:
            row = SaintCache(date=d, payload="{}")
            db.session.add(row)
        row.enriched = blob
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.warning("Enriched saint DB write failed", exc_info=True)
    return result


def _saint_for_uncached(d: _date) -> dict:
    """Slow path — actually fetches & translates. Use saint_for() instead.

    Source priority:
      1. mycatholic.life (richer Reflection text, better images)
      2. catholic-readings-api (liturgical calendar metadata, including season)
      3. catholic.org (Roman Martyrology fallback for ferias)
    """
    # Always grab the JSON calendar first — needed for the liturgical season
    raw = get_raw(d) or {}
    celebration = raw.get("celebration", {}) if raw else {}
    season = raw.get("season", "")

    name_en = celebration.get("name", "") or ""
    type_ = celebration.get("type", "FERIA")
    description = celebration.get("description", "") or ""
    quote = celebration.get("quote", "") or ""
    image = celebration.get("image", "") or ""
    source_url = ""

    # ---- 1. Try mycatholic.life first ----
    try:
        from services.mycatholic_life import fetch_for_date as _mcl_fetch
        mcl = _mcl_fetch(d)
    except Exception:
        current_app.logger.warning("mycatholic.life fetch errored", exc_info=True)
        mcl = None

    if mcl and mcl.get("name"):
        name_en = mcl["name"]
        description = mcl.get("description") or description
        image = mcl.get("image") or image
        quote = mcl.get("quote") or quote
        source_url = mcl.get("source_url", "")
        type_ = mcl.get("type", type_)
        has_saint = True
    else:
        has_saint = type_ in SAINT_TYPES and (
            "saint" in name_en.lower()
            or "blessed" in name_en.lower()
            or "our lady" in name_en.lower()
            or "lord" in name_en.lower()
            or "trinity" in name_en.lower()
            or "spirit" in name_en.lower()
        )

    # ---- 2. FERIA fallback — try Catholic Online for a martyrology saint ----
    if not has_saint:
        co = _fetch_from_catholic_online(d)
        if co and co.get("name"):
            name_en = co["name"]
            description = co.get("description") or description
            image = co.get("image") or image
            source_url = co.get("source_url", "")
            type_ = co.get("type", "MEMORIAL")
            has_saint = True

    next_saint = None
    if not has_saint:
        # Look up to 7 days ahead for the next named celebration
        for offset in range(1, 8):
            future = d + timedelta(days=offset)
            f_raw = get_raw(future) or {}
            f_cel = f_raw.get("celebration", {})
            f_name = (f_cel.get("name") or "").lower()
            f_type = f_cel.get("type", "FERIA")
            if f_type in SAINT_TYPES and ("saint" in f_name or "lady" in f_name or "lord" in f_name):
                next_saint = {
                    "date": future.isoformat(),
                    "name_en": f_cel.get("name", ""),
                    "name_ta": tamil_name_for(f_cel.get("name", "")),
                    "type": f_type,
                    "image": f_cel.get("image", ""),
                    "days_away": offset,
                }
                break

    # Tamil translation of the biography for the Tamil page
    description_ta = ""
    if has_saint and description:
        from services.translate import translate
        description_ta = translate(description, source="en", target="ta")

    # Cache the saint image locally once — public API + templates use this
    image_local = ""
    image_remote = image
    if has_saint and image:
        try:
            from services.mycatholic_life import cache_image
            image_local = cache_image(image) or ""
        except Exception:
            current_app.logger.warning("Saint image cache failed", exc_info=True)
        if image_local:
            # Use the local copy in `image` so templates serve it from /static
            image = image_local
        else:
            # Download failed (e.g. catholic.org "Not readable file" stub)
            # Drop the broken remote URL so templates can use saint-fallback.webp
            image = ""

    return {
        "date": d.isoformat(),
        "has_saint": has_saint,
        "name_en": name_en,
        "name_ta": tamil_name_for(name_en),
        "type": type_,
        "description": description,
        "description_ta": description_ta,
        "quote": quote,
        "image": image,              # local path if cached, else remote
        "image_remote": image_remote, # original (for citation)
        "source_url": source_url,
        "season": season,
        "next_saint": next_saint,
    }


def refresh_today():
    return get_raw(_date.today())
