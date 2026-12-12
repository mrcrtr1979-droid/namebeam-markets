"""The wall on the public record (2026-12-11, Terry's word 4:13PM CT, OVS-DECISIONS-1211 item 6; LAW.md full stop 6).

The record index, the market pages, the day pages, the home page and /data/ each carry the approved wall paragraph once. The generators
(tools/refresh_pages.py, tools/refresh_day_pages.py) keep it: a regenerated or new page carries it once, a second regeneration changes
nothing. The wall changes no data row, count or CSV.

Run:  py -I -B tools/test_record_wall.py
ASCII only.
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import record_wall  # noqa: E402
import refresh_day_pages  # noqa: E402

# The paragraph the Counter approved on https://namebeam.ai/monitor/ (the wall box), copied here on purpose so a change to
# record_wall.WALL fails this test until Terry's word is on file.
APPROVED = ("The Namebeam public record is free and the same for everyone. It never takes money and no payment changes it: no one pays for "
            "placement, removal or edits. Public record data stays available without a paywall. We never rewrite or delete it. We add "
            "corrections and preserve them. Namebeam may offer a separate paid Monitor trial to any business, including businesses named "
            "in the public record. Monitor payments will never change the public record. The record's questions, runs and corrections are "
            "the same for everyone, whether or not a business pays.")
PHRASES = ("never takes money", "no payment changes it", "We add corrections and preserve them.")


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


class RecordWall(unittest.TestCase):
    def test_module_selftest_is_green(self):
        self.assertEqual(record_wall.selftest(), 0)

    def test_the_wall_is_the_approved_paragraph_word_for_word(self):
        self.assertEqual(record_wall.WALL, APPROVED)

    def test_every_page_carries_one_current_wall(self):
        n, bad = record_wall.run_test(ROOT)
        self.assertGreater(n, 3000, "expected the home page, the record index, /data/, every market page and every day page")
        self.assertEqual(bad, [])

    def test_the_three_named_pages_print_the_tested_phrases(self):
        for rel in ("index.html", "record/index.html", "data/index.html", "record/atlanta-hvac/index.html"):
            s = read(rel)
            for ph in PHRASES:
                self.assertIn(ph, s, rel + " lacks: " + ph)
            self.assertEqual(s.count(APPROVED), 1, rel)

    def test_a_day_page_prints_the_wall_once(self):
        rel = "record/atlanta-hvac/2026-12-11/index.html"
        s = read(rel)
        self.assertEqual(s.count(APPROVED), 1)
        self.assertLess(s.find(record_wall.MARK_OPEN), s.rfind("</main>"))

    def _generate(self, market_slug, template_text, tmp):
        market_dir = Path(ROOT) / "record" / market_slug
        rows_by_date = refresh_day_pages.parse_all_csv(market_dir / "all.csv")
        dates = sorted(rows_by_date)
        date, prev = dates[-1], dates[-2]
        market, niche, question = refresh_day_pages.get_market_meta(market_dir)
        tpl = Path(tmp) / "template.html"
        tpl.write_text(template_text, encoding="utf-8", newline="\n")
        return refresh_day_pages.generate_day_page(
            tpl, date, market, niche, question, rows_by_date[date], prev, rows_by_date[prev],
            market_dir / (date + ".csv"), dates[0], date, offer_day=date)

    def test_a_generated_day_page_carries_the_wall_once_from_either_template(self):
        import tempfile
        market = "atlanta-hvac"
        with tempfile.TemporaryDirectory() as tmp:
            _, tpl_path = refresh_day_pages.find_newest_template(Path(ROOT) / "record" / market)
            with_wall = Path(tpl_path).read_text(encoding="utf-8")
            self.assertEqual(with_wall.count(record_wall.MARK_OPEN), 1)
            a = self._generate(market, with_wall, tmp)
            b = self._generate(market, record_wall.strip(with_wall), tmp)  # a template that predates the wall
            self.assertEqual(a.count(APPROVED), 1)
            self.assertEqual(b.count(APPROVED), 1)
            self.assertEqual(a, b, "the wall does not depend on whether the template had it")
            self.assertEqual(record_wall.insert_block(a), a, "a second pass changes nothing")

    def test_repair_pass_heals_a_day_page_written_without_the_wall(self):
        import tempfile
        market = "atlanta-hvac"
        with tempfile.TemporaryDirectory() as tmp:
            mdir = Path(tmp) / market
            for d in ("2026-12-10", "2026-12-11"):
                (mdir / d).mkdir(parents=True)
                page = record_wall.strip(read("record/%s/%s/index.html" % (market, d)))
                (mdir / d / "index.html").write_text(page, encoding="utf-8", newline="\n")
            self.assertEqual(refresh_day_pages.repair_links(mdir, market), 2)
            for d in ("2026-12-10", "2026-12-11"):
                s = (mdir / d / "index.html").read_text(encoding="utf-8")
                self.assertEqual(s.count(APPROVED), 1)
                self.assertIsNone(record_wall.check_page(s))
            self.assertEqual(refresh_day_pages.repair_links(mdir, market), 0, "a second pass changes nothing")

    def test_the_generators_call_the_wall(self):
        self.assertIn("record_wall.insert_block", read("tools/refresh_pages.py"))
        self.assertIn("record_wall.insert_block", read("tools/refresh_day_pages.py"))

    def test_the_wall_is_not_wired_into_data_index_by_the_daily_job(self):
        # data/index.html is static; the daily job's scope guard does not list it, so no generator may write it.
        for rel in ("tools/refresh_pages.py", "tools/refresh_day_pages.py", "tools/daily_refresh.py"):
            self.assertNotIn("data/index.html", read(rel), rel)


if __name__ == "__main__":
    unittest.main()
