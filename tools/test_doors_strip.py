"""The strips under the free record (2026-12-07, R111, Counter ruling PATCH 12 and 13).

Every market page and the record index carries ONE strip after the free result. The record pages serve business owners, so the strip
is the Monitor waitlist copy with one link; the /agencies/ page carries the Pack strip with one link, to /buy/. The strip is never on
/buy/ or /agency/ (the pages that sell carry the wall box instead), and never on a page that does not name its offer.

Run:  py -I -B tools/test_doors_strip.py
ASCII only.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import doors_strip  # noqa: E402

PACK_LEAD = "See the Agency Evidence Pack sample, eligible Edition 1 markets and order terms."
WALL = ("The Namebeam public record is free to read, download and check. No one can pay for placement, removal or edits. "
        "Its questions, runs and corrections follow the same rules for everyone.")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class DoorsStrip(unittest.TestCase):
    def test_module_selftest_is_green(self):
        self.assertEqual(doors_strip.selftest(), 0)

    def test_every_record_page_carries_its_strip(self):
        n, bad = doors_strip.run_test(ROOT)
        self.assertGreater(n, 30, "expected the record index and every market page")
        self.assertEqual(bad, [])

    def test_the_audience_switch_is_set_to_owner(self):
        self.assertEqual(doors_strip.STRIP_AUDIENCE, "owner")

    def test_record_strip_is_after_the_free_downloads_and_before_related_records(self):
        for kind, rel, slug in doors_strip.pages(ROOT):
            if kind != "record":
                continue
            s = read(rel)
            a = s.index(doors_strip.MARK_OPEN)
            self.assertGreater(a, s.index("<h2>Downloads (ungated)</h2>"), rel)
            if "<h2>Related records</h2>" in s:
                self.assertLess(a, s.index("<h2>Related records</h2>"), rel)

    def test_agencies_page_carries_one_pack_strip_with_one_link_to_buy(self):
        s = read("agencies/index.html")
        self.assertEqual(s.count('id="nb-strip"'), 1)
        m = re.search(r"<!--nb:doors-strip-pack-->(<p [^>]*id=\"nb-strip\".*?</p>)", s, re.S)
        self.assertIsNotNone(m)
        para = m.group(1)
        self.assertEqual(re.sub(r"<[^>]+>", "", para), PACK_LEAD + " " + WALL)
        self.assertEqual(para.count("<a "), 1)
        self.assertIn('href="https://markets.namebeam.ai/buy/?utm_source=agencies&amp;utm_medium=strip&amp;utm_campaign=doors_1207"', para)
        self.assertIn('data-strip-to="pack"', para)

    def test_pages_that_sell_carry_the_wall_box_not_a_strip(self):
        for p in ("buy/index.html", "agency/index.html"):
            s = read(p)
            self.assertNotIn('id="nb-strip"', s, p)
            self.assertNotIn("doors-strip", s, p)

    def test_the_monitor_strip_is_never_on_a_page_that_links_the_order_page_and_vice_versa(self):
        for kind, rel, slug in doors_strip.pages(ROOT):
            para = re.search(r'id="nb-strip".*?</p>', read(rel), re.S).group(0)
            self.assertNotIn("/buy/", para, rel)
            self.assertIn("namebeam.ai/monitor/", para, rel)

    def test_no_49_usd_line_anywhere_on_a_record_page(self):
        for kind, rel, slug in doors_strip.pages(ROOT):
            s = read(rel)
            self.assertNotIn("49 USD", s, rel)
            self.assertNotIn("$49", s, rel)


if __name__ == "__main__":
    unittest.main()
