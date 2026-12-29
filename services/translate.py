"""English → Tamil translation via the MyMemory free API.

MyMemory is a free translation aggregator. We chunk long text on sentence
boundaries (their per-call limit is ~500 chars) and disk-cache results so
each unique paragraph is fetched only once."""
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from flask import current_app


API_URL = "https://api.mymemory.translated.net/get"
MAX_CHUNK = 480  # MyMemory's per-call free limit


def _cache_dir() -> Path:
    p = Path(current_app.instance_path) / "translation_cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _cache_key(text: str, lang_pair: str) -> str:
    h = hashlib.sha1(f"{lang_pair}|{text}".encode("utf-8")).hexdigest()
    return h


def _split_sentences(text: str, max_len: int = MAX_CHUNK):
    """Split into chunks <= max_len, preferring sentence boundaries."""
    parts = re.split(r"(?<=[.!?])\s+", text)
    chunks, current = [], ""
    for sentence in parts:
        if not sentence:
            continue
        if len(sentence) > max_len:
            # Hard-split a runaway sentence
            if current:
                chunks.append(current)
                current = ""
            for i in range(0, len(sentence), max_len):
                chunks.append(sentence[i : i + max_len])
            continue
        if len(current) + len(sentence) + 1 > max_len:
            chunks.append(current)
            current = sentence
        else:
            current = (current + " " + sentence).strip() if current else sentence
    if current:
        chunks.append(current)
    return chunks


def _translate_chunk(text: str, source: str = "en", target: str = "ta") -> str:
    pair = f"{source}|{target}"
    key = _cache_key(text, pair)
    cache_file = _cache_dir() / f"{pair.replace('|','_')}_{key}.txt"
    if cache_file.exists():
        try:
            return cache_file.read_text(encoding="utf-8")
        except Exception:
            pass

    try:
        email = current_app.config.get("ADMIN_EMAIL", "")
        params = {"q": text, "langpair": pair}
        if email:
            params["de"] = email
        r = requests.get(
            API_URL, params=params, timeout=15,
            headers={"User-Agent": "SpiritFilledProclamation/1.0"},
        )
        if r.status_code != 200:
            return text
        data = r.json()
        if data.get("responseStatus") != 200:
            return text
        translated = (data.get("responseData") or {}).get("translatedText", "") or text
        # Cache successful translations
        try:
            cache_file.write_text(translated, encoding="utf-8")
        except Exception:
            pass
        return translated
    except Exception:
        current_app.logger.warning("Translate fetch failed", exc_info=True)
        return text


def translate(text: str, source: str = "en", target: str = "ta") -> str:
    if not text or not text.strip():
        return text or ""
    if source == target:
        return text

    # Split paragraph-by-paragraph, then sentence-chunk inside each paragraph
    paras = [_split_sentences(p.strip()) for p in text.split("\n\n") if p.strip()]
    flat = [c for chunks in paras for c in chunks]

    # One HTTP call per chunk. Sequential took ~30s for a saint bio — longer
    # than a serverless request may live, so the result was never cached.
    # ponytail: 8 threads, fine for MyMemory's free tier; lower if it starts 429ing.
    app = current_app._get_current_object()

    def _one(c):
        with app.app_context():
            return _translate_chunk(c, source, target)

    with ThreadPoolExecutor(max_workers=8) as ex:
        done = iter(ex.map(_one, flat))  # map keeps input order
    return "\n\n".join(" ".join(next(done) for _ in chunks) for chunks in paras)
