#!/usr/bin/env python3
"""test_market_bodylink_utm.py (J1201-76): the market pages carry ONE body link to the free check, tagged
utm_source=markets&utm_medium=body, directly under the dated meta block, written by scripts/rebuild_market_pages.py.
Run from the repo root:  python3 -I -B tools/test_market_bodylink_utm.py
Stdlib only. Works on a temp copy; the repo files are never touched by the test."""
import glob, os, re, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(ROOT, 'scripts', 'rebuild_market_pages.py')
TAGGED = '<p>Get your own free check: <a href="https://check.namebeam.ai/?utm_source=markets&amp;utm_medium=body">https://check.namebeam.ai</a></p>'
ANY_BODY = re.compile(r'<p>Get your own free check: <a href="https://check\.namebeam\.ai[^"]*">[^<]*</a></p>')
NAV = re.compile(r'<a href="https://check\.namebeam\.ai/\?utm_source=markets&amp;utm_medium=crosslink"[^>]*>FREE CHECK</a>')


def pages():
    return sorted(glob.glob(os.path.join(ROOT, 'market_*.html')))


def run_gen(cwd, *args):
    return subprocess.run([sys.executable, '-I', '-B', GEN] + list(args), cwd=cwd, capture_output=True, text=True)


class BodyLink(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='lb7120176_')
        for f in pages():
            shutil.copy(f, cls.tmp)
        shutil.copytree(os.path.join(ROOT, 'data'), os.path.join(cls.tmp, 'data'))
        cls.before = {os.path.basename(f): open(f, encoding='utf-8', newline='').read() for f in pages()}
        cls.r1 = run_gen(cls.tmp, '--body-link-only')
        cls.after = {n: open(os.path.join(cls.tmp, n), encoding='utf-8', newline='').read() for n in cls.before}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_flag_runs_clean(self):
        self.assertEqual(self.r1.returncode, 0, self.r1.stdout + self.r1.stderr)

    def test_every_market_page_has_exactly_one_tagged_body_link(self):
        self.assertEqual(len(self.after), 12)
        for n, t in self.after.items():
            self.assertEqual(t.count(TAGGED), 1, n)
            self.assertEqual(len(ANY_BODY.findall(t)), 1, n + ': an untagged or second body line remains')

    def test_link_sits_directly_under_the_dated_meta_block(self):
        for n, t in self.after.items():
            m = re.search(r'<div class="meta">.*?</div>\n', t, re.S)
            self.assertIsNotNone(m, n)
            self.assertTrue(t[m.end():].startswith(TAGGED + '\n<div class="disclosure">'), n)
            self.assertIn('As of ', m.group(0), n)

    def test_footer_no_longer_carries_the_untagged_line(self):
        for n, t in self.after.items():
            foot = t[t.index('<div class="footer">'):]
            self.assertNotIn('Get your own free check', foot, n)

    def test_the_only_change_is_that_one_line_moved_and_tagged(self):
        for n in self.before:
            b = self.before[n].replace('<p>Get your own free check: <a href="https://check.namebeam.ai">https://check.namebeam.ai</a></p>\n', '').replace(TAGGED + '\n', '')
            a = self.after[n].replace(TAGGED + '\n', '')
            self.assertEqual(a, b, n)

    def test_nav_crosslink_is_untouched(self):
        for n in self.before:
            self.assertEqual(NAV.findall(self.after[n]), NAV.findall(self.before[n]), n)
            self.assertEqual(len(NAV.findall(self.after[n])), 1, n)

    def test_second_run_is_byte_identical(self):
        r = run_gen(self.tmp, '--body-link-only')
        self.assertEqual(r.returncode, 0)
        for n, t in self.after.items():
            self.assertEqual(open(os.path.join(self.tmp, n), encoding='utf-8', newline='').read(), t, n)

    def test_a_full_rebuild_keeps_the_link_in_place(self):
        # The ten pages in the generator's PAGES table: a rebuild from the data file the pages were built on
        # must not drop or double the link (a rebuild that loses it would silently undo the test).
        r = run_gen(self.tmp, 'data/explorer_data_2026-11-10.json', '--built', '2026-11-11')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for n in self.after:
            t = open(os.path.join(self.tmp, n), encoding='utf-8', newline='').read()
            self.assertEqual(t.count(TAGGED), 1, n)
            self.assertEqual(len(ANY_BODY.findall(t)), 1, n)
            m = re.search(r'<div class="meta">.*?</div>\n', t, re.S)
            self.assertTrue(t[m.end():].startswith(TAGGED + '\n<div class="disclosure">'), n)

    def test_full_rebuild_from_the_old_pages_places_it_on_all_twelve(self):
        # the two pages the data file does not rebuild (Tampa, US) still get the one line on a full rebuild
        tmp = tempfile.mkdtemp(prefix='lb7120176b_')
        try:
            for n, t in self.before.items():
                open(os.path.join(tmp, n), 'w', encoding='utf-8', newline='').write(t)
            shutil.copytree(os.path.join(ROOT, 'data'), os.path.join(tmp, 'data'))
            r = run_gen(tmp, 'data/explorer_data_2026-11-10.json', '--built', '2026-11-11')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            for n in self.before:
                t = open(os.path.join(tmp, n), encoding='utf-8', newline='').read()
                self.assertEqual(t.count(TAGGED), 1, n)
                self.assertEqual(len(ANY_BODY.findall(t)), 1, n)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_no_new_claim_in_page_text(self):
        # visible text of the link is unchanged from the old footer line
        self.assertEqual(re.sub(r'<[^>]+>', '', TAGGED), 'Get your own free check: https://check.namebeam.ai')


if __name__ == '__main__':
    unittest.main(verbosity=2)
