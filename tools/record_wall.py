#!/usr/bin/env python3
"""record_wall (2026-12-11, Terry's word 2026-12-11 4:13PM CT, OVS-DECISIONS-1211 item 6): the full wall is printed on the public record.

LAW.md full stop 6: the public record never takes money and is never changed by payment. The record index, the day pages and /data/
lacked the wall's own phrases on 2026-12-11 (read 3:05PM CT), so one paragraph, word for word the paragraph the Counter approved on
the namebeam.ai /monitor/ page (the wall box), is printed once on each of these pages:

    index.html            the home page of markets.namebeam.ai
    record/index.html     the record index
    record/<slug>/index.html           each market page
    record/<slug>/<date>/index.html    each day page
    data/index.html       Data and API

The block sits between <!--nb:record-wall--> markers, immediately before the last </main>, the same way tools/doors_strip.py keeps its
strip. tools/refresh_pages.py and tools/refresh_day_pages.py call insert_block() on every page they write, and the idempotent repair pass in
tools/refresh_day_pages.py (repair_links) heals the wall on any day page written without it, so the daily job keeps the wall on
regenerated, new and older pages. data/index.html is static (no generator writes it, and the daily job's scope guard does not list
it), so it is written by --apply here and graded by tools/test_record_wall.py.

The wall changes no data row, count or CSV: it is one HTML block and nothing else on a page is touched (strip() restores the page
byte for byte).

Usage (from the repository root):
  py -3 -I -B tools/record_wall.py --test       exit 1 and list every page whose wall is missing, stale, doubled or misplaced
  py -3 -I -B tools/record_wall.py --apply      write the wall where it is missing or stale (idempotent), then run the test
  py -3 -I -B tools/record_wall.py --selftest
ASCII only.
"""
import re
import sys
from pathlib import Path

MARK_OPEN = "<!--nb:record-wall-->"
MARK_CLOSE = "<!--/nb:record-wall-->"

# Word for word: the wall box paragraph on https://namebeam.ai/monitor/ (live and on branch claude/monitor-19-cta-1211 head 4ef1e50,
# compared equal on 2026-12-11). Do not edit without Terry's word; tools/test_record_wall.py pins it.
WALL = ("The Namebeam public record is free and the same for everyone. It never takes money and no payment changes it: "
        "no one pays for placement, removal or edits. Public record data stays available without a paywall. "
        "We never rewrite or delete it. We add corrections and preserve them. "
        "Namebeam may offer a separate paid Monitor trial to any business, including businesses named in the public record. "
        "Monitor payments will never change the public record. "
        "The record's questions, runs and corrections are the same for everyone, whether or not a business pays.")

BLOCK = (MARK_OPEN + '<div class="pv-wrap nb-wall-wrap"><p class="pv-note nb-wall" id="nb-wall"><strong>The wall:</strong> '
         + WALL + '</p></div>' + MARK_CLOSE)

MAIN_CLOSE = "</main>"


def insert_block(html):
    """The page with the current wall written once, immediately before its last </main>. A page that already has exactly that is
    returned unchanged (idempotent); a stale, moved or doubled wall is removed and one current block written; a page with no </main>
    is returned unchanged and check_page names it."""
    base = strip(html)
    pos = base.rfind(MAIN_CLOSE)
    if pos < 0:
        return html
    out = base[:pos] + BLOCK + "\n" + base[pos:]
    return html if out == html else out


def strip(html):
    """The page with every wall block (and the one newline insert_block wrote after it) removed: the page as it was before the wall."""
    out = html
    while True:
        a = out.find(MARK_OPEN)
        if a < 0:
            return out
        b = out.find(MARK_CLOSE, a)
        if b < 0:
            return out
        end = b + len(MARK_CLOSE)
        if out[end:end + 1] == "\n":
            end += 1
        out = out[:a] + out[end:]


def check_page(html):
    """None when the page carries exactly one current wall block before its last </main>; else the reason."""
    if html.count(MARK_OPEN) != 1 or html.count(MARK_CLOSE) != 1:
        return "wall markers: found %d open and %d close, need 1 and 1" % (html.count(MARK_OPEN), html.count(MARK_CLOSE))
    a, b = html.find(MARK_OPEN), html.find(MARK_CLOSE)
    if not a < b:
        return "wall markers out of order"
    if html[a:b + len(MARK_CLOSE)] != BLOCK:
        return "the wall block is not the current approved block"
    if html.count('id="nb-wall"') != 1:
        return "more than one nb-wall id on the page"
    if html.count(WALL) != 1:
        return "the approved wall paragraph does not appear exactly once"
    if html.rfind(MAIN_CLOSE) < b:
        return "the wall sits after the last </main>"
    if html.find("<main") > a:
        return "the wall sits before <main>"
    if not BLOCK.isascii():
        return "non-ASCII byte in the wall"
    return None


def pages(root):
    """Relative paths of every page that must carry the wall."""
    root = Path(root)
    out = []
    for rel in ("index.html", "record/index.html", "data/index.html"):
        if (root / rel).exists():
            out.append(rel)
    rec = root / "record"
    if rec.is_dir():
        for p in sorted(rec.glob("*/index.html")):
            out.append(p.relative_to(root).as_posix())
        for p in sorted(rec.glob("*/*/index.html")):
            out.append(p.relative_to(root).as_posix())
    return out


def run_test(root, simulate=False):
    """Grade every page. simulate=True grades what insert_block WOULD write (the test can run before the first daily refresh)."""
    bad = []
    n = 0
    for rel in pages(root):
        html = (Path(root) / rel).read_text(encoding="utf-8")
        if simulate:
            html = insert_block(html)
        why = check_page(html)
        n += 1
        if why:
            bad.append((rel, why))
    return n, bad


def selftest():
    res = []

    def check(name, cond, detail=""):
        res.append((bool(cond), name, detail))

    page = '<html><body><main>\n<div class="pv-wrap"><h1>t</h1></div>\n</main>\n<footer>f</footer></body></html>'
    out = insert_block(page)
    check("W1 the wall lands once, before </main>", out.count(WALL) == 1 and out.find(MARK_OPEN) < out.rfind(MAIN_CLOSE))
    check("W2 idempotent: a second pass changes nothing", insert_block(out) == out)
    check("W3 strip restores the page byte for byte", strip(out) == page, repr(strip(out)[:80]))
    stale = out.replace("never takes money", "takes no money")
    check("W4 a stale wall is rewritten in place, one block", insert_block(stale) == out and insert_block(stale).count(MARK_OPEN) == 1)
    doubled = out.replace(MARK_CLOSE, MARK_CLOSE + BLOCK, 1)
    check("W5 a doubled wall is collapsed to one", insert_block(doubled).count(MARK_OPEN) == 1 and check_page(insert_block(doubled)) is None)
    check("W6 a page with no </main> is returned unchanged", insert_block("<h1>t</h1>") == "<h1>t</h1>")
    check("W7 check_page passes the written page and names a missing wall", check_page(out) is None and check_page(page) is not None, check_page(out))
    check("W8 the block is ASCII", BLOCK.isascii())
    check("W9 the three phrases the 2026-12-11 read looked for are present",
          "never takes money" in WALL and "no payment changes it" in WALL and "We add corrections and preserve them." in WALL)
    check("W10 the wall carries no link and no address", "<a " not in BLOCK and "@" not in BLOCK)
    two = insert_block(page.replace("</main>", "<p>x</p></main>"))
    check("W11 the wall goes before the LAST </main> only", two.count(MARK_OPEN) == 1)
    n_ok = sum(1 for ok, _, _ in res if ok)
    for ok, name, detail in res:
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  :: %s" % (detail,)))
    print("%s record_wall selftest %d of %d" % ("GREEN" if n_ok == len(res) else "RED", n_ok, len(res)))
    return 0 if n_ok == len(res) else 1


def main(argv):
    root = Path(__file__).resolve().parent.parent
    if "--selftest" in argv:
        return selftest()
    if "--apply" in argv:
        changed = 0
        for rel in pages(root):
            p = root / rel
            html = p.read_text(encoding="utf-8")
            new = insert_block(html)
            if new != html:
                p.write_text(new, encoding="utf-8", newline="\n")
                changed += 1
        print("record_wall --apply: %d page(s) written" % changed)
    n, bad = run_test(root)
    if bad:
        for rel, why in bad[:50]:
            print("RED %s: %s" % (rel, why))
        print("RED record_wall: %d pages graded, %d lacking" % (n, len(bad)))
        return 1
    print("GREEN record_wall: %d pages graded, 0 lacking" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
