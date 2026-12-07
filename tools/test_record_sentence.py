"""Build test for tools/record_sentence.py (2026-12-07 correction). Run from the repository root: py -3 -I -B tools/test_record_sentence.py

1. The module's own selftest.
2. Every record page in this checkout, as tools/refresh_pages.py writes it (record_sentence.retire), carries no copy of
   "We do not sell to the businesses we measure." and, where the receipt line exists, reads exactly
   "The record for this market is free to read and download. No one can pay for placement, removal or edits. Questions: email works best, hello@namebeam.ai."
   This grades what the daily job WILL write, so it passes before and after the first refresh puts the sentence on the files.
3. No record page mentions a pack, a price or the Monitor outside the one marked strip <!--nb:doors-strip-->...<!--/nb:doors-strip-->;
   the strip itself is graded by tools/test_doors_strip.py.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import record_sentence  # noqa: E402

LINE = re.compile(r"<p>The record for this market is free to read and download\. (.*?) Questions: email works best, "
                  r"<!--email_off-->hello@namebeam\.ai<!--/email_off-->\.</p>")
WANT = "No one can pay for placement, removal or edits."
OFFER_WORDS = re.compile(r"Agency Evidence Pack|397 USD|Monitor waitlist|nb-strip", re.I)


def record_pages():
    base = os.path.join(ROOT, "record")
    for name in sorted(os.listdir(base)):
        p = os.path.join(base, name, "index.html")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                yield os.path.relpath(p, ROOT).replace(os.sep, "/"), f.read()


class RecordSentence(unittest.TestCase):
    def test_selftest(self):
        self.assertEqual(record_sentence.selftest(), 0)

    def test_pages_as_the_generator_writes_them(self):
        n = 0
        with_line = 0
        for rel, html in record_pages():
            out = record_sentence.retire(html)
            n += 1
            self.assertNotIn(record_sentence.OLD, out, rel)
            m = LINE.search(out)
            if m:
                with_line += 1
                self.assertEqual(m.group(1), WANT, rel)
            self.assertTrue(record_sentence.retire(out) == out, rel + " is not idempotent")
        self.assertGreaterEqual(n, 30)
        self.assertGreaterEqual(with_line, 20)

    def test_no_offer_words_on_record_pages_in_this_set(self):
        for rel, html in record_pages():
            outside = re.sub(r"<!--nb:doors-strip-->.*?<!--/nb:doors-strip-->", "", record_sentence.retire(html), flags=re.S)
            self.assertIsNone(OFFER_WORDS.search(outside), rel)


if __name__ == "__main__":
    unittest.main()
