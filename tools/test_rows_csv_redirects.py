#!/usr/bin/env python3
"""Build and routing-precedence test for the six all.csv to rows.csv redirects (PR 144 / OVS-1214-PUSH item 2).

Run from the repository root:  py -3 -I -B tools/test_rows_csv_redirects.py -v
"""
import csv
import http.server
import io
import os
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROWS_ONLY = (
    "atlanta-dentists",
    "atlanta-orthodontists",
    "dallas-dentists",
    "dallas-orthodontists",
    "phoenix-dentists",
    "phoenix-orthodontists",
)
SLUG_META = {
    "atlanta-dentists": ("Atlanta GA", "dentists"),
    "atlanta-orthodontists": ("Atlanta GA", "orthodontists"),
    "dallas-dentists": ("Dallas TX", "dentists"),
    "dallas-orthodontists": ("Dallas TX", "orthodontists"),
    "phoenix-dentists": ("Phoenix AZ", "dentists"),
    "phoenix-orthodontists": ("Phoenix AZ", "orthodontists"),
}
UNAFFECTED_META = {
    "dallas-roofing": ("Dallas TX", "roofing"),
    "phoenix-hvac": ("Phoenix AZ", "hvac"),
    "pleasanton-dentists": ("Pleasanton CA", "dentists"),
}
REFERENCE_ALL_CSV = "dallas-roofing"
EXPECTED_HEADER = [
    "date", "question_slug", "market", "niche", "engine", "run",
    "status", "names_count", "businesses_named", "check_id", "raw_file", "raw_file_sha256",
]


def folders(root=ROOT):
    rec = os.path.join(root, "record")
    out = {}
    for d in sorted(os.listdir(rec)):
        p = os.path.join(rec, d)
        if os.path.isdir(p):
            out[d] = set(os.listdir(p))
    return out


def parse_redirects(text):
    rules = []
    bad_lines = []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        parts = s.split()
        if len(parts) != 3:
            bad_lines.append((n, len(parts)))
            continue
        rules.append((n, parts[0], parts[1], parts[2]))
    return rules, bad_lines


def check_redirects(text, fold, expected=ROWS_ONLY):
    """List of problems (empty list = fine). text is the _redirects file; fold is {slug: set(file names)}."""
    problems = []
    rules, bad_lines = parse_redirects(text)
    for n, cnt in bad_lines:
        problems.append("line %d: expected 'source destination status', got %d fields" % (n, cnt))
    for n, src, dst, _code in rules:
        if any(ch in src + dst for ch in "*:?"):
            problems.append("line %d: wildcard or placeholder rule could shadow the six sources" % n)
    sources = [r[1] for r in rules]
    for src in set(sources):
        if sources.count(src) > 1:
            problems.append("duplicate source %s" % src)
    dests = {r[2] for r in rules}
    for n, src, dst, _code in rules:
        if src in dests:
            problems.append("line %d: source %s is also a destination (chain)" % (n, src))
        if src == dst:
            problems.append("line %d: source equals destination" % n)
    want = {"/record/%s/all.csv" % s: ("/record/%s/rows.csv" % s, "301") for s in expected}
    got = {}
    for _n, src, dst, code in rules:
        if src not in got:
            got[src] = (dst, code)  # first-match-wins like Cloudflare Pages
    for src, val in want.items():
        if got.get(src) != val:
            problems.append("missing or wrong rule for %s: want %s, got %s" % (src, val, got.get(src)))
    for src in got:
        if src.startswith("/record/") and src.endswith("/all.csv") and src not in want:
            problems.append("redirects an all.csv that is not one of the six: %s" % src)
    for slug in expected:
        files = fold.get(slug)
        if files is None:
            problems.append("%s: record folder is not in the checkout" % slug)
            continue
        if "rows.csv" not in files:
            problems.append("%s: redirect target rows.csv is not in the checkout" % slug)
        if "all.csv" in files:
            problems.append("%s: a real all.csv exists, so it must not be redirected" % slug)
    for slug, files in fold.items():
        if "all.csv" in files and "rows.csv" in files:
            problems.append("%s holds both all.csv and rows.csv" % slug)
        if slug not in expected and "rows.csv" in files and "all.csv" not in files:
            problems.append("%s is rows_only but has no redirect rule in the expected six" % slug)
    return problems


def header(path):
    with open(path, encoding="utf-8", newline="") as f:
        return next(csv.reader(f))


class _NoFollow(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _make_csv(market, niche):
    return (
        ",".join(EXPECTED_HEADER)
        + "\r\n2026-10-08,q,%s,%s,openai,1,OK,1,Sample Clinic,c1,r1,h1\r\n" % (market, niche)
    )


def simulate_cf_pages_routing(redirects_text, files_map, checks_fn):
    """Local HTTP simulator for Cloudflare Pages _redirects (exact first-match-wins + query preservation + static file map)."""
    rules, _ = parse_redirects(redirects_text)
    rule_list = [(src, dst, int(code)) for _n, src, dst, code in rules]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _handle(self, head_only):
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            query = parsed.query
            # Cloudflare Pages checks exact static file vs _redirects; here we match rules first for missing assets
            # and also fail if an earlier rule shadows!
            for src, dst, code in rule_list:
                if src == path or (src.endswith("/*") and path.startswith(src[:-1])):
                    loc = dst + (("?" + query) if query else "")
                    self.send_response(code)
                    self.send_header("Location", loc)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
            entry = files_map.get(path)
            if entry is None:
                body = b"<!doctype html><title>404</title>"
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head_only:
                    self.wfile.write(body)
                return
            st, ct, body = entry
            self.send_response(st)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def do_GET(self):
            self._handle(False)

        def do_HEAD(self):
            self._handle(True)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        return checks_fn(base)
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=5)


def http_req(url, method="GET"):
    req = urllib.request.Request(url, method=method)
    opener = urllib.request.build_opener(_NoFollow)
    try:
        with opener.open(req, timeout=10) as r:
            return r.status, {k.title(): v for k, v in r.headers.items()}, (r.read() if method == "GET" else b"")
    except urllib.error.HTTPError as e:
        try:
            return e.code, {k.title(): v for k, v in e.headers.items()}, b""
        finally:
            e.close()


def verify_six_routes_over_http(base, slug_meta=SLUG_META):
    problems = []
    for slug, (want_market, want_niche) in slug_meta.items():
        q = "cb=12345&src=pr144"
        src_url = "%s/record/%s/all.csv?%s" % (base, slug, q)
        for m in ("HEAD", "GET"):
            st, h, _ = http_req(src_url, m)
            loc = h.get("Location", "")
            want_loc = "/record/%s/rows.csv?%s" % (slug, q)
            if st != 301 or loc != want_loc:
                problems.append("%s %s: expected 301 %s, got %s %r" % (slug, m, want_loc, st, loc))
        # Follow once (no further redirect)
        dst_url = "%s/record/%s/rows.csv?%s" % (base, slug, q)
        st2, h2, body2 = http_req(dst_url, "GET")
        ct = h2.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if st2 != 200 or ct != "text/csv":
            problems.append("%s target: expected 200 text/csv, got %s %r" % (slug, st2, ct))
            continue
        rows = list(csv.reader(io.StringIO(body2.decode("utf-8-sig"), newline=""), strict=True))
        if len(rows) < 2:
            problems.append("%s target: empty CSV (%d rows)" % (slug, len(rows)))
            continue
        if rows[0] != EXPECTED_HEADER:
            problems.append("%s target: wrong header %r" % (slug, rows[0]))
            continue
        m_idx, n_idx = rows[0].index("market"), rows[0].index("niche")
        if rows[1][m_idx] != want_market or rows[1][n_idx] != want_niche:
            problems.append("%s target: wrong market/niche (%r, %r)" % (slug, rows[1][m_idx], rows[1][n_idx]))
    return problems


GOOD = "/compare /agency/ 301\n/compare/ /agency/ 301\n" + "".join(
    "/record/%s/all.csv /record/%s/rows.csv 301\n" % (s, s) for s in ROWS_ONLY
)
GOOD_FOLD = dict(
    {s: {"rows.csv", "summary.json", "index.html"} for s in ROWS_ONLY},
    **{"dallas-roofing": {"all.csv", "changes.csv", "index.html"}},
)


def good_files_map():
    m = {}
    for s, (mkt, nch) in SLUG_META.items():
        m["/record/%s/rows.csv" % s] = (200, "text/csv; charset=utf-8", _make_csv(mkt, nch).encode("utf-8"))
    for s, (mkt, nch) in UNAFFECTED_META.items():
        m["/record/%s/all.csv" % s] = (200, "text/csv; charset=utf-8", _make_csv(mkt, nch).encode("utf-8"))
    return m


def mutated_fold(slug, add=(), drop=()):
    fold = {k: set(v) for k, v in GOOD_FOLD.items()}
    fold[slug] = (fold[slug] | set(add)) - set(drop)
    return fold


class RowsCsvRedirects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.path.isfile(os.path.join(ROOT, "_redirects")) and os.path.isdir(os.path.join(ROOT, "record")):
            with open(os.path.join(ROOT, "_redirects"), encoding="utf-8", newline="") as f:
                cls.text = f.read()
            cls.fold = folders()
        else:
            cls.text = None
            cls.fold = None

    def test_repo_redirects_have_no_problems(self):
        if self.text is None:
            self.skipTest("not running inside namebeam-markets checkout")
        self.assertEqual(check_redirects(self.text, self.fold), [])
        self.assertEqual(sorted(s for s, fl in self.fold.items() if "rows.csv" in fl and "all.csv" not in fl), sorted(ROWS_ONLY))

    def test_header_row_matches_the_day_pages_all_csv_header(self):
        if self.text is None:
            self.skipTest("not running inside namebeam-markets checkout")
        ref = header(os.path.join(ROOT, "record", REFERENCE_ALL_CSV, "all.csv"))
        for slug in ROWS_ONLY:
            self.assertEqual(header(os.path.join(ROOT, "record", slug, "rows.csv")), ref, slug)

    def test_fixture_is_clean(self):
        self.assertEqual(check_redirects(GOOD, GOOD_FOLD), [])

    def test_negative_missing_rule(self):
        t = "".join(l for l in GOOD.splitlines(True) if "/record/dallas-dentists/all.csv" not in l)
        self.assertTrue(any("missing or wrong" in p for p in check_redirects(t, GOOD_FOLD)))

    def test_negative_duplicate_rule(self):
        t = GOOD + "/record/dallas-dentists/all.csv /record/dallas-dentists/rows.csv 301\n"
        self.assertTrue(any("duplicate" in p for p in check_redirects(t, GOOD_FOLD)))

    def test_negative_wrong_status(self):
        t = GOOD.replace("/record/phoenix-dentists/rows.csv 301", "/record/phoenix-dentists/rows.csv 302")
        self.assertTrue(any("missing or wrong" in p for p in check_redirects(t, GOOD_FOLD)))

    def test_negative_wrong_target(self):
        t = GOOD.replace("/record/atlanta-dentists/rows.csv 301", "/record/atlanta-dentist/rows.csv 301")
        self.assertTrue(any("missing or wrong" in p for p in check_redirects(t, GOOD_FOLD)))

    def test_negative_wildcard_rule_present(self):
        self.assertTrue(any("wildcard" in p for p in check_redirects("/record/* /record/ 301\n" + GOOD, GOOD_FOLD)))

    def test_negative_redirects_a_real_all_csv(self):
        t = GOOD + "/record/dallas-roofing/all.csv /record/dallas-roofing/changes.csv 301\n"
        self.assertTrue(any("not one of the six" in p for p in check_redirects(t, GOOD_FOLD)))

    def test_negative_chain(self):
        t = GOOD + "/record/dallas-dentists/rows.csv /record/dallas-dentists/summary.json 301\n"
        self.assertTrue(any("chain" in p for p in check_redirects(t, GOOD_FOLD)))

    def test_negative_wrong_field_count(self):
        self.assertTrue(any("fields" in p for p in check_redirects(GOOD + "/compare /agency/\n", GOOD_FOLD)))

    def test_negative_conflicting_all_csv_all_six_folders(self):
        for slug in ROWS_ONLY:
            problems = check_redirects(GOOD, mutated_fold(slug, add=("all.csv",)))
            self.assertTrue(any("both" in p for p in problems), slug)
            self.assertTrue(any("a real all.csv exists" in p for p in problems), slug)

    def test_negative_target_file_missing(self):
        self.assertTrue(any("not in the checkout" in p for p in check_redirects(GOOD, mutated_fold("phoenix-dentists", drop=("rows.csv",)))))

    def test_negative_expected_folder_entirely_absent(self):
        fold = {k: v for k, v in GOOD_FOLD.items() if k != "atlanta-orthodontists"}
        problems = check_redirects(GOOD, fold)
        self.assertTrue(any("atlanta-orthodontists: record folder is not in the checkout" in p for p in problems), problems)

    def test_negative_new_rows_only_folder_without_a_rule(self):
        fold = dict(GOOD_FOLD, **{"houston-dentists": {"rows.csv"}})
        self.assertTrue(any("no redirect rule" in p for p in check_redirects(GOOD, fold)))

    def test_http_six_routes_and_precedence_matrix(self):
        fmap = good_files_map()
        def run_checks(base):
            probs = verify_six_routes_over_http(base)
            # Precedence checks: query string preserved, direct rows.csv 200, unaffected markets 200,
            # trailing slash / case / .csv.bak do not hijack or loop
            for slug in UNAFFECTED_META:
                st, h, _ = http_req("%s/record/%s/all.csv?cb=1" % (base, slug), "HEAD")
                if st != 200 or "text/csv" not in h.get("Content-Type", ""):
                    probs.append("unaffected market %s got %s" % (slug, st))
            for slug in ROWS_ONLY:
                st, h, _ = http_req("%s/record/%s/rows.csv?cb=1" % (base, slug), "HEAD")
                if st != 200 or "text/csv" not in h.get("Content-Type", ""):
                    probs.append("direct rows.csv %s got %s" % (slug, st))
            for variant in ("/record/Dallas-Dentists/all.csv", "/record/dallas-dentists/ALL.CSV", "/record/dallas-dentists/all.csv/", "/record/dallas-dentists/all.csv.bak"):
                st, _h, _ = http_req(base + variant, "HEAD")
                if st == 301:
                    probs.append("exact rule unexpectedly matched variant %s" % variant)
            return probs
        self.assertEqual(simulate_cf_pages_routing(GOOD, fmap, run_checks), [])

    def test_http_negative_controls_html_empty_loop_wrong_market_shadow(self):
        # 1. HTML fallback on target fails
        f1 = good_files_map()
        f1["/record/dallas-dentists/rows.csv"] = (200, "text/html; charset=utf-8", b"<html>404</html>")
        p1 = simulate_cf_pages_routing(GOOD, f1, verify_six_routes_over_http)
        self.assertTrue(any("dallas-dentists target: expected 200 text/csv" in p for p in p1), p1)

        # 2. Empty file fails
        f2 = good_files_map()
        f2["/record/dallas-dentists/rows.csv"] = (200, "text/csv; charset=utf-8", (",".join(EXPECTED_HEADER) + "\r\n").encode("utf-8"))
        p2 = simulate_cf_pages_routing(GOOD, f2, verify_six_routes_over_http)
        self.assertTrue(any("dallas-dentists target: empty CSV" in p for p in p2), p2)

        # 3. Wrong-market CSV fails
        f3 = good_files_map()
        f3["/record/phoenix-orthodontists/rows.csv"] = (200, "text/csv; charset=utf-8", _make_csv("Atlanta GA", "dentists").encode("utf-8"))
        p3 = simulate_cf_pages_routing(GOOD, f3, verify_six_routes_over_http)
        self.assertTrue(any("phoenix-orthodontists target: wrong market/niche" in p for p in p3), p3)

        # 4. Earlier shadowing rule breaks routing (all 6 sources redirected to /record/other/)
        shadow_rules = "/record/* /record/other/ 301\n" + GOOD
        p4 = simulate_cf_pages_routing(shadow_rules, good_files_map(), verify_six_routes_over_http)
        self.assertEqual(len(p4), 18, p4)
        self.assertTrue(all("/record/other/" in p or "got 301" in p for p in p4), p4)

        # 5. Target redirect loop fails
        loop_rules = GOOD + "/record/dallas-dentists/rows.csv /record/dallas-dentists/all.csv 301\n"
        p5 = simulate_cf_pages_routing(loop_rules, good_files_map(), verify_six_routes_over_http)
        self.assertTrue(any("dallas-dentists target: expected 200 text/csv, got 301" in p for p in p5), p5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
