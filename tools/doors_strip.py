#!/usr/bin/env python3
"""doors_strip (2026-12-07, R111, Counter ruling): the free record pages point at ONE offer, chosen by who reads the page.

One strip per page, after the free result, with the wall wording of the Counter's PATCH 12 and exactly one link, to the offer the
strip names. The record pages (market pages and the record index) serve business owners: they carry the free sample request, so
they carry the OWNER copy, "Join the Monitor waitlist for private tracking. The Monitor is currently closed to orders." The
agency copy ("See the Agency Evidence Pack sample, eligible Edition 1 markets and order terms.") is for agency pages and samples and
only during the open Pack trial; STRIP_AUDIENCE below is the one switch for the record pages:

    "owner"   write the Monitor waitlist strip (default)
    "agency"  write the Pack strip (links the /buy/ order page; use only while the Pack trial is open)
    "off"     remove the strip on the next run (the trial closed, or the Monitor signup is not live)

tools/refresh_pages.py calls insert_block() for each page it refreshes, so the daily job writes the strip and keeps it current,
the same way tools/lb101_check_links.py keeps the check link. The block sits between <!--nb:doors-strip--> markers.

Usage (from the repository root):
  py -3 -I -B tools/doors_strip.py --test       exit 1 and list every page whose strip is missing, stale or misplaced
  py -3 -I -B tools/doors_strip.py --apply      write the strip where it is missing or stale (idempotent), then run the test
  py -3 -I -B tools/doors_strip.py --selftest
ASCII only.
"""
import re
import sys
from pathlib import Path

STRIP_AUDIENCE = "owner"  # "owner" | "agency" | "off"

MARK_OPEN = "<!--nb:doors-strip-->"
MARK_CLOSE = "<!--/nb:doors-strip-->"
BUY = "https://markets.namebeam.ai/buy/"
MONITOR = "https://namebeam.ai/monitor/"
CAMPAIGN = "doors_1207"
MONITOR_LEAD = "Join the Monitor waitlist for private tracking."
MONITOR_CLOSED = "The Monitor is currently closed to orders."
PACK_LEAD = "See the Agency Evidence Pack sample, eligible Edition 1 markets and order terms."
WALL = ("The Namebeam public record is free to read, download and check. No one can pay for placement, removal or edits. "
        "Its questions, runs and corrections follow the same rules for everyone.")
TEXT = {"owner": MONITOR_LEAD + " " + MONITOR_CLOSED + " " + WALL, "agency": PACK_LEAD + " " + WALL}
TARGET = {"owner": "monitor", "agency": "pack"}

CLICK_SCRIPT = (
    '<script>(function(){var s=document.getElementById("nb-strip");if(!s)return;'
    's.addEventListener("click",function(e){var a=e.target&&e.target.closest?e.target.closest("a[data-strip-to]"):null;'
    'if(!a||!window.posthog||typeof window.posthog.capture!=="function")return;'
    'try{window.posthog.capture("strip_click",{surface:s.getAttribute("data-strip"),target:a.getAttribute("data-strip-to"),path:location.pathname},'
    '{send_instantly:true,transport:"sendBeacon"});}catch(err){}});})();</script>'
)

LICENSE_RE = re.compile(r'<p>License: CC BY 4\.0.*?</p>', re.S)
INDEX_ANCHOR = '<p><a href="/record/manifest.sha256">manifest.sha256</a> lists the SHA-256 of every CSV on these pages.</p>'


def block(kind, slug=None, audience=None):
    """The marked HTML for one page class: 'record' (a market page, utm_content the slug) or 'record_index' (utm_content index)."""
    audience = audience or STRIP_AUDIENCE
    if audience == "off":
        return ""
    content = slug if kind == "record" else "index"
    q = "utm_source=record&amp;utm_medium=strip&amp;utm_campaign=" + CAMPAIGN + "&amp;utm_content=" + content
    if audience == "owner":
        para = ('<p class="pv-note nb-strip" id="nb-strip" data-strip="record"><a href="' + MONITOR + '?' + q + '" data-strip-to="monitor">'
                + MONITOR_LEAD + '</a> ' + MONITOR_CLOSED + ' ' + WALL + '</p>')
    else:
        para = ('<p class="pv-note nb-strip" id="nb-strip" data-strip="record"><a href="' + BUY + '?' + q + '" data-strip-to="pack">'
                + PACK_LEAD + '</a> ' + WALL + '</p>')
    return MARK_OPEN + para + CLICK_SCRIPT + MARK_CLOSE


def anchor_end(kind, html):
    """Index just past the anchor the strip follows, or -1 when the page has none."""
    if kind == "record":
        m = LICENSE_RE.search(html)
        return m.end() if m else -1
    i = html.find(INDEX_ANCHOR)
    return i + len(INDEX_ANCHOR) if i >= 0 else -1


def insert_block(kind, html, slug=None, audience=None):
    """The page with the current strip written. A page that already carries it is returned unchanged (idempotent); a stale strip is
    replaced in place; with audience "off" any strip is removed; a page with no anchor is returned unchanged and check_page names it."""
    want = block(kind, slug, audience)
    a, b = html.find(MARK_OPEN), html.find(MARK_CLOSE)
    if a >= 0 and b > a:
        end = b + len(MARK_CLOSE)
        if not want:
            cut = html[:a - 1] if html[a - 1:a] == "\n" else html[:a]
            return cut + html[end:]
        return html if html[a:end] == want else html[:a] + want + html[end:]
    if not want:
        return html
    pos = anchor_end(kind, html)
    if pos < 0:
        return html
    return html[:pos] + "\n" + want + html[pos:]


def check_page(kind, html, slug=None, audience=None):
    """None when the page carries exactly its strip where it must; else the reason."""
    audience = audience or STRIP_AUDIENCE
    if audience == "off":
        return "a strip is present but the switch is off" if (MARK_OPEN in html or 'id="nb-strip"' in html) else None
    if html.count(MARK_OPEN) != 1 or html.count(MARK_CLOSE) != 1:
        return "strip markers: found %d open and %d close, need 1 and 1" % (html.count(MARK_OPEN), html.count(MARK_CLOSE))
    a, b = html.find(MARK_OPEN), html.find(MARK_CLOSE)
    if not a < b:
        return "strip markers out of order"
    got = html[a:b + len(MARK_CLOSE)]
    if got != block(kind, slug, audience):
        return "strip is not the current block for this page"
    if html.count('id="nb-strip"') != 1:
        return "more than one nb-strip id on the page"
    if anchor_end(kind, html.replace(got, "")) < 0:
        return "the anchor the strip follows is missing"
    if kind == "record":
        if a < html.find("<h2>Downloads (ungated)</h2>") or a < html.find("</h1>"):
            return "strip sits before the downloads or the h1: it must follow the free result"
    elif a < html.find("</table>"):
        return "strip sits before the record table: it must follow the free result"
    para = got[len(MARK_OPEN):got.find("</p>") + 4]
    if re.sub(r"<[^>]+>", "", para) != TEXT[audience]:
        return "the strip text is not the ruled text"
    if para.count("<a ") != 1:
        return "the strip must carry exactly one link, found %d" % para.count("<a ")
    if ('data-strip-to="%s"' % TARGET[audience]) not in para:
        return "the strip link does not name the offer the strip names"
    if audience == "owner" and "/buy/" in para:
        return "an owner strip must not link the order page"
    if "49 USD" in html or "$49" in html:
        return "a 49 USD price is on the page"
    if not got.isascii():
        return "non-ASCII byte in the strip"
    return None


def pages(root):
    """(kind, relative path, slug) for every page graded."""
    root = Path(root)
    out = []
    if (root / "record" / "index.html").exists():
        out.append(("record_index", "record/index.html", None))
    for p in sorted((root / "record").glob("*/index.html")):
        out.append(("record", p.relative_to(root).as_posix(), p.parent.name))
    return out


def run_test(root, simulate=False):
    """Grade every page. simulate=True grades what insert_block WOULD write, so the test can run before the first daily refresh."""
    bad = []
    n = 0
    for kind, rel, slug in pages(root):
        html = (Path(root) / rel).read_text(encoding="utf-8")
        if simulate:
            html = insert_block(kind, html, slug)
        why = check_page(kind, html, slug)
        n += 1
        if why:
            bad.append((rel, why))
    return n, bad


def selftest():
    res = []

    def check(name, cond, detail=""):
        res.append((bool(cond), name, detail))

    page = ('<h1>t</h1><h2>Downloads (ungated)</h2><ul><li>x</li></ul><p>License: CC BY 4.0. Credit: Namebeam. Read the <a href="/method/">method</a>.</p>\n'
            '<h2>Related records</h2><p class="pv-note">Compiled by x</p>')
    out = insert_block("record", page, "dallas-dentists")
    check("D1 the strip lands right after the license line and before Related records", out.find("License: CC BY 4.0") < out.find(MARK_OPEN) < out.find("<h2>Related records</h2>"))
    check("D2 idempotent: a second pass changes nothing", insert_block("record", out, "dallas-dentists") == out)
    stale = out.replace("currently closed", "now closed")
    check("D3 a stale strip is rewritten in place, one strip", insert_block("record", stale, "dallas-dentists") == out and out.count(MARK_OPEN) == 1)
    check("D4 a page with no anchor is returned unchanged", insert_block("record", "<h1>t</h1>", "x") == "<h1>t</h1>")
    check("D5 check_page passes the written page", check_page("record", out, "dallas-dentists") is None, check_page("record", out, "dallas-dentists"))
    check("D6 check_page names a missing strip", check_page("record", page, "dallas-dentists") is not None)
    check("D7 the owner strip has exactly one link, to the Monitor, and no order-page link", out.count('data-strip-to=') == 1 and 'data-strip-to="monitor"' in out and "/buy/" not in out)
    idx = '<table><tr><td>x</td></tr></table><h2>Data for every question</h2>' + INDEX_ANCHOR + '</div>'
    o2 = insert_block("record_index", idx)
    check("D8 index strip follows the manifest line and the table", o2.find("</table>") < o2.find(MARK_OPEN) and check_page("record_index", o2) is None, check_page("record_index", o2))
    ag = insert_block("record", page, "dallas-dentists", "agency")
    check("D9 the agency variant links only the order page", ag.count('data-strip-to=') == 1 and 'data-strip-to="pack"' in ag and "namebeam.ai/monitor" not in ag)
    check("D10 both variants print the wall wording once", out.count(WALL) == 1 and ag.count(WALL) == 1)
    check("D11 switching to off removes the strip and leaves the page as it was", insert_block("record", out, "dallas-dentists", "off") == page, repr(insert_block("record", out, "dallas-dentists", "off")[:80]))
    check("D12 a 49 USD line is RED", check_page("record", out.replace("<h2>Related", "<p>49 USD a month</p><h2>Related"), "dallas-dentists") is not None)
    check("D13 the block is ASCII", block("record", "x").isascii() and block("record", "x", "agency").isascii())
    check("D14 the owner text and the agency text are the ruled words", TEXT["owner"].startswith("Join the Monitor waitlist for private tracking. The Monitor is currently closed to orders.")
          and TEXT["agency"].startswith("See the Agency Evidence Pack sample, eligible Edition 1 markets and order terms."))
    n_ok = sum(1 for ok, _, _ in res if ok)
    for ok, name, detail in res:
        print("%s  %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  :: %s" % (detail,)))
    print("%s doors_strip selftest %d of %d" % ("GREEN" if n_ok == len(res) else "RED", n_ok, len(res)))
    return 0 if n_ok == len(res) else 1


def main(argv):
    root = Path(__file__).resolve().parent.parent
    if "--selftest" in argv:
        return selftest()
    if "--apply" in argv:
        changed = 0
        for kind, rel, slug in pages(root):
            p = root / rel
            html = p.read_text(encoding="utf-8")
            new = insert_block(kind, html, slug)
            if new != html:
                p.write_text(new, encoding="utf-8", newline="\n")
                changed += 1
        print("doors_strip --apply: %d page(s) written" % changed)
    n, bad = run_test(root)
    if bad:
        for rel, why in bad:
            print("RED %s: %s" % (rel, why))
        print("RED doors_strip: %d pages graded, %d lacking" % (n, len(bad)))
        return 1
    print("GREEN doors_strip: %d pages graded (record index 1, market pages %d), 0 lacking" % (n, n - 1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
