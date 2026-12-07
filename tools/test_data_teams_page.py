"""The /data/teams/ page: the inbound page for data buyers (software vendors, research and fund-data teams), graded.

What this file grades:
  - the page prints the record's facts with their denominators and dates (Edition 1 window, run days, failed calls, the gaps), the DOI, and a dated
    Source line for each block of figures; it names the known gaps next to the wins.
  - the page is plain: no price, no dollar sign, no form, no script, no analytics, no promise of a result, no claim that a paid product or licence exists.
  - the wall sentence is printed once; the only contact is terry@namebeam.ai inside the email_off markers; the one mailto carries the subject
    "Data team: sample and questions" and the four questions.
  - every link on the page resolves: internal links to a file in this tree, external links are https. The /data/ index links the page once, the sitemap
    lists it once, and /buy/ does not link it.
  - ASCII only; no em dash, en dash or emoji.

Run:  py -I -B tools/test_data_teams_page.py
"""
import os
import re
import unittest
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = "data/teams/index.html"
WALL = ("The Namebeam public record is free to read, download and check. The public record takes no payments. "
        "Payment cannot change what we ask, run, publish, remove or correct. Its questions, runs and corrections follow the same rules for everyone.")
HYPE = ("unlock", "supercharge", "revolutionary", "game-changing", "seamless", "effortless", "best-in-class", "guarantee", "honest")
RETIRED = re.compile("alpha" + " vault|carter" + " studio", re.I)
SECTIONS = ("<h2>What the record is</h2>", "<h2>What a data team can get free</h2>", "<h2>Known gaps</h2>", "<h2>Before you write</h2>", "<h2>Tell us what you need</h2>")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def text_of(html):
    body = re.sub(r"(?s)<!--.*?-->|<script.*?</script>|<style.*?</style>", " ", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()


class DataTeamsPage(unittest.TestCase):
    def setUp(self):
        self.s = read(PAGE)
        self.t = text_of(self.s)

    def test_plain_ascii_and_no_dashes(self):
        raw = self.s.encode("utf-8")
        self.assertEqual([b for b in raw if b > 127], [])
        for bad in ("&mdash;", "&ndash;", "&#8212;", "&#8211;"):
            self.assertNotIn(bad, self.s)

    def test_no_price_no_form_no_script_no_hype_no_retired_name(self):
        self.assertIsNone(re.search(r"\$\s?\d", self.s))
        self.assertNotIn("USD", self.s)
        for tag in ("<form", "<input", "<script", "<iframe", "posthog"):
            self.assertNotIn(tag, self.s)
        low = text_of(re.search(r"<main>(.*?)</main>", self.s, re.S).group(1)).lower()  # the page body; the shared footer carries its own disclaimer
        for w in HYPE:
            self.assertNotIn(w, low)
        self.assertIsNone(RETIRED.search(self.s))
        self.assertIn("We currently offer no paid data-team product or licence.", self.t)

    def test_the_wall_is_printed_once(self):
        self.assertEqual(self.t.count(WALL), 1)

    def test_sections_come_in_order(self):
        pos = [self.s.find(h) for h in SECTIONS]
        self.assertTrue(all(p >= 0 for p in pos), pos)
        self.assertEqual(pos, sorted(pos))
        self.assertEqual(self.s.count("<h1>For data teams</h1>"), 1)

    def test_the_figures_carry_their_denominators_and_dates(self):
        for needle in (
            "The daily record starts on 2026-08-05.",
            "It covers 2026-09-01 to 2026-10-13: 42 run days out of 43 calendar dates, with no run on 2026-10-05.",
            "Of the 12,180 rows for that period, 8,160 record AI engine calls, 2,010 record Google result-page checks and 2,010 record engine agreement.",
            "Of the 8,160 AI engine calls, 6,330 returned answers and 1,830 failed.",
            "Of the 2,010 Google checks, 892 had unreadable result pages.",
            "Anthropic 0 of 2,010, Gemini 1,668 of 2,010, OpenAI 6 of 2,010, Perplexity 156 of 2,130.",
            "All Gemini calls on run days from 2026-09-27 through 2026-10-13 failed with HTTP 402.",
            "Failed AI engine calls from 2026-09-01 through 2026-10-13, by engine:",
            "(235 of 235 rows)",
            "OpenAI name-based figures start on 2026-09-06.",
            "from 2026-10-25 Perplexity answer text is held privately",
            "https://doi.org/10.5281/zenodo.23626831",
            "(version edition-1). The Edition 1 page says it was released on 2026-10-15; its page data lists a modified date of 2026-10-24.",
        ):
            self.assertIn(needle, self.t, needle)
        self.assertEqual(1830 + 6330, 8160)
        self.assertEqual(0 + 1668 + 6 + 156, 1830)
        sources = re.findall(r"Source: .*?Read 2026-\d\d-\d\d", self.s, re.S)
        self.assertEqual(len(sources), 4, "each block of figures has a dated Source line")

    def test_before_you_write_answers_the_three_buyer_questions_from_public_files(self):
        a = self.s.index("<h2>Before you write</h2>")
        sec = text_of(self.s[a:self.s.index("<h2>Tell us what you need</h2>")])
        for needle in (
            "data/prompts.csv, which lists all 73 questions in the exact words asked",
            "in a record CSV, one row is one engine on one day",
            "one row is one raw answer file, with its source_file name and SHA-256",
            "its check_id column is the raw answer file name without .json",
            "The Edition 1 README does not name a join key, so treat the README as the reference.",
            "CC BY 4.0 allows commercial reuse of Namebeam's Edition 1 compilation when you follow the licence terms, including attribution.",
            "Ask us about reusing our compilation without attribution.",
            "Check the applicable rights before reusing engine-written text or material from linked sites.",
            "The Edition 1 raw answer files, in corpus/e1",
            "each carry their question in the prompt_text field.",
            "For the daily record, the method page says to read prompt_text in each dated file.",
        ):
            self.assertIn(needle, sec, needle)
        self.assertEqual(len(re.findall(r"Source: .*?Read 2026-\d\d-\d\d", self.s[a:self.s.index("<h2>Tell us what you need</h2>")], re.S)), 1)

    def test_the_only_contact_is_terry_inside_email_off_and_the_mailto_is_exact(self):
        self.assertNotIn("hello@", self.s)
        wrapped = re.findall(r"<!--email_off-->.*?<!--/email_off-->", self.s, re.S)
        self.assertEqual(self.s.count("terry@namebeam.ai"), sum(w.count("terry@namebeam.ai") for w in wrapped))
        m = re.findall(r'href="(mailto:terry@namebeam\.ai\?[^"]*)"', self.s)
        self.assertEqual(len(m), 1)
        subject = re.search(r"subject=([^&]*)&amp;body=", m[0])
        self.assertEqual(unquote(subject.group(1)), "Data team: sample and questions")
        body = unquote(m[0].split("&amp;body=", 1)[1])
        for q in ("1. What would you use the record for?", "2. Which markets or categories do you need?",
                  "3. How often do you need it (daily, or as a fixed dated release)?", "4. Optional: What budget range, if any, should we keep in mind?"):
            self.assertIn(q, body)
        self.assertEqual(len(re.findall(r'href="mailto:', self.s)), 3, "the button, the note link and the footer Contact link only")

    def test_links_resolve(self):
        hrefs = re.findall(r'(?:href|src)="([^"]+)"', self.s)
        self.assertTrue(hrefs)
        for h in hrefs:
            if h.startswith("mailto:") or h.startswith("#"):
                continue
            if h.startswith("http://"):
                self.fail("insecure link " + h)
            if h.startswith("https://"):
                continue
            self.assertTrue(h.startswith("/"), h)
            path = h.split("#")[0].split("?")[0].lstrip("/")
            cand = [path, os.path.join(path, "index.html")]
            self.assertTrue(any(os.path.isfile(os.path.join(ROOT, c)) for c in cand), "internal link does not resolve: " + h)
        for need in ("/data/", "/record/", "/edition-1/", "/method/", "/corrections/", "/verify/", "/agency/sample-pack/"):
            self.assertIn('href="%s"' % need, self.s, need)

    def test_wired_into_the_data_index_and_the_sitemap_not_the_buy_page(self):
        self.assertEqual(read("data/index.html").count('href="/data/teams/"'), 1)
        sm = read("sitemap.xml")
        self.assertEqual(sm.count("<loc>https://markets.namebeam.ai/data/teams/</loc>"), 1)
        self.assertNotIn("/data/teams", read("buy/index.html"))
        self.assertNotIn("/data/teams", read("agency/index.html"))


if __name__ == "__main__":
    unittest.main()
