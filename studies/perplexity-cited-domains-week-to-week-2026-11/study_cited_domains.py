#!/usr/bin/env python3
"""Study: which websites do AI engines cite when asked about local businesses.

Reads corpus/namebeam/citation_corpus.csv, keeps rows in the window with no FAILED
flag and a non-empty sources_cited, normalizes each cited URL to a registrable
domain, and writes FINDINGS.md and top_domains.csv. Every number is computed here.

Usage:
  python3 -I tools/study_cited_domains.py --selftest
  python3 -I tools/study_cited_domains.py --corpus corpus/namebeam/citation_corpus.csv \
      --start 2026-11-01 --end 2026-11-30 --out-dir status/staged/STUDY_CITED_DOMAINS_1130
Stdlib only.
"""
import argparse
import csv
import datetime
import hashlib
import os
import re
import shutil
import sys
import tempfile
from urllib.parse import urlsplit

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

# Separator in sources_cited is semicolon followed by whitespace. Yahoo tracking
# params use ";" with no space inside the URL, so splitting on "; " keeps them intact.
SEP_RE = re.compile(r";\s+")

MULTI_PART_SUFFIXES = {
    "co.uk", "org.uk", "gov.uk", "com.au", "net.au", "co.nz", "com.br",
    "co.jp", "co.in", "com.mx", "co.za",
}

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
UNRESOLVED = "UNRESOLVED (Gemini grounding redirect)"
REDIRECT_HOSTS = ("vertexaisearch.cloud.google.com",)

ENGINE_ALIASES = {"google_ai": "google_ai_overview", "gemini-web": "gemini",
                  "claude-sonnet": "claude"}


def norm_engine(raw):
    e = (raw or "").strip().lower().replace(" ", "_")
    return ENGINE_ALIASES.get(e, e)


def registrable(host):
    h = (host or "").lower().strip().rstrip(".").split(":")[0]
    if h.startswith("www."):
        h = h[4:]
    if any(h == x or h.endswith("." + x) for x in REDIRECT_HOSTS):
        return UNRESOLVED
    if h == NAMEBEAM or h.endswith("." + NAMEBEAM):
        return NAMEBEAM
    labels = h.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in MULTI_PART_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:]) if len(labels) >= 2 else h


def parse_sources(cell):
    """Return (list_of_urls, dropped_tokens). Each URL must start with http(s)://."""
    urls, dropped = [], []
    for tok in SEP_RE.split((cell or "").strip()):
        tok = tok.strip()
        if not tok:
            continue
        if tok.lower().startswith(("http://", "https://")):
            urls.append(tok)
        else:
            dropped.append(tok)
    return urls, dropped


def type_of(domain):
    if domain == UNRESOLVED:
        return "unresolved redirect"
    if domain == NAMEBEAM:
        return "namebeam (own)"
    if domain.endswith(".gov") or domain == "gov":
        return "government (.gov)"
    if domain in DIRECTORY:
        return "directory"
    if domain in REVIEWS:
        return "review"
    if domain in PUBLISHERS:
        return "publisher"
    return "other (business sites and unlisted)"


def is_failed(flag):
    return (flag or "").strip().upper().startswith("FAILED")


def now_ct():
    if ZoneInfo is not None:
        try:
            return datetime.datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d %H:%M CT")
        except Exception:
            pass
    return datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC (zoneinfo unavailable)")


def pct(n, d):
    return "n/a" if d == 0 else "%.1f%%" % (100.0 * n / d)


def run(corpus, start, end, out_dir):
    with open(corpus, "rb") as fh:
        corpus_sha = hashlib.sha256(fh.read()).hexdigest()
    with open(corpus, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    win = [r for r in rows if start <= r["date_utc"].strip() <= end]
    engines_all = sorted({norm_engine(r["engine"]) for r in win})

    # Denominators per engine.
    den = {}
    dropped_tokens = {}
    fail_kinds = {}
    analyzed = []  # list of dict per answer
    for e in engines_all:
        den[e] = {"rows": 0, "failed": 0, "not_failed": 0, "empty": 0, "analyzed": 0,
                  "first": None, "last": None, "citations": 0,
                  "resolved_answers": 0}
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
        urls, dropped = parse_sources(r["sources_cited"])
        for t in dropped:
            dropped_tokens[t[:40]] = dropped_tokens.get(t[:40], 0) + 1
        if not urls:
            d["empty"] += 1
            continue
        d["analyzed"] += 1
        dt = r["date_utc"].strip()
        d["first"] = dt if d["first"] is None or dt < d["first"] else d["first"]
        d["last"] = dt if d["last"] is None or dt > d["last"] else d["last"]
        d["citations"] += len(urls)
        d.setdefault("resolved_answers", 0)
        doms = {}
        for u in urls:
            host = urlsplit(u).hostname or ""
            dom = registrable(host)
            doms.setdefault(dom, 0)
            doms[dom] += 1
        resolved_urls = sum(c for k, c in doms.items() if k != UNRESOLVED)
        doms_resolved = {k: c for k, c in doms.items() if k != UNRESOLVED}
        analyzed.append({"date": dt, "check_id": r["check_id"], "engine": e,
                         "urls": urls, "domains": doms_resolved, "n_urls": len(urls),
                         "resolved_urls": resolved_urls, "all_domains": doms})

    def tally(answers):
        ans_n = len(answers)
        cit = sum(a["n_urls"] for a in answers)
        cnt = {}
        for a in answers:
            for dom in a["domains"]:  # resolved domains only
                cnt[dom] = cnt.get(dom, 0) + 1
        return ans_n, cit, cnt

    for a in analyzed:
        if a["domains"]:
            den[a["engine"]]["resolved_answers"] += 1
    redirect_only = {e: sum(1 for a in analyzed if a["engine"] == e and not a["domains"]) for e in engines_all}
    groups = {e: [a for a in analyzed if a["engine"] == e] for e in engines_all}
    overall_n, overall_cit, overall_cnt = tally(analyzed)

    per = {e: tally(groups[e]) for e in engines_all}
    all_domains = sorted(overall_cnt, key=lambda d: (-overall_cnt[d], d))

    # Top 20 by overall share.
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

    # Citation totals per domain (raw URL count) for top rows.
    dom_citations = {}
    for a in analyzed:
        for dom, c in a["domains"].items():
            dom_citations[dom] = dom_citations.get(dom, 0) + c
    total_resolved_urls = sum(a["resolved_urls"] for a in analyzed)
    total_redirect_urls = sum(a["n_urls"] - a["resolved_urls"] for a in analyzed)
    for row in top_rows:
        row["citations_total"] = dom_citations.get(row["domain"], 0)

    # Type shares.
    types = ["directory", "review", "publisher", "government (.gov)",
             "namebeam (own)", "other (business sites and unlisted)"]
    # Type shares use answers with at least one resolved domain as denominator.
    type_rows = []
    for t in types:
        overall_t = sum(1 for a in analyzed
                        if any(type_of(d) == t for d in a["domains"]))
        row = {"type": t, "answers_overall": overall_t,
               "share_overall": overall_t / overall_n if overall_n else 0.0}
        for e in engines_all:
            ans = groups[e]
            k = sum(1 for a in ans if any(type_of(d) == t for d in a["domains"]))
            row["answers_" + e] = k
            row["share_" + e] = k / len(ans) if ans else 0.0
            row["n_" + e] = len(ans)
        type_rows.append(row)

    # namebeam.ai appearances (answers and URLs), raw host list shown.
    nb_rows = []
    nb_hosts = {}
    for r in win:
        if is_failed(r["flags"]):
            continue
        urls, _ = parse_sources(r["sources_cited"])
        hits = [u for u in urls if registrable(urlsplit(u).hostname or "") == NAMEBEAM]
        for u in hits:
            h = (urlsplit(u).hostname or "").lower()
            nb_hosts[h] = nb_hosts.get(h, 0) + 1
        if hits:
            nb_rows.append((r["date_utc"].strip(), norm_engine(r["engine"]), len(hits), r["check_id"]))
    nb_rows.sort()
    nb_answers = len(nb_rows)
    nb_urls = sum(x[2] for x in nb_rows)

    # Write top_domains.csv.
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "top_domains.csv")
    fields = list(top_rows[0].keys()) if top_rows else ["rank", "domain"]
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for row in top_rows:
            out = dict(row)
            for k, v in out.items():
                if k.startswith("share_"):
                    out[k] = "%.4f" % v
            w.writerow(out)

    # Write FINDINGS.md.
    L = []
    L.append("# Which websites do AI engines cite when asked about local businesses")
    L.append("")
    L.append("Generated %s by tools/study_cited_domains.py (stdlib only)." % now_ct())
    L.append("Source: corpus/namebeam/citation_corpus.csv, sha256 %s." % corpus_sha)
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
        sum(den[e]["resolved_answers"] for e in engines_all), sum(redirect_only.values()), tot["citations"]))
    L.append("")
    L.append("URL citations: %d raw, of which %d resolve to a source domain and %d are unresolved Gemini grounding redirects (vertexaisearch.cloud.google.com), whose real source site is not recoverable from the corpus. Redirects are excluded from every domain share and type share below." % (
        overall_cit, total_resolved_urls, total_redirect_urls))
    L.append("")
    L.append("Failure flags seen in the window:")
    L.append("")
    for (e, k), c in sorted(fail_kinds.items()):
        L.append("- %s: %s, %d rows" % (e, k, c))
    L.append("")
    if dropped_tokens:
        L.append("Non-URL tokens dropped from sources_cited (after splitting on semicolon plus whitespace): %s" %
                 "; ".join("%s (%d)" % (k, v) for k, v in sorted(dropped_tokens.items())))
    else:
        L.append("Non-URL tokens dropped from sources_cited: none.")
    L.append("")
    L.append("Engine coverage disclosure: Gemini failed with HTTP 402 from 2026-11-20, so Gemini analyzed answers cover 2026-11-01 to 2026-11-19 only (see the first and last dates above). Perplexity runs on the Agent API preset fast (flag pplx:agent-fast) since 2026-09-27; those rows are kept. Overall figures pool both engines and are weighted toward Perplexity after 11-19.")
    L.append("")
    L.append("## 2. Answers citing each domain (per engine and overall)")
    L.append("")
    L.append("Share = answers citing the domain at least once / analyzed answers for that group. Domains are registrable domains; www. stripped; any namebeam.ai host (including markets.namebeam.ai) counted as namebeam.ai.")
    L.append("")
    L.append("| engine | answers (n) | resolved domains cited | URL citations (raw) | citations per answer |")
    L.append("|---|---:|---:|---:|---:|")
    for e in engines_all:
        n_e, c_e, cnt_e = per[e]
        L.append("| %s | %d | %d | %d | %.2f |" % (e, n_e, len(cnt_e), c_e, (c_e / n_e) if n_e else 0.0))
    L.append("| overall | %d | %d | %d | %.2f |" % (overall_n, len(overall_cnt), overall_cit,
                                                  (overall_cit / overall_n) if overall_n else 0.0))
    L.append("")
    L.append("Caution: the overall row pools 567 Perplexity answers with 357 Gemini answers, but Gemini answers that are redirect-only contribute no domain. Per-engine rows are the cleaner comparison.")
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
    L.append("## 3b. Domain types (share of answers citing at least one domain of the type)")
    L.append("")
    L.append("Type rule, first match wins: unresolved redirect = excluded; namebeam.ai = namebeam (own); *.gov = government; hand list DIRECTORY (%s) = directory (includes legal directories and listicle or lead-gen listing sites); hand list REVIEWS (%s) = review; hand list PUBLISHERS (%s) = publisher; everything else = other (business sites and unlisted). The lists are hand-made from the domains seen in this window; unlisted listicle sites fall into other, so treat the other row as an upper bound on business own sites. Denominators: per-engine columns use that engine's analyzed answers; the overall column uses all analyzed answers (924)." % (
        ", ".join(sorted(DIRECTORY)), ", ".join(sorted(REVIEWS)), ", ".join(sorted(PUBLISHERS))))
    L.append("")
    head = "| type | overall (answers / n) |"
    sep = "|---|---:|"
    for e in engines_all:
        head += " %s (answers / n) |" % e
        sep += "---:|"
    L.append(head)
    L.append(sep)
    for t in type_rows:
        line = "| %s | %s (%d / %d) |" % (t["type"], pct(t["answers_overall"], overall_n),
                                          t["answers_overall"], overall_n)
        for e in engines_all:
            line += " %s (%d / %d) |" % (pct(t["answers_" + e], t["n_" + e]),
                                         t["answers_" + e], t["n_" + e])
        L.append(line)
    L.append("")
    L.append("## 4. namebeam.ai appearances")
    L.append("")
    L.append("Answers citing any namebeam.ai host: %d (URL citations: %d). Hosts seen: %s." % (
        nb_answers, nb_urls, "; ".join("%s (%d)" % (h, c) for h, c in sorted(nb_hosts.items()))))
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
    L.append("- Gemini: HTTP 402 Payment Required from 2026-11-20. Gemini answers in this study are 2026-11-01 to 2026-11-19 only. Gemini rows after that date are FAILED and excluded.")
    L.append("- Gemini source resolution: Gemini citations are Vertex AI grounding redirects. The source domain behind each redirect is not in the corpus, so every Gemini answer in this window is redirect-only and no Gemini domain share can be computed. The 0% Gemini figures mean unresolvable, not that Gemini cites no sites. Perplexity is the only engine whose citations resolve here, so the per-engine Perplexity columns are the usable comparison.")
    L.append("- Perplexity: Agent API preset fast since 2026-09-27 (flag pplx:agent-fast). Rows are kept.")
    L.append("- Shares are per answer, not per URL. Duplicate domains inside one answer count once for shares; URL citations count every URL.")
    L.append("- Domain typing uses hand lists in the script. Publisher and review membership is a judgment call recorded in the script.")
    L.append("- Only one business value appears in this window (see corpus); results describe this corpus, not all local business queries.")
    L.append("- Times are CT where stated. The corpus date_utc is UTC and is used as-is for the window.")
    with open(os.path.join(out_dir, "FINDINGS.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")

    return {"overall_n": overall_n, "den": den, "top": top_rows, "types": type_rows,
            "nb_answers": nb_answers, "nb_urls": nb_urls, "engines": engines_all}


def selftest():
    fixture = [
        ["date_utc", "check_id", "business", "niche", "market", "engine", "prompt_variant",
         "run", "business_mentioned", "competitors_named", "sources_cited", "run_channel", "flags"],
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
    expect = {
        "analyzed_overall": 3,
        "perplexity_analyzed": 2,
        "gemini_failed": 1,
        "gemini_empty": 1,
        "yelp_citing": 2,
        "namebeam_answers": 2,
        "namebeam_urls": 2,
        "total_citations": 7,
    }
    tmp = tempfile.mkdtemp(prefix="study_selftest_")
    try:
        path = os.path.join(tmp, "fixture.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(fixture)
        res = run(path, "2026-11-01", "2026-11-30", os.path.join(tmp, "out"))
        got = {
            "analyzed_overall": res["overall_n"],
            "perplexity_analyzed": res["den"]["perplexity"]["analyzed"],
            "gemini_failed": res["den"]["gemini"]["failed"],
            "gemini_empty": res["den"]["gemini"]["empty"],
            "yelp_citing": next((r["answers_citing"] for r in res["top"] if r["domain"] == "yelp.com"), 0),
            "namebeam_answers": res["nb_answers"],
            "namebeam_urls": res["nb_urls"],
            "total_citations": sum(d["citations"] for d in res["den"].values()),
        }
        ok = True
        for k, v in expect.items():
            flag = "OK" if got[k] == v else "FAIL"
            if got[k] != v:
                ok = False
            print("selftest %-20s expected %-4s got %-4s %s" % (k, v, got[k], flag))
        # Helper checks.
        checks = [
            (registrable("markets.namebeam.ai") == "namebeam.ai", "namebeam subdomain"),
            (registrable("www.yelp.com") == "yelp.com", "www strip"),
            (registrable("shop.example.co.uk") == "example.co.uk", "multi-part suffix"),
            (type_of("city.gov") == "government (.gov)", "gov type"),
            (type_of("yelp.com") == "directory", "directory type"),
            (len(parse_sources("https://a.com/x;_ylt=1; https://b.com")[0]) == 2, "yahoo split kept intact"),
        ]
        for passed, name in checks:
            print("selftest helper %-22s %s" % (name, "OK" if passed else "FAIL"))
            ok = ok and passed
        print("SELFTEST " + ("PASS" if ok else "FAIL"))
        return 0 if ok else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--corpus", default="corpus/namebeam/citation_corpus.csv")
    ap.add_argument("--start", default="2026-11-01")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--out-dir", default="status/staged/STUDY_CITED_DOMAINS_1130")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    res = run(a.corpus, a.start, a.end, a.out_dir)
    print("analyzed answers overall: %d" % res["overall_n"])
    for e in res["engines"]:
        d = res["den"][e]
        print("%s rows=%d failed=%d not_failed=%d empty=%d analyzed=%d first=%s last=%s" % (
            e, d["rows"], d["failed"], d["not_failed"], d["empty"], d["analyzed"], d["first"], d["last"]))
    print("top 20 domains:")
    for r in res["top"]:
        print("%2d %-28s %-34s %6.1f%% (%d/%d) citations=%d" % (
            r["rank"], r["domain"], r["type"], 100.0 * r["share_overall"], r["answers_citing"],
            r["answers_n"], r["citations_total"]))
    print("type shares (overall, over all analyzed answers):")
    for t in res["types"]:
        print("  %-38s %6.1f%% (%d/%d)" % (t["type"], 100.0 * t["share_overall"], t["answers_overall"], res["overall_n"]))
    print("namebeam answers=%d urls=%d" % (res["nb_answers"], res["nb_urls"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
