#!/usr/bin/env python3
"""Perplexity-only cited-domains study, week to week: builds the public page and CSVs.

Measures what the all-questions cited-domains page says it did not: how much the list of
sites Perplexity listed as sources moved from one calendar week to the next, for each
fixed question and for all questions together.

Reads corpus/namebeam/citation_corpus.csv. The loader and helpers are imported from
tools/study_cited_domains_page.py and tools/study_cited_domains.py (not rewritten): rows are
Perplexity, in the window, with no FAILED flag and a non-empty sources_cited; each URL is
reduced to a registrable domain; a domain counts once per answer. Only sites typed
directory, publisher, review or government are eligible to be named; individual business
sites are counted in the answers but never named. Gemini is out of scope: its sources are
redirect links that do not name the destination site.

Weeks: the window is cut into blocks of 7 calendar days from --start; days left over after the
last whole block join the last block (a 29 day window gives 4 weeks, the last of 8 days).
Per question and week: the TOP_N most-listed eligible sites (count of answers listing the
site, ties broken by site name). Overlap of week A with week B = how many of week A's top
sites are also in week B's top sites. A question-week with fewer than MIN_WEEK answers
prints no share and its pairs are not classified. Every number on the page is computed here.

Usage:
  python3 -I tools/study_cited_domains_stability.py --selftest
  python3 -I tools/study_cited_domains_stability.py --corpus corpus/namebeam/citation_corpus.csv \
      --start 2026-11-01 --end 2026-11-30 --out-dir status/staged/STUDY_STABILITY_1202/PAGE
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

SLUG = "perplexity-cited-domains-week-to-week-2026-11"
EARLIER_SLUG = scdp.SLUG
TOP_N = 5
MIN_WEEK = 5
TOO_FEW = "too few answers"
NO_SITE = "no classified site"
LISTED_TYPES = scdp.LISTED_TYPES
NUM_WORDS = scdp.NUM_WORDS
TOPIC_LABELS = [  # slug prefix, label; longest prefix first
    ("personal_injury_law", "Personal injury law"), ("health_insurance", "Health insurance"),
    ("family_law", "Family law"), ("roofing", "Roofing"), ("dental", "Dental"), ("hvac", "HVAC"),
    ("ecommerce", "Product"),
]
CITY_LABELS = {"kansas_city": "Kansas City"}
CLASS_5 = "5 of 5"
CLASS_4 = "4 of 5"
CLASS_3 = "3 or fewer of 5"
CLASS_SHORT = "week A listed fewer than 5 eligible sites"
CLASS_FEW = TOO_FEW
CLASSES = [CLASS_5, CLASS_4, CLASS_3, CLASS_SHORT, CLASS_FEW]


def question_label(niche):
    n = (niche or "").replace("segment_", "", 1)
    for p, label in TOPIC_LABELS:
        if n == p or n.startswith(p + "_"):
            rest = n[len(p) + 1:]
            if not rest:
                return label
            if p == "ecommerce":
                return "Product: %s" % rest.replace("_", " ")
            return "%s, %s" % (label, CITY_LABELS.get(rest, rest.replace("_", " ").title()))
    return n.replace("_", " ")


def question_sort_key(niche):
    order = {label: i for i, (label, _p) in enumerate(scdp.GROUPS)}
    return (order.get(scdp.group_of(niche), 99), question_label(niche))


def week_of(date_iso, start, nweeks):
    off = (datetime.date.fromisoformat(date_iso) - datetime.date.fromisoformat(start)).days
    return min(off // 7, nweeks - 1)


def pct1(n, d):
    return scdp.pct(n, d)


def ordered_eligible(sets):
    """Eligible sites ordered by answers listing (desc), then site name."""
    c = collections.Counter()
    for st in sets:
        for d in st:
            if scd.type_of(d) in LISTED_TYPES:
                c[d] += 1
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


def cell_of(sets):
    """One question-week (or pooled week): answers, ordered eligible list, tie flags."""
    od = ordered_eligible(sets)
    n = len(sets)
    tie_first = len(od) > 1 and od[1][1] == od[0][1]
    tie_fifth = len(od) > TOP_N and od[TOP_N][1] == od[TOP_N - 1][1]
    leaders = {d for d, k in od if od and k == od[0][1]}
    return {"n": n, "ordered": od, "top": od[0] if od else None, "leaders": leaders,
            "top_sites": [d for d, _k in od[:TOP_N]], "tie_first": tie_first, "tie_fifth": tie_fifth,
            "share_ok": n >= MIN_WEEK}


def overlap(a, b):
    """Overlap of week A with week B: (matches, size of A's top list, class)."""
    if not a["share_ok"] or not b["share_ok"]:
        return (None, len(a["top_sites"]), CLASS_FEW)
    m = len(set(a["top_sites"]) & set(b["top_sites"]))
    size = len(a["top_sites"])
    if size < TOP_N:
        return (m, size, CLASS_SHORT)
    if m == TOP_N:
        return (m, size, CLASS_5)
    if m == TOP_N - 1:
        return (m, size, CLASS_4)
    return (m, size, CLASS_3)


def analyse(analyzed, start, nweeks):
    """analyzed: [(row, urls, doms)]. Returns per-question and pooled week cells."""
    per_q = collections.defaultdict(lambda: [[] for _ in range(nweeks)])
    pooled = [[] for _ in range(nweeks)]
    week_dates = [set() for _ in range(nweeks)]
    for r, _urls, doms in analyzed:
        w = week_of(r["date_utc"], start, nweeks)
        st = set(doms)
        per_q[r.get("niche")][w].append(st)
        pooled[w].append(st)
        week_dates[w].add(r["date_utc"])
    qcells = {q: [cell_of(s) for s in ws] for q, ws in per_q.items()}
    pcells = [cell_of(s) for s in pooled]
    return qcells, pcells, week_dates


def summarize(qcells, pcells, all_sets, nweeks):
    """Counts the page quotes. Everything derives from the cells."""
    qs = sorted(qcells, key=question_sort_key)
    out = {"questions": qs}
    measured, unchanged = [], []
    for q in qs:
        tops = [c["top"][0] if c["top"] and c["share_ok"] else None for c in qcells[q]]
        if all(t is not None for t in tops):
            measured.append(q)
            if len(set(tops)) == 1:
                unchanged.append(q)
    out["top_measured"] = measured
    out["top_unchanged"] = unchanged
    out["top_none"] = [q for q in qs if q not in measured]
    # Tie-inclusive: some site is among the sites tied for first place in every week.
    out["top_shared_leader"] = [q for q in measured if set.intersection(*[qcells[q][w]["leaders"] for w in range(nweeks)])]
    out["tie_first_qw"] = sum(1 for q in qs for c in qcells[q] if c["tie_first"])
    out["tie_fifth_qw"] = sum(1 for q in qs for c in qcells[q] if c["tie_fifth"])
    pair_class = {}
    counts = collections.Counter()
    for q in qs:
        for w in range(nweeks - 1):
            m, size, cl = overlap(qcells[q][w], qcells[q][w + 1])
            pair_class[(q, w)] = (m, size, cl)
            counts[cl] += 1
    out["pair_class"] = pair_class
    out["pair_counts"] = {cl: counts.get(cl, 0) for cl in CLASSES}
    short = [v for v in pair_class.values() if v[2] == CLASS_SHORT]
    out["short_none"] = sum(1 for m, size, _c in short if size == 0)
    out["short_all"] = sum(1 for m, size, _c in short if size > 0 and m == size)
    out["short_some"] = sum(1 for m, size, _c in short if size > 0 and m < size)
    out["pairs_total"] = sum(counts.values())
    out["qw_total"] = sum(len(qcells[q]) for q in qs)
    out["qw_too_few"] = sum(1 for q in qs for c in qcells[q] if not c["share_ok"])
    sizes = [c["n"] for q in qs for c in qcells[q]]
    out["qw_min"], out["qw_max"] = (min(sizes), max(sizes)) if sizes else (0, 0)
    out["pooled_pairs"] = [overlap(pcells[w], pcells[w + 1]) for w in range(nweeks - 1)]
    # Top site overall: most-listed eligible site over the whole window.
    od = ordered_eligible(all_sets)
    out["overall_top"] = od[0][0] if od else None
    out["overall_top_n"] = od[0][1] if od else 0
    return out


def site_in_cell(sets_by_cell, site):
    return sum(1 for st in sets_by_cell if site in st)


def fmt_top(c):
    if not c["share_ok"]:
        return TOO_FEW
    if not c["top"]:
        return NO_SITE
    return "%s, %d of %d" % (scdp.esc(c["top"][0]), c["top"][1], c["n"])


def fmt_overlap(res):
    m, size, cl = res
    if cl == CLASS_FEW:
        return TOO_FEW
    if size == 0:
        return "no eligible site in week A"
    if cl == CLASS_SHORT:
        return "%d of %d (week A listed %d)" % (m, size, size)
    return "%d of %d" % (m, TOP_N)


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
    cal_days = (w1 - w0).days + 1
    nweeks = cal_days // 7
    if nweeks < 2:
        raise SystemExit("window shorter than two weeks; refusing to write a page")
    allday = {(w0 + datetime.timedelta(days=i)).isoformat() for i in range(cal_days)}
    missing = sorted(allday - set(dates))
    if not missing:
        miss_txt = "none"
    elif len(missing) == 1:
        miss_txt = missing[0]
    else:
        miss_txt = ", ".join(missing[:-1]) + " or " + missing[-1]
    weeks = []
    for w in range(nweeks):
        s = w0 + datetime.timedelta(days=7 * w)
        e = (w0 + datetime.timedelta(days=7 * w + 6)) if w < nweeks - 1 else w1
        weeks.append((s.isoformat(), e.isoformat(), (e - s).days + 1))
    qcells, pcells, week_dates = analyse(analyzed, start, nweeks)
    all_sets = [set(doms) for _r, _u, doms in analyzed]
    summ = summarize(qcells, pcells, all_sets, nweeks)
    target = summ["overall_top"]
    # Target site share by week: pooled and per question.
    t_pooled = []
    per_week_sets = [[] for _ in range(nweeks)]
    per_q_week_sets = collections.defaultdict(lambda: [[] for _ in range(nweeks)])
    for r, _u, doms in analyzed:
        w = week_of(r["date_utc"], start, nweeks)
        per_week_sets[w].append(set(doms))
        per_q_week_sets[r.get("niche")][w].append(set(doms))
    for w in range(nweeks):
        t_pooled.append((site_in_cell(per_week_sets[w], target), len(per_week_sets[w])))
    t_q = {}
    for q in summ["questions"]:
        row = [(site_in_cell(per_q_week_sets[q][w], target), len(per_q_week_sets[q][w])) for w in range(nweeks)]
        if sum(k for k, _ in row) > 0:
            t_q[q] = row
    gem_dates = sorted({r["date_utc"] for r in gem_ok})
    gem_fail_dates = sorted({r["date_utc"] for r in gem_failed_rows})
    res = {
        "n": n, "first": first, "last": last, "run_days": len(dates), "calendar_days": cal_days,
        "missing_days": miss_txt, "nweeks": nweeks, "weeks": weeks,
        "week_run_days": [len(d) for d in week_dates], "qcells": qcells, "pcells": pcells, "summ": summ,
        "target": target, "t_pooled": t_pooled, "t_q": t_q, "per_week_n": [len(x) for x in per_week_sets],
        "sha": sha, "perp_rows": len(eng_rows), "gem_redirect": gem_redirect, "gem_failed": len(gem_failed_rows),
        "gem_first": gem_dates[0] if gem_dates else "n/a", "gem_last": gem_dates[-1] if gem_dates else "n/a",
        "gem_fail_first": gem_fail_dates[0] if gem_fail_dates else "n/a",
        "short_qw": sum(1 for q in summ["questions"] for c in qcells[q] if len(c["top_sites"]) < TOP_N),
        "stamp": scd.now_ct(), "window_tag": "%s_to_%s" % (first, last),
    }
    res["counts_csv"] = "question_week_counts_perplexity_%s.csv" % res["window_tag"]
    res["summary_csv"] = "question_week_summary_perplexity_%s.csv" % res["window_tag"]
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(res))
    write_csvs(res, out_dir, per_q_week_sets, per_week_sets)
    for name in ("study_cited_domains_stability.py", "study_cited_domains_page.py", "study_cited_domains.py"):
        shutil.copyfile(os.path.join(HERE, name), os.path.join(out_dir, name))
    return res


def write_csvs(res, out_dir, per_q_week_sets, per_week_sets):
    weeks, summ, target = res["weeks"], res["summ"], res["target"]
    nweeks = res["nweeks"]
    units = [(q, question_label(q), res["qcells"][q], per_q_week_sets[q]) for q in summ["questions"]]
    units.append(("ALL_QUESTIONS", "All questions together", res["pcells"], per_week_sets))
    with open(os.path.join(out_dir, res["counts_csv"]), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["question_slug", "question", "week", "week_start", "week_end", "answers_in_week",
                    "site", "type", "answers_listing", "share"])
        for slug, label, cells, _sets in units:
            for i, c in enumerate(cells):
                ws, we, _d = weeks[i]
                base = [slug, label, i + 1, ws, we, c["n"]]
                if not c["share_ok"]:
                    w.writerow(base + [TOO_FEW, "", "", ""])
                    continue
                if not c["ordered"]:
                    w.writerow(base + [NO_SITE, "", "", ""])
                for d, k in c["ordered"]:
                    w.writerow(base + [d, scd.type_of(d), k, "%.4f" % (k / c["n"])])
    with open(os.path.join(out_dir, res["summary_csv"]), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["question_slug", "question", "week", "week_start", "week_end", "run_days", "answers_in_week",
                    "most_listed_site", "answers_listing_it", "share", "tie_for_first", "top5_sites",
                    "tie_at_fifth", "overlap_with_next_week", "overlap_class",
                    "overall_top_site", "overall_top_site_answers", "overall_top_site_share"])
        for slug, label, cells, sets in units:
            for i, c in enumerate(cells):
                ws, we, _d = weeks[i]
                if slug == "ALL_QUESTIONS":
                    ov = summ["pooled_pairs"][i] if i < nweeks - 1 else None
                else:
                    ov = summ["pair_class"][(slug, i)] if i < nweeks - 1 else None
                if ov is None:
                    ov_txt, ov_cls = "", ""
                elif ov[2] == CLASS_FEW:
                    ov_txt, ov_cls = "", ov[2]
                else:
                    ov_txt, ov_cls = "%d of %d" % (ov[0], ov[1]), ov[2]
                tk = site_in_cell(sets[i], target)
                if c["share_ok"]:
                    top = c["top"]
                    top_site, top_k = (top[0], top[1]) if top else (NO_SITE, "")
                    top_share = "%.4f" % (top[1] / c["n"]) if top else ""
                    t_share = "%.4f" % (tk / c["n"])
                    t_k = tk
                else:
                    top_site, top_k, top_share, t_share, t_k = TOO_FEW, "", "", "", ""
                w.writerow([slug, label, i + 1, ws, we, res["week_run_days"][i] if slug == "ALL_QUESTIONS" else "",
                            c["n"], top_site, top_k, top_share, "yes" if c["tie_first"] else "no",
                            "; ".join(c["top_sites"]) if c["share_ok"] else "",
                            "yes" if c["tie_fifth"] else "no", ov_txt, ov_cls, target, t_k, t_share])


def nw(k):
    return NUM_WORDS.get(k, str(k))


def render(res):
    esc = scdp.esc
    first, last = res["first"], res["last"]
    weeks, nweeks, summ = res["weeks"], res["nweeks"], res["summ"]
    qcells, pcells, target = res["qcells"], res["pcells"], res["target"]
    qs = summ["questions"]
    pc = summ["pair_counts"]
    L = []
    a = L.append
    title = "How much did the list of websites Perplexity listed as sources change from week to week, %s to %s?" % (first, last)
    last_w = weeks[-1]
    wk_txt = "; ".join("week %d, %s to %s (%d days)" % (i + 1, s, e, d) for i, (s, e, d) in enumerate(weeks))
    a('<!DOCTYPE html>')
    a('<html lang="en">')
    a('<head>')
    a('<meta charset="UTF-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1.0">')
    a('<title>%s | Namebeam</title>' % esc(title))
    a('<meta name="description" content="%s">' % esc(
        "Counts of how many of the five most-listed sites Perplexity listed as sources for each of %d fixed questions carried over from one calendar week to the next, %s to %s."
        % (len(qs), first, last)))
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
    a('<p>We split %d Perplexity answers to %d fixed questions about local services and consumer products into %s calendar weeks, %s to %s: %s. For each question and week we counted which sites eligible to be named Perplexity listed as sources, then compared each week with the next. The <a href="https://markets.namebeam.ai/studies/%s/">all-questions page</a> counted sites over the whole window and did not measure how the list moves from week to week. This page does. All counts are Perplexity only. Gemini, the other engine in this collection, lists its sources as redirect links that do not name the site (see limits).</p>'
      % (res["n"], len(qs), nw(nweeks), first, last, esc(wk_txt), EARLIER_SLUG))
    meas, unch = summ["top_measured"], summ["top_unchanged"]
    a('<p>Most-listed site, %s to %s: %d of the %d questions had an eligible most-listed site in all %s weeks, and for %d of those %d the most-listed site was the same site in every week (ties at first place broken by site name; counting a site that tied for first place in a week as most-listed, the number is %d of %d). Top-%d overlap between consecutive weeks, %d question-week pairs (%d questions, %d pairs each): %d pairs carried over %s of %s sites, %d carried over %s of %s, %d carried over %s or fewer, and %d were not classified because week A listed fewer than %s eligible sites.</p>'
      % (first, last, len(meas), len(qs), nw(nweeks), len(unch), len(meas), len(summ["top_shared_leader"]), len(meas), TOP_N, summ["pairs_total"], len(qs), nweeks - 1,
         pc[CLASS_5], nw(TOP_N), nw(TOP_N), pc[CLASS_4], nw(TOP_N - 1), nw(TOP_N), pc[CLASS_3], nw(TOP_N - 2), pc[CLASS_SHORT], nw(TOP_N)))
    a('<h2>How we measured</h2>')
    a('<p>Each question has one Perplexity answer per run day, so a week holds %s to %s answers per question, %s to %s. The last week is %d calendar days long, %s to %s, with %d run days (no run on %s). A site is counted once per answer. For a question and week, the %s most-listed sites eligible to be named are the %s sites that appear in the most answers, with ties broken by site name. Eligible sites are those we could classify as a directory, publisher, review site or government site; individual business websites are counted but not named here.</p>'
      % (summ["qw_min"], summ["qw_max"], first, last, last_w[2], last_w[0], last_w[1], res["week_run_days"][-1], res["missing_days"], nw(TOP_N), nw(TOP_N)))
    a('<p>From %s to %s, overlap of week A with week B is the number of week A\'s %d most-listed sites that are also among week B\'s %d, written as a count of %d. "The list changed by X" means %d minus the overlap: 0 means all %s sites carried over, 5 means none did. A week with fewer than %d answers for a question prints no share and its pairs are not classified; %d of %d question-weeks fall under that rule, %s to %s. Where a question-week had a tie at first place the count uses the alphabetical order of the tied sites: %d of %d question-weeks had one. Where it had a tie for fifth place, the same rule picks the fifth site: %d of %d question-weeks had one.</p>'
      % (first, last, TOP_N, TOP_N, TOP_N, TOP_N, nw(TOP_N), MIN_WEEK, summ["qw_too_few"], summ["qw_total"], first, last,
         summ["tie_first_qw"], summ["qw_total"], summ["tie_fifth_qw"], summ["qw_total"]))
    a('<h2>Counts of question-week pairs</h2>')
    a('<p>Of the %d pairs not classified, %d had no eligible site in week A, %d carried over every site week A listed (week A listed one to four sites), and %d carried over fewer than every site week A listed, %s to %s.</p>'
      % (pc[CLASS_SHORT], summ["short_none"], summ["short_all"], summ["short_some"], first, last))
    a('<table>')
    a('<thead><tr><th>Overlap of week A with the next week</th><th>Question-week pairs</th></tr></thead>')
    a('<tbody>')
    for cl in CLASSES:
        a('<tr><td>%s</td><td>%d of %d</td></tr>' % (esc(cl), pc[cl], summ["pairs_total"]))
    a('</tbody>')
    a('</table>')
    a('<p>Source: Namebeam citation collection, Perplexity Agent API preset fast, %s to %s (%d run days out of %d calendar days; no run on %s). Counted %s by tools/study_cited_domains_stability.py.</p>'
      % (first, last, res["run_days"], res["calendar_days"], res["missing_days"], res["stamp"]))
    a('')
    a('<h2>Most-listed site and overlap, by question</h2>')
    a('<p>Each cell counts the answers in that question and week that listed the site at least once. The last four columns compare week A with the next week, %s to %s. A cell with fewer than %d answers prints \'%s\' and no count.</p>' % (first, last, MIN_WEEK, TOO_FEW))
    heads = ["Question", "Answers per week"] + ["Most listed, week %d" % (i + 1) for i in range(nweeks)] + ["Same site in every week"]
    heads += ["Overlap, week %d to %d" % (i + 1, i + 2) for i in range(nweeks - 1)]
    a('<table>')
    a('<thead><tr>%s</tr></thead>' % "".join("<th>%s</th>" % h for h in heads))
    a('<tbody>')
    for q in qs:
        cells = qcells[q]
        tops = [c["top"][0] if c["top"] and c["share_ok"] else None for c in cells]
        if all(t is not None for t in tops):
            same = "yes" if len(set(tops)) == 1 else "no"
        else:
            same = "not measured"
        row = [esc(question_label(q)), ", ".join(str(c["n"]) for c in cells)] + [fmt_top(c) for c in cells] + [same]
        row += [fmt_overlap(summ["pair_class"][(q, w)]) for w in range(nweeks - 1)]
        a('<tr>%s</tr>' % "".join("<td>%s</td>" % x for x in row))
    a('</tbody>')
    a('</table>')
    a('<p>Source: same collection, %s to %s. "Not measured" means at least one week had no eligible site or fewer than %d answers.</p>' % (first, last, MIN_WEEK))
    a('')
    a('<h2>All questions together</h2>')
    a('<p>Each week pools the answers to all %d questions. Share is the number of answers that listed the site at least once, divided by that week\'s answers, %s to %s.</p>' % (len(qs), first, last))
    a('<table>')
    a('<thead><tr><th>Week</th><th>Dates</th><th>Answers</th><th>Most listed site</th><th>Share of answers</th><th>Overlap with next week</th></tr></thead>')
    a('<tbody>')
    for i, c in enumerate(pcells):
        s, e, d = weeks[i]
        top = c["top"]
        site = esc(top[0]) if top else NO_SITE
        sh = "%d of %d (%s)" % (top[1], c["n"], pct1(top[1], c["n"])) if top and c["share_ok"] else TOO_FEW
        ov = fmt_overlap(summ["pooled_pairs"][i]) if i < nweeks - 1 else "last week"
        a('<tr><td>%d</td><td>%s to %s (%d days)</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (i + 1, s, e, d, c["n"], site, sh, ov))
    a('</tbody>')
    a('</table>')
    a('<p>Source: same collection, %s to %s.</p>' % (first, last))
    a('')
    a('<h2>%s by week</h2>' % esc(target))
    a('<p>%s is the most-listed eligible site over the whole window, in %d of %d answers, %s to %s. The table shows the share of answers that listed it in each week, for all questions together and for each question where it was listed at least once. A question-week with fewer than %d answers prints no share.</p>'
      % (esc(target), summ["overall_top_n"], res["n"], first, last, MIN_WEEK))
    a('<table>')
    a('<thead><tr><th>Question</th>%s</tr></thead>' % "".join("<th>Week %d</th>" % (i + 1) for i in range(nweeks)))
    a('<tbody>')

    def tcell(k, nn):
        return "%d of %d (%s)" % (k, nn, pct1(k, nn)) if nn >= MIN_WEEK else TOO_FEW
    a('<tr><td>All questions together</td>%s</tr>' % "".join("<td>%s</td>" % tcell(k, nn) for k, nn in res["t_pooled"]))
    for q in qs:
        if q in res["t_q"]:
            a('<tr><td>%s</td>%s</tr>' % (esc(question_label(q)), "".join("<td>%s</td>" % tcell(k, nn) for k, nn in res["t_q"][q])))
    a('</tbody>')
    a('</table>')
    a('<p>Source: same collection, %s to %s.</p>' % (first, last))
    a('')
    a('<p><a href="%s">Question-week counts (CSV)</a> | <a href="%s">Question-week summary (CSV)</a> | <a href="#limits">Limits</a></p>' % (res["counts_csv"], res["summary_csv"]))
    a('<p>For %s to %s, the counts CSV lists every eligible site in each question and week, with its count and share, and the summary CSV carries the most-listed site, the five most-listed sites and the overlap for each question-week. Individual business sites are counted but not named. namebeam.ai, Namebeam\'s own site, is left out of these tables.</p>' % (first, last))
    a('<p class="nb-check" id="nb-check"><a class="btn" href="https://check.namebeam.ai/?utm_source=study&amp;utm_medium=page&amp;utm_content=stability_1202">Check your own city and trade, free</a> <a href="/record/">Record pages, by market</a>.</p>')
    a('<p>The Namebeam public record is free and the same for everyone. It never takes money, and no payment changes it. The Namebeam Monitor is a separate paid tool for private tracking: <a href="https://namebeam.ai/monitor/?utm_source=study&amp;utm_medium=page&amp;utm_campaign=monitor_from_stability_study_1202">namebeam.ai/monitor/</a>, live 2026-12-01.</p>')
    a('<p>Source: wall text printed on namebeam.ai/monitor/, read 2026-12-01.</p>')
    a('')
    a('<h2 id="limits">What these counts do not show</h2>')
    a('<p>Window of every figure on this page: %s to %s.</p>' % (first, last))
    a('<h3>Which engines</h3>')
    a('<p>This page covers Perplexity only. Gemini answers in the same collection list their sources as redirect links from Google, so the collection does not identify the destination sites: %d Gemini answers were redirect-only, %s to %s. Gemini calls also failed with a billing error from %s, which left %d failed rows. No Gemini site share can be computed, and a zero for Gemini would mean unreadable, not none.</p>'
      % (res["gem_redirect"], res["gem_first"], res["gem_last"], res["gem_fail_first"], res["gem_failed"]))
    a('<h3>Questions and sample</h3>')
    a('<p>From %s to %s, on each of the %d run days, the record asked %d fixed questions and collected one Perplexity answer per question. A week holds %d to %d answers per question, so a small weekly count is noisy: one answer more or fewer moves a site\'s weekly share by about %.0f points. We chose the questions. They are not a sample of all searches or all markets, and the counts would differ with other questions or other days.</p>'
      % (first, last, res["run_days"], len(qs), summ["qw_min"], summ["qw_max"], 100.0 / summ["qw_max"]))
    a('<h3>Weeks and run days</h3>')
    a('<p>There are %d run days out of %d calendar days in the window; no run on %s. The weeks are %s. Week %d is %d calendar days long and has %d run days; the other weeks are 7 calendar days. Perplexity answers come from the Agent API with the fast preset since 2026-09-27, and rows from that setting are all kept. One answer per question per day means a week-to-week difference in a list can include run-to-run variation. We did not measure that variation for this series, and this page reports counts only: it does not test why a list moved.</p>'
      % (res["run_days"], res["calendar_days"], res["missing_days"], esc(wk_txt), nweeks, last_w[2], res["week_run_days"][-1]))
    a('<h3>What "listed as a source" means</h3>')
    a('<p>The count is of sites returned in the answer\'s source list. We did not test which of them the answer text quotes or links. A listing does not show that the site influenced the answer, that a person visited it, or that its owner paid for or asked for the listing. Nothing here rates a site or a business.</p>')
    a('<h3>Site types</h3>')
    a('<p>Types come from a hand list built from the sites seen in this window. A site not on the list is not classified and can be a directory or a publisher we did not label. Individual business websites sit in the unclassified remainder and are not named; a question where most listed sites are business websites can show fewer than %d eligible sites in a week, as it did in %d of %d question-weeks, %s to %s. Listicle and lead-generation sites are counted under directory or publisher by our judgment.</p>' % (TOP_N, res["short_qw"], summ["qw_total"], first, last))
    a('<h3>Counting rules</h3>')
    a('<p>A site is counted once per answer however many of its pages appear. Sites are grouped by registrable domain with www removed. Only answers with a non-empty source list count (%d of %d Perplexity answers in the window). The raw source lists stay private under our release policy, so the tables cannot be recounted from public rows; the CSV files carry counts only and the method scripts are linked below. CC BY 4.0, credit Namebeam, covers this compilation and its derived columns. Provider answers and search-result rows are outside that license.</p>'
      % (res["n"], res["perp_rows"]))
    a('<p>Source: Namebeam citation collection, %s to %s; corpus file sha256 %s. Method scripts: <a href="study_cited_domains_stability.py">study_cited_domains_stability.py</a>, <a href="study_cited_domains_page.py">study_cited_domains_page.py</a> and <a href="study_cited_domains.py">study_cited_domains.py</a> (counting helpers). Corrections to this page are added and dated, never removed.</p>'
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
    hv = "segment_hvac_atlanta"
    # Window 2026-11-01 to 2026-11-15: week 1 = 11-01..11-07, week 2 = 11-08..11-15 (8 days).
    # Week 1 counts: thumbtack 7, yelp 6, angi 5, bbb 4, porch 3, houzz 2 (+ a business site daily).
    w1 = {"thumbtack.com": 7, "yelp.com": 6, "angi.com": 5, "bbb.org": 4, "porch.com": 3, "houzz.com": 2}
    # Week 2 counts (8 answers): thumbtack 8, yelp 8, forbes 6, reddit 5, wikipedia 4, angi 1.
    w2 = {"thumbtack.com": 8, "yelp.com": 8, "forbes.com": 6, "reddit.com": 5, "wikipedia.org": 4, "angi.com": 1}
    for wk, spec, days in ((1, w1, range(1, 8)), (2, w2, range(8, 16))):
        for i, d in enumerate(days):
            urls = ["https://www.%s/a" % s for s, k in spec.items() if i < k]
            urls.append("https://acme-hvac.com/z")
            rows.append(row("2026-11-%02d" % d, hv, "perplexity", "; ".join(urls)))
    # Second question: 7 answers in week 1 (justia), 3 answers in week 2 (too few).
    fl = "segment_family_law_denver"
    for d in range(1, 8):
        rows.append(row("2026-11-%02d" % d, fl, "perplexity", "https://justia.com/a; https://jonesfamilylaw.com/x"))
    for d in (8, 9, 15):
        rows.append(row("2026-11-%02d" % d, fl, "perplexity", "https://justia.com/a; https://jonesfamilylaw.com/x"))
    # Third question: no eligible site at all.
    for d in range(1, 16):
        rows.append(row("2026-11-%02d" % d, "segment_dental_charlotte", "perplexity", "https://smiledental.com/a"))
    rows.append(row("2026-11-02", hv, "perplexity", "", "FAILED: HTTP 500"))
    rows.append(row("2026-11-02", hv, "gemini", "https://vertexaisearch.cloud.google.com/r/1"))
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    out = os.path.join(tmp, "out")
    res = build(p, "2026-11-01", "2026-11-30", out)
    assert res["nweeks"] == 2 and res["calendar_days"] == 15, (res["nweeks"], res["calendar_days"])
    assert res["weeks"] == [("2026-11-01", "2026-11-07", 7), ("2026-11-08", "2026-11-15", 8)], res["weeks"]
    assert week_of("2026-11-15", "2026-11-01", 2) == 1 and week_of("2026-11-07", "2026-11-01", 2) == 0
    qc = res["qcells"][hv]
    assert qc[0]["n"] == 7 and qc[1]["n"] == 8, "answers per week"
    assert qc[0]["ordered"][:5] == [("thumbtack.com", 7), ("yelp.com", 6), ("angi.com", 5), ("bbb.org", 4), ("porch.com", 3)], qc[0]["ordered"]
    assert qc[0]["top_sites"] == ["thumbtack.com", "yelp.com", "angi.com", "bbb.org", "porch.com"]
    assert qc[1]["top_sites"] == ["thumbtack.com", "yelp.com", "forbes.com", "reddit.com", "wikipedia.org"], qc[1]["top_sites"]
    assert all("acme-hvac.com" != d for d, _k in qc[0]["ordered"]), "business site must not be eligible"
    assert res["summ"]["pair_class"][(hv, 0)] == (2, 5, CLASS_3), res["summ"]["pair_class"][(hv, 0)]
    assert overlap({"share_ok": True, "top_sites": list("abcde")}, {"share_ok": True, "top_sites": list("abcde")})[2] == CLASS_5
    assert overlap({"share_ok": True, "top_sites": list("abcde")}, {"share_ok": True, "top_sites": list("abcdx")})[2] == CLASS_4
    assert overlap({"share_ok": True, "top_sites": list("abc")}, {"share_ok": True, "top_sites": list("abc")})[2] == CLASS_SHORT
    assert overlap({"share_ok": False, "top_sites": []}, {"share_ok": True, "top_sites": list("abcde")})[2] == CLASS_FEW
    fq = res["qcells"][fl]
    assert fq[1]["n"] == 3 and not fq[1]["share_ok"], "3 answers is under the minimum"
    assert res["summ"]["pair_class"][(fl, 0)][2] == CLASS_FEW
    assert res["summ"]["pair_class"][("segment_dental_charlotte", 0)][2] == CLASS_SHORT
    assert res["summ"]["top_unchanged"] == [hv], res["summ"]["top_unchanged"]
    assert res["summ"]["top_measured"] == [hv], res["summ"]["top_measured"]
    assert res["summ"]["top_shared_leader"] == [hv], "thumbtack leads week 1 and ties for first in week 2"
    assert qc[1]["leaders"] == {"thumbtack.com", "yelp.com"} and qc[1]["tie_first"] and not qc[0]["tie_first"]
    assert (res["summ"]["short_none"], res["summ"]["short_all"], res["summ"]["short_some"]) == (1, 0, 0), "dental has no eligible site"
    assert res["summ"]["pairs_total"] == 3 and res["summ"]["pair_counts"][CLASS_3] == 1
    assert res["target"] == "thumbtack.com", res["target"]
    assert res["t_pooled"][0] == (7, 21), res["t_pooled"]
    assert res["summ"]["qw_too_few"] == 1
    page = open(os.path.join(out, "index.html"), encoding="utf-8").read()
    assert all(ord(c) < 128 for c in page), "non-ascii"
    for bad in ("acme-hvac.com", "jonesfamilylaw.com", "smiledental.com"):
        assert bad not in page, "business site named: " + bad
    assert "thumbtack.com, 7 of 7" in page and "thumbtack.com, 8 of 8" in page
    assert page.count(TOO_FEW) >= 2
    assert "3 of 3 (100.0%)" not in page and "justia.com, 3 of 3" not in page, "under-minimum cell printed a count"
    assert "2 of 5" in page
    counts = open(os.path.join(out, res["counts_csv"]), encoding="utf-8").read()
    summ = open(os.path.join(out, res["summary_csv"]), encoding="utf-8").read()
    assert "acme-hvac.com" not in counts + summ and "jonesfamilylaw.com" not in counts + summ
    assert counts.splitlines()[0] == "question_slug,question,week,week_start,week_end,answers_in_week,site,type,answers_listing,share"
    assert "segment_hvac_atlanta,\"HVAC, Atlanta\",1,2026-11-01,2026-11-07,7,thumbtack.com,directory,7,1.0000" in counts
    assert "segment_family_law_denver,\"Family law, Denver\",2,2026-11-08,2026-11-15,3,too few answers,,," in counts
    for name in ("study_cited_domains_stability.py", "study_cited_domains_page.py", "study_cited_domains.py"):
        assert os.path.exists(os.path.join(out, name)), name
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
    ap.add_argument("--out-dir", default="status/staged/STUDY_STABILITY_1202/PAGE")
    a = ap.parse_args(argv)
    if a.selftest:
        selftest()
        return 0
    res = build(a.corpus, a.start, a.end, a.out_dir)
    s = res["summ"]
    print("wrote", a.out_dir, "answers", res["n"], "weeks", res["nweeks"], "run_days", res["run_days"],
          "top_measured", len(s["top_measured"]), "top_unchanged", len(s["top_unchanged"]),
          "pairs", s["pairs_total"], dict(s["pair_counts"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
