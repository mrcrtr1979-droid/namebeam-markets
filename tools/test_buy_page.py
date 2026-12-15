"""Replacement unit test for namebeam-markets/tools/test_buy_page.py while the Agency Evidence Pack is being rebuilt (AG-1215-PACK-W3).

Replaces the 397 USD checkout assertions with rebuild-waitlist assertions:
- Zero Stripe checkout links or {PACK_BUY_URL} placeholders
- Zero price promises (no $, USD, or 397)
- Plain text rebuild notice and mailto:terry@namebeam.ai contact line on /buy/ and /agency/
- Independence wall (#the-wall) printed once on each page
- Dead payment link list includes 3cIeVdaJu9p7bD26pidIA1b and 28EaEX8Bm0SB5eE4hadIA0T
- ASCII-only, no em dash, no retired names
"""
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote
import os
import hashlib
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
NOTICE = "The Agency Evidence Pack is currently being rebuilt and is not available for purchase right now."
PROTECTION = ("No one pays for placement, removal or edits, and a purchase does not change what any AI answer "
              "engine says about any business. The counts in the pack come from the free public record: any pack "
              "fee pays for assembling and branding the files for your markets, not for the data. "
              "The pack promises no result for you or your clients.")
PRICE = re.compile(r"\$\s*\d|\bUSD\s*\d|\b\d[\d,.]*\s*USD\b|\b397\b", re.I)
BANNED = re.compile(r"guarantee|rank higher|improve your ranking|get recommended|boost|per month|a month|subscription|pay for placement", re.I)


# Any change to a held surface requires a fresh review before release.
FROZEN = {
    "buy/index.html": "90b733749963adf14d1b6c8e0f3b247e2423049d88fde37414808f3c49c21fbc",
    "agency/index.html": "99596caf66826183b40c7d79b8eced4a449ae9dae650329ee4f7d7e3788dc1c9",
    "agencies/index.html": "ad018b98a6d0bb4c8fa998d3b27e07eb4908c8604c6c651b2f2cd91b49837d58",
    "agency/sample-pack/index.html": "44dd313d4ce46a19e5ba3cdacf6333044e99990a017f80e725b061542e338380",
    "agency/sample/index.html": "5558ba3a27000c70a9017e6b90237dfdd1370a8d86b4ded0fb6c11f05172074d",
    "thanks/pack/index.html": "b2aedcf06fd5ec9fb2fc86e4dafa6c06e7914a55e4f46951a646896077b371e0"
}


def held_page_matches(path, text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest() == FROZEN[path]


class Markup(HTMLParser):
    """Check static body content. Browser layout is a separate review."""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.visible, self.wall, self.contacts, self.errors = [], [], [], []
        self.walls = 0
        self.protected = False

    def handle_comment(self, text):
        if text.strip() in ("email_off", "/email_off"):
            self.protected = text.strip() == "email_off"

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        href = unquote(a.get("href", "")).strip().lower()
        if tag in ("form", "button", "input", "iframe") or "data-price" in a or "formaction" in a:
            self.errors.append("purchase control")
        if re.search(r"/(?:checkout|pay)(?:[/#?]|$)", href):
            self.errors.append("checkout link")
        if href.startswith("mailto:"):
            self.contacts.append(href)
            if href != "mailto:terry@namebeam.ai" or not self.protected:
                self.errors.append("contact")
        wall = a.get("id") == "the-wall"
        self.walls += int(wall)
        hidden = (tag in ("head", "style", "script", "template", "noscript") or "hidden" in a
                  or a.get("aria-hidden") == "true" or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0\b", a.get("style", ""), re.I))
        if tag not in "area base br col embed hr img input link meta param source track wbr".split():
            self.stack.append((tag, hidden, wall))

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if any(t[1] for t in self.stack) or not any(t[0] == "body" for t in self.stack):
            return
        if "@" in data and not self.protected:
            self.errors.append("unprotected email")
        self.visible.append(data)
        if any(t[2] for t in self.stack):
            self.wall.append(data)


def issues(source):
    doc = Markup()
    doc.feed(source)
    doc.close()
    body = " ".join(" ".join(doc.visible).split())
    wall = " ".join(" ".join(doc.wall).split())
    decoded = unquote(unescape(source)).lower()
    if any(t in decoded for t in ("buy.stripe.com", "checkout.stripe.com", "nb-checkout-ref.js", "{pack_buy_url}", "hello@")):
        doc.errors.append("blocked destination")
    if not doc.contacts or "terry@namebeam.ai" not in body:
        doc.errors.append("contact missing")
    if NOTICE not in body:
        doc.errors.append("notice")
    if doc.walls != 1 or WALL not in wall or PROTECTION not in wall:
        doc.errors.append("wall")
    if PRICE.search(body) or BANNED.search(body.replace("Not a guarantee of rankings, traffic, or bookings", "")):
        doc.errors.append("price or promise")
    return doc.errors


class TestReleaseGuards(unittest.TestCase):
    def test_page_contract(self):
        for p in PAGES:
            self.assertEqual(issues(read(p)), [], p)

    def test_regressions(self):
        for p in PAGES:
            html = read(p)
            for extra in ('<a href="https://BUY.STRIPE.COM/&#51;cIeVdaJu9p7bD26pidIA1b">Pay</a>',
                          '<a data-price = "49">Pay</a>', '<form action="/checkout"></form>',
                          '<script src="/nb-checkout-ref.js"></script>', '<div id="the-wall"></div>',
                          'USD 49', '49&nbsp;USD', '&#36;49', 'Pay for placement and guaranteed rankings.'):
                self.assertTrue(issues(html.replace("</body>", extra + "</body>")), (p, extra))
            for old, new in ((NOTICE, ""), (NOTICE, "<span hidden>" + NOTICE + "</span>"),
                             (PROTECTION, "Pay for placement."), ('id="the-wall"', 'hidden id="the-wall"'),
                             ("mailto:terry@namebeam.ai", "mailto:terry@namebeam.ai.invalid"),
                             ("<!--email_off-->", "")):
                self.assertTrue(issues(html.replace(old, new)), (p, old))
            commented = re.sub(r'<div class="pv-prod" id="the-wall">.*?</p></div>', r'<!--\g<0>-->', html, flags=re.S)
            self.assertIn("wall", issues(commented))
            self.assertFalse(issues(html.replace("</body>", '<img src="/assets/397.png"></body>')))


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
            doc = Markup()
            doc.feed(s)
            self.assertIsNone(PRICE.search(" ".join(doc.visible)), p)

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
                        if DEAD.search(re.sub(r"[\t\n\r]", "", unquote(unescape(fh.read())))):
                            bad.append(os.path.relpath(os.path.join(dp, f), ROOT))
        self.assertEqual(bad, [])


class TestNoFalsePublicClaim(unittest.TestCase):
    """COS1214B 2026-12-15: /buy/ must not claim all raw files are public (method page: Perplexity and AI Overview text held privately)."""
    def test_synced_hold(self):
        for path in FROZEN:
            text = read(path)
            self.assertTrue(held_page_matches(path, text), path)
            self.assertNotRegex(text.lower(), r"order terms|order page|/buy/#eligible-markets")
        self.assertIn('href="/method/"', read("buy/index.html"))

    def test_hold_mutations(self):
        for path in PAGES:
            s = read(path)
            for extra in ('<a href="/checkout.html">Order now</a>',
                          '<a href="https://buy.&#9;stripe.com/">Pay</a>',
                          'We sell placement', 'All raw files are public', '[date and time CT]', '&mdash;'):
                self.assertFalse(held_page_matches(path, s.replace('</body>', extra + '</body>')))
            for old, new in (('<main>', '<main><details>'), (NOTICE, '<dialog>'+NOTICE+'</dialog>'),
                             ('mailto:terry@namebeam.ai', '/contact/'), ('<!--/email_off-->', ''),
                             ('<title>', '<title>USD 49 '), ('Agencies who want', '')):
                self.assertIn(old, s)
                self.assertFalse(held_page_matches(path, s.replace(old, new, 1)))

    def test_private_text_disclosed(self):
        s = read("buy/index.html")
        self.assertNotIn("The raw files are public in the namebeam-visibility-index repository", s)
        self.assertIn("Some answer text is held privately", s)


if __name__ == "__main__":
    unittest.main()
