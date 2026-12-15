"""Replacement unit test for namebeam-markets/tools/test_buy_page.py while the Agency Evidence Pack is being rebuilt (AG-1215-PACK-W3).

Replaces the 397 USD checkout assertions with rebuild-waitlist assertions:
- Zero Stripe checkout links or {PACK_BUY_URL} placeholders
- Zero price promises (no $, USD, or 397)
- Plain text rebuild notice and mailto:terry@namebeam.ai contact line on /buy/ and /agency/
- Independence wall (#the-wall) printed once on each page
- Dead payment link list includes 3cIeVdaJu9p7bD26pidIA1b and 28EaEX8Bm0SB5eE4hadIA0T
- ASCII-only, no em dash, no retired names
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WALL = (
    "The Namebeam public record is free to read, download and check. Its questions, runs and published corrections "
    "follow the same rules for everyone. It never takes money and no payment changes it."
)
DEAD = re.compile(
    r"7sY28rbNy58RbD25ledIA0V|dRmaEX2cY6cVayY14YdIA18|5kQ5kD2cYdFn36w4hadIA12|"
    r"fZufZh6tebxfgXm6pidIA1a|3cIeVdaJu9p7bD26pidIA1b|28EaEX8Bm0SB5eE4hadIA0T"
)
PAGES = ("buy/index.html", "agency/index.html")
PRICE = re.compile(r"(?:\$\s?\d|\b\d[\d,]*\s?USD\b|\b397\b)", re.I)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class BuyPageRebuild(unittest.TestCase):
    def test_each_page_prints_the_wall_once(self):
        for p in PAGES:
            s = read(p)
            self.assertIn('id="the-wall"', s, p)
            self.assertEqual(s.count(WALL), 1, p)

    def test_no_checkout_button_placeholder_or_stripe_link(self):
        for p in PAGES:
            s = read(p)
            self.assertNotIn("buy.stripe.com", s, p)
            self.assertNotIn("{PACK_BUY_URL}", s, p)
            self.assertNotIn("data-price=", s, p)
            self.assertNotIn("Buy the Agency Evidence Pack", s, p)

    def test_rebuild_notice_and_terry_email_present(self):
        for p in PAGES:
            s = read(p)
            self.assertIn("currently being rebuilt", s, p)
            self.assertIn("mailto:terry@namebeam.ai", s, p)

    def test_no_price_promise_on_rebuild_pages(self):
        for p in PAGES:
            s = read(p)
            self.assertIsNone(PRICE.search(s), p)

    def test_no_as_of_marker(self):
        for p in PAGES:
            self.assertNotIn("nb:buy-asof", read(p), p)

    def test_pages_are_ascii_and_carry_no_retired_name(self):
        for p in PAGES:
            s = read(p)
            self.assertTrue(s.isascii(), p)
            for retired in ("alpha" + " vault", "carter" + " studio"):
                self.assertNotIn(retired, s.lower(), p)

    def test_no_page_links_a_closed_payment_link(self):
        bad = []
        for dp, dn, fn in os.walk(ROOT):
            dn[:] = [d for d in dn if d not in (".git", "node_modules")]
            for f in fn:
                if f.endswith(".html"):
                    with open(os.path.join(dp, f), encoding="utf-8", errors="replace") as fh:
                        if DEAD.search(fh.read()):
                            bad.append(os.path.relpath(os.path.join(dp, f), ROOT))
        self.assertEqual(bad, [])


class TestNoFalsePublicClaim(unittest.TestCase):
    """COS1214B 2026-12-15: /buy/ must not claim all raw files are public (method page: Perplexity and AI Overview text held privately)."""
    def test_private_text_disclosed(self):
        s = read("buy/index.html")
        self.assertNotIn("The raw files are public in the namebeam-visibility-index repository", s)
        self.assertIn("Some answer text is held privately", s)


if __name__ == "__main__":
    unittest.main()

