"""The served-model companion CSV (2026-12-11, Terry's word 4:13PM CT, OVS-DECISIONS-1211 item 12).

One free CSV next to the record's CSVs: record/served_model_companion_2026-11.csv, one row for each public November 2026 row of OpenAI,
Anthropic and Gemini, keyed (date, question_slug, engine, run), with the served_model the raw archive holds and a status. It is additive:
no existing row or file of the record changes. The /data/ page links it once and states its numbers. It makes no claim about why any
count changed.

Run:  py -I -B tools/test_served_model_companion.py
ASCII only.
"""
import csv
import hashlib
import os
import unittest
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL = "record/served_model_companion_2026-11.csv"
COLS = ["date", "question_slug", "engine", "run", "served_model", "served_model_status"]
ENGINES = {"openai", "anthropic", "gemini"}
SHA = "aa890334fd7ef68b92fa8ed4b55de66f97a364300fb099b888650592228a04c5"


def rows():
    with open(os.path.join(ROOT, REL), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def live_keys():
    keys = set()
    rec = os.path.join(ROOT, "record")
    for slug in sorted(os.listdir(rec)):
        p = os.path.join(rec, slug, "all.csv")
        if os.path.isfile(p):
            with open(p, encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if r["date"].startswith("2026-11") and r["engine"] in ENGINES:
                        keys.add((r["date"], r["question_slug"], r["engine"], r["run"]))
    return keys


class ServedModelCompanion(unittest.TestCase):
    def test_file_is_the_reviewed_bytes_and_ascii(self):
        # The published bytes are the repository blob (LF). A Windows checkout with core.autocrlf shows CRLF, so normalize before hashing.
        b = open(os.path.join(ROOT, REL), "rb").read().replace(b"\r\n", b"\n")
        self.assertTrue(b.isascii())
        self.assertEqual(hashlib.sha256(b).hexdigest(), SHA)

    def test_header_and_row_count(self):
        with open(os.path.join(ROOT, REL), encoding="utf-8", newline="") as f:
            self.assertEqual(next(csv.reader(f)), COLS)
        self.assertEqual(len(rows()), 2351)

    def test_keys_equal_the_live_record_november_rows_exactly(self):
        got = [(r["date"], r["question_slug"], r["engine"], r["run"]) for r in rows()]
        self.assertEqual(len(got), len(set(got)), "duplicate key")
        self.assertEqual(set(got), live_keys())

    def test_status_counts_are_the_numbers_the_data_page_prints(self):
        c = Counter(r["served_model_status"] for r in rows())
        self.assertEqual(dict(c), {"READ_FROM_RAW_ARCHIVE": 2116, "BLANK_IN_ARCHIVE": 71, "NO_ARCHIVE_ROW": 164})
        for r in rows():
            if r["served_model_status"] == "READ_FROM_RAW_ARCHIVE":
                self.assertTrue(r["served_model"], r)
            else:
                self.assertEqual(r["served_model"], "", r)

    def test_data_page_links_it_once_and_prints_the_numbers(self):
        s = open(os.path.join(ROOT, "data/index.html"), encoding="utf-8").read()
        self.assertEqual(s.count('href="/record/served_model_companion_2026-11.csv"'), 1)
        link = 'href="/record/served_model_companion_2026-11.csv"'
        start = s.rindex("<p>", 0, s.index(link))
        paragraph = s[start:s.index("</p>", start)]
        for needle in (
            "all 2,351 public record rows for OpenAI, Anthropic and Gemini from 2026-11-01 through 2026-11-30",
            "keyed by date, question_slug, engine and run",
            "The served_model_status field",
            "READ_FROM_RAW_ARCHIVE identifies 2,116 rows with a model identifier, all marked OK in the public record.",
            "BLANK_IN_ARCHIVE identifies 71 rows whose archive entry has a blank model field.",
            "The public record marks 61 of those calls FAILED and 10 QUOTA_BLOCKED.",
            "NO_ARCHIVE_ROW identifies 164 rows with no matching entry in that archive.",
            "all rows for the three engines on 2026-11-24 (81 rows) and 2026-11-30 (83 rows)",
            "The served_model field is blank for both groups.",
            "Free, CC BY 4.0. SHA-256 " + SHA + ".",
        ):
            self.assertIn(needle, paragraph)

    def test_the_sentences_on_the_data_page_are_true_of_the_record(self):
        live = {}
        rec = os.path.join(ROOT, "record")
        for slug in sorted(os.listdir(rec)):
            p = os.path.join(rec, slug, "all.csv")
            if os.path.isfile(p):
                with open(p, encoding="utf-8", newline="") as f:
                    for r in csv.DictReader(f):
                        live[(r["date"], r["question_slug"], r["engine"], r["run"])] = r["status"]
        by = {"READ_FROM_RAW_ARCHIVE": Counter(), "BLANK_IN_ARCHIVE": Counter()}
        no_archive_dates = Counter()
        for r in rows():
            k = (r["date"], r["question_slug"], r["engine"], r["run"])
            if r["served_model_status"] in by:
                by[r["served_model_status"]][live[k]] += 1
            else:
                no_archive_dates[r["date"]] += 1
        self.assertEqual(dict(by["READ_FROM_RAW_ARCHIVE"]), {"OK": 2116})
        self.assertEqual(dict(by["BLANK_IN_ARCHIVE"]), {"FAILED": 61, "QUOTA_BLOCKED": 10})
        self.assertEqual(dict(no_archive_dates), {"2026-11-24": 81, "2026-11-30": 83})
        all_by_date = Counter(r["date"] for r in rows())
        self.assertEqual((all_by_date["2026-11-24"], all_by_date["2026-11-30"]), (81, 83), "every row of those two days, and no others")

    def test_no_why_claim_on_the_data_page(self):
        s = open(os.path.join(ROOT, "data/index.html"), encoding="utf-8").read()
        i = s.index("Served-model companion")
        para = s[i:s.index("</p>", i)]
        for bad in ("because the model", "caused", "explains why", "due to the model"):
            self.assertNotIn(bad, para)


if __name__ == "__main__":
    unittest.main()
