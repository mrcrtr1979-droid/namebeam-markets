#!/usr/bin/env python3
"""Build test for tools/label_edition1_blocks.py (OVS-1214-PUSH item 2, flag 2, rework 2026-12-14).

Run from the repository root:  py -3 -I -B tools/test_edition1_labels.py   (verbosity 2 prints one line per test)

Two groups, and every claim in the report maps to a test that can fail:
  REPO tests grade the real record pages in this checkout (27 exactly labeled pages, the note's run-day count equals an independent
  recount of each page's all.csv, Codex's exact Dallas roofing strings, no label inside an nb: marker, the changes.csv link only for
  slugs read as served, the six rows_only pages untouched).
  FIXTURE tests build 27 tiny consistent markets in a temp folder, prove the tool labels them, then corrupt one thing at a time and
  require REFUSED (a negative control per check): duplicate / missing / extra engine row, wrong header, wrong By engine numbers, wrong
  Names counts, wrong changes rows (including a malformed run-day link in a later row and a changes.csv engines_compared that differs),
  an attributed row (<tr class="extra">) in each of the three tables, stray text between rows or cells, a cutoff the file does not reach
  (for all engines and for one engine only), a csv row with the wrong number of fields, a csv file that is not valid UTF-8 or has a
  field over the reader's size limit (REFUSED, never an exception), no Edition 1 footer, wrong slug, header window mismatch, repeated
  anchor, anchor inside a marker, and labeled pages with a wrong run-day count, wrong date, missing note, missing link or a leftover
  old heading. Write tests: preflight refuses all (nothing written), CRLF kept, atomic replace, rollback when a later write fails,
  second run writes nothing.
What the tool does NOT verify is listed in tools/label_edition1_blocks.py; this file does not claim more.
"""
import csv
import glob
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import label_edition1_blocks as lab  # noqa: E402

SLUG = "dallas-roofing"
ENG = (("OpenAI", "openai"), ("Anthropic", "anthropic"), ("Perplexity", "perplexity"), ("Gemini", "gemini"), ("Google search", "google_serp"))
FOOT = "Source files generated 2026-10-08"


def rd(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def wr(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# ---------------------------------------------------------------- the fixture market (hand counted, independent of the tool)
DAYS = ["2026-10-0%d" % i for i in range(1, 8)]          # 10-01 .. 10-07, the Edition 1 window of the fixture
POST = "2026-10-08"                                         # a row after the cutoff that must not be counted


def spec(key, i):
    if key == "openai":
        return "OK", 0, ""
    if key == "anthropic":
        return "OK", 1, "Alpha Roofing"
    if key == "perplexity":
        return ("FAILED", 0, "") if i == 2 else ("OK", 2, "Alpha Roofing; Beta Roofing")
    if key == "gemini":
        return ("QUOTA_BLOCKED", 0, "") if i < 2 else ("OK", 1, "Beta Roofing")
    return ("EXTRACTION_FAILED", 0, "") if i == 3 else ("OK", 0, "")


def all_csv_text(drop_last_day=False):
    lines = ["date,question_slug,market,niche,engine,run,status,names_count,businesses_named,check_id,raw_file,raw_file_sha256"]
    for i, d in enumerate(DAYS + [POST]):
        if drop_last_day and d == DAYS[-1]:
            continue
        for _, key in ENG:
            st, n, names = ("OK", 1, "Zeta Roofing") if d == POST else spec(key, i)
            names = '"%s"' % names if "," in names else names
            lines.append("%s,q,Dallas TX,roofing,%s,1,%s,%d,%s,c,r,h" % (d, key, st, n, names))
    return "\r\n".join(lines) + "\r\n"


CHANGES = [  # date, previous, engines_compared, change, name
    ("2026-10-07", "2026-10-06", "openai anthropic perplexity gemini google_serp", "entered", "Gamma Roofing"),
    ("2026-10-05", "2026-10-04", "openai anthropic perplexity gemini", "dropped", "Beta Roofing"),
    ("2026-10-04", "2026-10-03", "openai anthropic gemini", "entered", "Delta Roofing"),
    ("2026-10-04", "2026-10-03", "openai anthropic gemini", "dropped", "Eps Roofing"),
    ("2026-10-08", "2026-10-07", "openai anthropic perplexity gemini google_serp", "entered", "Zeta Roofing"),
]


def changes_csv_text():
    lines = ["date,previous_run_day,days_apart,engines_compared,change,name,engines_naming"]
    for d, p, e, c, n in CHANGES:
        lines.append("%s,%s,1,%s,%s,%s,x" % (d, p, e, c, n))
    return "\r\n".join(lines) + "\r\n"


def td(vals):
    return "".join('<td class="n">%s</td>' % v for v in vals)


BY_ROWS = {"OpenAI": [7, 0, 0, 0, 7, 7], "Anthropic": [7, 0, 0, 0, 0, 7], "Perplexity": [6, 0, 0, 1, 0, 7],
           "Gemini": [5, 0, 2, 0, 0, 7], "Google search": [6, 1, 0, 0, 6, 7]}
NAMES_TOP = [7, 7, 6, 5, 6]
NAMES_ROWS = {"Alpha Roofing": [0, 7, 6, 0, 0], "Beta Roofing": [0, 0, 6, 5, 0]}
ALL5 = "OpenAI, Anthropic, Perplexity, Gemini, Google search"


def by_row(label):
    return "<tr><td>%s</td>%s</tr>" % (label, td(BY_ROWS[label]))


def names_row(name):
    return "<tr><td>%s</td>%s</tr>" % (name, td(NAMES_ROWS[name]))


def chg_row(slug, day, prev, eng, ent, drp):
    return ('<tr><td><a href="/record/%s/%s/">%s</a></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (slug, day, day, prev, eng, ent, drp))


def page_html(slug):
    by = ("<tr><th>Engine</th><th>OK</th><th>EXTRACTION_FAILED</th><th>QUOTA_BLOCKED</th><th>FAILED</th><th>OK, 0 names</th>"
          "<th>Rows</th></tr>" + "".join(by_row(l) for l, _ in ENG))
    nm = ("<tr><th>Name as extracted</th><th>OpenAI</th><th>Anthropic</th><th>Perplexity</th><th>Gemini</th><th>Google search</th></tr>"
          "<tr><td><i>OK answers in window</i></td>%s</tr>" % td(NAMES_TOP) + "".join(names_row(n) for n in NAMES_ROWS))
    ch = ("<tr><th>Run day</th><th>Compared with</th><th>Engines compared</th><th>Entered</th><th>Dropped</th></tr>"
          + chg_row(slug, "2026-10-07", "2026-10-06", ALL5, "Gamma Roofing", "none")
          + chg_row(slug, "2026-10-06", "2026-10-05", ALL5, "none", "none")
          + chg_row(slug, "2026-10-05", "2026-10-04", "OpenAI, Anthropic, Perplexity, Gemini", "none", "Beta Roofing")
          + chg_row(slug, "2026-10-04", "2026-10-03", "OpenAI, Anthropic, Gemini", "Delta Roofing", "Eps Roofing"))
    return (
        "<!DOCTYPE html>\n<html><head><title>x</title><!--nb:rec-meta--><meta name=\"description\" content=\"d\"><!--/nb:rec-meta--></head><body>\n"
        "<!--nb:rec-agency--><p>Dated window 2026-10-01 to 2026-10-08, 8 run days, 36 OK answers of 40 rows.</p><!--/nb:rec-agency-->\n"
        "<h2>Downloads (ungated)</h2><ul><li><!--nb:rec-downloads--><a href=\"/record/%s/all.csv\">all.csv</a><!--/nb:rec-downloads--></li></ul>\n" % slug
        + "<h2>By engine</h2><div class=\"pv-scroll\"><p class=\"pv-note\">Counted from the extracted business lists.</p><table class=\"pv-t\">%s</table></div>\n" % by
        + "<h2>Names by engine, whole window</h2><p class=\"pv-note\">Each cell counts OK answers.</p><div class=\"pv-scroll\"><table class=\"pv-t\">%s</table></div>\n" % nm
        + "<h2>Who entered and who dropped</h2><p class=\"pv-note\">Each run day is compared with the previous run day. The full list is in changes.csv.</p>"
          "<div class=\"pv-scroll\"><table class=\"pv-t\">%s</table></div>\n" % ch
        + "<h2>Every run day</h2><p class=\"pv-note\">Newest at the top.</p>\n"
        "<p class=\"pv-note\">Compiled by T. %s. Page built 2026-10-08.</p>\n</body></html>\n" % FOOT)


def sub(text, old, new):
    assert old in text, "fixture mutation target not found: %r" % old[:80]
    return text.replace(old, new, 1)


class Market:
    """A temp checkout holding the 27 expected pages as the fixture."""

    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        for slug in lab.EXPECTED_SLUGS:
            d = os.path.join(self.root, "record", slug)
            os.makedirs(d)
            wr(os.path.join(d, "index.html"), page_html(slug))
            wr(os.path.join(d, "all.csv"), all_csv_text())
            wr(os.path.join(d, "changes.csv"), changes_csv_text())

    def page(self, slug=SLUG):
        return os.path.join(self.root, "record", slug, "index.html")

    def csv(self, slug=SLUG, name="all.csv"):
        return os.path.join(self.root, "record", slug, name)

    def state(self, slug=SLUG):
        return lab.analyse(self.root, slug, rd(self.page(slug)))

    def close(self):
        self.tmp.cleanup()


# ---------------------------------------------------------------- repo tests

class RepoPages(unittest.TestCase):
    def test_selftest(self):
        self.assertEqual(lab.selftest(), 0)

    def test_every_page_is_exactly_the_expected_labeled_page(self):
        results, problems = lab.scan(ROOT)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(r[0] for r in results), sorted(lab.EXPECTED_SLUGS))
        self.assertEqual([(r[0], r[1], r[2]) for r in results if r[1] != "LABELED"], [])
        self.assertEqual(len(results), 27)

    def test_note_run_day_count_and_dates_equal_an_independent_recount(self):
        for slug in lab.EXPECTED_SLUGS:
            html = rd(os.path.join(ROOT, "record", slug, "index.html"))
            m = re.search(r'<p class="pv-note" id="edition1-window">The engine and names tables cover (\d+) Edition 1 run days '
                          r'from (\w+ \d+) to (\w+ \d+), 2026\. ', html)
            self.assertIsNotNone(m, slug)
            dates = set()
            with open(os.path.join(ROOT, "record", slug, "all.csv"), encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    if row["date"] <= "2026-10-07":
                        dates.add(row["date"])
            self.assertEqual(int(m.group(1)), len(dates), slug)
            self.assertEqual(m.group(2), lab.pretty(min(dates)), slug)
            self.assertEqual(m.group(3), "October 7", slug)
            self.assertEqual(html.count(m.group(0)), 1, slug)

    def test_dallas_roofing_copy_is_codexs_exact_text(self):
        html = rd(os.path.join(ROOT, "record", "dallas-roofing", "index.html"))
        for s in ("<h2>By engine, Edition 1, August 9 to October 7, 2026</h2>",
                  '<p class="pv-note" id="edition1-window">The engine and names tables cover 59 Edition 1 run days from August 9 to '
                  'October 7, 2026. The changes table shows recent comparisons from that edition. The page summary covers the current '
                  'reporting window.</p>',
                  "<h2>Names by engine, Edition 1, August 9 to October 7, 2026</h2>",
                  "<td><i>OK answers, August 9 to October 7, 2026</i></td>",
                  "<h2>Who entered and who dropped, recent Edition 1 comparisons through October 7, 2026</h2>",
                  'Download <a href="/record/dallas-roofing/changes.csv">changes.csv</a>.'):
            self.assertEqual(html.count(s), 1, s)
        for old in lab.OLD_ANCHORS:
            self.assertNotIn(old, html)

    def test_no_new_copy_has_a_dash_or_non_ascii_and_no_label_sits_inside_a_marker(self):
        for slug in lab.EXPECTED_SLUGS:
            html = rd(os.path.join(ROOT, "record", slug, "index.html"))
            spans = lab.marker_spans(html)
            f = lab.facts_for(ROOT, slug)
            for anchor, text in lab.new_strings(slug, f["first"], f["run_days"], True).items():
                self.assertTrue(text.isascii(), slug)
                self.assertNotIn("-", re.sub(r"<[^>]*>", "", text), slug)
                at = html.index(text)
                self.assertFalse(any(a <= at < b for a, b in spans), slug + " label inside a marker")

    def test_changes_link_present_only_for_slugs_read_as_served_and_the_file_exists(self):
        for slug in lab.EXPECTED_SLUGS:
            html = rd(os.path.join(ROOT, "record", slug, "index.html"))
            link = 'Download <a href="/record/%s/changes.csv">changes.csv</a>.' % slug
            self.assertEqual(link in html, slug in lab.CHANGES_CSV_SERVED, slug)
            if slug in lab.CHANGES_CSV_SERVED:
                self.assertTrue(os.path.isfile(os.path.join(ROOT, "record", slug, "changes.csv")), slug)

    def test_the_six_rows_only_pages_carry_no_edition_1_label_or_old_table(self):
        for slug in ("atlanta-dentists", "atlanta-orthodontists", "dallas-dentists", "dallas-orthodontists", "phoenix-dentists", "phoenix-orthodontists"):
            html = rd(os.path.join(ROOT, "record", slug, "index.html"))
            self.assertNotIn(lab.NOTE_ID, html, slug)
            for a in lab.OLD_ANCHORS:
                self.assertNotIn(a, html, slug)


# ---------------------------------------------------------------- fixture tests

class FixtureBase(unittest.TestCase):
    def setUp(self):
        self.m = Market()
        self.addCleanup(self.m.close)

    def refuse(self, why, mutate_page=None, mutate_all=None, mutate_changes=None, slug=SLUG, html=None):
        p = self.m.page(slug)
        text = html if html is not None else rd(p)
        if mutate_page:
            text = mutate_page(text)
        if mutate_all:
            wr(self.m.csv(slug), mutate_all(rd(self.m.csv(slug))))
        if mutate_changes:
            wr(self.m.csv(slug, "changes.csv"), mutate_changes(rd(self.m.csv(slug, "changes.csv"))))
        state, new, detail, _ = lab.analyse(self.m.root, slug, text)
        self.assertEqual(state, "REFUSED", "expected REFUSED (%s), got %s %s" % (why, state, detail))
        self.assertIsNone(new)
        self.assertIn(why, detail)
        return detail


class FixturePositive(FixtureBase):
    def test_unlabeled_page_needs_labeling_and_the_labeled_result_is_recognised(self):
        state, new, detail, ev = self.m.state()
        self.assertEqual(state, "NEEDS")
        self.assertEqual(detail, "October 1 to October 7, 2026, 7 run days")
        self.assertEqual((ev["names_rows"], ev["changes_rows"], ev["run_days"], ev["first"]), (2, 4, 7, "2026-10-01"))
        state2, new2, _, _ = lab.analyse(self.m.root, SLUG, new)
        self.assertEqual(state2, "LABELED")
        self.assertEqual(new2, new)
        self.assertEqual(lab.unlabel(new, SLUG, "2026-10-01", 7, True), rd(self.m.page()))

    def test_slug_not_read_as_served_keeps_the_original_changes_sentence(self):
        real = lab.CHANGES_CSV_SERVED
        lab.CHANGES_CSV_SERVED = tuple(s for s in real if s != SLUG)
        try:
            state, new, detail, _ = self.m.state()
        finally:
            lab.CHANGES_CSV_SERVED = real
        self.assertEqual(state, "NEEDS")
        self.assertIn(lab.TAIL_OLD, new)
        self.assertNotIn("Download <a", new)

    def test_a_download_link_on_a_page_not_read_as_served_is_refused(self):
        with_link = self.m.state()[1]
        real = lab.CHANGES_CSV_SERVED
        lab.CHANGES_CSV_SERVED = tuple(s for s in real if s != SLUG)
        try:
            state, _, detail, _ = lab.analyse(self.m.root, SLUG, with_link)
        finally:
            lab.CHANGES_CSV_SERVED = real
        self.assertEqual(state, "REFUSED")
        self.assertIn("0 times, expected exactly once", detail)

    def test_rows_after_the_cutoff_are_not_counted(self):
        # the fixture holds 8 rows per engine in all.csv; the page counts 7. A tool that counted all rows would refuse the fixture.
        self.assertEqual(self.m.state()[0], "NEEDS")
        self.assertEqual(rd(self.m.csv()).count("\n"), 1 + 5 * 8)


class FixtureRefusals(FixtureBase):
    def test_duplicate_engine_row_refused(self):
        self.refuse("By engine rows are", mutate_page=lambda t: sub(t, by_row("Google search"), by_row("OpenAI")))

    def test_missing_engine_row_refused(self):
        self.refuse("By engine rows are", mutate_page=lambda t: sub(t, by_row("Gemini"), ""))

    def test_extra_engine_row_refused(self):
        self.refuse("By engine rows are", mutate_page=lambda t: sub(t, by_row("Google search"), by_row("Google search") + by_row("Google search")))

    def test_engine_rows_in_another_order_refused(self):
        a, b = by_row("OpenAI"), by_row("Anthropic")
        self.refuse("By engine rows are", mutate_page=lambda t: sub(t, a + b, b + a))

    def test_an_attributed_sixth_engine_row_refused(self):
        # <tr class="extra"> is displayed by a browser; a parser that only matches a bare <tr> would skip it and certify a table with six rows
        extra = '<tr class="extra"><td>Bing</td>' + td([7, 0, 0, 0, 0, 7]) + "</tr>"
        self.refuse("By engine: unexpected table markup outside a row", mutate_page=lambda t: sub(t, by_row("Google search"), by_row("Google search") + extra))

    def test_an_attributed_duplicate_name_row_refused(self):
        extra = '<tr class="extra"><td>Alpha Roofing</td>' + td([0, 7, 6, 0, 0]) + "</tr>"
        self.refuse("Names by engine: unexpected table markup outside a row", mutate_page=lambda t: sub(t, names_row("Beta Roofing"), names_row("Beta Roofing") + extra))

    def test_an_attributed_false_comparison_row_refused(self):
        last = chg_row(SLUG, "2026-10-04", "2026-10-03", "OpenAI, Anthropic, Gemini", "Delta Roofing", "Eps Roofing")
        extra = chg_row(SLUG, "2026-10-03", "2026-10-01", ALL5, "Nobody Roofing", "none").replace("<tr>", '<tr class="extra">', 1)
        self.assertIn('class="extra"', extra)
        self.refuse("Who entered and who dropped: unexpected table markup outside a row", mutate_page=lambda t: sub(t, last, last + extra))

    def test_text_between_rows_refused(self):
        self.refuse("By engine: unexpected table markup outside a row", mutate_page=lambda t: sub(t, by_row("Gemini"), "stray text" + by_row("Gemini")))

    def test_markup_between_cells_refused(self):
        self.refuse("By engine: unexpected markup outside a cell", mutate_page=lambda t: sub(t, by_row("OpenAI"), by_row("OpenAI").replace("</td><td", "</td><span>x</span><td", 1)))

    def test_swapped_headers_refused_the_header_row_must_match_exactly(self):
        self.refuse("By engine: header is", mutate_page=lambda t: sub(t, "<th>OK</th><th>EXTRACTION_FAILED</th>", "<th>EXTRACTION_FAILED</th><th>OK</th>"))

    def test_wrong_ok_count_refused(self):
        self.refuse("By engine Perplexity", mutate_page=lambda t: sub(t, by_row("Perplexity"), by_row("Perplexity").replace('>6<', '>5<', 1)))

    def test_wrong_rows_count_refused(self):
        last = '<td class="n">7</td></tr>'
        row = by_row("OpenAI")
        self.assertTrue(row.endswith(last))
        self.refuse("By engine OpenAI", mutate_page=lambda t: sub(t, row, row[:-len(last)] + '<td class="n">8</td></tr>'))

    def test_wrong_ok_zero_names_refused(self):
        self.refuse("By engine Google search", mutate_page=lambda t: sub(t, by_row("Google search"), "<tr><td>Google search</td>" + td([6, 1, 0, 0, 5, 7]) + "</tr>"))

    def test_names_ok_row_differing_from_by_engine_refused(self):
        self.refuse("Names OK answers row", mutate_page=lambda t: sub(t, td(NAMES_TOP), td([7, 7, 6, 5, 7])))

    def test_wrong_name_count_refused(self):
        self.refuse("Names by engine 'Beta Roofing'", mutate_page=lambda t: sub(t, names_row("Beta Roofing"), "<tr><td>Beta Roofing</td>" + td([0, 0, 6, 4, 0]) + "</tr>"))

    def test_repeated_name_row_refused(self):
        self.refuse("repeated name", mutate_page=lambda t: sub(t, names_row("Beta Roofing"), names_row("Alpha Roofing")))

    def test_names_header_in_another_order_refused(self):
        self.refuse("Names by engine: header is", mutate_page=lambda t: sub(t, "<th>OpenAI</th><th>Anthropic</th><th>Perplexity</th><th>Gemini</th><th>Google search</th></tr><tr><td><i>OK",
                                                                           "<th>Anthropic</th><th>OpenAI</th><th>Perplexity</th><th>Gemini</th><th>Google search</th></tr><tr><td><i>OK"))

    def test_changes_entered_wrong_refused(self):
        self.refuse("entered", mutate_page=lambda t: sub(t, "<td>Gamma Roofing</td>", "<td>Gamma Roofing; Extra Roofing</td>"))

    def test_changes_dropped_wrong_refused(self):
        self.refuse("dropped", mutate_page=lambda t: sub(t, "<td>Beta Roofing</td></tr>", "<td>none</td></tr>"))

    def test_changes_compared_with_wrong_refused(self):
        self.refuse("Compared with", mutate_page=lambda t: sub(t, "<td>2026-10-06</td><td>%s</td>" % ALL5, "<td>2026-10-05</td><td>%s</td>" % ALL5))

    def test_changes_engines_compared_wrong_refused(self):
        self.refuse("Engines compared", mutate_page=lambda t: sub(t, "<td>OpenAI, Anthropic, Perplexity, Gemini</td>", "<td>OpenAI, Anthropic, Perplexity</td>"))

    def test_changes_newest_day_not_the_cutoff_refused(self):
        self.refuse("newest displayed comparison", mutate_page=lambda t: sub(t, chg_row(SLUG, "2026-10-07", "2026-10-06", ALL5, "Gamma Roofing", "none"), ""))

    def test_changes_rows_not_consecutive_refused(self):
        self.refuse("not consecutive", mutate_page=lambda t: sub(t, chg_row(SLUG, "2026-10-06", "2026-10-05", ALL5, "none", "none"), ""))

    def test_changes_link_to_another_days_page_refused(self):
        self.refuse("run-day cell", mutate_page=lambda t: sub(t, 'href="/record/%s/2026-10-05/"' % SLUG, 'href="/record/%s/2026-10-04/"' % SLUG))

    def test_changes_malformed_link_in_a_later_row_refused(self):
        # the second displayed row has a link whose text is not a date; this used to raise AttributeError while row 1 was compared with it
        self.refuse("changes row 2: run-day cell", mutate_page=lambda t: sub(t, '<a href="/record/%s/2026-10-06/">2026-10-06</a>' % SLUG, '<a href="/record/%s/2026-10-06/">yesterday</a>' % SLUG))

    def test_a_short_row_in_all_csv_is_refused_not_an_error(self):
        # a row cut after names_count used to leave businesses_named as None and raise AttributeError
        self.refuse("wrong number of fields", mutate_all=lambda t: sub(t, "2026-10-03,q,Dallas TX,roofing,anthropic,1,OK,1,Alpha Roofing,c,r,h", "2026-10-03,q,Dallas TX,roofing,anthropic,1,OK,1"))

    def test_all_csv_that_is_not_valid_utf8_is_refused_not_an_error(self):
        # invalid bytes used to raise UnicodeDecodeError (a ValueError) out of read_csv
        with open(self.m.csv(), "ab") as f:
            f.write(b"2026-10-03,q,Dallas TX,roofing,anthropic,1,OK,1,\xff\xfe,c,r,h\r\n")
        state, new, detail, _ = lab.analyse(self.m.root, SLUG, rd(self.m.page()))
        self.assertEqual(state, "REFUSED", detail)
        self.assertIsNone(new)
        self.assertIn("is not readable as a utf-8 csv file", detail)

    def test_changes_csv_that_is_not_valid_utf8_is_refused_not_an_error(self):
        with open(self.m.csv(name="changes.csv"), "ab") as f:
            f.write(b"2026-10-06,2026-10-05,1,openai,entered,\xc3\x28,x\r\n")
        state, new, detail, _ = lab.analyse(self.m.root, SLUG, rd(self.m.page()))
        self.assertEqual(state, "REFUSED", detail)
        self.assertIn("is not readable as a utf-8 csv file", detail)

    def test_a_csv_field_over_the_readers_size_limit_is_refused_not_an_error(self):
        # csv.Error ("field larger than field limit") used to escape read_csv
        big = "x" * (csv.field_size_limit() + 10)
        self.refuse("is not readable as a utf-8 csv file", mutate_all=lambda t: sub(t, "Alpha Roofing,c,r,h", big + ",c,r,h"))

    def test_an_extra_field_in_changes_csv_is_refused(self):
        self.refuse("wrong number of fields", mutate_changes=lambda t: t.replace("Gamma Roofing,x", "Gamma Roofing,x,extra"))

    def test_changes_csv_engines_compared_disagreeing_refused(self):
        self.refuse("engines_compared", mutate_changes=lambda t: t.replace("2026-10-07,2026-10-06,1,openai anthropic perplexity gemini google_serp,entered",
                                                                         "2026-10-07,2026-10-06,1,openai anthropic,entered"))

    def test_changes_csv_disagreeing_with_the_page_refused(self):
        self.refuse("entered", mutate_changes=lambda t: t.replace("Gamma Roofing", "Other Roofing"))

    def test_changes_csv_previous_day_disagreeing_refused(self):
        self.refuse("previous_run_day", mutate_changes=lambda t: t.replace("2026-10-07,2026-10-06,1", "2026-10-07,2026-10-05,1"))

    def test_cutoff_not_reached_refused(self):
        # all.csv whose last eligible row is 2026-10-06: the page would get an end date the file does not reach
        def drop_day(t):
            return "".join(l for l in t.splitlines(True) if not l.startswith("2026-10-07,"))
        self.refuse("cutoff not reached", mutate_all=drop_day)

    def test_a_single_engine_missing_the_cutoff_refused(self):
        # only Gemini lacks its 2026-10-07 row; the other four engines reach the cutoff, so a check on the first engine or on the file as a whole passes
        def drop_one(t):
            return "".join(l for l in t.splitlines(True) if not (l.startswith("2026-10-07,") and ",gemini," in l))
        detail = self.refuse("cutoff not reached", mutate_all=drop_one)
        self.assertIn("engine gemini", detail)

    def test_missing_edition_1_footer_refused(self):
        self.refuse("not shown to be Edition 1", mutate_page=lambda t: t.replace(FOOT, "Source files generated 2026-11-01"))

    def test_slug_outside_the_expected_27_refused(self):
        state, new, detail, _ = lab.analyse(self.m.root, "dallas-dentists", rd(self.m.page()))
        self.assertEqual(state, "REFUSED")
        self.assertIn("not one of the 27", detail)

    def test_header_window_starting_on_another_date_refused(self):
        self.refuse("page header window starts", mutate_page=lambda t: t.replace("Dated window 2026-10-01", "Dated window 2026-09-30"))

    def test_unknown_status_in_all_csv_refused(self):
        self.refuse("unknown status", mutate_all=lambda t: t.replace(",OK,1,Alpha Roofing", ",MAYBE,1,Alpha Roofing", 1))

    def test_missing_engine_in_all_csv_refused(self):
        self.refuse("engine set through", mutate_all=lambda t: "".join(l for l in t.splitlines(True) if ",gemini," not in l))

    def test_repeated_anchor_refused(self):
        self.refuse("2 times, expected exactly once", mutate_page=lambda t: t + "<h2>Names by engine, whole window</h2>")

    def test_label_inside_an_nb_marker_refused(self):
        state_detail = self.refuse("sits inside an nb: marker", mutate_page=lambda t: sub(t, "<h2>Who entered and who dropped</h2>", "<!--nb:x--><h2>Who entered and who dropped</h2><!--/nb:x-->"))
        self.assertIn("sits inside", state_detail)


class FixtureLabeledPages(FixtureBase):
    """A page that looks labeled is only LABELED if every heading, the date, the run-day count and the note are exactly right."""

    def labeled(self):
        return self.m.state()[1]

    def refuse_labeled(self, why, mutate):
        new = self.labeled()
        text = mutate(new)
        self.assertNotEqual(text, new)
        state, n, detail, _ = lab.analyse(self.m.root, SLUG, text)
        self.assertEqual(state, "REFUSED", detail)
        self.assertIn(why, detail)

    def test_wrong_run_day_count_in_the_note_refused(self):
        self.refuse_labeled("expected labeled string", lambda t: t.replace("cover 7 Edition 1 run days", "cover 8 Edition 1 run days"))

    def test_wrong_first_date_in_the_heading_refused(self):
        self.refuse_labeled("expected labeled string", lambda t: t.replace("<h2>By engine, Edition 1, October 1 to", "<h2>By engine, Edition 1, September 30 to"))

    def test_wrong_end_date_in_the_top_row_refused(self):
        self.refuse_labeled("expected labeled string", lambda t: t.replace("OK answers, October 1 to October 7, 2026", "OK answers, October 1 to October 8, 2026"))

    def test_missing_note_refused(self):
        self.refuse_labeled("expected labeled string", lambda t: re.sub(r'<p class="pv-note" id="edition1-window">.*?</p>', "", t, flags=re.S))

    def test_missing_changes_link_refused(self):
        self.refuse_labeled("expected labeled string", lambda t: t.replace('Download <a href="/record/%s/changes.csv">changes.csv</a>.' % SLUG, "Download changes.csv."))

    def test_leftover_old_heading_refused(self):
        self.refuse_labeled("2 times, expected exactly once", lambda t: t + "<h2>Names by engine, whole window</h2>")

    def test_one_old_heading_left_with_the_rest_labeled_refused(self):
        self.refuse_labeled("expected labeled string", lambda t: t.replace("<h2>Names by engine, Edition 1, October 1 to October 7, 2026</h2>", "<h2>Names by engine, whole window</h2>"))

    def test_note_repeated_refused(self):
        new = self.labeled()
        note = re.search(r'<p class="pv-note" id="edition1-window">.*?</p>', new, flags=re.S).group(0)
        state, _, detail, _ = lab.analyse(self.m.root, SLUG, new + note)
        self.assertEqual(state, "REFUSED")

    def test_labeled_page_whose_table_was_altered_afterwards_refused(self):
        self.refuse_labeled("Names by engine", lambda t: t.replace(names_row("Beta Roofing"), "<tr><td>Beta Roofing</td>" + td([0, 0, 6, 4, 0]) + "</tr>"))


class FixtureSetAndWrite(FixtureBase):
    def test_scan_refuses_a_missing_expected_page(self):
        os.remove(self.m.page("tyler-tanning-salons"))
        results, problems = lab.scan(self.m.root)
        self.assertTrue(any("missing ['tyler-tanning-salons']" in p for p in problems))

    def test_scan_refuses_an_extra_page_carrying_edition_1_tables(self):
        d = os.path.join(self.m.root, "record", "houston-dentists")
        os.makedirs(d)
        wr(os.path.join(d, "index.html"), page_html("houston-dentists"))
        results, problems = lab.scan(self.m.root)
        self.assertTrue(any("extra ['houston-dentists']" in p for p in problems))

    def test_write_labels_all_27_and_a_second_write_writes_nothing(self):
        n, bad = lab.write(self.m.root)
        self.assertEqual((n, bad), (27, []))
        results, problems = lab.scan(self.m.root)
        self.assertEqual([r[1] for r in results], ["LABELED"] * 27)
        self.assertEqual(lab.write(self.m.root), (0, []))

    def test_preflight_refusal_writes_nothing_even_for_good_pages(self):
        bad_page = self.m.page("miami-roofing")
        wr(bad_page, sub(rd(bad_page), by_row("Gemini"), "<tr><td>Gemini</td>" + td([5, 0, 2, 0, 0, 8]) + "</tr>"))
        before = {s: rd(self.m.page(s)) for s in lab.EXPECTED_SLUGS}
        n, bad = lab.write(self.m.root)
        self.assertEqual(n, 0)
        self.assertTrue(any(b.startswith("miami-roofing:") for b in bad))
        self.assertEqual({s: rd(self.m.page(s)) for s in lab.EXPECTED_SLUGS}, before)

    def test_crlf_line_endings_are_kept(self):
        for slug in lab.EXPECTED_SLUGS:
            wr(self.m.page(slug), rd(self.m.page(slug)).replace("\n", "\r\n"))
        original = rd(self.m.page())
        self.assertNotIn("\n", original.replace("\r\n", ""))
        n, bad = lab.write(self.m.root)
        self.assertEqual((n, bad), (27, []))
        new = rd(self.m.page())
        self.assertNotIn("\n", new.replace("\r\n", ""))
        self.assertEqual(new.count("\r\n"), original.count("\r\n"))
        self.assertEqual(lab.unlabel(new, SLUG, "2026-10-01", 7, True), original)

    def test_a_failure_part_way_restores_the_pages_already_written_and_leaves_no_temp_file(self):
        before = {s: rd(self.m.page(s)) for s in lab.EXPECTED_SLUGS}
        real = lab.atomic_write
        calls = {"n": 0}

        def flaky(path, text):
            calls["n"] += 1
            if calls["n"] == 5:
                raise OSError("disk full")
            return real(path, text)

        lab.atomic_write = flaky
        try:
            n, bad = lab.write(self.m.root)
        finally:
            lab.atomic_write = real
        self.assertEqual(n, 0)
        self.assertTrue(any("disk full" in b for b in bad))
        self.assertEqual({s: rd(self.m.page(s)) for s in lab.EXPECTED_SLUGS}, before)
        self.assertEqual(glob.glob(os.path.join(self.m.root, "record", "*", ".edition1-*.tmp")), [])

    def test_atomic_write_removes_its_temp_file_when_the_replace_fails(self):
        target = self.m.page()
        before = rd(target)
        real = os.replace

        def boom(a, b):
            raise OSError("replace refused")

        os.replace = boom
        try:
            with self.assertRaises(OSError):
                lab.atomic_write(target, "x")
        finally:
            os.replace = real
        self.assertEqual(rd(target), before)
        self.assertEqual(glob.glob(os.path.join(os.path.dirname(target), ".edition1-*.tmp")), [])

    def test_atomic_write_replaces_in_one_step_and_keeps_the_text_exact(self):
        target = self.m.page()
        lab.atomic_write(target, "a\r\nb\n")
        with open(target, "rb") as f:
            self.assertEqual(f.read(), b"a\r\nb\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
