#!/usr/bin/env python3
"""Perplexity-only cited-domains study, by city and topic: builds the public page and CSV.

The corpus is read ONCE, as bytes, by analyze() in study_cited_domains_page.py (the same
loader and checks as the local-business page): one answer per question per run day (a
repeated (date, question) row refuses), the explicit 21-question roster, the preset flag
as a whole token, an exact HTTP 402 for the Gemini claim, malformed or redirect sources
refuse. This file takes the answers analyze() returns, splits the city-named questions
into city x topic cells and counts DISTINCT answers (one per run day and question) in each
cell. A cell with fewer than MIN_CELL answers prints no share ('too few answers').
Only sites typed directory, publisher, review or government are named; individual business
sites are counted, never named. Gemini is out of scope: its sources are redirect links.

Outputs: index.html and cell_counts_perplexity_<window>.csv, both rebuilt in a temp dir,
compared byte for byte with --out-dir (--check-only), and replaced only with
--replace-published --reason, all or none, with every original restored on a failure.
Dated correction lines in the published index.html are carried into the rebuilt page.
The three linked scripts are committed files in the study folder; this builder never
copies them, and refuses when they are missing from --out-dir or are not byte-identical
to the scripts that are running. --expect-corpus-sha256 and --expect-no-run-days (a comma list
of the days with no run, or none) are required, so a changed corpus or a deleted run day
refuses by name.

Run from any working directory with absolute quoted paths; there are no defaults:

  STUDY="/path/to/studies/perplexity-cited-domains-by-city-2026-11"
  python3 -I "$STUDY/study_cited_domains_by_city.py" --selftest
  python3 -I "$STUDY/study_cited_domains_by_city.py" --corpus "/path/to/citation_corpus.csv" \\
      --expect-corpus-sha256 "<64 hex of the pinned corpus snapshot>" \\
      --expect-no-run-days 2026-11-23,2026-11-25 \\
      --start 2026-11-01 --end 2026-11-30 --out-dir "$STUDY" \\
      --counted-at "2026-12-02 07:37" --monitor-waitlist-read "2026-12-02 3:20AM CT" --check-only

(PowerShell: put the command on one line; the backslash continuation is for a POSIX shell.)
Stdlib only. ASCII output only. No assert statements, so python3 -I -O behaves the same.
"""
import argparse
import collections
import datetime
import importlib.util
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True  # importing the helpers must not drop a __pycache__ into the study folder
_helper_path = os.path.join(HERE, "study_cited_domains_page.py")
if not os.path.isfile(_helper_path):
    sys.stderr.write("REFUSE linked_script_missing: " + _helper_path + " is not next to this script, so nothing was built or written\n")
    sys.exit(1)
_spec = importlib.util.spec_from_file_location("scdp", _helper_path)
scdp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scdp)
scd = scdp.scd
refuse = scd.refuse

# This study publishes two files, not three: tell the shared publish code which ones.
scdp.STALE_PREFIXES = ("cell_counts_",)
scdp.ROLE_SET = ("cell", "index.html")

SLUG = "perplexity-cited-domains-by-city-2026-11"
MIN_CELL = 20
LISTED_TYPES = scdp.LISTED_TYPES
GROUPS = [g for g in scdp.GROUPS if g[0] != scdp.PRODUCT_TOPIC]
CITY_LABELS = {"kansas_city": "Kansas City"}
TOO_FEW = "too few answers"
LINKED_SCRIPTS = ("study_cited_domains_by_city.py", "study_cited_domains_page.py", "study_cited_domains.py")
READ_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{1,2}:\d{2}[AP]M CT$")


def city_of(niche):
    """City label for a city-named question slug, else None (product questions name no city).
    A topic prefix with nothing after it refuses."""
    n = (niche or "").strip()
    n = n[len("segment_"):] if n.startswith("segment_") else n
    for _label, prefixes in GROUPS:
        for p in prefixes:
            if n.startswith(p + "_"):
                rest = n[len(p) + 1:]
                if not rest:
                    refuse("no_city", "question %r has a topic prefix and no city" % niche)
                return CITY_LABELS.get(rest, rest.replace("_", " ").title())
    return None


def group_of(niche):
    """Topic label of a city question; None for a product question; an unknown topic refuses."""
    g = scdp.group_of(niche)
    if g == scdp.PRODUCT_TOPIC:
        return None
    if g == "other":
        refuse("unclassified_niche", "question %r is not in any topic group" % niche)
    return g


def compute_cells(answer_sets):
    """answer_sets: [(question, day, sorted domains)]. Returns {(city, topic): {"answers": {(day, question): set(domains)}, "questions": set}}.
    One entry per distinct (day, question): a second row for the same key refuses, so a cell
    can never be filled by repeating one answer."""
    seen = set()
    cells = {}
    for niche, day, doms in answer_sets:
        key = (day, niche)
        if key in seen:
            refuse("duplicate_answer", "more than one answer for %s on %s; a cell counts distinct answers" % (niche, day))
        seen.add(key)
        topic = group_of(niche)
        if topic is None:
            continue
        city = city_of(niche)
        if city is None:
            refuse("no_city", "city question %r names no city" % niche)
        c = cells.setdefault((city, topic), {"answers": {}, "questions": set()})
        c["answers"][key] = set(doms)
        c["questions"].add(niche)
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
        sets = list(c["answers"].values())
        ans = len(sets)
        ranked = eligible_counts(sets)
        out.append({"city": city, "topic": topic, "answers": ans, "questions": len(c["questions"]),
                    "printed": ans >= MIN_CELL, "ranked": ranked, "top3": ranked[:3]})
    return out


def analyze(corpus, start, end, expect_sha=None, roster=None):
    """One read of the corpus (scdp.analyze), then the city cells. Returns the page model."""
    m = scdp.analyze(corpus, start, end, roster)
    if expect_sha and m["sha"] != expect_sha.strip().lower():
        refuse("corpus_sha_mismatch", "corpus sha256 is %s but --expect-corpus-sha256 is %s" % (m["sha"], expect_sha.strip().lower()))
    cells = compute_cells(m["answer_sets"])
    if not cells:
        refuse("no_city_cells", "no city question has an analyzable answer in the window")
    table = cell_table(cells)
    city_qs = {q for c in cells.values() for q in c["questions"]}
    per_q = sorted(k for q, k in m["segs"] if q in city_qs)
    return {
        "n": m["n"], "first": m["first"], "last": m["last"], "run_days": m["run_days"], "calendar_days": m["calendar_days"],
        "missing_days": m["missing_days"], "missing_day_list": m["missing_day_list"], "cells": table, "cities": sorted({k[0] for k in cells}),
        "city_answers": sum(len(c["answers"]) for c in cells.values()), "city_questions": len(city_qs),
        "all_questions": m["segments"], "product_questions": m["segments"] - len(city_qs),
        "per_q_min": per_q[0], "per_q_max": per_q[-1], "sha": m["sha"], "perp_rows": m["perp_rows"],
        "gem_redirect": m["gem_redirect"], "gem_failed": m["gem_failed"], "gem_first": m["gem_first"],
        "gem_last": m["gem_last"], "gem_fail_first": m["gem_failed_first"], "window_tag": m["window_tag"],
    }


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
    a('<p>Source: Namebeam citation collection, Perplexity Agent API preset fast, %s to %s (%d run days out of %d calendar days; no run on %s). Counted %s CT by tools/study_cited_domains_by_city.py.</p>'
      % (first, last, res["run_days"], res["calendar_days"], res["missing_days"], res["stamp"]))
    a('')
    a('<h2>What the table covers</h2>')
    a('<p>The %d questions that name a city account for %d of the %d Perplexity answers with a source list, %s to %s. The other %d questions ask about consumer products and name no city, so they are not in this table.</p>'
      % (res["city_questions"], res["city_answers"], res["n"], first, last, res["product_questions"]))
    a('<p><a href="cell_counts_perplexity_%s.csv">Cell counts (CSV)</a> | <a href="#limits">Limits</a></p>' % res["window_tag"])
    a('<p>For %s to %s, the CSV lists every site eligible to be named in each cell that has at least %d answers, with its count and share; cells with fewer print \'%s\'. Individual business sites are counted but not named. namebeam.ai, Namebeam\'s own site, is left out of these tables.</p>' % (first, last, MIN_CELL, TOO_FEW))
    a('<p class="nb-check" id="nb-check"><a class="btn" href="https://check.namebeam.ai/?utm_source=study&amp;utm_medium=page&amp;utm_content=city_sites_1202">Check your own city and trade, free</a> <a href="/record/">Record pages, by market</a>.</p>')
    a('<p>The Namebeam public record is free and the same for everyone. It never takes money, and no payment changes it. The separate Namebeam Monitor is planned as a paid tool for private tracking. <a href="https://namebeam.ai/monitor/?utm_source=study&amp;utm_medium=page&amp;utm_campaign=monitor_from_city_study_1202">Join the Monitor waitlist</a>.</p>')
    a('<p>Source: the Monitor waitlist page at namebeam.ai/monitor/, read %s.</p>' % esc(res["monitor_read"]))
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


def build_files(corpus, start, end, stamp, monitor_read, expect_sha=None, roster=None):
    """Return (res, {file name: bytes}). Writes nothing."""
    res = analyze(corpus, start, end, expect_sha, roster)
    res["stamp"] = stamp
    res["monitor_read"] = monitor_read
    table = res["cells"]
    rows = []
    for c in table:
        if not c["printed"]:
            rows.append([c["city"], c["topic"], c["answers"], TOO_FEW, "", "", ""])
            continue
        if not c["ranked"]:
            rows.append([c["city"], c["topic"], c["answers"], "no site on our hand list", "", "", ""])
        for d, k in c["ranked"]:
            rows.append([c["city"], c["topic"], c["answers"], d, scd.type_of(d), k, "%.4f" % (k / c["answers"])])
    files = {
        "index.html": render(res).encode("utf-8"),
        "cell_counts_perplexity_%s.csv" % res["window_tag"]: scdp.csv_bytes(
            ["city", "topic", "answers_in_cell", "site", "type", "answers_listing", "share"], rows),
    }
    for name, data in files.items():
        try:
            data.decode("ascii")
        except UnicodeDecodeError:
            refuse("non_ascii_output", "%s contains non-ASCII text; outputs must be ASCII" % name)
    return res, files


def run_build(a, roster=None):
    if not a.monitor_waitlist_read:
        refuse("missing_flag", "--monitor-waitlist-read \"YYYY-MM-DD H:MMAM CT\" is required: the page prints the time someone read the Monitor waitlist page, which a script cannot verify")
    if not READ_STAMP_RE.match(a.monitor_waitlist_read):
        refuse("bad_monitor_read", "--monitor-waitlist-read %r is not 'YYYY-MM-DD H:MMAM CT'" % a.monitor_waitlist_read)
    try:
        read_at = datetime.datetime.strptime(a.monitor_waitlist_read[:-3], "%Y-%m-%d %I:%M%p")
    except ValueError:
        refuse("bad_monitor_read", "--monitor-waitlist-read %r is not a real date and time" % a.monitor_waitlist_read)
    if read_at.strftime("%Y-%m-%d %H:%M") > scd.now_ct()[:16]:
        refuse("date_in_future", "--monitor-waitlist-read %s is after the Central clock now" % a.monitor_waitlist_read)
    if a.replace_published and not (a.reason or "").strip():
        refuse("reason_required", "--replace-published needs --reason \"<text>\"")
    if a.reason and not a.replace_published:
        refuse("reason_without_replace", "--reason only goes with --replace-published")
    if a.check_only and a.replace_published:
        refuse("conflicting_flags", "--check-only never writes; do not combine it with --replace-published")
    out_dir = os.path.abspath(a.out_dir)
    pth = os.path.join(out_dir, "index.html")
    if os.path.exists(pth) and not os.path.isfile(pth):  # refuse before anything reads it
        refuse("published_not_a_file", "index.html in out-dir exists but is not a regular file")
    missing = [n for n in LINKED_SCRIPTS if not os.path.isfile(os.path.join(out_dir, n))]
    if missing:
        refuse("linked_script_missing", "the page links %s, which %s not in %s" % (", ".join(missing), "is" if len(missing) == 1 else "are", out_dir))
    # The linked scripts must be the very scripts running now: an empty placeholder or an older copy cannot reproduce the page.
    differ = [n for n in LINKED_SCRIPTS if scdp.sha(scdp.read_bytes(os.path.join(out_dir, n))) != scdp.sha(scdp.read_bytes(os.path.join(HERE, n)))]
    if differ:
        refuse("linked_script_mismatch", "%s in out-dir %s not byte-identical to the script that is running" % (", ".join(differ), "is" if len(differ) == 1 else "are"))
    if a.counted_at:
        stamp = scdp.parse_stamp(a.counted_at)
    elif a.check_only:
        idx = os.path.join(out_dir, "index.html")
        m = re.search(r"Counted (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) CT by", scdp.read_bytes(idx).decode("utf-8", "replace")) if os.path.exists(idx) else None
        if not m:
            refuse("counted_at_required", "--check-only needs --counted-at when the out-dir has no index.html with a Counted stamp")
        stamp = scdp.parse_stamp(m.group(1))
    else:
        stamp = scd.now_ct().replace(" CT", "")
    res, files = build_files(a.corpus, a.start, a.end, stamp, a.monitor_waitlist_read, a.expect_corpus_sha256, roster)
    if getattr(a, "expect_no_run_days", None) is not None:
        want = [] if a.expect_no_run_days.strip().lower() == "none" else sorted(x.strip() for x in a.expect_no_run_days.split(",") if x.strip())
        if want != sorted(res["missing_day_list"]):
            refuse("no_run_days_mismatch", "the data has no run on %s but --expect-no-run-days says %s" % (", ".join(res["missing_day_list"]) or "no day", ", ".join(want) or "none"))
    built = dict(files)
    old_idx = os.path.join(out_dir, "index.html")
    expected_old = {}
    if os.path.exists(old_idx):  # dated corrections in the published page are carried into the rebuilt page (read only)
        old_bytes = scdp.read_bytes(old_idx)
        expected_old["index.html"] = scdp.sha(old_bytes)
        built["index.html"], copied, found = scdp.carry_corrections(built["index.html"], old_bytes)
        if found or a.replace_published:
            print("dated corrections in the published page: %d, copied into the new page: %d; rule: %s" % (found, copied, scdp.CORRECTION_RULE))
    if a.check_only:
        if not os.path.isdir(out_dir):
            print("MISSING out-dir %s" % out_dir)
            return 1
        return scdp.check_only(built, out_dir)
    wrote = scdp.publish(built, out_dir, a.replace_published, (a.reason or "").strip(), expected_old)
    pr = sum(1 for c in res["cells"] if c["printed"])
    print("wrote %s answers %d cells %d printed %d too_few %d run_days %d files %s" % (
        out_dir, res["n"], len(res["cells"]), pr, len(res["cells"]) - pr, res["run_days"], ",".join(wrote) if wrote else "none"))
    return 0


# ----------------------------------------------------------------- selftest
def _ns(corpus, out, **kw):
    d = dict(corpus=corpus, start="2026-11-01", end="2026-11-21", out_dir=out, counted_at="2026-12-01 22:40",
             monitor_waitlist_read="2026-12-02 3:20AM CT", expect_corpus_sha256=None, check_only=False,
             replace_published=False, reason=None)
    d.update(kw)
    return argparse.Namespace(**d)


def selftest():
    c = scd.Checks()
    qs = scdp.QS  # hvac_atlanta, roofing_dallas, personal_injury_law_dallas, ecommerce_skincare
    days21 = tuple("2026-11-%02d" % i for i in range(1, 22))
    days10 = days21[:10]
    c.check(city_of("segment_roofing_kansas_city") == "Kansas City" and city_of("segment_personal_injury_law_dallas") == "Dallas" and city_of("segment_hvac_atlanta") == "Atlanta", "city labels from slugs")
    c.check(city_of("segment_ecommerce_skincare") is None and city_of("segment_plumbing_atlanta") is None, "product and unknown slugs name no city")
    c.refusal(lambda: city_of("segment_hvac_"), "no_city", "a topic prefix with no city refuses")
    c.check(group_of("segment_ecommerce_skincare") is None and group_of("segment_hvac_mars") == "HVAC", "product has no topic; hvac_mars is an HVAC cell")
    c.refusal(lambda: group_of("segment_plumbing_atlanta"), "unclassified_niche", "an unknown topic refuses")
    c.refusal(lambda: compute_cells([("segment_hvac_atlanta", "2026-11-01", ("a.com",)), ("segment_hvac_atlanta", "2026-11-01", ("a.com",))]), "duplicate_answer", "one answer repeated refuses in the cell counter")
    only = compute_cells([("segment_hvac_atlanta", "2026-11-0%d" % i, ("a.com",)) for i in range(1, 10)])
    c.check(len(only[("Atlanta", "HVAC")]["answers"]) == 9, "nine distinct answers count as nine")
    with tempfile.TemporaryDirectory(prefix="study_city_selftest_") as tmp:
        n = [0]

        def corpus(rows):
            n[0] += 1
            p = os.path.join(tmp, "c%d.csv" % n[0])
            scdp.swrite(p, rows)
            return p

        def build(rows, start="2026-11-01", end="2026-11-21"):
            return build_files(corpus(rows), start, end, "2026-12-01 22:40", "2026-12-02 3:20AM CT", None, qs)

        res, files = build(scdp.sbase(days21, qs))
        byk = {(x["city"], x["topic"]): x for x in res["cells"]}
        hv = byk[("Atlanta", "HVAC")]
        page = files["index.html"].decode("ascii")
        csvtxt = files[[k for k in files if k.endswith(".csv")][0]].decode("ascii")
        c.check(len(res["cells"]) == 3 and hv["answers"] == 21 and hv["printed"], "three cells; 21 distinct answers print")
        c.check(hv["top3"][0] == ("forbes.com", 21), "a site is counted once per answer")
        c.check("acme-hvac.com" not in page and "acme-hvac.com" not in csvtxt, "an individual business site is never named")
        c.check(res["product_questions"] == 1 and res["city_questions"] == 3 and res["cities"] == ["Atlanta", "Dallas"], "product question and cities counted")
        c.check(csvtxt.splitlines()[0] == "city,topic,answers_in_cell,site,type,answers_listing,share" and "forbes.com" in csvtxt, "csv header and a named site")
        res10, files10 = build(scdp.sbase(days10, qs), end="2026-11-10")
        pg10 = files10["index.html"].decode("ascii")
        csv10 = files10[[k for k in files10 if k.endswith(".csv")][0]].decode("ascii")
        c.check(all(not x["printed"] for x in res10["cells"]) and pg10.count(TOO_FEW) >= 3 and "forbes.com" not in pg10.split("<tbody>")[1].split("</tbody>")[0], "cells under 20 answers print no site")
        c.check(csv10.count(TOO_FEW) == 3 and "forbes.com" not in csv10, "csv prints too few for every small cell")
        # the Counter attack: one Atlanta HVAC answer repeated 20 times on one day
        rep = scdp.sbase(days10, qs)
        base_row = [r for r in rep if r["niche"] == "segment_hvac_atlanta" and r["engine"] == "perplexity"][0]
        rep += [dict(base_row) for _ in range(19)]
        c.refusal(lambda: build(rep, end="2026-11-10"), "duplicate_key", "20 repeats of one answer refuse (same date, same check id)")
        swap = [r for r in scdp.sbase(days21, qs) if not (r["niche"] == "segment_hvac_atlanta" and r["date_utc"] == "2026-11-05" and r["engine"] == "perplexity")]
        swap.append(dict(base_row))
        c.refusal(lambda: build(swap), "duplicate_key", "a missing answer replaced by a duplicate refuses")
        gap = [r for r in scdp.sbase(days21, qs) if not (r["niche"] == "segment_hvac_atlanta" and r["date_utc"] == "2026-11-05" and r["engine"] == "perplexity")]
        c.refusal(lambda: build(gap), "missing_answer", "a missing answer refuses")
        odd = scdp.sbase(days10, qs) + [scdp.srow(d, "segment_plumbing_atlanta", "perplexity", "https://forbes.com/y", scdp.PRESET_FLAG) for d in days10]
        c.refusal(lambda: build(odd, end="2026-11-10"), "question_roster_mismatch", "an unknown city question refuses")
        c.refusal(lambda: build_files(corpus(scdp.sbase(days21, qs)), "2026-11-01", "2026-11-21", "2026-12-01 22:40", "2026-12-02 3:20AM CT", "0" * 64, qs), "corpus_sha_mismatch", "a wrong pinned corpus hash refuses")
        pinned = scdp.sha(scdp.read_bytes(corpus(scdp.sbase(days21, qs))))
        c.check(build_files(os.path.join(tmp, "c%d.csv" % n[0]), "2026-11-01", "2026-11-21", "2026-12-01 22:40", "2026-12-02 3:20AM CT", pinned, qs)[0]["sha"] == pinned, "the right pinned hash passes")

        # publish, check-only, replace, corrections
        out = os.path.join(tmp, "study")
        os.makedirs(out)
        for name in LINKED_SCRIPTS:
            shutil.copyfile(os.path.join(HERE, name), os.path.join(out, name))
        good = corpus(scdp.sbase(days21, qs))
        c.check(run_build(_ns(good, out), qs) == 0 and len(os.listdir(out)) == 5, "a fresh build writes index.html and one cell csv beside the scripts")
        c.check(run_build(_ns(good, out, check_only=True), qs) == 0, "check-only is identical right after a build")
        c.check(run_build(_ns(good, out), qs) == 0, "a second build writes nothing and succeeds")
        idx = os.path.join(out, "index.html")
        old_bytes = scdp.read_bytes(idx)
        with open(idx, "wb") as fh:
            fh.write(old_bytes.replace(b"HVAC", b"HVAX", 1))
        c.check(run_build(_ns(good, out, check_only=True), qs) == 1, "check-only reports an edited page as different")
        c.refusal(lambda: run_build(_ns(good, out), qs), "published_files_differ", "a differing page needs --replace-published")
        c.refusal(lambda: run_build(_ns(good, out, replace_published=True), qs), "reason_required", "--replace-published needs a reason")
        with open(idx, "wb") as fh:
            fh.write(old_bytes.replace(b"</div>\n</main>", b"<p>2026-12-03 Correction: a test correction.</p>\n</div>\n</main>"))
        c.check(run_build(_ns(good, out, replace_published=True, reason="selftest"), qs) == 0 and b"2026-12-03 Correction: a test correction." in scdp.read_bytes(idx), "a dated correction survives a replace")
        c.check(run_build(_ns(good, out, check_only=True), qs) == 0, "check-only identical with the carried correction")
        with open(os.path.join(out, "cell_counts_perplexity_2026-10-01_to_2026-10-02.csv"), "wb") as fh:
            fh.write(b"x\n")
        c.refusal(lambda: run_build(_ns(good, out), qs), "stale_study_files", "a stale cell csv refuses")
        os.remove(os.path.join(out, "cell_counts_perplexity_2026-10-01_to_2026-10-02.csv"))
        os.remove(os.path.join(out, "study_cited_domains.py"))
        c.refusal(lambda: run_build(_ns(good, out), qs), "linked_script_missing", "a missing linked script refuses")
        with open(os.path.join(out, "study_cited_domains.py"), "wb") as fh:
            fh.write(b"# linked script placeholder\n")
        c.refusal(lambda: run_build(_ns(good, out), qs), "linked_script_mismatch", "an empty placeholder in place of a linked script refuses")
        shutil.copyfile(os.path.join(HERE, "study_cited_domains.py"), os.path.join(out, "study_cited_domains.py"))
        c.refusal(lambda: run_build(_ns(good, out, monitor_waitlist_read="2099-01-01 3:20AM CT"), qs), "date_in_future", "a future Monitor read time refuses")
        c.refusal(lambda: run_build(_ns(good, out, monitor_waitlist_read="2026-13-45 3:20AM CT"), qs), "bad_monitor_read", "an impossible Monitor read date refuses")
        c.refusal(lambda: run_build(_ns(good, out, expect_no_run_days="2026-11-03"), qs), "no_run_days_mismatch", "a wrong list of no-run days refuses")
        c.refusal(lambda: run_build(_ns(good, out, monitor_waitlist_read=None), qs), "missing_flag", "the monitor read time is required")
        c.refusal(lambda: run_build(_ns(good, out, monitor_waitlist_read="yesterday"), qs), "bad_monitor_read", "the monitor read time has a fixed form")
        c.refusal(lambda: run_build(_ns(good, out, check_only=True, replace_published=True, reason="x"), qs), "conflicting_flags", "check-only and replace conflict")

        # a directory in place of index.html must refuse before anything is touched
        out2 = os.path.join(tmp, "study2")
        os.makedirs(os.path.join(out2, "index.html"))
        for name in LINKED_SCRIPTS:
            shutil.copyfile(os.path.join(HERE, name), os.path.join(out2, name))
        c.refusal(lambda: run_build(_ns(good, out2, replace_published=True, reason="selftest"), qs), "published_not_a_file", "a directory in place of index.html refuses")
    for path in (os.path.join(HERE, "study_cited_domains_by_city.py"),):
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        c.check(not re.search(r"^\s*assert\b", src, re.M), "no assert statements in this file")
        c.check(all(ord(ch) < 128 for ch in src), "this file is ASCII")
    if c.failed or c.n == 0:
        print("SELFTEST FAIL (%d of %d checks failed: %s)" % (len(c.failed), c.n, "; ".join(c.failed)))
        return 1
    print("SELFTEST PASS (%d checks)" % c.n)
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="Perplexity cited-domains by-city page builder; see the module docstring for the quoted-path commands.")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--corpus", help="path to citation_corpus.csv (required)")
    ap.add_argument("--expect-corpus-sha256", help="refuse unless the corpus bytes hash to this value (pins the snapshot)")
    ap.add_argument("--expect-no-run-days", help="comma list of the run days that had no run (the page prints them), or none; the build refuses if the data differs (required)")
    ap.add_argument("--start", help="first run day, YYYY-MM-DD; must equal the first run day in the data (required)")
    ap.add_argument("--end", help="last run day or the day after it, YYYY-MM-DD (required)")
    ap.add_argument("--out-dir", help="the study folder: index.html, the cell csv and the three linked scripts (required)")
    ap.add_argument("--counted-at", help="Central time stamp 'YYYY-MM-DD HH:MM' to print; default is the clock now (check-only default: the stamp in the existing index.html)")
    ap.add_argument("--monitor-waitlist-read", help="'YYYY-MM-DD H:MMAM CT' when someone read the Monitor waitlist page (required for a build)")
    ap.add_argument("--check-only", action="store_true", help="rebuild in memory and compare byte for byte with --out-dir; exit 0 identical, 1 not")
    ap.add_argument("--replace-published", action="store_true", help="allow replacing existing different files; needs --reason")
    ap.add_argument("--reason", help="why published files are being replaced")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    for name in ("corpus", "start", "end", "out_dir", "expect_corpus_sha256", "expect_no_run_days"):
        if not getattr(a, name):
            ap.error("--%s is required" % name.replace("_", "-"))
    return run_build(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
