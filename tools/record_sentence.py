#!/usr/bin/env python3
"""record_sentence (2026-12-07 correction): one sentence on the market (record) pages was false after R111.

The receipt line of a record page said "We do not sell to the businesses we measure." Since R111 (2026-12-06 9:07PM CT) any buyer
may buy the separate paid offers, so the sentence is replaced by the wall's own words. The record pages are written in place by
tools/refresh_pages.py (refresh_record_pages), so the replacement lives here once and the generator calls it; a page that
does not carry the old sentence is returned unchanged (idempotent).

Resulting line: "The record for this market is free to read and download. No one can pay for placement, removal or edits.
Questions: email works best, hello@namebeam.ai."

Usage (from the repository root):  py -3 -I -B tools/record_sentence.py --selftest
ASCII only.
"""
import sys

OLD = "We do not sell to the businesses we measure."
NEW = "No one can pay for placement, removal or edits."


def retire(html):
    """The page with the false sentence replaced; a page without it is unchanged."""
    return html.replace(OLD, NEW)


def selftest():
    ok = True
    line = "<p>The record for this market is free to read and download. " + OLD + " Questions: email works best, x.</p>"
    out = retire(line)
    for name, cond in (("old sentence gone", OLD not in out), ("new sentence present once", out.count(NEW) == 1),
                       ("idempotent", retire(out) == out), ("untouched page unchanged", retire("<p>x</p>") == "<p>x</p>"),
                       ("ascii", (OLD + NEW).isascii())):
        print("%s  %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond
    print("%s record_sentence selftest" % ("GREEN" if ok else "RED"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(selftest())
