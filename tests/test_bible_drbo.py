"""Run: python tests/test_bible_drbo.py — drbo verses stop at their paragraph (no notes, nav or script)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from services.bible import _verses_from_drbo_html

# Trimmed from drbo.org/chapter/47001.htm: a note mid-chapter, a note after the
# last verse, then the page's nav table and Statcounter script.
html = """<td class=textarea valign=top><p class=desc>Summary.</p>
<p>
<a class=vn href="/cgi-bin/d?b=drb&bk=47&ch=1&l=1-#x">&nbsp;1&nbsp;</a>The book of the generation.
<p class=note>
[1] Note on verse one.
</p>
<a class=vn href="/cgi-bin/d?b=drb&bk=47&ch=1&l=2-#x">&nbsp;2&nbsp;</a>Abraham begot <u>Isaac</u>.
<a class=vn href="/cgi-bin/d?b=drb&bk=47&ch=1&l=3-#x">&nbsp;3&nbsp;</a>And he called his name JESUS.
<p class=note>
[2] <u>"Isaac"</u>: grouped note, placed after verse 3.
</p>
<p class=note>
[3] "Till she brought forth": commentary.
</p>

</p>
</td></tr></table>
<td class="bookname">Gospel According to St Matthew</td><td class="next"><a href="48001.htm">next ></a></td>
<a href="#">TOP OF PAGE</a><script>side_ads("../")</script>
<script type="text/javascript">var sc_project = 12672635;</script>
"""

v = _verses_from_drbo_html(html)
assert [x["verse"] for x in v] == [1, 2, 3], v
assert v[0]["text"] == "The book of the generation.", v[0]
assert v[1]["text"] == "Abraham begot Isaac.", v[1]
assert v[2]["text"] == "And he called his name JESUS.", v[2]
for x in v:
    for junk in ("Note", "commentary", "next >", "TOP OF PAGE", "sc_project", "Gospel According"):
        assert junk not in x["text"], (junk, x)
# Notes go to the verse their [N] names, not the verse they follow.
assert v[0]["notes"] == ["Note on verse one."], v[0]
assert v[1]["notes"] == ['"Isaac": grouped note, placed after verse 3.'], v[1]
assert v[2]["notes"] == ['"Till she brought forth": commentary.'], v[2]
print("ok: drbo verses")
