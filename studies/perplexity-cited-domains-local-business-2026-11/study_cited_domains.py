#!/usr/bin/env python3
"""Study helper: which websites do AI engines cite when asked about local businesses.

Reads a citation corpus CSV ONCE as bytes, hashes those exact bytes, parses the rows
from the same bytes, keeps rows in the window with no FAILED flag and a non-empty
sources_cited, normalizes each cited URL to a registrable domain, and writes
FINDINGS.md and top_domains.csv. Every number is computed here. No network.
The page builder study_cited_domains_page.py imports the helpers in this file.
This helper counts every kept row in the window; it does not enforce one answer per question
per day. The page builder does, and it refuses duplicates, so only the page builder's numbers
are published.

This file lives in the study folder next to the page builder. Run it from any working
directory with a quoted path; corpus and output paths are required, there are no
defaults that depend on the current directory:

  STUDY="/path/to/studies/perplexity-cited-domains-local-business-2026-11"
  python3 -I "$STUDY/study_cited_domains.py" --selftest
  python3 -I "$STUDY/study_cited_domains.py" --corpus "/path/to/citation_corpus.csv" \
      --start 2026-11-01 --end 2026-11-30 --out-dir "/path/to/new_empty_output_dir"

Refuses (nonzero exit, one line on stderr) on an empty window, a reversed window, a
malformed date, or a missing column. Stdlib only. Contains no assert statements, so
python3 -I -O behaves the same.
"""
import argparse
import csv
import datetime
import hashlib
import io
import os
import re
import sys
import tempfile
from urllib.parse import urlsplit

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

# sources_cited is a list of URLs. The separator is a semicolon followed by whitespace,
# or a bare semicolon directly followed by a new http(s):// URL. Yahoo tracking params
# use ";_ylt=" inside a URL (semicolon, no space, no scheme next), so they stay intact.
SEP_RE = re.compile(r";\s+|;(?=https?://)", re.I)

# Shared-hosting suffixes: every tenant is a different site (a.blogspot.com and b.blogspot.com
# are two sites, not one). Merged into MULTI_PART_SUFFIXES below. None occurs in the pinned
# 2026-11 corpus, so no published count depends on this list.
SHARED_HOSTING_SUFFIXES = {
    "blogspot.com", "github.io", "herokuapp.com", "netlify.app", "vercel.app", "pages.dev",
    "web.app", "firebaseapp.com", "wixsite.com", "weebly.com", "azurewebsites.net",
    "s3.amazonaws.com", "wordpress.com", "substack.com",
    "uk.com", "us.com", "eu.com", "de.com", "co.com", "ru.com", "cn.com", "gb.com", "za.com",
}

# Two-level public suffixes (small embedded table, no network). A host ending in one of
# these keeps three labels: shop.example.co.kr -> example.co.kr, not co.kr.
MULTI_PART_SUFFIXES = {
    "co.uk", "org.uk", "gov.uk", "ac.uk", "me.uk", "ltd.uk", "plc.uk", "net.uk", "sch.uk",
    "com.au", "net.au", "org.au", "edu.au", "gov.au", "asn.au", "id.au",
    "co.nz", "org.nz", "net.nz", "govt.nz", "ac.nz", "school.nz",
    "com.br", "org.br", "net.br", "gov.br", "edu.br",
    "co.jp", "or.jp", "ne.jp", "ac.jp", "go.jp", "ad.jp", "ed.jp",
    "co.kr", "or.kr", "ne.kr", "go.kr", "ac.kr", "re.kr", "pe.kr",
    "co.in", "net.in", "org.in", "gov.in", "ac.in", "firm.in", "gen.in", "ind.in",
    "com.mx", "org.mx", "gob.mx", "edu.mx", "net.mx",
    "co.za", "org.za", "gov.za", "ac.za", "net.za",
    "com.cn", "net.cn", "org.cn", "gov.cn", "edu.cn",
    "com.hk", "org.hk", "gov.hk", "edu.hk", "com.sg", "edu.sg", "gov.sg", "com.tw", "org.tw",
    "com.tr", "org.tr", "gov.tr", "com.ar", "gob.ar", "com.co", "com.pe", "com.ve", "com.uy",
    "co.id", "or.id", "go.id", "ac.id", "co.il", "org.il", "gov.il", "ac.il",
    "co.th", "or.th", "go.th", "ac.th", "in.th", "com.my", "gov.my", "com.ph", "gov.ph",
    "com.vn", "gov.vn", "com.ua", "com.pl", "com.eg", "com.sa", "com.ng", "co.ke", "co.tz",
    "co.ug", "co.zw", "com.pk", "com.bd", "com.np", "com.lk", "com.ec", "com.gt", "com.do",
    "co.cr", "co.ve", "co.ma", "co.at", "or.at", "co.hu", "co.il", "com.ru", "com.ge",
}

# A valid public hostname: two or more dot-separated labels, each alphanumeric with inner
# hyphens, and a TLD that starts with a letter (this also rejects IPv4 addresses).
HOST_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
# Public .gov allowlist: a valid hostname ending .gov with at least one label before it.
GOV_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+gov$")
DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?Z?)?$")

# Type rule (printed in FINDINGS.md). Order matters: first match wins.
DIRECTORY = {"yelp.com", "bbb.org", "angi.com", "angieslist.com", "thumbtack.com",
             "yellowpages.com", "homeadvisor.com", "porch.com", "houzz.com",
             "namesandnumbers.com",
             # Legal directories and listicle or lead-gen listing sites (not business own sites).
             "justia.com", "avvo.com", "superlawyers.com", "lawyers.com", "bestlawfirms.com",
             "5starhomeservicepros.com", "homematchup.com", "roofs.wiki", "ontoplist.com"}
REVIEWS = {"consumeraffairs.com", "expertise.com", "trustpilot.com", "g2.com",
           "birdeye.com"}
# Publishers: editorial, news, listicle and reference sites. Hand list, extended
# only by reading the printed domain list; see FINDINGS.md for the list used.
PUBLISHERS = {"yahoo.com", "wikipedia.org", "reddit.com", "medium.com", "patch.com",
              "cityvetted.com", "bestinhood.com", "bestprosintown.com", "theroofingbrief.com",
              "thephoenixreview.com", "nypost.com", "usatoday.com", "cbsnews.com",
              "nbcnews.com", "kansascity.com", "star-telegram.com", "chron.com",
              "azcentral.com", "nj.com", "bizjournals.com", "forbes.com"}
NAMEBEAM = "namebeam.ai"
# Gemini grounding links are Vertex AI redirects; the real source site is not in the corpus.
# Real pattern in the corpus: https://vertexaisearch.cloud.google.com/grounding-api-redirect/<token>
UNRESOLVED = "UNRESOLVED (Gemini grounding redirect)"
REDIRECT_HOSTS = ("vertexaisearch.cloud.google.com",)
REDIRECT_PATH_PREFIX = "/grounding-api-redirect/"

ENGINE_ALIASES = {"google_ai": "google_ai_overview", "gemini-web": "gemini",
                  "claude-sonnet": "claude"}

REQUIRED_COLUMNS = ("date_utc", "check_id", "niche", "market", "engine", "prompt_variant", "run",
                    "sources_cited", "flags")


def refuse(name, detail=""):
    """One-line named refusal on stderr, nonzero exit. Used instead of assert."""
    line = ("REFUSE %s: %s" % (name, detail)).strip()
    line = line.encode("ascii", "backslashreplace").decode("ascii")
    raise SystemExit(" ".join(line.split()))


def norm_engine(raw):
    e = (raw or "").strip().lower().replace(" ", "_")
    return ENGINE_ALIASES.get(e, e)


def valid_host(h):
    return bool(h) and len(h) <= 253 and HOST_RE.match(h) is not None


MULTI_PART_SUFFIXES = MULTI_PART_SUFFIXES | SHARED_HOSTING_SUFFIXES


def registrable(host):
    """Registrable domain of a hostname, or None when the host is not a valid public name."""
    h = (host or "").lower().strip().rstrip(".")
    if h.startswith("www."):
        h = h[4:]
    if not valid_host(h):
        return None
    if h == NAMEBEAM or h.endswith("." + NAMEBEAM):
        return NAMEBEAM
    labels = h.split(".")
    if ".".join(labels[-2:]) in MULTI_PART_SUFFIXES:
        if len(labels) < 3:
            return None  # the host is itself a public suffix such as co.kr
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_redirect_url(sp):
    host = (sp.hostname or "").lower()
    path = sp.path or ""
    return host in REDIRECT_HOSTS and path.startswith(REDIRECT_PATH_PREFIX) and len(path) > len(REDIRECT_PATH_PREFIX)


def read_sources(cell):
    """Split one sources_cited cell and classify every token.

    Returns dict(urls=[(url, host, domain)], dropped=[token], malformed=[token]).
    domain is UNRESOLVED for a Gemini grounding redirect. A token that does not start
    with http(s):// is dropped; a token whose URL cannot be parsed, has a blank host,
    a non-numeric or out-of-range port, a host with no dot, an IP address or another
    invalid hostname is malformed. Both are
    counted by the caller, never silently merged into a domain.
    """
    urls, dropped, malformed = [], [], []
    for tok in SEP_RE.split((cell or "").strip()):
        tok = tok.strip()
        if not tok:
            continue
        if not tok.lower().startswith(("http://", "https://")):
            dropped.append(tok)
            continue
        if re.search(r"[\x00-\x20\x7f-\x9f]", tok):  # urlsplit silently deletes tabs and newlines inside a host
            malformed.append(tok)
            continue
        try:
            sp = urlsplit(tok)
            host = sp.hostname
            port = sp.port  # urlsplit defers port validation to this access; a bad or out-of-range port raises ValueError
            if port is not None and not 1 <= port <= 65535:
                raise ValueError("port out of range 1 to 65535")  # urlsplit lets port 0 through
        except ValueError:
            malformed.append(tok)
            continue
        if not host:
            malformed.append(tok)
            continue
        if is_redirect_url(sp):
            urls.append((tok, host, UNRESOLVED))
            continue
        if host.lower() in REDIRECT_HOSTS:  # a Vertex host with no real redirect path is not a source site
            malformed.append(tok)
            continue
        dom = registrable(host)
        if dom is None:
            malformed.append(tok)
            continue
        urls.append((tok, host, dom))
    return {"urls": urls, "dropped": dropped, "malformed": malformed}


def parse_sources(cell):
    """Return (list_of_urls, dropped_tokens); malformed URLs are in neither list."""
    info = read_sources(cell)
    return [u for u, _, _ in info["urls"]], info["dropped"] + info["malformed"]


def type_of(domain):
    if domain == UNRESOLVED:
        return "unresolved redirect"
    if domain == NAMEBEAM:
        return "namebeam (own)"
    if GOV_RE.match(domain or ""):
        return "government (.gov)"
    if domain in DIRECTORY:
        return "directory"
    if domain in REVIEWS:
        return "review"
    if domain in PUBLISHERS:
        return "publisher"
    return "other (business sites and unlisted)"


_FAILED_RE = re.compile(r"^FAILED\b", re.I)


def is_failed(flag):
    """True when ANY flag segment (split on semicolon, comma, pipe) starts with FAILED, so
    'retry; FAILED: HTTP 500' is a failed row, not only a flags cell that starts with FAILED."""
    return any(_FAILED_RE.match(s.strip()) for s in re.split(r"[;,|]", flag or ""))


# The recorded failure text is "FAILED: HTTP Error <status>: <reason phrase>", for example
# "FAILED: HTTP Error 402: Payment Required". The status is the number directly after
# "HTTP Error"; nothing else in the flag text is a status.
_HTTP_STATUS_RE = re.compile(r"^FAILED:[ \t]*HTTP Error (\d{3})(?::[ \t]*[A-Za-z ]*)?$")


def http_status(flag):
    """HTTP status recorded in a FAILED flag as an int, or None when the flag is not exactly
    'FAILED: HTTP Error <3 digits>' with an optional ': reason' (no semicolon). So
    'FAILED: HTTP Error 500; request 402' is None (it is not a clean 402 record) and so is
    '...Error 4020...'; only a clean 'FAILED: HTTP Error 402[: reason]' returns 402."""
    m = _HTTP_STATUS_RE.match((flag or "").strip())
    return int(m.group(1)) if m else None


_FLAG_SPLIT_RE = re.compile(r"[;,|\s]+")


def flag_tokens(flag):
    """The flags column as a list of complete tokens (split on semicolon, comma, pipe, space)."""
    return [t for t in _FLAG_SPLIT_RE.split((flag or "").strip()) if t]


def safe_cell(v):
    """Neutralize spreadsheet formulas: a text cell starting with = + - @ tab or CR gets a
    leading single quote. Numbers are not text and pass through untouched."""
    if isinstance(v, str) and (v[:1] in ("=", "+", "-", "@", "\t", "\r", "\n") or v.lstrip(" \t\r\n\f\v")[:1] in ("=", "+", "-", "@")):
        return "'" + v
    return v


def now_ct():
    if ZoneInfo is None:
        refuse("zoneinfo_unavailable", "no zoneinfo module; cannot read the Central time clock; use Python 3.9+ with tzdata")
    try:
        tz = ZoneInfo("America/Chicago")
    except Exception:
        refuse("zoneinfo_data_missing", "no IANA data for America/Chicago; install tzdata; refusing to print a non-CT time")
    return datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M CT")


def pct(n, d):
    return "n/a" if d == 0 else "%.1f%%" % (100.0 * n / d)


def day_of(value):
    """YYYY-MM-DD of a date_utc cell (plain date or ISO timestamp), or None."""
    m = DATE_RE.match((value or "").strip())
    if not m:
        return None
    try:
        datetime.date.fromisoformat(m.group(1))
        if m.group(2):  # a time part must be a real time of day (T99:99 is not)
            datetime.time.fromisoformat(m.group(2)[1:].rstrip("Z"))
    except ValueError:
        return None
    return m.group(1)


def parse_iso_day(value, what):
    try:
        return datetime.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        refuse("bad_date_argument", "%s %r is not YYYY-MM-DD" % (what, value))


def check_window(start, end):
    start = parse_iso_day(start, "--start")
    end = parse_iso_day(end, "--end")
    if start > end:
        refuse("reversed_window", "--start %s is after --end %s" % (start, end))
    return start, end


def read_corpus(path):
    """Read the corpus ONCE as bytes. The returned sha256 is of exactly these bytes (line
    endings and any BOM included); the rows are parsed from the same bytes, so the hash
    and the counts can never describe two different files. A UTF-8 BOM is stripped for
    parsing only. Returns (sha256_hex, [(csv_line_number, row_dict)])."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as e:
        refuse("corpus_unreadable", "%s" % e.__class__.__name__)
    sha = hashlib.sha256(raw).hexdigest()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        refuse("corpus_not_utf8", "corpus bytes are not valid UTF-8")
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    try:
        cols = reader.fieldnames or []
        if len(set(cols)) != len(cols):
            refuse("duplicate_column", "corpus header repeats a column name, so a value would be read from the wrong one")
        missing = [c for c in REQUIRED_COLUMNS if c not in cols]
        if missing:
            refuse("missing_column", "corpus header lacks %s" % ",".join(missing))
        rows = []
        for r in reader:
            if None in r or any(v is None for v in r.values()):
                refuse("ragged_row", "corpus line %d has the wrong number of fields" % reader.line_num)
            rows.append((reader.line_num, r))
    except csv.Error as e:
        refuse("csv_error", str(e))
    return sha, rows


def run(corpus, start, end, out_dir):
    start, end = check_window(start, end)
    generated = now_ct()  # read the Central clock before any file is written; no tz data refuses here
    corpus_sha, all_rows = read_corpus(corpus)
    win = []
    for line, r in all_rows:
        day = day_of(r["date_utc"])
        if day is None:
            refuse("bad_date_utc", "corpus line %d has date_utc %r" % (line, r["date_utc"][:30]))
        if start <= day <= end:
            r["_day"] = day
            win.append(r)
    if not win:
        refuse("empty_window", "no corpus rows between %s and %s" % (start, end))
    engines_all = sorted({norm_engine(r["engine"]) for r in win})

    den = {}
    dropped_tokens = {}
    fail_kinds = {}
    flag_kinds = {}
    malformed_total = 0
    analyzed = []  # one dict per answer
    for e in engines_all:
        den[e] = {"rows": 0, "failed": 0, "not_failed": 0, "empty": 0, "analyzed": 0,
                  "first": None, "last": None, "citations": 0, "resolved_answers": 0}
    for r in win:
        e = norm_engine(r["engine"])
        d = den[e]
        d["rows"] += 1
        if is_failed(r["flags"]):
            d["failed"] += 1
            k = r["flags"].strip()[:60]
            fail_kinds[(e, k)] = fail_kinds.get((e, k), 0) + 1
            continue
        d["not_failed"] += 1
        if r["flags"].strip():
            fk = (e, r["flags"].strip()[:40])
            flag_kinds[fk] = flag_kinds.get(fk, 0) + 1
        info = read_sources(r["sources_cited"])
        for t in info["dropped"]:
            dropped_tokens[t[:40]] = dropped_tokens.get(t[:40], 0) + 1
        malformed_total += len(info["malformed"])
        if not info["urls"]:
            d["empty"] += 1
            continue
        d["analyzed"] += 1
        dt = r["_day"]
        d["first"] = dt if d["first"] is None or dt < d["first"] else d["first"]
        d["last"] = dt if d["last"] is None or dt > d["last"] else d["last"]
        d["citations"] += len(info["urls"])
        doms = {}
        for _, _, dom in info["urls"]:
            doms[dom] = doms.get(dom, 0) + 1
        resolved_urls = sum(c for k, c in doms.items() if k != UNRESOLVED)
        analyzed.append({"date": dt, "check_id": r["check_id"], "engine": e,
                         "urls": info["urls"], "domains": {k: c for k, c in doms.items() if k != UNRESOLVED},
                         "n_urls": len(info["urls"]), "resolved_urls": resolved_urls})
    if not analyzed:
        refuse("no_analyzable_rows", "window %s to %s has no non-FAILED row with a usable source" % (start, end))

    def tally(answers):
        cnt = {}
        for a in answers:
            for dom in a["domains"]:  # resolved domains only
                cnt[dom] = cnt.get(dom, 0) + 1
        return len(answers), sum(a["n_urls"] for a in answers), cnt

    for a in analyzed:
        if a["domains"]:
            den[a["engine"]]["resolved_answers"] += 1
    redirect_only = {e: sum(1 for a in analyzed if a["engine"] == e and not a["domains"]) for e in engines_all}
    groups = {e: [a for a in analyzed if a["engine"] == e] for e in engines_all}
    resolved_groups = {e: [a for a in groups[e] if a["domains"]] for e in engines_all}
    overall_n, overall_cit, overall_cnt = tally(analyzed)
    resolved_n = sum(den[e]["resolved_answers"] for e in engines_all)
    per = {e: tally(groups[e]) for e in engines_all}
    all_domains = sorted(overall_cnt, key=lambda d: (-overall_cnt[d], d))

    top = all_domains[:20]
    top_rows = []
    for rank, dom in enumerate(top, 1):
        row = {"rank": rank, "domain": dom, "type": type_of(dom),
               "answers_citing": overall_cnt[dom], "answers_n": overall_n,
               "share_overall": overall_cnt[dom] / overall_n if overall_n else 0.0}
        for e in engines_all:
            n_e, _, c_e = per[e]
            row["answers_" + e] = c_e.get(dom, 0)
            row["n_" + e] = n_e
            row["share_" + e] = c_e.get(dom, 0) / n_e if n_e else 0.0
        top_rows.append(row)

    dom_citations = {}
    for a in analyzed:
        for dom, c in a["domains"].items():
            dom_citations[dom] = dom_citations.get(dom, 0) + c
    total_resolved_urls = sum(a["resolved_urls"] for a in analyzed)
    total_redirect_urls = sum(a["n_urls"] - a["resolved_urls"] for a in analyzed)
    for row in top_rows:
        row["citations_total"] = dom_citations.get(row["domain"], 0)

    # Type shares: the denominator is the resolved answers (answers with at least one
    # resolved domain). Redirect-only answers are outside every type share.
    types = ["directory", "review", "publisher", "government (.gov)",
             "namebeam (own)", "other (business sites and unlisted)"]
    type_rows = []
    for t in types:
        overall_t = sum(1 for a in analyzed if any(type_of(d) == t for d in a["domains"]))
        row = {"type": t, "answers_overall": overall_t, "n_overall": resolved_n,
               "share_overall": overall_t / resolved_n if resolved_n else 0.0}
        for e in engines_all:
            ans = resolved_groups[e]
            k = sum(1 for a in ans if any(type_of(d) == t for d in a["domains"]))
            row["answers_" + e] = k
            row["n_" + e] = len(ans)
            row["share_" + e] = k / len(ans) if ans else 0.0
        type_rows.append(row)

    nb_rows = []
    nb_hosts = {}
    for a in analyzed:
        hits = [(u, h) for u, h, dom in a["urls"] if dom == NAMEBEAM]
        for _, h in hits:
            nb_hosts[h.lower()] = nb_hosts.get(h.lower(), 0) + 1
        if hits:
            nb_rows.append((a["date"], a["engine"], len(hits), a["check_id"]))
    nb_rows.sort()
    nb_answers = len(nb_rows)
    nb_urls = sum(x[2] for x in nb_rows)

    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "top_domains.csv")
    fields = list(top_rows[0].keys()) if top_rows else ["rank", "domain", "type", "answers_citing", "answers_n", "share_overall"]
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for row in top_rows:
            out = dict(row)
            for k, v in out.items():
                out[k] = "%.4f" % v if k.startswith("share_") else safe_cell(v)
            w.writerow(out)

    businesses = sorted({(r["business"] if "business" in r else "").strip() for r in win})
    L = []
    L.append("# Which websites do AI engines cite when asked about local businesses")
    L.append("")
    L.append("Generated %s by study_cited_domains.py (stdlib only)." % generated)
    L.append("Source: citation corpus CSV, sha256 %s (hash of the exact bytes read)." % corpus_sha)
    L.append("Window: %s to %s (date_utc)." % (start, end))
    L.append("")
    L.append("## 1. Denominators")
    L.append("")
    L.append("Analysis rows: not FAILED and sources_cited non-empty. A FAILED row is one whose flags begin with FAILED.")
    L.append("")
    L.append("| engine | rows in window | FAILED | not FAILED | not FAILED, empty sources | analyzed answers | answers with a resolved source domain | redirect-only answers | first date | last date | URL citations (raw) |")
    L.append("|---|---:|---:|---:|---:|---:|---:|---:|---|---|---:|")
    tot = {"rows": 0, "failed": 0, "not_failed": 0, "empty": 0, "analyzed": 0, "citations": 0}
    for e in engines_all:
        d = den[e]
        for k in tot:
            tot[k] += d[k]
        L.append("| %s | %d | %d | %d | %d | %d | %d | %d | %s | %s | %d |" % (
            e, d["rows"], d["failed"], d["not_failed"], d["empty"], d["analyzed"],
            d["resolved_answers"], redirect_only[e], d["first"] or "n/a", d["last"] or "n/a", d["citations"]))
    L.append("| all engines | %d | %d | %d | %d | %d | %d | %d | | | %d |" % (
        tot["rows"], tot["failed"], tot["not_failed"], tot["empty"], tot["analyzed"],
        resolved_n, sum(redirect_only.values()), tot["citations"]))
    L.append("")
    L.append("URL citations: %d raw, of which %d resolve to a source domain and %d are unresolved Gemini grounding redirects (%s%s...), whose real source site is not recoverable from the corpus. Redirects are excluded from every domain share and type share below." % (
        overall_cit, total_resolved_urls, total_redirect_urls, REDIRECT_HOSTS[0], REDIRECT_PATH_PREFIX))
    L.append("")
    L.append("Failure flags seen in the window:")
    L.append("")
    if fail_kinds:
        for (e, k), c in sorted(fail_kinds.items()):
            L.append("- %s: %s, %d rows" % (e, k, c))
    else:
        L.append("- none")
    L.append("")
    if dropped_tokens:
        L.append("Non-URL tokens dropped from sources_cited (after splitting on semicolon plus whitespace): %s" %
                 "; ".join("%s (%d)" % (k, v) for k, v in sorted(dropped_tokens.items())))
    else:
        L.append("Non-URL tokens dropped from sources_cited: none.")
    L.append("")
    L.append("Malformed URLs skipped (blank host, unparsable, host with no dot, IP address or invalid hostname): %d." % malformed_total)
    L.append("")
    cover = "; ".join("%s %s to %s" % (e, den[e]["first"] or "n/a", den[e]["last"] or "n/a") for e in engines_all)
    L.append("Engine coverage (first and last date of analyzed answers, computed from the window): %s. Overall figures pool the engines in proportion to their analyzed answers (%s)." % (
        cover, ", ".join("%s %d" % (e, den[e]["analyzed"]) for e in engines_all)))
    if flag_kinds:
        L.append("")
        L.append("Row flags on non-FAILED rows (engine, flag, rows): %s." % "; ".join(
            "%s %s %d" % (e, k, c) for (e, k), c in sorted(flag_kinds.items())))
    L.append("")
    L.append("## 2. Answers citing each domain (per engine and overall)")
    L.append("")
    L.append("Share = answers citing the domain at least once / analyzed answers for that group. Domains are registrable domains (two-level public suffixes such as co.uk and co.kr keep three labels); www. stripped; any namebeam.ai host (including markets.namebeam.ai) counted as namebeam.ai.")
    L.append("")
    L.append("| engine | answers (n) | resolved domains cited | URL citations (raw) | citations per answer |")
    L.append("|---|---:|---:|---:|---:|")
    for e in engines_all:
        n_e, c_e, cnt_e = per[e]
        L.append("| %s | %d | %d | %d | %.2f |" % (e, n_e, len(cnt_e), c_e, (c_e / n_e) if n_e else 0.0))
    L.append("| overall | %d | %d | %d | %.2f |" % (overall_n, len(overall_cnt), overall_cit,
                                                  (overall_cit / overall_n) if overall_n else 0.0))
    L.append("")
    L.append("Caution: the overall row pools %s analyzed answers, but redirect-only answers (%s) contribute no domain. Per-engine rows are the cleaner comparison." % (
        ", ".join("%d %s" % (den[e]["analyzed"], e) for e in engines_all),
        ", ".join("%d %s" % (redirect_only[e], e) for e in engines_all)))
    L.append("")
    L.append("## 3. Top 20 domains overall by share of answers")
    L.append("")
    head = "| rank | domain | type | overall (answers citing / n) |"
    sep = "|---:|---|---|---:|"
    for e in engines_all:
        head += " %s (citing / n) |" % e
        sep += "---:|"
    head += " URL citations |"
    sep += "---:|"
    L.append(head)
    L.append(sep)
    for row in top_rows:
        line = "| %d | %s | %s | %s (%d / %d) |" % (row["rank"], row["domain"], row["type"],
                                                   pct(row["answers_citing"], row["answers_n"]),
                                                   row["answers_citing"], row["answers_n"])
        for e in engines_all:
            line += " %s (%d / %d) |" % (pct(row["answers_" + e], row["n_" + e]),
                                         row["answers_" + e], row["n_" + e])
        line += " %d |" % row["citations_total"]
        L.append(line)
    L.append("")
    L.append("## 3b. Domain types (share of resolved answers citing at least one domain of the type)")
    L.append("")
    L.append("Type rule, first match wins: unresolved redirect = excluded; namebeam.ai = namebeam (own); a valid hostname ending .gov with at least one label before it = government; hand list DIRECTORY (%s) = directory (includes legal directories and listicle or lead-gen listing sites); hand list REVIEWS (%s) = review; hand list PUBLISHERS (%s) = publisher; everything else = other (business sites and unlisted). The lists are hand-made from the domains seen in this window; unlisted listicle sites fall into other, so treat the other row as an upper bound on business own sites. Denominators are RESOLVED answers, meaning answers with at least one resolved domain: per-engine columns use that engine's resolved answers (%s); the overall column uses all resolved answers (%d)." % (
        ", ".join(sorted(DIRECTORY)), ", ".join(sorted(REVIEWS)), ", ".join(sorted(PUBLISHERS)),
        ", ".join("%s %d" % (e, den[e]["resolved_answers"]) for e in engines_all), resolved_n))
    L.append("")
    head = "| type | overall (answers / n) |"
    sep = "|---|---:|"
    for e in engines_all:
        head += " %s (answers / n) |" % e
        sep += "---:|"
    L.append(head)
    L.append(sep)
    for t in type_rows:
        line = "| %s | %s (%d / %d) |" % (t["type"], pct(t["answers_overall"], t["n_overall"]),
                                          t["answers_overall"], t["n_overall"])
        for e in engines_all:
            line += " %s (%d / %d) |" % (pct(t["answers_" + e], t["n_" + e]),
                                         t["answers_" + e], t["n_" + e])
        L.append(line)
    L.append("")
    L.append("## 4. namebeam.ai appearances")
    L.append("")
    L.append("Answers citing any namebeam.ai host: %d (URL citations: %d). Hosts seen: %s." % (
        nb_answers, nb_urls, "; ".join("%s (%d)" % (h, c) for h, c in sorted(nb_hosts.items())) or "none"))
    L.append("")
    if nb_rows:
        by_eng = {}
        for _, e, _, _ in nb_rows:
            by_eng[e] = by_eng.get(e, 0) + 1
        L.append("By engine (answers): %s." % ", ".join("%s %d" % (e, c) for e, c in sorted(by_eng.items())))
        L.append("")
        L.append("| date_utc | engine | check_id | namebeam URLs in answer |")
        L.append("|---|---|---|---:|")
        for dt, e, c, cid in nb_rows:
            L.append("| %s | %s | %s | %d |" % (dt, e, cid, c))
    L.append("")
    L.append("## 5. Disclosures")
    L.append("")
    for e in engines_all:
        d = den[e]
        if d["failed"]:
            L.append("- %s: %d FAILED rows in the window are excluded (see the failure flags above)." % (e, d["failed"]))
    for e in engines_all:
        d = den[e]
        if d["analyzed"] and redirect_only[e] == d["analyzed"]:
            L.append("- %s source resolution: every analyzed %s answer (%d) is redirect-only, so no %s domain share can be computed. A 0%% figure means unresolvable, not that %s cites no sites." % (e, e, d["analyzed"], e, e))
        elif redirect_only[e]:
            L.append("- %s source resolution: %d of %d analyzed %s answers are redirect-only and contribute no domain." % (e, redirect_only[e], d["analyzed"], e))
    L.append("- Shares are per answer, not per URL. Duplicate domains inside one answer count once for shares; URL citations count every URL.")
    L.append("- Domain typing uses hand lists in the script. Publisher and review membership is a judgment call recorded in the script.")
    L.append("- Distinct business values in the window rows: %d (%s). Results describe this corpus window, not all local business queries." % (
        len(businesses), "; ".join(b or "(blank)" for b in businesses[:5]) + (" ..." if len(businesses) > 5 else "")))
    L.append("- Times are CT where stated. The corpus date_utc is UTC and is used as-is for the window.")
    with open(os.path.join(out_dir, "FINDINGS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")

    return {"overall_n": overall_n, "resolved_n": resolved_n, "den": den, "top": top_rows, "types": type_rows,
            "nb_answers": nb_answers, "nb_urls": nb_urls, "engines": engines_all,
            "malformed": malformed_total, "sha": corpus_sha}


class Checks:
    """Counts every check; nothing here uses assert, so python3 -I -O runs all of them."""

    def __init__(self):
        self.n = 0
        self.failed = []

    def check(self, cond, name):
        self.n += 1
        print("selftest check %-52s %s" % (name, "OK" if cond else "FAIL"))
        if not cond:
            self.failed.append(name)

    def refusal(self, fn, needle, name):
        """fn must raise SystemExit whose message contains needle (not any SystemExit)."""
        self.n += 1
        got = None
        try:
            fn()
        except SystemExit as e:
            got = str(e.code)
        ok = got is not None and needle in got
        print("selftest check %-52s %s" % (name, "OK" if ok else "FAIL (got %r)" % got))
        if not ok:
            self.failed.append(name)


def _write_csv(path, rows, bom=False, crlf=False):
    cols = ["date_utc", "check_id", "business", "niche", "market", "engine", "prompt_variant",
            "run", "business_mentioned", "competitors_named", "sources_cited", "run_channel", "flags"]
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\r\n" if crlf else "\n")
    w.writerow(cols)
    w.writerows(rows)
    data = buf.getvalue().encode("utf-8")
    with open(path, "wb") as fh:
        fh.write((b"\xef\xbb\xbf" if bom else b"") + data)


def _no_assert_in_source(path):
    import ast
    with open(path, "rb") as fh:
        tree = ast.parse(fh.read())
    return not any(isinstance(n, ast.Assert) for n in ast.walk(tree))


def selftest():
    c = Checks()
    fixture = [
        ["2026-11-02", "NB-T1", "Biz", "n", "m", "perplexity", "1", "1", "false", "",
         "https://www.yelp.com/biz/a; https://namebeam.ai/x; https://www.bbb.org/y", "api", ""],
        ["2026-11-03", "NB-T2", "Biz", "n", "m", "perplexity", "1", "1", "false", "",
         "https://markets.namebeam.ai/; https://news.yahoo.com/a.html;_ylt=abc;_ylu=def; https://city.gov/x",
         "api", "pplx:agent-fast"],
        ["2026-11-04", "NB-T3", "Biz", "n", "m", "gemini", "1", "1", "false", "", "", "api", ""],
        ["2026-11-20", "NB-T4", "Biz", "n", "m", "gemini", "1", "1", "false", "", "", "api",
         "FAILED: HTTP Error 402: Payment Required"],
        ["2026-11-05", "NB-T5", "Biz", "n", "m", "gemini", "1", "1", "false", "",
         "https://www.yelp.com/x", "api", ""],
    ]
    with tempfile.TemporaryDirectory(prefix="study_selftest_") as tmp:
        path = os.path.join(tmp, "fixture.csv")
        _write_csv(path, fixture)
        res = run(path, "2026-11-01", "2026-11-30", os.path.join(tmp, "out"))
        d = res["den"]
        c.check(res["overall_n"] == 3, "analyzed answers overall is 3")
        c.check(d["perplexity"]["analyzed"] == 2, "perplexity analyzed is 2")
        c.check(d["gemini"]["failed"] == 1, "gemini failed is 1")
        c.check(d["gemini"]["empty"] == 1, "gemini empty is 1")
        c.check(next((r["answers_citing"] for r in res["top"] if r["domain"] == "yelp.com"), 0) == 2, "yelp cited in 2 answers")
        c.check(res["nb_answers"] == 2, "namebeam answers is 2")
        c.check(res["nb_urls"] == 2, "namebeam urls is 2")
        c.check(sum(x["citations"] for x in d.values()) == 7, "total citations is 7")
        c.check(res["sha"] == hashlib.sha256(open(path, "rb").read()).hexdigest(), "printed hash is the hash of the file bytes")

        # Window refusals.
        c.refusal(lambda: run(path, "2027-01-01", "2027-01-31", os.path.join(tmp, "o2")), "empty_window", "empty window refused with empty_window")
        c.refusal(lambda: run(path, "2026-11-30", "2026-11-01", os.path.join(tmp, "o3")), "reversed_window", "reversed window refused with reversed_window")
        c.refusal(lambda: run(path, "2026-11-0x", "2026-11-30", os.path.join(tmp, "o3")), "bad_date_argument", "bad date argument refused")
        no_id = os.path.join(tmp, "no_check_id.csv")
        with open(path, newline="", encoding="utf-8") as fh_in:
            rows_in = list(csv.reader(fh_in))
        drop_at = rows_in[0].index("check_id")
        with open(no_id, "w", newline="", encoding="utf-8") as fh_out:
            csv.writer(fh_out, lineterminator="\n").writerows([[v for i, v in enumerate(r) if i != drop_at] for r in rows_in])
        c.refusal(lambda: run(no_id, "2026-11-01", "2026-11-30", os.path.join(tmp, "o4")), "missing_column", "missing check_id column refused with missing_column")
        c.check(not os.path.exists(os.path.join(tmp, "o2")) and not os.path.exists(os.path.join(tmp, "o3")), "refused runs wrote nothing")

        # Resolved share denominator: one resolved Perplexity answer + one redirect-only Gemini answer.
        p50 = os.path.join(tmp, "p50.csv")
        _write_csv(p50, [
            ["2026-11-01", "X1", "", "n", "", "perplexity", "1", "1", "false", "", "https://yelp.com/a", "api", ""],
            ["2026-11-01", "X2", "", "n", "", "gemini", "1", "1", "false", "",
             "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA", "api", ""]])
        r50 = run(p50, "2026-11-01", "2026-11-02", os.path.join(tmp, "o50"))
        dirrow = [t for t in r50["types"] if t["type"] == "directory"][0]
        c.check(r50["resolved_n"] == 1 and r50["overall_n"] == 2, "resolved answers 1 of analyzed 2")
        c.check(dirrow["n_overall"] == 1 and dirrow["share_overall"] == 1.0, "directory share is 1 of 1 resolved, not 50 percent")
        c.check(dirrow["n_gemini"] == 0, "gemini resolved denominator is 0")

        # BOM and CRLF.
        pb = os.path.join(tmp, "bom.csv")
        _write_csv(pb, fixture, bom=True, crlf=True)
        rb = run(pb, "2026-11-01", "2026-11-30", os.path.join(tmp, "ob"))
        c.check(rb["overall_n"] == 3, "BOM plus CRLF corpus parses to the same 3 answers")
        c.check(rb["sha"] != res["sha"], "hash is of the exact bytes (BOM and CRLF change it)")

    # Source parsing and registrable domains.
    c.check(registrable("markets.namebeam.ai") == "namebeam.ai", "namebeam subdomain")
    c.check(registrable("www.yelp.com") == "yelp.com", "www strip")
    c.check(registrable("shop.example.co.uk") == "example.co.uk", "co.uk keeps three labels")
    c.check(registrable("shop.example.co.kr") == "example.co.kr", "co.kr keeps three labels")
    suffix_cases = {"a.b.example.com.au": "example.com.au", "x.example.co.jp": "example.co.jp",
                    "x.example.co.nz": "example.co.nz", "x.example.com.br": "example.com.br",
                    "x.example.org.uk": "example.org.uk", "x.example.ac.uk": "example.ac.uk",
                    "x.example.gov.uk": "example.gov.uk", "x.example.com": "example.com"}
    c.check(all(registrable(h) == v for h, v in suffix_cases.items()), "eight suffix cases (au jp nz br org.uk ac.uk gov.uk com)")
    c.check(registrable("co.kr") is None and registrable("com") is None and registrable("1.2.3.4") is None, "public suffix, no-dot and IP hosts have no registrable domain")
    c.check(is_failed("FAILED: HTTP Error 402: Payment Required") and is_failed("retry; FAILED: HTTP 500") and is_failed("pplx:agent-fast; failed: x") and not is_failed("pplx:agent-fast") and not is_failed("") and not is_failed(None), "a FAILED segment anywhere in the flags marks the row failed")
    c.check(registrable("a.blogspot.com") == "a.blogspot.com" and registrable("www.b.blogspot.com") == "b.blogspot.com" and registrable("blogspot.com") is None, "shared-hosting tenants are separate sites")
    c.check(not is_failed("FAILEDOVER") and http_status("FAILED: HTTP Error 402: x | FAILED: HTTP Error 500") is None and http_status("FAILED: HTTP Error 402: Payment Required") == 402, "FAILED needs a word boundary and a 402 record has one failure and a plain reason")
    c.check(safe_cell("\n=1+1").startswith("'") and safe_cell(" =1+1").startswith("'") and safe_cell("plain") == "plain", "spreadsheet neutralizer sees a formula after a newline or space")
    c.check(day_of("2026-11-01T99:99") is None and day_of("2026-11-01T12:30:05Z") == "2026-11-01" and day_of("2026-11-01") == "2026-11-01", "a date_utc time part must be a real time of day")
    c.check(registrable("a.uk.com") != registrable("b.uk.com") and registrable("uk.com") is None, "uk.com style tenants are separate sites")
    c.check(read_sources("https://vertexaisearch.cloud.google.com/grounding-api-redirect/")["malformed"] and read_sources("https://vertexaisearch.cloud.google.com/x")["malformed"] and not read_sources("https://vertexaisearch.cloud.google.com/grounding-api-redirect/AAA")["malformed"], "a Vertex host needs a real redirect path with a token")
    c.check(read_sources("https://ya\thoo.com/x")["malformed"] and not read_sources("https://yahoo.com/x")["malformed"], "a control character inside a URL is malformed, not silently removed")
    with tempfile.TemporaryDirectory(prefix="study_selftest_h_") as tmp:
        dup_h = os.path.join(tmp, "dup_header.csv")
        with open(dup_h, "wb") as fh:
            fh.write(b"date_utc,check_id,niche,market,engine,prompt_variant,run,sources_cited,flags,engine\n2026-11-01,X,n,m,gemini,1,1,,,perplexity\n")
        c.refusal(lambda: read_corpus(dup_h), "duplicate_column", "a repeated header name refuses")
        unterminated = os.path.join(tmp, "unterminated.csv")
        with open(unterminated, "wb") as fh:
            fh.write(b"date_utc,check_id,niche,market,engine,prompt_variant,run,sources_cited,flags\n2026-11-01,X,n,m,gemini,1,1,\"https://a.com,\n")
        c.refusal(lambda: read_corpus(unterminated), "csv_error", "an unterminated quoted field refuses")
    c.check(type_of("city.gov") == "government (.gov)" and type_of("healthcare.gov") == "government (.gov)", "valid gov type")
    c.check(all(type_of(x) != "government (.gov)" for x in (".gov", "..gov", "gov", "-a.gov", "a b.gov", "a..gov")), "malformed gov names not admitted")
    c.check(type_of("yelp.com") == "directory", "directory type")
    c.check(len(parse_sources("https://a.com/x;_ylt=1; https://b.com")[0]) == 2, "yahoo split kept intact")
    c.check(len(parse_sources("https://a.com;https://b.com")[0]) == 2, "semicolon without space still splits two URLs")
    info = read_sources("https:///x; https://[bad; https://nodot/x; https://a.com/ok; ftp://x.com/y; https://1.2.3.4/z")
    c.check([u[2] for u in info["urls"]] == ["a.com"], "only the valid URL survives")
    c.check(len(info["malformed"]) == 4 and len(info["dropped"]) == 1, "four malformed and one dropped token counted")
    for bad in ("https://example.com:bad/x", "https://example.com:99999/x", "https://example.com:-1/x", "https://example.com:0/x"):
        ib = read_sources(bad + "; https://forbes.com/y")
        c.check([u[2] for u in ib["urls"]] == ["forbes.com"] and ib["malformed"] == [bad], "bad port is malformed, not a source: %s" % bad.split("/")[2])
    ip = read_sources("https://example.com:8080/x; https://example.com:/y; https://example.com:443/z")
    c.check([u[2] for u in ip["urls"]] == ["example.com"] * 3 and not ip["malformed"], "valid, empty and standard ports still count")
    c.check(http_status("FAILED: HTTP Error 402: Payment Required") == 402 and http_status("FAILED: HTTP Error 402") == 402, "real 402 flag text parses to 402")
    c.check(http_status("FAILED: HTTP Error 500: Internal Server Error") == 500 and http_status("FAILED: HTTP Error 500; request 402") != 402, "a 402 later in the text is not the HTTP status")
    c.check(all(http_status(x) is None for x in ("FAILED: HTTP Error 500; request 402", "FAILED: HTTP Error 4020: x", "FAILED: request 402", "FAILED: HTTP Error 402: a; HTTP Error 500", "", "pplx:agent-fast")), "other texts have no HTTP status")
    c.check(flag_tokens("pplx:agent-fast") == ["pplx:agent-fast"] and "pplx:agent-fast" not in flag_tokens("pplx:agent-fast-v2") and "pplx:agent-fast" in flag_tokens("a; pplx:agent-fast"), "flag tokens match whole values only")
    rr = read_sources("https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc; https://forbes.com/x")
    c.check([u[2] for u in rr["urls"]] == [UNRESOLVED, "forbes.com"], "redirect pattern is unresolved, plain forbes is not")
    c.check(safe_cell("=1+1") == "'=1+1" and safe_cell("+x") == "'+x" and safe_cell("-x") == "'-x" and safe_cell("@x") == "'@x"
            and safe_cell("\tx") == "'\tx" and safe_cell("\rx") == "'\rx" and safe_cell("abc") == "abc" and safe_cell(5) == 5, "csv formula neutralizer")

    # No guarding assert anywhere in this file.
    c.check(_no_assert_in_source(os.path.abspath(__file__)), "no assert statement in this file")

    # zoneinfo must fail loudly, never print a UTC time labeled CT.
    saved = globals()["ZoneInfo"]
    globals()["ZoneInfo"] = None
    try:
        c.refusal(now_ct, "zoneinfo_unavailable", "missing zoneinfo refuses, no UTC stamp")
    finally:
        globals()["ZoneInfo"] = saved

    if c.failed or c.n == 0:
        print("SELFTEST FAIL (%d of %d checks failed: %s)" % (len(c.failed), c.n, "; ".join(c.failed)))
        return 1
    print("SELFTEST PASS (%d checks)" % c.n)
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="Cited-domains helper; see the module docstring for the quoted-path command.")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--corpus", help="path to citation_corpus.csv (required)")
    ap.add_argument("--start", help="first date_utc day, YYYY-MM-DD (required)")
    ap.add_argument("--end", help="last date_utc day, YYYY-MM-DD, inclusive (required)")
    ap.add_argument("--out-dir", help="output directory for FINDINGS.md and top_domains.csv (required)")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    for name in ("corpus", "start", "end", "out_dir"):
        if not getattr(a, name):
            ap.error("--%s is required" % name.replace("_", "-"))
    res = run(a.corpus, a.start, a.end, a.out_dir)
    print("analyzed answers overall: %d (resolved: %d)" % (res["overall_n"], res["resolved_n"]))
    for e in res["engines"]:
        d = res["den"][e]
        print("%s rows=%d failed=%d not_failed=%d empty=%d analyzed=%d first=%s last=%s" % (
            e, d["rows"], d["failed"], d["not_failed"], d["empty"], d["analyzed"], d["first"], d["last"]))
    print("top 20 domains:")
    for r in res["top"]:
        print("%2d %-28s %-34s %6.1f%% (%d/%d) citations=%d" % (
            r["rank"], r["domain"], r["type"], 100.0 * r["share_overall"], r["answers_citing"],
            r["answers_n"], r["citations_total"]))
    print("type shares (overall, over resolved answers):")
    for t in res["types"]:
        print("  %-38s %6.1f%% (%d/%d)" % (t["type"], 100.0 * t["share_overall"], t["answers_overall"], t["n_overall"]))
    print("namebeam answers=%d urls=%d malformed_urls_skipped=%d" % (res["nb_answers"], res["nb_urls"], res["malformed"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
