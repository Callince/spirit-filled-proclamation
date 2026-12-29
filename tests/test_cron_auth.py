"""Run: python tests/test_cron_auth.py — cron endpoint accepts ?token= or Vercel's Bearer header."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(SCHEDULER_ENABLED="0", TURSO_DATABASE_URL="", DB_AUTO_INIT="0",
                  CRON_TOKEN="tok123", CRON_SECRET="sec456")

from app import app
app.config["CRON_TOKEN"] = "tok123"
c = app.test_client()
url = "/api/cron/no-such-job"  # passes auth -> 400 "unknown job", never runs real work

assert c.get(url + "?token=tok123").status_code == 400, "query token rejected"
assert c.get(url, headers={"Authorization": "Bearer sec456"}).status_code == 400, "Vercel bearer rejected"
assert c.get(url).status_code == 403, "no auth accepted"
assert c.get(url + "?token=wrong").status_code == 403, "wrong token accepted"
assert c.get(url, headers={"Authorization": "Bearer wrong"}).status_code == 403, "wrong bearer accepted"
assert c.get(url + "?token=%C3%A9").status_code == 403, "non-ASCII token should 403, not 500"
assert c.get(url, headers={"Authorization": "Bearer tok123"}).status_code == 403, "CRON_TOKEN must not work as bearer"
print("ok: cron auth")
