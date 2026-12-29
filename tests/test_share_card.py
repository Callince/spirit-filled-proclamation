"""Run: python tests/test_share_card.py — saint share card renders per request (Vercel's disk is read-only)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(SCHEDULER_ENABLED="0", TURSO_DATABASE_URL="", DB_AUTO_INIT="0")

from io import BytesIO
from PIL import Image
import services.saint_of_day as sod

FAKE = {"has_saint": True, "name_en": "St. Thomas Becket", "type": "Memorial", "image": ""}
sod.saint_for = lambda d: dict(FAKE)  # no network, no DB

from app import app
c = app.test_client()

page = c.get("/saint/2026-12-29").get_data(as_text=True)
assert "/saint/2026-12-29/share.png" in page, "og:image should point at the share card route"

r = c.get("/saint/2026-12-29/share.png")
assert r.status_code == 200 and r.mimetype == "image/png", (r.status_code, r.mimetype)
assert Image.open(BytesIO(r.data)).size == (1200, 630)
assert "s-maxage" in r.headers.get("Cache-Control", ""), "CDN must cache it, or every crawl re-renders"

assert c.get("/saint/not-a-date/share.png").status_code == 404
sod.saint_for = lambda d: {"has_saint": False}
assert c.get("/saint/2026-12-30/share.png").status_code == 404, "no saint -> no card"
print("ok: share card")
