"""Catholic Bible reader — fetches chapter text from catholicgallery.org
(திருவிவிலியம் / Thiruviviliyam Tamil + Douay-Rheims English) on demand
and caches per-chapter on disk.

Catalog covers the full 73-book Catholic canon plus the deuterocanonical
additions to Daniel and Esther (75 entries total)."""
import re
from html import unescape
from pathlib import Path

import requests
from flask import current_app


# Each entry: (slug, name_en, name_ta, chapter_count, testament, drbo_id)
# drbo_id is the book ID used by drbo.org's URL pattern /chapter/<id:02d><ch:03d>.htm
# A drbo_id of 0 means "no English source available" (e.g. catholicgallery's
# Daniel-additions / Esther-Greek which DR English merges into Daniel/Esther).
BOOKS = [
    # ===== Old Testament — Pentateuch =====
    ("genesis",         "Genesis",           "தொடக்கநூல்",                  50, "OT",  1),
    ("exodus",          "Exodus",            "விடுதலைப் பயணம்",             40, "OT",  2),
    ("leviticus",       "Leviticus",         "லேவியர்",                     27, "OT",  3),
    ("numbers",         "Numbers",           "எண்ணிக்கை",                   36, "OT",  4),
    ("deuteronomy",     "Deuteronomy",       "இணைச்சட்டம்",                 34, "OT",  5),
    # ===== Historical =====
    ("joshua",          "Joshua",            "யோசுவா",                      24, "OT",  6),
    ("judges",          "Judges",            "நீதித் தலைவர்கள்",             21, "OT",  7),
    ("ruth",            "Ruth",              "ரூத்து",                       4, "OT",  8),
    ("1-samuel",        "1 Samuel (1 Kings)","1 சாமுவேல்",                  31, "OT",  9),
    ("2-samuel",        "2 Samuel (2 Kings)","2 சாமுவேல்",                  24, "OT", 10),
    ("1-kings",         "1 Kings (3 Kings)", "1 அரசர்கள்",                  22, "OT", 11),
    ("2-kings",         "2 Kings (4 Kings)", "2 அரசர்கள்",                  25, "OT", 12),
    ("1-chronicles",    "1 Chronicles",      "1 குறிப்பேடு",                29, "OT", 13),
    ("2-chronicles",    "2 Chronicles",      "2 குறிப்பேடு",                36, "OT", 14),
    ("ezra",            "Ezra",              "எஸ்றா",                       10, "OT", 15),
    ("nehemiah",        "Nehemiah",          "நெகேமியா",                    13, "OT", 16),
    ("tobit",           "Tobit",             "தோபித்து",                    14, "OT", 17),
    ("judith",          "Judith",            "யூதித்து",                    16, "OT", 18),
    ("esther",          "Esther",            "எஸ்தர்",                      10, "OT", 19),
    ("esther-greek",    "Esther (Greek)",    "எஸ்தர் (கிரேக்கம்)",           10, "OT",  0),
    ("1-maccabees",     "1 Maccabees",       "1 மக்கபேயர்",                 16, "OT", 45),
    ("2-maccabees",     "2 Maccabees",       "2 மக்கபேயர்",                 15, "OT", 46),
    # ===== Wisdom =====
    ("job",             "Job",               "யோபு",                        42, "OT", 20),
    ("psalms",          "Psalms",            "திருப்பாடல்கள்",              150, "OT", 21),
    ("proverbs",        "Proverbs",          "நீதிமொழிகள்",                  31, "OT", 22),
    ("ecclesiastes",    "Ecclesiastes",      "சபை உரையாளர்",                12, "OT", 23),
    ("song-of-songs",   "Song of Songs",     "இனிமைமிகு பாடல்",              8, "OT", 24),
    ("wisdom",          "Wisdom",            "சாலமோனின் ஞானம்",             19, "OT", 25),
    ("sirach",          "Sirach",            "சீராக்கின் ஞானம்",             51, "OT", 26),
    # ===== Prophets =====
    ("isaiah",          "Isaiah (Isaias)",   "எசாயா",                       66, "OT", 27),
    ("jeremiah",        "Jeremiah (Jeremias)","எரேமியா",                     52, "OT", 28),
    ("lamentations",    "Lamentations",      "புலம்பல்",                      5, "OT", 29),
    ("baruch",          "Baruch",            "பாரூக்கு",                     6, "OT", 30),
    ("ezekiel",         "Ezekiel (Ezechiel)","எசேக்கியேல்",                 48, "OT", 31),
    ("daniel",          "Daniel",            "தானியேல்",                    12, "OT", 32),
    ("daniel-additions","Daniel — Additions","தானியேல் — பகுதிகள்",          3, "OT",  0),
    ("hosea",           "Hosea (Osee)",      "ஓசேயா",                       14, "OT", 33),
    ("joel",            "Joel",              "யோவேல்",                       3, "OT", 34),
    ("amos",            "Amos",              "ஆமோஸ்",                        9, "OT", 35),
    ("obadiah",         "Obadiah (Abdias)",  "ஒபதியா",                       1, "OT", 36),
    ("jonah",           "Jonah (Jonas)",     "யோனா",                         4, "OT", 37),
    ("micah",           "Micah (Micheas)",   "மீக்கா",                       7, "OT", 38),
    ("nahum",           "Nahum",             "நாகூம்",                       3, "OT", 39),
    ("habakkuk",        "Habakkuk (Habacuc)","அபக்கூக்கு",                   3, "OT", 40),
    ("zephaniah",       "Zephaniah (Sophonias)","செப்பனியா",                  3, "OT", 41),
    ("haggai",          "Haggai (Aggeus)",   "ஆகாய்",                        2, "OT", 42),
    ("zechariah",       "Zechariah (Zacharias)","செக்கரியா",                14, "OT", 43),
    ("malachi",         "Malachi (Malachias)","மலாக்கி",                     4, "OT", 44),
    # ===== New Testament — Gospels =====
    ("matthew",         "Matthew",           "மத்தேயு",                     28, "NT", 47),
    ("mark",            "Mark",              "மாற்கு",                      16, "NT", 48),
    ("luke",            "Luke",              "லூக்கா",                      24, "NT", 49),
    ("john",            "John",              "யோவான்",                      21, "NT", 50),
    ("acts",            "Acts of the Apostles","திருத்தூதர் பணிகள்",         28, "NT", 51),
    # ===== Pauline Letters =====
    ("romans",          "Romans",            "உரோமையர்",                    16, "NT", 52),
    ("1-corinthians",   "1 Corinthians",     "1 கொரிந்தியர்",               16, "NT", 53),
    ("2-corinthians",   "2 Corinthians",     "2 கொரிந்தியர்",               13, "NT", 54),
    ("galatians",       "Galatians",         "கலாத்தியர்",                   6, "NT", 55),
    ("ephesians",       "Ephesians",         "எபேசியர்",                     6, "NT", 56),
    ("philippians",     "Philippians",       "பிலிப்பியர்",                   4, "NT", 57),
    ("colossians",      "Colossians",        "கொலோசையர்",                    4, "NT", 58),
    ("1-thessalonians", "1 Thessalonians",   "1 தெசலோனிக்கர்",               5, "NT", 59),
    ("2-thessalonians", "2 Thessalonians",   "2 தெசலோனிக்கர்",               3, "NT", 60),
    ("1-timothy",       "1 Timothy",         "1 திமொத்தேயு",                 6, "NT", 61),
    ("2-timothy",       "2 Timothy",         "2 திமொத்தேயு",                 4, "NT", 62),
    ("titus",           "Titus",             "தீத்து",                       3, "NT", 63),
    ("philemon",        "Philemon",          "பிலமோன்",                      1, "NT", 64),
    ("hebrews",         "Hebrews",           "எபிரேயர்",                    13, "NT", 65),
    # ===== Catholic Letters =====
    ("james",           "James",             "யாக்கோபு",                     5, "NT", 66),
    ("1-peter",         "1 Peter",           "1 பேதுரு",                     5, "NT", 67),
    ("2-peter",         "2 Peter",           "2 பேதுரு",                     3, "NT", 68),
    ("1-john",          "1 John",            "1 யோவான்",                     5, "NT", 69),
    ("2-john",          "2 John",            "2 யோவான்",                     1, "NT", 70),
    ("3-john",          "3 John",            "3 யோவான்",                     1, "NT", 71),
    ("jude",            "Jude",              "யூதா",                         1, "NT", 72),
    # ===== Apocalypse =====
    ("revelation",      "Revelation (Apocalypse)","திருவெளிப்பாடு",          22, "NT", 73),
]

BOOK_BY_SLUG = {b[0]: b for b in BOOKS}


def get_book(slug: str):
    return BOOK_BY_SLUG.get(slug)


def book_for_lang(slug: str, lang: str):
    b = BOOK_BY_SLUG.get(slug)
    if not b:
        return None
    _, name_en, name_ta, chapters, testament, drbo_id = b
    return {
        "slug": slug,
        "name_en": name_en,
        "name_ta": name_ta,
        "name": name_ta if lang == "ta" else name_en,
        "chapters": chapters,
        "testament": testament,
        "has_english": drbo_id > 0,
    }


def all_books_for_lang(lang: str):
    return [book_for_lang(b[0], lang) for b in BOOKS]


# ---- Chapter content fetcher ----

CG_BASE = "https://bible.catholicgallery.org"


def _cache_dir() -> Path:
    p = Path(current_app.instance_path) / "bible_cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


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


def _verses_from_html(body_html: str):
    """Parse Catholic Gallery's verse markup into verse dicts.

    Each verse is a <p class="bibvtxt"><span class="bibvnum">N</span>text</p>.
    Some verses are merged into ranges (e.g. <span class="bibvnum">1-2</span>
    or <span class="bibvnum">22-23</span>) — we keep the original label
    ("1-2") for display and use the first number for sorting/anchoring.
    """
    verses = []
    pattern = re.compile(
        r'<p[^>]*class="[^"]*bibvtxt[^"]*"[^>]*>(.*?)</p>',
        re.DOTALL | re.IGNORECASE,
    )
    for m in pattern.finditer(body_html):
        inner = m.group(1)
        # Match the verse number span — capture the raw label (1, 1-2, 22-23, etc.)
        n = re.search(
            r'<span[^>]*class="[^"]*bibvnum[^"]*"[^>]*>\s*([\d‐–—\-]+)\s*</span>',
            inner, re.IGNORECASE,
        )
        if not n:
            continue
        label = n.group(1).strip()
        # Normalize unicode hyphens to ASCII '-'
        label_norm = re.sub(r"[‐–—]", "-", label)
        first_num_match = re.match(r"(\d+)", label_norm)
        if not first_num_match:
            continue
        verse_no = int(first_num_match.group(1))

        # Strip the verse-number span, then any other tags
        body = re.sub(
            r'<span[^>]*class="[^"]*bibvnum[^"]*"[^>]*>.*?</span>',
            "", inner, count=1, flags=re.DOTALL | re.IGNORECASE,
        )
        body = re.sub(r"<[^>]+>", "", body)
        body = unescape(body)
        body = re.sub(r"\s+", " ", body).strip()
        if body:
            verses.append({
                "verse": verse_no,        # for ordering / anchors
                "label": label_norm,      # what to display (handles "1-2")
                "text": body,
            })
    return verses


def _trim_trailer(verses):
    """Drop verses obviously outside the Bible body (nav links / comments)."""
    cleaned = []
    for v in verses:
        text = v["text"]
        # Stop at month-navigation arrows or unrelated section headings
        for marker in ("◄", "►", "Stay Connected", "Recently added Bibles"):
            if marker in text:
                text = text.split(marker)[0].rstrip()
                break
        # Skip if mostly non-script noise
        if not text or len(text) < 3:
            continue
        v = dict(v, text=text)
        cleaned.append(v)
    return cleaned


DRBO_BASE = "https://drbo.org"


def _drbo_text(html: str) -> str:
    # Strip tags; inline ones (<u>) add no space, like a browser
    text = re.sub(r"<br\s*/?>", " ", html, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\s+", " ", unescape(text)).strip()


def _verses_from_drbo_html(body_html: str):
    """Parse drbo.org's English (Douay-Rheims) verse markup.

    Each verse is anchored by:
        <a class=vn href="...l=NN-#x">&nbsp;NN&nbsp;</a>verse text
    The verse text runs until the next <a class=vn> or end of paragraph.
    Challoner's notes (<p class=note>) and, after the last verse, the page's
    nav/script markup come after the verse's paragraph, so they're cut off.
    Each note is attached to its verse as v["notes"].
    """
    # Notes open with the verse they explain, "[16] ...", but drbo groups them
    # at paragraph breaks (a note on verse 6 can follow verse 10), so match by
    # that number, not by position.
    # ponytail: a note with no [N] marker is dropped; none seen on drbo.
    notes = {}
    for n in re.finditer(r"<p\s+class=note>(.*?)</p>", body_html, re.IGNORECASE | re.DOTALL):
        mark = re.match(r"\s*\[(\d+)[^\]]*\]", n.group(1))
        if mark:
            notes.setdefault(int(mark.group(1)), []).append(_drbo_text(n.group(1)[mark.end():]))

    verses = []
    # Find all (verse_no, start_pos) pairs of verse-number anchors
    anchor_re = re.compile(
        r'<a\s+class=vn\s+href="[^"]*"[^>]*>\s*(?:&nbsp;|\s)*(\d+)(?:&nbsp;|\s)*</a>',
        re.IGNORECASE,
    )
    matches = list(anchor_re.finditer(body_html))
    for i, m in enumerate(matches):
        verse_no = int(m.group(1))
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body_html)
        chunk = body_html[start:end]
        # Stop where the verse's paragraph ends: a note <p>, </p> or </td>.
        chunk = re.split(r"<p[\s>]|</p>|</td>", chunk, maxsplit=1, flags=re.IGNORECASE)[0]
        # Drop leading pilcrows/dots drbo puts before some verses
        text = re.sub(r"^[\s\.¶]+", "", _drbo_text(chunk))
        if text:
            verses.append({
                "verse": verse_no,
                "label": str(verse_no),
                "text": text,
                "notes": notes.get(verse_no, []),
            })
    return verses


def fetch_chapter(slug: str, chapter: int, lang: str = "ta") -> dict | None:
    """Fetch a chapter from catholicgallery.org (Tamil) or drbo.org (English).
    Returns: { 'slug', 'chapter', 'lang', 'heading', 'verses': [...], 'source_url' }
    """
    b = BOOK_BY_SLUG.get(slug)
    if not b or chapter < 1 or chapter > b[3]:
        return None
    drbo_id = b[5]

    cache_file = _cache_dir() / f"{lang}_{slug}_{chapter}.txt"
    if cache_file.exists():
        try:
            import json as _j
            return _j.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    if lang == "ta":
        url = f"{CG_BASE}/tamil/etb-{slug}-{chapter}/"
    else:
        # Douay-Rheims via drbo.org
        if drbo_id <= 0:
            # No English source for this book (Daniel-additions / Esther-Greek
            # are merged into Daniel/Esther in DR English)
            return None
        url = f"{DRBO_BASE}/chapter/{drbo_id:02d}{chapter:03d}.htm"

    try:
        r = requests.get(url, timeout=25, headers={"User-Agent": "SpiritFilledProclamation/1.0 (+spiritfilledproclamation.com)"})
    except Exception:
        current_app.logger.warning("Bible fetch failed: %s", url, exc_info=True)
        return None
    if r.status_code != 200:
        return None

    # Heading from <h1> (catholicgallery) or <title> (drbo)
    h1 = re.search(r"<h1[^>]*>([^<]+)</h1>", r.text)
    h2 = re.search(r"<h2[^>]*>([^<]+)</h2>", r.text)
    title = re.search(r"<title>([^<]+)</title>", r.text)
    heading = unescape((h1.group(1) if h1 else (title.group(1) if title else "")).strip())
    sub = unescape((h2.group(1) if h2 else "").strip())

    if lang == "ta":
        body_match = re.search(
            r'<div[^>]*class="[^"]*entry-content[^"]*"[^>]*>(.+?)(?=<footer|<aside|<div\s+class="(?:wp-block-comments|comments-area))',
            r.text, re.DOTALL,
        )
        if not body_match:
            body_match = re.search(r'<div[^>]*class="[^"]*entry-content[^"]*"[^>]*>(.+?)</article>', r.text, re.DOTALL)
        if not body_match:
            return None
        verses = _trim_trailer(_verses_from_html(body_match.group(1)))
    else:
        # drbo.org wraps verses inside <p> blocks with no special class.
        # Whole-page parsing is safe because vn anchors are unique to verses.
        verses = _verses_from_drbo_html(r.text)

    payload = {
        "slug": slug,
        "chapter": chapter,
        "lang": lang,
        "heading": heading,
        "subheading": sub,
        "verses": verses,
        "source_url": url,
    }

    try:
        import json as _j
        cache_file.write_text(_j.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

    return payload
