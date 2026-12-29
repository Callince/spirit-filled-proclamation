"""Run: python tests/test_translate.py  — no network, no pytest needed."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(SCHEDULER_ENABLED="0", TURSO_DATABASE_URL="", DB_AUTO_INIT="0")

from app import app
import services.translate as tr


def fake_chunk(text, source="en", target="ta"):
    from flask import current_app
    assert current_app  # worker threads must still have an app context
    time.sleep(0.5)     # stand-in for one MyMemory HTTP round-trip
    return f"<{text}>"


tr._translate_chunk = fake_chunk
sentence = "x" * 470 + "."  # one sentence ≈ one chunk
text = " ".join([sentence] * 5) + "\n\n" + " ".join([sentence] * 5)

with app.app_context():
    t = time.time()
    out = tr.translate(text)
    elapsed = time.time() - t

paras = out.split("\n\n")
assert len(paras) == 2, paras
assert paras[0] == " ".join([f"<{sentence}>"] * 5), "order/joining broken"
assert elapsed < 2.0, f"10 chunks took {elapsed:.1f}s — still sequential"
print(f"ok: 10 chunks in {elapsed:.2f}s")
