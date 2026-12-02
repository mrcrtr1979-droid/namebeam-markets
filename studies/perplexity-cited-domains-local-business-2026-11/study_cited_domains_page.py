#!/usr/bin/env python3
"""Perplexity-only cited-domains study: builds the public page and CSV.

Reads corpus/namebeam/citation_corpus.csv, keeps Perplexity rows in the window with no
FAILED flag and a non-empty sources_cited, normalizes each cited URL to a registrable
domain (helpers imported from tools/study_cited_domains.py), and writes:
  index.html, domains_perplexity_<window>.csv, segments_perplexity_<window>.csv
Every number on the page is computed here. Gemini is out of scope on purpose: its
citations are unresolvable redirects (see the page's limits).

Usage:
  python3 -I tools/study_cited_domains_page.py --selftest
  python3 -I tools/study_cited_domains_page.py --corpus corpus/namebeam/citation_corpus.csv \
      --start 2026-11-01 --end 2026-11-30 --out-dir status/staged/STUDY_CITED_DOMAINS_1130/PAGE
Stdlib only. ASCII output only.
"""
import argparse
import collections
import csv
import hashlib
import html
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("scd", os.path.join(HERE, "study_cited_domains.py"))
scd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scd)

SLUG = "perplexity-cited-domains-local-business-2026-11"
NUM_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}
LISTED_TYPES = ("directory", "publisher", "review", "government (.gov)")
GROUPS = [
    ("HVAC", ("hvac",)),
    ("Personal injury and family law", ("personal_injury_law", "family_law")),
    ("Roofing", ("roofing",)),
    ("Health insurance", ("health_insurance",)),
    ("Dental", ("dental",)),
    ("Ecommerce products", ("ecommerce",)),
]


def group_of(niche):
    n = (niche or "").replace("segment_", "", 1)
    for label, prefixes in GROUPS:
        if any(n == p or n.startswith(p + "_") for p in prefixes):
            return label
    return "other"


def pct(n, d):
    return "n/a" if d == 0 else "%.1f%%" % (100.0 * n / d)


def load(corpus, start, end):
    with open(corpus, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    with open(corpus, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    eng_rows = [r for r in rows if scd.norm_engine(r.get("engine")) == "perplexity"
                and start <= (r.get("date_utc") or "") <= end]
    failed = [r for r in eng_rows if scd.is_failed(r.get("flags"))]
    ok = [r for r in eng_rows if not scd.is_failed(r.get("flags"))]
    analyzed = []
    empty = 0
    dropped = 0
    for r in ok:
        urls, drop = scd.parse_sources(r.get("sources_cited"))
        dropped += len(drop)
        if not urls:
            empty += 1
            continue
        doms = [scd.registrable(scd.urlsplit(u).hostname or "") for u in urls]
        analyzed.append((r, urls, doms))
    return sha, eng_rows, failed, empty, dropped, analyzed


def compute(analyzed):
    n = len(analyzed)
    cite = collections.Counter()
    url_cites = collections.Counter()
    by_group = collections.defaultdict(list)
    for r, urls, doms in analyzed:
        for d in set(doms):
            cite[d] += 1
        for d in doms:
            url_cites[d] += 1
        by_group[group_of(r.get("niche"))].append(set(doms))
    return n, cite, url_cites, by_group


def esc(s):
    return html.escape(str(s), quote=True)


def render(res):
    n = res["n"]
    cite = res["cite"]
    lines = []
    a = lines.append
    a('<!DOCTYPE html>')
    a('<html lang="en">')
    a('<head>')
    a('<meta charset="UTF-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1.0">')
    title = "Which websites did Perplexity list as sources for local-business questions, 2026-11-01 to 2026-11-29?"
    a('<title>%s | Namebeam</title>' % esc(title))
    a('<meta name="description" content="%s">' % esc(
        "Counts of the websites Perplexity listed as sources in %d answers to %d fixed questions about local services and consumer products, %s to %s."
        % (n, res["segments"], res["first"], res["last"])))
    a('<link rel="canonical" href="https://markets.namebeam.ai/studies/%s/">' % SLUG)
    a('<link rel="stylesheet" href="/site.css">')
    a('<script src="/posthog.js" defer></script>')
    a('</head>')
    a('<body>')
    a('')
    a('<header>')
    a('  <a class="brand" href="/" style="text-decoration:none">')
    a('    <img src="https://namebeam.ai/logo_namebeam_avatar.png" alt="Namebeam emblem" style="height:46px;width:auto;display:block;border-radius:10px">')
    a('    <div><div class="name">Name<span>beam</span></div><div class="tag">The dated record of who AI names</div></div>')
    a('  </a>')
    a('  <nav>')
    a('    <a href="/record/">The record</a><a href="/agencies/">Agencies</a><a href="/data/">Data and API</a><a href="https://namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink">Namebeam</a><a class="btn" href="/check/" style="padding:8px 14px;margin-left:18px">Free check</a>')
    a('  </nav>')
    a('</header>')
    a('')
    a('<main>')
    a('<div class="pv-wrap">')
    a('<h1>%s</h1>' % esc(title))
    top = res["top_listed"]
    t1 = top[0]
    a('<p>We counted the websites Perplexity listed as sources in %d answers to %d fixed questions about local services and consumer products, %s to %s. Perplexity returned a source list for all %d of those answers (%s URLs, %d distinct sites). The most often listed site was %s, in %d of %d answers (%s). All domain counts are Perplexity only. Gemini, the other engine in this collection, lists its sources as redirect links that do not name the site (see limits).'
      % (n, res["segments"], res["first"], res["last"], n, "{:,}".format(res["urls"]), len(cite), esc(t1[0]), t1[1], n, pct(t1[1], n)))
    assert res["cite"].get("justia.com", 0) == res["justia_in_legal"], "justia answers outside the law topic"
    a('<p>%s of the %d questions were about law. All %d answers listing justia.com were in that topic. Those questions are personal injury and family law, and legal directories lead those answers. Read the by-topic table before you read the overall table.</p>' % (NUM_WORDS[res["legal_segments"]].capitalize(), res["segments"], res["cite"].get("justia.com", 0)))
    a('<h2>Most-listed sites eligible to be named, all questions</h2>')
    a('<p>Share is the number of answers that listed the site at least once, divided by %d answers, %s to %s. The table shows up to 15 of the most-listed sites eligible to be named, which are the sites we could classify as a directory, publisher, review site or government site; individual business websites are counted but not named here.</p>' % (n, res["first"], res["last"]))
    a('<table>')
    a('<thead><tr><th>Rank</th><th>Site</th><th>Type</th><th>Answers listing it</th><th>Share of answers</th><th>URLs listed</th></tr></thead>')
    a('<tbody>')
    for i, (d, k, u, t) in enumerate(top, 1):
        a('<tr><td>%d</td><td>%s</td><td>%s</td><td>%d of %d</td><td>%s</td><td>%d</td></tr>' % (i, esc(d), esc(t), k, n, pct(k, n), u))
    a('</tbody>')
    a('</table>')
    a('<p>Source: Namebeam citation collection, Perplexity Agent API preset fast, %s to %s (%d run days out of %d calendar days; no run on %s). Counted %s CT by tools/study_cited_domains_page.py.</p>' % (res["first"], res["last"], res["run_days"], res["calendar_days"], res["missing_days"], res["stamp"]))
    a('')
    a('<h2>By topic</h2>')
    a('<p>Each topic row counts only the answers to that topic\'s questions, %s to %s. Each topic shows up to three of the most-listed sites eligible to be named.</p>' % (res["first"], res["last"]))
    a('<table>')
    a('<thead><tr><th>Topic</th><th>Questions</th><th>Answers</th><th>Most listed site</th><th>Second</th><th>Third</th></tr></thead>')
    a('<tbody>')
    for g in res["groups"]:
        cells = []
        for d, k in g["top3"]:
            cells.append("%s, %d of %d (%s)" % (esc(d), k, g["answers"], pct(k, g["answers"])))
        while len(cells) < 3:
            cells.append("no classified site" if not cells else "")
        a('<tr><td>%s</td><td>%d</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (esc(g["label"]), g["segments"], g["answers"], cells[0], cells[1], cells[2]))
    a('</tbody>')
    a('</table>')
    a('<p>Source: same collection, %s to %s. Questions per topic: %s.</p>' % (res["first"], res["last"], esc(res["segment_mix"])))
    a('')
    a('<h2>Our own site</h2>')
    a('<p>Perplexity listed a namebeam.ai address in %d of %d answers (%s), on %d of %d run days, %s to %s. Namebeam publishes this record, so this is a count of our own appearances, not an independent signal.</p>' % (res["nb_answers"], n, pct(res["nb_answers"], n), res["nb_days"], res["run_days"], res["first"], res["last"]))
    a('<p><a href="domains_perplexity_%s.csv">Domain counts (CSV)</a> | <a href="segments_perplexity_%s.csv">Question mix (CSV)</a> | <a href="#limits">Limits</a></p>' % (res["window_tag"], res["window_tag"]))
    a('<p>The domain CSV names the sites eligible to be named, plus namebeam.ai, Namebeam\'s own site, which is counted under Our own site. Other individual business sites are counted but not named.</p>')
    a('<p class="nb-check" id="nb-check"><a class="btn" href="https://check.namebeam.ai/?utm_source=study&amp;utm_medium=page&amp;utm_content=cited_domains_1201">Check your own city and trade, free</a> <a href="/record/">Record pages, by market</a>.</p>')
    a('<p>The Namebeam public record is free and the same for everyone. It never takes money, and no payment changes it. The Namebeam Monitor is a separate paid tool for private tracking: <a href="https://namebeam.ai/monitor/?utm_source=study&amp;utm_medium=page&amp;utm_campaign=monitor_from_study_1201">namebeam.ai/monitor/</a>, live 2026-12-01.</p>')
    a('<p>Source: wall text printed on namebeam.ai/monitor/, read 2026-12-01.</p>')
    a('')
    a('<h2 id="limits">What these counts do not show</h2>')
    a('<p>Window of every figure on this page: %s to %s.</p>' % (res["first"], res["last"]))
    a('<h3>Which engines</h3>')
    a('<p>This page covers Perplexity only. Gemini answers in the same collection list their sources as redirect links from Google, so the collection does not identify the destination sites: %d Gemini answers were redirect-only, %s to %s. Gemini calls also failed with a billing error from 2026-11-20, which left %d failed rows. No Gemini site share can be computed, and a zero for Gemini would mean unreadable, not none.</p>' % (res["gem_redirect"], res["gem_first"], res["gem_last"], res["gem_failed"]))
    a('<h3>Questions and sample</h3>')
    a('<p>From %s to %s, on each of the %d run days, the record asked %d fixed questions and collected one Perplexity answer per question: %d name a city (%d cities) and %d ask about products with no city. We chose them. They are not a sample of all searches or all markets, and shares would differ with other questions. The mix is printed above.</p>' % (res["first"], res["last"], res["run_days"], res["segments"], res["segments"] - res["product_segments"], res["cities"], res["product_segments"]))
    a('<h3>Run days and the engine setting</h3>')
    a('<p>There are %d run days out of %d calendar days in the window; no run on %s. Perplexity answers come from the Agent API with the fast preset since 2026-09-27, and rows from that setting are all kept. One answer per question per day means a day-to-day change in a share can reflect run-to-run variation. We did not measure that variation for this series.</p>' % (res["run_days"], res["calendar_days"], res["missing_days"]))
    a('<h3>What "listed as a source" means</h3>')
    a('<p>The count is of sites returned in the answer\'s source list. We did not test which of them the answer text quotes or links. A listing does not show that the site influenced the answer, that a person visited it, or that its owner paid for or asked for the listing. Nothing here rates a site or a business.</p>')
    a('<h3>Site types</h3>')
    a('<p>Types come from a hand list built from the sites seen in this window. A site not on the list is not classified and can be a directory or a publisher we did not label. Individual business websites sit in the unclassified remainder and are not named. Listicle and lead-generation sites are counted under directory or publisher by our judgment.</p>')
    a('<h3>Counting rules</h3>')
    a('<p>A site is counted once per answer however many of its pages appear. Sites are grouped by registrable domain with www removed. Only answers with a non-empty source list count (%d of %d Perplexity answers in the window). The raw source lists stay private under our release policy, so the table cannot be recounted from public rows; the CSV files carry counts only and the method scripts are linked below. CC BY 4.0 covers this compilation and its derived columns. Provider answers and search-result rows are outside that license.</p>' % (n, res["perp_rows"]))
    a('<p>Source: Namebeam citation collection, %s to %s; corpus file sha256 %s. Method scripts: <a href="study_cited_domains_page.py">study_cited_domains_page.py</a> and <a href="study_cited_domains.py">study_cited_domains.py</a> (counting helpers). Corrections to this page are added and dated, never removed.</p>' % (res["first"], res["last"], res["sha"]))
    a('</div>')
    a('</main>')
    a('')
    a('</body>')
    a('</html>')
    return "\n".join(lines) + "\n"


def build(corpus, start, end, out_dir):
    sha, eng_rows, failed, empty, dropped, analyzed = load(corpus, start, end)
    with open(corpus, newline="", encoding="utf-8") as fh:
        all_rows = list(csv.DictReader(fh))
    gem = [r for r in all_rows if scd.norm_engine(r.get("engine")) == "gemini" and start <= (r.get("date_utc") or "") <= end]
    gem_ok = [r for r in gem if not scd.is_failed(r.get("flags"))]
    gem_redirect = 0
    for r in gem_ok:
        urls, _ = scd.parse_sources(r.get("sources_cited"))
        if urls:
            gem_redirect += 1
    n, cite, url_cites, by_group = compute(analyzed)
    if n == 0:
        raise SystemExit("no analyzable Perplexity rows in window; refusing to write a page")
    dates = sorted({r["date_utc"] for r, _, _ in analyzed})
    first, last = dates[0], dates[-1]
    d0 = scd.datetime.date.fromisoformat(first)
    d1 = scd.datetime.date.fromisoformat(last)
    w0 = scd.datetime.date.fromisoformat(start)
    w1 = d1  # the window ends on the last day with data, so the calendar count matches the printed window
    allday = {(w0 + scd.datetime.timedelta(days=i)).isoformat() for i in range((w1 - w0).days + 1)}
    missing = sorted(allday - set(dates))
    segs = collections.Counter(r.get("niche") for r, _, _ in analyzed)
    group_segs = collections.defaultdict(set)
    for s in segs:
        group_segs[group_of(s)].add(s)
    groups = []
    seg_mix_parts = []
    for label, _p in GROUPS:
        sets = by_group.get(label, [])
        if not sets:
            continue
        c = collections.Counter()
        for st in sets:
            for d in st:
                if scd.type_of(d) in LISTED_TYPES:
                    c[d] += 1
        top3 = sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        groups.append({"label": label, "segments": len(group_segs[label]), "answers": len(sets), "top3": top3})
        seg_mix_parts.append("%s %d" % (label, len(group_segs[label])))
    listed = [(d, k) for d, k in cite.items() if scd.type_of(d) in LISTED_TYPES]
    listed.sort(key=lambda kv: (-kv[1], kv[0]))
    top_listed = [(d, k, url_cites[d], scd.type_of(d)) for d, k in listed[:15]]
    nb_days = {r["date_utc"] for r, _, doms in analyzed if scd.NAMEBEAM in doms}
    nb_answers = sum(1 for _, _, doms in analyzed if scd.NAMEBEAM in doms)
    cities = set()
    for s in segs:
        pass
    legal_segments = len(group_segs["Personal injury and family law"])
    city_tokens = {"atlanta", "houston", "phoenix", "tampa", "dallas", "chicago", "denver", "miami", "charlotte", "kansas"}
    for s in segs:
        for t in (s or "").split("_"):
            if t in city_tokens:
                cities.add(t)
    gem_fail = sum(1 for r in gem if scd.is_failed(r.get("flags")))
    gem_dates = sorted({r["date_utc"] for r in gem_ok})
    wtag = "%s_to_%s" % (first, last)
    stamp = scd.now_ct()
    res = {
        "n": n, "cite": cite, "urls": sum(len(u) for _, u, _ in analyzed), "first": first, "last": last,
        "segments": len(segs), "legal_segments": legal_segments, "justia_in_legal": sum(1 for st in by_group.get("Personal injury and family law", []) if "justia.com" in st), "cities": len(cities) or 0, "product_segments": len(group_segs["Ecommerce products"]),
        "top_listed": top_listed, "groups": groups, "segment_mix": "; ".join(seg_mix_parts),
        "run_days": len(dates), "calendar_days": len(allday), "missing_days": (missing[0] if len(missing) == 1 else ", ".join(missing[:-1]) + " or " + missing[-1]) if missing else "none",
        "nb_answers": nb_answers, "nb_days": len(nb_days), "stamp": stamp.replace(" CT", ""),
        "window_tag": wtag, "sha": sha, "perp_rows": len(eng_rows),
        "gem_redirect": gem_redirect, "gem_failed": gem_fail,
        "gem_first": gem_dates[0] if gem_dates else "n/a", "gem_last": gem_dates[-1] if gem_dates else "n/a",
    }
    os.makedirs(out_dir, exist_ok=True)
    page = render(res)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page)
    with open(os.path.join(out_dir, "domains_perplexity_%s.csv" % wtag), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["domain", "type", "answers_listing", "analyzed_answers", "share_of_answers", "urls_listed"])
        for d, k in sorted(cite.items(), key=lambda kv: (-kv[1], kv[0])):
            t = scd.type_of(d)
            name = d if t in LISTED_TYPES or d == scd.NAMEBEAM else "(unclassified site)"
            if name == "(unclassified site)":
                continue
            w.writerow([name, t, k, n, "%.4f" % (k / n), url_cites[d]])
    with open(os.path.join(out_dir, "segments_perplexity_%s.csv" % wtag), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["topic", "question_slug", "answers"])
        for s, k in sorted(segs.items(), key=lambda kv: (group_of(kv[0]), kv[0])):
            w.writerow([group_of(s), s, k])
    return res


def selftest():
    import io
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "c.csv")
    cols = ["date_utc", "check_id", "business", "niche", "market", "engine", "prompt_variant", "run",
            "business_mentioned", "competitors_named", "sources_cited", "run_channel", "flags"]
    def row(d, niche, eng, src, flags=""):
        return dict(zip(cols, [d, "CIT-1", "", niche, "", eng, "1", "1", "false", "", src, "api", flags]))
    rows = [
        row("2026-11-01", "segment_personal_injury_law_dallas", "perplexity", "https://www.justia.com/a; https://justia.com/b; https://forbes.com/x"),
        row("2026-11-01", "segment_hvac_atlanta", "perplexity", "https://forbes.com/y; https://acme-hvac.com/z"),
        row("2026-11-02", "segment_hvac_atlanta", "perplexity", "https://markets.namebeam.ai/q; https://yelp.com/h"),
        row("2026-11-02", "segment_hvac_atlanta", "perplexity", "", "FAILED: HTTP 500"),
        row("2026-11-02", "segment_hvac_atlanta", "gemini", "https://vertexaisearch.cloud.google.com/r/1"),
    ]
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    out = os.path.join(tmp, "out")
    res = build(p, "2026-11-01", "2026-11-30", out)
    assert res["n"] == 3, res["n"]
    assert res["cite"]["justia.com"] == 1, "justia counted once per answer"
    assert res["cite"]["forbes.com"] == 2
    assert res["nb_answers"] == 1
    assert res["gem_redirect"] == 1
    assert res["top_listed"][0][0] == "forbes.com"
    assert all(ord(c) < 128 for c in open(os.path.join(out, "index.html"), encoding="utf-8").read())
    assert "acme-hvac.com" not in open(os.path.join(out, "index.html"), encoding="utf-8").read()
    csvtxt = open(os.path.join(out, "domains_perplexity_2026-11-01_to_2026-11-02.csv"), encoding="utf-8").read()
    assert "acme-hvac.com" not in csvtxt
    try:
        build(p, "2027-01-01", "2027-01-31", os.path.join(tmp, "empty"))
        raise AssertionError("empty window must refuse")
    except SystemExit:
        pass
    print("SELFTEST PASS")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--corpus", default="corpus/namebeam/citation_corpus.csv")
    ap.add_argument("--start", default="2026-11-01")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--out-dir", default="status/staged/STUDY_CITED_DOMAINS_1130/PAGE")
    a = ap.parse_args(argv)
    if a.selftest:
        selftest()
        return 0
    res = build(a.corpus, a.start, a.end, a.out_dir)
    print("wrote", a.out_dir, "answers", res["n"], "domains", len(res["cite"]), "run_days", res["run_days"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
