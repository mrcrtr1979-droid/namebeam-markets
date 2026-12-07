"""The /buy/ and /agency/ pages: the Agency Evidence Pack order page and its agency door, graded against the Counter ruling (2026-12-06).

R111 (Terry 2026-12-06 9:07PM CT): anyone may buy the paid offers, starting with the Agency Evidence Pack, 397 USD once.
LAW.md full stop 6 (the wall): the free public record never takes money and no payment changes it; the wall is printed on both pages.
This file replaces tools/test_buy_closed.py (payer rule D, closed). The dead payment-link check from that file is kept.

What the ruling fixes, and this file grades:
  - /buy/ has exactly one checkout button, and it sits BELOW the eligible-market list, the delivery terms and the refund terms.
  - the only link placeholder is {PACK_BUY_URL}; the release fields stay visible in square brackets until the owner releases the page.
  - /agency/ has no checkout button, no price and no placeholder; it links /buy/ and prints the wall.
  - the only price printed is 397 USD; no dollar sign; no 49 USD line.
  - the order, question and refund address is terry@namebeam.ai (terms approved 2026-12-07); the sample pack page and its files exist and match.
  - the page promises no result for any business and says what is not included.

Run:  py -I -B tools/test_buy_page.py
Set NB_REQUIRE_RELEASE=1 to refuse the staged placeholders (the pre-deploy gate; tools/release_buy.py fills them).
ASCII only.
"""
import hashlib
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLACEHOLDER = "{PACK_BUY_URL}"
# the release fields the owner fills (square brackets on the page, visible until then)
FIELDS = ("[date and time CT]", "[Publish the independently verified list of eligible Edition 1 city-and-trade markets here.]")
WALL_P1 = ("The Namebeam public record is free to read, download and check. Its questions, runs and published corrections follow the same "
           "rules for everyone. No one can pay for placement, removal or edits. The original public data remains available.")
WALL_P2 = ("Your payment covers assembling and branding the pack from the free Edition 1 data. Buying the pack does not change what an AI "
           "answer engine says about any business.")
DEAD = re.compile(r'7sY28rbNy58RbD25ledIA0V|dRmaEX2cY6cVayY14YdIA18|5kQ5kD2cYdFn36w4hadIA12|fZufZh6tebxfgXm6pidIA1a')
PRICE = re.compile(r"\b\d[\d,]*\s?USD\b")
BUY_ANCHOR = re.compile(r'<a [^>]*href="(\{PACK_BUY_URL\}|https://buy\.stripe\.com/[^"]+)"[^>]*>')
OLD_WALL = ("free, fixed and the same for everyone", "never takes money")  # the earlier till wording; the ruling replaced it


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def text_of(html):
    body = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()


class BuyPage(unittest.TestCase):
    def test_both_pages_print_the_wall_once(self):
        for p in ("buy/index.html", "agency/index.html"):
            s = read(p)
            self.assertEqual(s.count(WALL_P1), 1, p)
            self.assertEqual(s.count(WALL_P2), 1, p)
            for old in OLD_WALL:
                self.assertNotIn(old, s, p)

    def test_buy_has_exactly_one_pack_button_and_agency_has_none(self):
        s = read("buy/index.html")
        anchors = BUY_ANCHOR.findall(s)
        self.assertEqual(len(anchors), 1)
        self.assertNotIn("buy.stripe.com", s.replace(anchors[0], ""))
        a = read("agency/index.html")
        self.assertEqual(BUY_ANCHOR.findall(a), [])
        self.assertNotIn("buy.stripe.com", a)
        self.assertNotIn(PLACEHOLDER, a)
        self.assertIn('href="/buy/"', a, "/agency/ must link the order page")

    def test_the_button_sits_below_the_market_list_and_the_terms(self):
        s = read("buy/index.html")
        btn = BUY_ANCHOR.search(s).start()
        for needle in ('id="eligible-markets"', "<h2>What you receive</h2>", "<h2>How delivery works</h2>", "Offer terms and delivery window approved by the seller"):
            self.assertIn(needle, s)
            self.assertLess(s.index(needle), btn, needle + " must come before the button")

    def test_the_only_price_printed_is_397_usd_and_agency_prints_none(self):
        s = read("buy/index.html")
        self.assertIsNone(re.search(r"\$\s?\d", s))
        self.assertEqual(set(re.sub(r"\s|,|USD", "", m) for m in PRICE.findall(s)), {"397"})
        a = read("agency/index.html")
        self.assertIsNone(re.search(r"\$\s?\d", a))
        self.assertEqual(PRICE.findall(a), [], "/agency/ carries no price; the order page does")

    def test_buy_states_scope_delivery_and_refund_in_the_rulings_words(self):
        t = text_of(read("buy/index.html"))
        for needle in (
            "Up to ten branded one-page market PDFs, a data story PDF and a CSV folder",
            "Every pack uses Edition 1 of the Namebeam public record, covering September 1 through October 13, 2026.",
            "We email the pack within three business days after we receive both your payment and your complete selection of eligible markets.",
            "Business days are Monday through Friday, Central time.",
            "If we cannot deliver a market you name, we will issue a full refund unless you choose an eligible replacement.",
            "If we miss the delivery deadline, we will issue a full refund. We send full refunds to the original payment method.",
            "Not included: audits of individual businesses, and any promise about results.",
            "Stripe checkout shows any applicable taxes and the final total before payment.",
            "You may also request a full refund for any reason within 7 days of the delivery email: email terry@namebeam.ai from the address you used at checkout.",
            "This is a dated trial offer: New payments close at 11:59 PM CT on December 20, 2026. If you paid by then, you can still email your selection after orders close.",
        ):
            self.assertIn(needle, t)

    def test_the_refund_exceptions_are_gone_and_the_order_page_links_terms_and_refund(self):
        """Counter release reply 2026-12-07 (patches 1, 6, 7, 9 to 11): no replacement-or-refund choice, no written-extension exception."""
        t = text_of(read("buy/index.html"))
        for gone in ("request a full refund before delivery", "unless you agree in writing to a new delivery date",
                     "The raw files are public in the namebeam-visibility-index repository",
                     "The two can differ by a day for one engine"):
            self.assertNotIn(gone, t)
        for need in ("The repository provides public raw files where available. Some answer text is held privately.",
                     "Failed requests can reduce the number of answered days."):
            self.assertIn(need, t)
        s = read("buy/index.html")
        self.assertEqual(s.count('href="https://namebeam.ai/terms/"'), 1)
        self.assertEqual(s.count('href="https://namebeam.ai/refund/"'), 1)

    def test_the_payment_received_page_follows_the_order_page(self):
        """/thanks/pack/ is noindex and has no Stripe link; it repeats the delivery and refund terms of /buy/ and prints the wall in short."""
        s = read("thanks/pack/index.html")
        t = text_of(s)
        self.assertIn("<title>Agency pack: after paying | Namebeam</title>", s)
        self.assertIn("<h1>After paying, email us your markets.</h1>", s)
        self.assertIn("<span>After paying</span>", s)
        self.assertNotIn("Payment received", s)
        self.assertIn("The public record is free. It takes no payments, and paying for the pack cannot change it.", t)
        for need in ("We email the pack within three business days after we receive both your payment and your complete selection of eligible markets.",
                     "Business days are Monday through Friday, Central time.",
                     "we will issue a full refund unless you choose an eligible replacement.",
                     "You may also request a full refund for any reason within 7 days of the delivery email"):
            self.assertIn(need, t)
        for gone in ("request a full refund before delivery", "unless you agree in writing", "hello@", "24 hours"):
            self.assertNotIn(gone, s)
        self.assertNotIn("buy.stripe.com", s)
        self.assertIn('name="robots" content="noindex"', s)

    def test_orders_questions_and_refunds_go_to_terry_on_the_pack_pages(self):
        """Terry 2026-12-07 (terms approved): orders, questions and refunds go to terry@namebeam.ai. No hello@ on the three pack pages."""
        for p in ("buy/index.html", "agency/index.html", "agency/sample-pack/index.html"):
            s = read(p)
            self.assertNotIn("hello@", s, p)
            self.assertIn("terry@namebeam.ai", s, p)
        # every visible address stays inside the Cloudflare address-protection wrapper
        for p in ("buy/index.html", "agency/index.html", "agency/sample-pack/index.html"):
            s = read(p)
            for m in re.finditer(r"terry@namebeam\.ai", s):
                self.assertIn("<!--email_off-->", s[max(0, m.start() - 80):m.start()], p)

    def test_the_sample_pack_page_links_files_that_exist_and_match(self):
        s = read("agency/sample-pack/index.html")
        hrefs = re.findall(r'href="(/agency/sample-pack/[^"]+)"', s)
        self.assertEqual(len(hrefs), 3, hrefs)
        t = text_of(s)
        for h in hrefs:
            p = os.path.join(ROOT, h.lstrip("/").replace("/", os.sep))
            self.assertTrue(os.path.isfile(p), h)
            self.assertLess(os.path.getsize(p), 5 * 1024 * 1024, h + " is over 5 MB")
            self.assertIn(format(os.path.getsize(p), ",") + " bytes", t, "printed size differs from the file: " + h)
        zp = [h for h in hrefs if h.endswith(".zip")]
        self.assertEqual(len(zp), 1)
        zpath = os.path.join(ROOT, zp[0].lstrip("/").replace("/", os.sep))
        with open(zpath, "rb") as f:
            self.assertIn(hashlib.sha256(f.read()).hexdigest(), s, "the zip's SHA-256 on the page differs from the file")
        import zipfile
        with zipfile.ZipFile(zpath) as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            self.assertEqual(len(names), 11)
            self.assertTrue(all(n.startswith("SAMPLE_PACK_V5/") for n in names))
            self.assertEqual(sum(1 for n in names if n.lower().endswith(".pdf")), 2)
            for n in names:
                if n.lower().endswith((".csv", ".html", ".txt", ".json", ".sha256")):
                    low = z.read(n).decode("utf-8", "replace").lower()
                    for retired in ("alpha" + " vault", "carter" + " studio"):
                        self.assertNotIn(retired, low, n)
        b = read("buy/index.html")
        self.assertEqual(b.count('<a href="/agency/sample-pack/">See a sample pack</a>'), 1)
        self.assertNotIn('href="/agency/sample/"', b)

    def test_buy_makes_no_promise_the_ruling_struck(self):
        s = read("buy/index.html")
        # the order content only: the shared footer disclaimer ("not a guarantee of rankings") is site-wide and is not this page's promise
        t = text_of(s[s.index("<h1>"):BUY_ANCHOR.search(s).end()]).lower()
        for banned in ("guarantee", "rank higher", "improve your ranking", "get recommended", "boost", "49 usd", "per month", "a month", "subscription"):
            self.assertNotIn(banned, t)

    def test_no_as_of_marker_so_the_daily_refresh_never_rewrites_the_price(self):
        for p in ("buy/index.html", "agency/index.html"):
            self.assertNotIn("nb:buy-asof", read(p), p)

    def test_pages_are_ascii_and_carry_no_retired_name(self):
        for p in ("buy/index.html", "agency/index.html", "agencies/index.html", "agency/sample-pack/index.html"):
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

    def test_staged_state_keeps_the_release_fields_visible_and_one_placeholder(self):
        """Until the owner releases the page, the brackets and {PACK_BUY_URL} stay in the source. The pre-deploy gate below refuses them."""
        s = read("buy/index.html")
        if PLACEHOLDER not in s:
            self.skipTest("released: the placeholders are filled; the release gate below is the check")
        for f in FIELDS:
            self.assertIn(f, s)
        self.assertEqual(s.count(PLACEHOLDER), 1)

    @unittest.skipUnless(os.environ.get("NB_REQUIRE_RELEASE") == "1", "pre-deploy gate: set NB_REQUIRE_RELEASE=1")
    def test_release_fields_are_filled_and_the_live_link_is_in(self):
        s = read("buy/index.html")
        self.assertNotIn(PLACEHOLDER, s, "the button still carries the placeholder")
        self.assertEqual(len(re.findall(r'href="https://buy\.stripe\.com/[^"]+"', s)), 1)
        for f in FIELDS:
            self.assertNotIn(f, s, "release field still open: " + f)
        self.assertIsNone(re.search(r"\[[^\]]*\]", text_of(s)), "a square-bracket field is still on the page")
        m = re.search(r'<div id="eligible-markets">(.*?)</div>', s, re.S)
        self.assertTrue(m and len(re.findall(r"<li>", m.group(1))) >= 1, "the eligible-market list is empty")
        self.assertEqual(len(re.findall(r"CT\b", s)) >= 3, True, "the three CT stamps are in")


if __name__ == "__main__":
    unittest.main()
