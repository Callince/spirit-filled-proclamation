"""Run: python tests/test_translations.py — the committed Tamil .mo matches its .po.

Vercel deploys from git, so the compiled .mo is what production reads. Edit the
.po without recompiling and this fails. Fix: pybabel compile -d translations
"""
import gettext, os
from babel.messages.pofile import read_po

root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'translations', 'ta', 'LC_MESSAGES')
with open(os.path.join(root, 'messages.po'), 'rb') as f:
    po = read_po(f)
with open(os.path.join(root, 'messages.mo'), 'rb') as f:
    mo = gettext.GNUTranslations(f)

stale = [m.id for m in po if m.id and m.string and isinstance(m.id, str) and mo.gettext(m.id) != m.string]
assert not stale, f"{len(stale)} stale, e.g. {stale[:3]}: run pybabel compile -d translations"
assert mo.gettext("Join Today's Prayer") == "இன்றைய ஜெபத்தில் சேருங்கள்"
print(f"ok: Tamil .mo matches .po ({len(po)} messages)")
