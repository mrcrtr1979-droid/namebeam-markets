#!/usr/bin/env python3
"""Perplexity-only cited-domains study, by city and topic: builds the public page and CSV.

Reads corpus/namebeam/citation_corpus.csv, keeps Perplexity rows in the window with no
FAILED flag and a non-empty sources_cited (loader and helpers are imported from
tools/study_cited_domains_page.py and tools/study_cited_domains.py, not rewritten),
splits the city-named questions into city x topic cells, and writes:
  index.html, cell_counts_perplexity_<window>.csv
Every number on the page is computed here. Only sites typed directory, publisher, review
or government are named; individual business sites are counted, never named. A cell with
fewer than MIN_CELL answers prints no share ('too few answers'). Gemini is out of scope:
its sources are redirect links that do not name the destination site.

Usage:
  python3 -I tools/study_cited_domains_by_city.py --selftest
  python3 -I tools/study_cited_domains_by_city.py --corpus corpus/namebeam/citation_corpus.csv \
      --start 2026-11-01 --end 2026-11-30 --out-dir status/staged/STUDY_CITY_SITES_1202/PAGE
Stdlib only. ASCII output only.
"""
import collections
import csv
import datetime
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("scdp", os.path.join(HERE, "study_cited_domains_page.py"))
scdp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scdp)
scd = scdp.scd

SLUG = "perplexity-cited-domains-by-city-2026-11"
MIN_CELL = 20
LISTED_TYPES = scdp.LISTED_TYPES
GROUPS = [g for g in scdp.GROUPS if g[0] != "Ecommerce products"]
CITY_LABELS = {"kansas_city": "Kansas City"}
TOO_FEW = "too few answers"


def city_of(niche):
    """City label for a city-named question slug, else None (product questions name no city)."""
    n = (niche or "").replace("segment_", "", 1)
    for _label, prefixes in GROUPS:
        for p in prefixes:
            if n.startswith(p + "_"):
                rest = n[len(p) + 1:]
                return CITY_LABELS.get(rest, rest.replace("_", " ").title())
    return None


def group_of(niche):
    g = scdp.group_of(niche)
    return g if g != "Ecommerce products" else None


def compute_cells(analyzed):
    """Return {(city, topic): {"sets": [domain sets], "questions": set(niche)}}."""
    cells = collections.defaultdict(lambda: {"sets": [], "questions": set()})
    for r, _urls, doms in analyzed:
        city = city_of(r.get("niche"))
        topic = group_of(r.get("niche"))
        if city is None or topic is None:
            continue
        c = cells[(city, topic)]
        c["sets"].append(set(doms))
        c["questions"].add(r.get("niche"))
    return cells


def eligible_counts(sets):
    c = collections.Counter()
    for st in sets:
        for d in st:
            if scd.type_of(d) in LISTED_TYPES:
                c[d] += 1
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


def cell_table(cells):
    topic_order = {label: i for i, (label, _p) in enumerate(GROUPS)}
    out = []
    for (city, topic), c in sorted(cells.items(), key=lambda kv: (kv[0][0], topic_order[kv[0][1]])):
        ans = len(c["sets"])
        ranked = eligible_counts(c["sets"])
        out.append({"city": city, "topic": topic, "answers": ans, "questions": len(c["questions"]),
                    "printed": ans >= MIN_CELL, "ranked": ranked, "top3": ranked[:3]})
    return out


def build(corpus, start, end, out_dir):
    sha, eng_rows, _failed, _empty, _dropped, analyzed = scdp.load(corpus, start, end)
    with open(corpus, newline="", encoding="utf-8") as fh:
        all_rows = list(csv.DictReader(fh))
    gem = [r for r in all_rows if scd.norm_engine(r.get("engine")) == "gemini" and start <= (r.get("date_utc") or "") <= end]
    gem_ok = [r for r in gem if not scd.is_failed(r.get("flags"))]
    gem_redirect = sum(1 for r in gem_ok if scd.parse_sources(r.get("sources_cited"))[0])
    gem_failed_rows = [r for r in gem if scd.is_failed(r.get("flags"))]
    n = len(analyzed)
    if n == 0:
        raise SystemExit("no analyzable Perplexity rows in window; refusing to write a page")
    dates = sorted({r["date_utc"] for r, _, _ in analyzed})
    first, last = dates[0], dates[-1]
    w0 = datetime.date.fromisoformat(start)
    w1 = datetime.date.fromisoformat(last)
    allday = {(w0 + datetime.timedelta(days=i)).isoformat() for i in range((w1 - w0).days + 1)}
    missing = sorted(allday - set(dates))
    if not missing:
        miss_txt = "none"
    elif len(missing) == 1:
        miss_txt = missing[0]
    else:
        miss_txt = ", ".join(missing[:-1]) + " or " + missing[-1]
    cells = compute_cells(analyzed)
    table = cell_table(cells)
    city_answers = sum(len(c["sets"]) for c in cells.values())
    city_questions = len({q for c in cells.values() for q in c["questions"]})
    cities = sorted({k[0] for k in cells})
    all_questions = len({r.get("niche") for r, _, _ in analyzed})
    per_q = collections.Counter(r.get("niche") for r, _, _ in analyzed if city_of(r.get("niche")))
    gem_dates = sorted({r["date_utc"] for r in gem_ok})
    gem_fail_dates = sorted({r["date_utc"] for r in gem_failed_rows})
    sizes = sorted(per_q.values())
    res = {
        "n": n, "first": first, "last": last, "run_days": len(dates), "calendar_days": len(allday),
        "missing_days": miss_txt, "cells": table, "cities": cities, "city_answers": city_answers,
        "city_questions": city_questions, "all_questions": all_questions,
        "product_questions": all_questions - city_questions, "per_q_min": sizes[0] if sizes else 0,
        "per_q_max": sizes[-1] if sizes else 0, "sha": sha, "perp_rows": len(eng_rows),
        "gem_redirect": gem_redirect, "gem_failed": len(gem_failed_rows),
        "gem_first": gem_dates[0] if gem_dates else "n/a", "gem_last": gem_dates[-1] if gem_dates else "n/a",
        "gem_fail_first": gem_fail_dates[0] if gem_fail_dates else "n/a",
        "stamp": scd.now_ct(), "window_tag": "%s_to_%s" % (first, last),
    }
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(res))
    with open(os.path.join(out_dir, "cell_counts_perplexity_%s.csv" % res["window_tag"]), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["city", "topic", "answers_in_cell", "site", "type", "answers_listing", "share"])
        for c in table:
            if not c["printed"]:
                w.writerow([c["city"], c["topic"], c["answers"], TOO_FEW, "", "", ""])
                continue
            if not c["ranked"]:
                w.writerow([c["city"], c["topic"], c["answers"], "no site on our hand list", "", "", ""])
            for d, k in c["ranked"]:
                w.writerow([c["city"], c["topic"], c["answers"], d, scd.type_of(d), k, "%.4f" % (k / c["answers"])])
    for name in ("study_cited_domains_by_city.py", "study_cited_domains_page.py", "study_cited_domains.py"):
        shutil.copyfile(os.path.join(HERE, name), os.path.join(out_dir, name))
    return res


def render(res):
    esc = scdp.esc
    pct = scdp.pct
    first, last = res["first"], res["last"]
    cells = res["cells"]
    printed = [c for c in cells if c["printed"]]
    few = [c for c in cells if not c["printed"]]
    csizes = sorted({c["answers"] for c in cells})
    if len(csizes) == 1 and not few:
        cells_txt = "All %d cells have %d answers. The table shows up to three listed sites per cell that meet our naming rules." % (len(cells), csizes[0])
    else:
        cells_txt = "%d cells have at least %d answers and print their most-listed sites; %d cells have fewer and print no share." % (len(printed), MIN_CELL, len(few))
    L = []
    a = L.append
    title = "Which websites did Perplexity list as sources in each city, by topic, %s to %s?" % (first, last)
    a('<!DOCTYPE html>')
    a('<html lang="en">')
    a('<head>')
    a('<meta charset="UTF-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1.0">')
    a('<title>%s | Namebeam</title>' % esc(title))
    a('<meta name="description" content="%s">' % esc(
        "Counts of the websites Perplexity listed as sources in %d answers to %d fixed questions that name a city, by city and topic, %s to %s."
        % (res["city_answers"], res["city_questions"], first, last)))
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
    a('<p>We counted the websites Perplexity listed as sources in %d answers to %d fixed questions that name a city, %s to %s, and split the counts by city and topic. There are %d cities and %d city and topic cells. %s All counts are Perplexity only. Gemini, the other engine in this collection, lists its sources as redirect links that do not name the site (see limits).</p>'
      % (res["city_answers"], res["city_questions"], first, last, len(res["cities"]), len(cells), cells_txt))
    a('<p>A cell is one city and one topic, for example HVAC in Atlanta. From %s to %s, on each of the %d run days, the record collected one Perplexity answer per question, so a cell holds about %d answers for each question in it. We chose the questions. They are not a sample of all searches.</p>'
      % (first, last, res["run_days"], res["run_days"]))
    a('<h2>Most-listed sites eligible to be named, by city and topic</h2>')
    a('<p>Each cell counts the answers that listed a site at least once, divided by the answers in that cell, %s to %s. Each cell shows up to three of the most-listed sites eligible to be named, which are the sites we could classify as a directory, publisher, review site or government site; individual business websites are counted but not named here. Sites that are not on our hand list, including individual business sites, can be listed in as many answers as the named sites or more, so the named sites in a cell are not always the most-listed sites in it. A cell with fewer than %d answers prints \'%s\' and no share.</p>' % (first, last, MIN_CELL, TOO_FEW))
    a('<table>')
    a('<thead><tr><th>City</th><th>Topic</th><th>Questions</th><th>Answers in cell</th><th>Most-listed eligible site</th><th>Second eligible site</th><th>Third eligible site</th></tr></thead>')
    a('<tbody>')
    for c in cells:
        if not c["printed"]:
            cs = [TOO_FEW, "", ""]
        else:
            cs = ["%s, %d of %d (%s)" % (esc(d), k, c["answers"], pct(k, c["answers"])) for d, k in c["top3"]]
            while len(cs) < 3:
                cs.append("no site on our hand list" if not cs else "")
        a('<tr><td>%s</td><td>%s</td><td>%d</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>'
          % (esc(c["city"]), esc(c["topic"]), c["questions"], c["answers"], cs[0], cs[1], cs[2]))
    a('</tbody>')
    a('</table>')
    a('<p>Source: Namebeam citation collection, Perplexity Agent API preset fast, %s to %s (%d run days out of %d calendar days; no run on %s). Counted %s by tools/study_cited_domains_by_city.py.</p>'
      % (first, last, res["run_days"], res["calendar_days"], res["missing_days"], res["stamp"]))
    a('')
    a('<h2>What the table covers</h2>')
    a('<p>The %d questions that name a city account for %d of the %d Perplexity answers with a source list, %s to %s. The other %d questions ask about consumer products and name no city, so they are not in this table.</p>'
      % (res["city_questions"], res["city_answers"], res["n"], first, last, res["product_questions"]))
    a('<p><a href="cell_counts_perplexity_%s.csv">Cell counts (CSV)</a> | <a href="#limits">Limits</a></p>' % res["window_tag"])
    a('<p>For %s to %s, the CSV lists every site eligible to be named in each cell that has at least %d answers, with its count and share; cells with fewer print \'%s\'. Individual business sites are counted but not named. namebeam.ai, Namebeam\'s own site, is left out of these tables.</p>' % (first, last, MIN_CELL, TOO_FEW))
    a('<p class="nb-check" id="nb-check"><a class="btn" href="https://check.namebeam.ai/?utm_source=study&amp;utm_medium=page&amp;utm_content=city_sites_1202">Check your own city and trade, free</a> <a href="/record/">Record pages, by market</a>.</p>')
    a('<p>The Namebeam public record is free and the same for everyone. It never takes money, and no payment changes it. The separate Namebeam Monitor is planned as a paid tool for private tracking. <a href="https://namebeam.ai/monitor/?utm_source=study&amp;utm_medium=page&amp;utm_campaign=monitor_from_city_study_1202">Join the Monitor waitlist</a>.</p>')
    a('<p>Source: the Monitor waitlist page at namebeam.ai/monitor/, read 2026-12-02 3:20AM CT.</p>')
    a('')
    a('<h2 id="limits">What these counts do not show</h2>')
    a('<p>Window of every figure on this page: %s to %s.</p>' % (first, last))
    a('<h3>Which engines</h3>')
    a('<p>This page covers Perplexity only. Gemini answers in the same collection list their sources as redirect links from Google, so the collection does not identify the destination sites: %d Gemini answers were redirect-only, %s to %s. Gemini calls also returned HTTP 402 (Payment Required) from %s, which left %d failed rows. No Gemini site share can be computed, and a zero for Gemini would mean unreadable, not none.</p>'
      % (res["gem_redirect"], res["gem_first"], res["gem_last"], res["gem_fail_first"], res["gem_failed"]))
    lo, hi = min(c["answers"] for c in cells), max(c["answers"] for c in cells)
    size_txt = "A cell of %d answers" % lo if lo == hi else "A cell of %d to %d answers" % (lo, hi)
    if res["per_q_min"] == res["per_q_max"]:
        q_txt = "Each city question has %d answers." % res["per_q_min"]
    else:
        q_txt = "A cell is about %d answers for each question in it, and the %d city questions have %d to %d answers each." % (res["run_days"], res["city_questions"], res["per_q_min"], res["per_q_max"])
    a('<h3>Questions and sample</h3>')
    a('<p>From %s to %s, on each of the %d run days, the record asked %d fixed questions and collected one Perplexity answer per question. %s We chose the questions. They are not a sample of all searches or all markets, and shares would differ with other questions or other days. %s is small, so read a difference of a few answers between two sites in a cell with care.</p>'
      % (first, last, res["run_days"], res["all_questions"], q_txt, size_txt))
    a('<h3>Run days and the engine setting</h3>')
    a('<p>There are %d run days out of %d calendar days in the window; no run on %s. Perplexity answers come from the Agent API with the fast preset since 2026-09-27, and rows from that setting are all kept. One answer per question per day means a day-to-day change in a share can reflect run-to-run variation. We did not measure that variation for this series.</p>'
      % (res["run_days"], res["calendar_days"], res["missing_days"]))
    a('<h3>What "listed as a source" means</h3>')
    a('<p>The count is of sites returned in the answer\'s source list. We did not test which of them the answer text quotes or links. A listing does not show that the site influenced the answer, that a person visited it, or that its owner paid for or asked for the listing. Nothing here rates a site or a business.</p>')
    a('<h3>Site types</h3>')
    a('<p>Types come from a hand list built from the sites seen in this window. A site not on the list is not classified and can be a directory or a publisher we did not label. Individual business websites sit in the unclassified remainder and are not named. We classify some listicle and lead-generation sites on our hand list as directories or publishers.</p>')
    a('<h3>Counting rules</h3>')
    a('<p>A site is counted once per answer however many of its pages appear. Sites are grouped by registrable domain with www removed. Only answers with a non-empty source list count (%d of %d Perplexity answers in the window). The raw source lists stay private under our release policy, so the table cannot be recounted from public rows; the CSV file carries counts only and the method scripts are linked below. CC BY 4.0, credit Namebeam, covers this compilation and its derived columns. Provider answers and search-result rows are outside that license.</p>'
      % (res["n"], res["perp_rows"]))
    a('<p>Source: Namebeam citation collection, %s to %s; corpus file sha256 %s. Method scripts: <a href="study_cited_domains_by_city.py">study_cited_domains_by_city.py</a>, <a href="study_cited_domains_page.py">study_cited_domains_page.py</a> (shared page helpers) and <a href="study_cited_domains.py">study_cited_domains.py</a> (counting helpers). Corrections to this page are added and dated, never removed.</p>'
      % (first, last, res["sha"]))
    a('</div>')
    a('</main>')
    a('')
    a('</body>')
    a('</html>')
    return "\n".join(L) + "\n"


def selftest():
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "c.csv")
    cols = ["date_utc", "check_id", "business", "niche", "market", "engine", "prompt_variant", "run",
            "business_mentioned", "competitors_named", "sources_cited", "run_channel", "flags"]

    def row(d, niche, eng, src, flags=""):
        return dict(zip(cols, [d, "CIT-1", "", niche, "", eng, "1", "1", "false", "", src, "api", flags]))
    rows = []
    for i in range(1, 22):  # 21 run days: a large cell for HVAC Atlanta
        d = "2026-11-%02d" % i
        rows.append(row(d, "segment_hvac_atlanta", "perplexity",
                        "https://www.thumbtack.com/a; https://thumbtack.com/b; https://acme-hvac.com/z"
                        + ("; https://yelp.com/h" if i % 2 else "")))
    for i in range(1, 4):  # 3 answers: too few
        rows.append(row("2026-11-%02d" % i, "segment_family_law_denver", "perplexity",
                        "https://justia.com/a; https://jonesfamilylaw.com/x"))
    rows.append(row("2026-11-01", "segment_roofing_kansas_city", "perplexity", "https://forbes.com/y"))
    rows.append(row("2026-11-01", "segment_ecommerce_skincare", "perplexity", "https://forbes.com/y"))
    rows.append(row("2026-11-02", "segment_hvac_atlanta", "perplexity", "", "FAILED: HTTP 500"))
    rows.append(row("2026-11-02", "segment_hvac_atlanta", "gemini", "https://vertexaisearch.cloud.google.com/r/1"))
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    out = os.path.join(tmp, "out")
    res = build(p, "2026-11-01", "2026-11-30", out)
    assert city_of("segment_roofing_kansas_city") == "Kansas City"
    assert city_of("segment_ecommerce_skincare") is None
    assert city_of("segment_personal_injury_law_dallas") == "Dallas"
    assert len(res["cells"]) == 3, len(res["cells"])
    byk = {(c["city"], c["topic"]): c for c in res["cells"]}
    hv = byk[("Atlanta", "HVAC")]
    assert hv["answers"] == 21 and hv["printed"], hv
    assert hv["top3"][0] == ("thumbtack.com", 21), "counted once per answer"
    assert hv["top3"][1] == ("yelp.com", 11), hv["top3"]
    assert not byk[("Denver", "Personal injury and family law")]["printed"]
    assert not byk[("Kansas City", "Roofing")]["printed"]
    page = open(os.path.join(out, "index.html"), encoding="utf-8").read()
    assert all(ord(c) < 128 for c in page), "non-ascii"
    assert "acme-hvac.com" not in page and "jonesfamilylaw.com" not in page, "business site named"
    assert "justia.com" not in page, "a cell under the minimum printed a site"
    assert page.count(TOO_FEW) >= 2
    assert "thumbtack.com, 21 of 21 (100.0%)" in page
    csvtxt = open(os.path.join(out, "cell_counts_perplexity_2026-11-01_to_2026-11-21.csv"), encoding="utf-8").read()
    assert "acme-hvac.com" not in csvtxt and "justia.com" not in csvtxt and "forbes.com" not in csvtxt
    assert csvtxt.splitlines()[0] == "city,topic,answers_in_cell,site,type,answers_listing,share"
    assert "Denver,Personal injury and family law,3,too few answers,,," in csvtxt
    try:
        build(p, "2027-01-01", "2027-01-31", os.path.join(tmp, "empty"))
        raise AssertionError("empty window must refuse")
    except SystemExit:
        pass
    print("SELFTEST PASS")


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--corpus", default="corpus/namebeam/citation_corpus.csv")
    ap.add_argument("--start", default="2026-11-01")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--out-dir", default="status/staged/STUDY_CITY_SITES_1202/PAGE")
    a = ap.parse_args(argv)
    if a.selftest:
        selftest()
        return 0
    res = build(a.corpus, a.start, a.end, a.out_dir)
    pr = sum(1 for c in res["cells"] if c["printed"])
    print("wrote", a.out_dir, "answers", res["n"], "cells", len(res["cells"]), "printed", pr,
          "too_few", len(res["cells"]) - pr, "run_days", res["run_days"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
