#!/usr/bin/env python3
"""Perplexity-only cited-domains study: builds the public page and its two CSVs.

Reads a citation corpus CSV ONCE as bytes (the printed sha256 is the hash of exactly
those bytes, line endings and any BOM included; the rows are parsed from the same
bytes), keeps Perplexity rows in the window with no FAILED flag and a non-empty
sources_cited, normalizes each cited URL to a registrable domain (helpers imported from
study_cited_domains.py in this folder), and writes:
  index.html, domains_perplexity_<window>.csv, segments_perplexity_<window>.csv
Every number on the page is computed here. Gemini is out of scope on purpose: its
citations are unresolvable redirects (see the page's limits). No network.

Both scripts live in this study folder. Run from any working directory with quoted
paths. The corpus, the window and the output folder are required arguments; there are
no defaults that depend on the current directory:

  STUDY="/path/to/studies/perplexity-cited-domains-local-business-2026-11"
  python3 -I "$STUDY/study_cited_domains_page.py" --selftest
  python3 -I -O "$STUDY/study_cited_domains_page.py" --selftest

  # Rebuild the published page and prove it is unchanged (exit 0 identical, 1 not):
  python3 -I "$STUDY/study_cited_domains_page.py" --corpus "/path/to/citation_corpus.csv" \
      --expect-corpus-sha256 "<64 hex of the pinned corpus snapshot>" --expect-no-run-days 2026-11-23,2026-11-25 \
      --start 2026-11-01 --end 2026-11-30 --out-dir "$STUDY" \
      --counted-at "2026-12-01 22:40" --monitor-live-read 2026-12-01 --wall-read 2026-12-01 \
      --check-only

Window rule: the first run day in the data must equal --start; the last run day must be
--end or the day before it (--end 2026-11-30 gives a page window ending 2026-11-29, the
last data day). The page window is first run day to last run day.

Claims a script cannot verify print only when the caller supplies a dated flag, and the
build refuses without them: --monitor-live-read DATE (the day the Monitor was seen live)
and --wall-read DATE (the day the wall text on namebeam.ai/monitor/ was read).

Row integrity: the build refuses on a repeated (date, question) key, a missing (date,
question), a question set that is not exactly the hard-coded 21-question roster
(QUESTION_ROSTER), a kept Perplexity row whose flags column lacks the complete token
pplx:agent-fast, a day that has rows but no kept Perplexity answer, a prompt_variant or run
outside the published set, an unclassified niche, a malformed source URL (including a
non-numeric or out-of-range port), a Gemini source that is not a grounding redirect, a
Gemini FAILED row that does not record HTTP status 402 exactly, a window that does not
match the data, and any non-ASCII output. Each refusal is one line on stderr starting REFUSE and a name.

Output safety: all three files are built in a temp directory first. If the out-dir
already holds one of them with different bytes, the build refuses unless you pass
--replace-published --reason "<text>" (old and new sha256 of each file and the reason
print). Stale domains_*.csv or segments_*.csv with other names in the out-dir always
refuse. Replacement is atomic and safe: the complete three-file set is staged in a fresh
sibling directory of the out-dir, verified (sizes and sha256 print), the originals are
backed up there, and only then does one pass of os.replace promote the changed files; if
any replace fails, the originals are restored from the staging backup and the build
refuses (promote_failed_rolled_back). --check-only writes nothing at all. Dated
corrections: a dated correction line is a <p> or <li> in index.html whose text starts with
YYYY-MM-DD, optional separators, then the word Correction. Every such line in the existing
published page is copied into the new page when the rebuild lacks it, and promotion
refuses (correction_not_carried) if one cannot be carried or is still absent.

Stdlib only. ASCII output only. Contains no assert statements, so python3 -I -O
behaves the same as python3 -I.
"""
import argparse
import collections
import csv
import datetime
import hashlib
import html
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True  # importing the helper must not drop a __pycache__ into the study folder
_helper_path = os.path.join(HERE, "study_cited_domains.py")
if not os.path.isfile(_helper_path):
    sys.stderr.write("REFUSE linked_script_missing: " + _helper_path + " is not next to this script, so nothing was built or written\n")
    sys.exit(1)
_spec = importlib.util.spec_from_file_location("scd", _helper_path)
scd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scd)
refuse = scd.refuse

SLUG = "perplexity-cited-domains-local-business-2026-11"
LISTED_TYPES = ("directory", "publisher", "review", "government (.gov)")
PRODUCT_TOPIC = "Ecommerce products"
LAW_TOPIC = "Personal injury and family law"
GROUPS = [
    ("HVAC", ("hvac",)),
    (LAW_TOPIC, ("personal_injury_law", "family_law")),
    ("Roofing", ("roofing",)),
    ("Health insurance", ("health_insurance",)),
    ("Dental", ("dental",)),
    (PRODUCT_TOPIC, ("ecommerce",)),
]
# Values found in the published run. Anything else in the window is refused.
ALLOWED_VARIANTS = {"1"}
ALLOWED_RUNS = {"1"}
PRESET_FLAG = "pplx:agent-fast"
# The 21 fixed questions of the published run, as they appear in the niche column (derived from
# the 567 kept Perplexity rows of 2026-11-01 to 2026-11-29: 21 distinct values, 27 answers each).
# The build refuses unless the kept questions are EXACTLY this set, so removing a question from
# every day cannot shrink the grid and pass.
QUESTION_ROSTER = (
    "segment_dental_charlotte",
    "segment_ecommerce_home_coffee_gear",
    "segment_ecommerce_organic_dog_food",
    "segment_ecommerce_running_shoes",
    "segment_ecommerce_skincare",
    "segment_family_law_denver",
    "segment_health_insurance_denver",
    "segment_health_insurance_kansas_city",
    "segment_hvac_atlanta",
    "segment_hvac_houston",
    "segment_hvac_phoenix",
    "segment_hvac_tampa",
    "segment_personal_injury_law_atlanta",
    "segment_personal_injury_law_chicago",
    "segment_personal_injury_law_dallas",
    "segment_personal_injury_law_houston",
    "segment_personal_injury_law_phoenix",
    "segment_roofing_charlotte",
    "segment_roofing_dallas",
    "segment_roofing_denver",
    "segment_roofing_miami",
)
OUT_ROLES = ("index.html", "domains", "segments")

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen"]
_TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty", 6: "sixty", 7: "seventy", 8: "eighty", 9: "ninety"}


def num_word(n):
    """Number word for 0 to 99; digits for anything else. Never raises."""
    if not isinstance(n, int) or n < 0 or n > 99:
        return str(n)
    if n < 20:
        return _ONES[n]
    t, o = divmod(n, 10)
    return _TENS[t] + ("-" + _ONES[o] if o else "")


def prefix_of(niche):
    n = niche[len("segment_"):] if niche.startswith("segment_") else niche
    for label, prefixes in GROUPS:
        for p in prefixes:
            if n == p or n.startswith(p + "_"):
                return label, p, n
    return "other", None, n


def group_of(niche):
    return prefix_of((niche or "").strip())[0]


def pct(n, d):
    return "n/a" if d == 0 else "%.1f%%" % (100.0 * n / d)


def esc(s):
    return html.escape(str(s), quote=True)


def city_key(niche, markets):
    """City of a city-question: the market column when present, else the slug remainder
    after the topic prefix (segment_hvac_kansas_city -> kansas_city). None for products."""
    label, p, n = prefix_of(niche)
    if label == PRODUCT_TOPIC:
        return None
    if markets:
        return " ".join(sorted(markets)[0].split()).lower()
    rest = n[len(p) + 1:] if p and n.startswith(p + "_") else ""
    if not rest:
        refuse("no_city", "question %r has no market value and no city in its slug" % niche)
    return rest


# The selftest turns this off for small fixtures that have no Gemini rows; real builds leave it on.
REQUIRE_GEMINI = True


def analyze(corpus, start, end, roster=None):
    """Read the corpus once, enforce row integrity, return the model for the page.

    roster is the explicit set of expected questions; None means QUESTION_ROSTER (the 21
    published questions). Only the selftest passes another roster, for its small fixtures."""
    roster = tuple(QUESTION_ROSTER if roster is None else roster)
    start, end = scd.check_window(start, end)
    sha, all_rows = scd.read_corpus(corpus)
    win = []
    preset_days = []
    for line, r in all_rows:
        day = scd.day_of(r["date_utc"])
        if day is None:
            refuse("bad_date_utc", "corpus line %d has date_utc %r" % (line, r["date_utc"][:30]))
        eng = scd.norm_engine(r["engine"])
        if eng == "perplexity" and not scd.is_failed(r["flags"]) and PRESET_FLAG in scd.flag_tokens(r["flags"]):
            preset_days.append(day)
        if eng not in ("perplexity", "gemini") or not (start <= day <= end):
            continue
        r["_day"], r["_eng"], r["_line"], r["_niche"] = day, eng, line, r["niche"].strip()
        win.append(r)

    # Variant and run values must be the published ones.
    for r in win:
        v, ru = r["prompt_variant"].strip(), r["run"].strip()
        if v not in ALLOWED_VARIANTS:
            refuse("unknown_prompt_variant", "corpus line %d has prompt_variant %r; published run has only %s" % (r["_line"], v[:40], ",".join(sorted(ALLOWED_VARIANTS))))
        if ru not in ALLOWED_RUNS:
            refuse("unknown_run", "corpus line %d has run %r; published run has only %s" % (r["_line"], ru[:40], ",".join(sorted(ALLOWED_RUNS))))

    pw = [r for r in win if r["_eng"] == "perplexity"]
    gem = [r for r in win if r["_eng"] == "gemini"]
    kept = [r for r in pw if not scd.is_failed(r["flags"])]
    if not kept:
        refuse("empty_window", "no kept Perplexity rows between %s and %s" % (start, end))
    if REQUIRE_GEMINI and not gem:
        refuse("gemini_rows_missing", "no Gemini rows between %s and %s; the page states what Gemini returned, and a renamed or missing engine would drop those checks" % (start, end))
    # check_id names the question: one non-blank id per question slug and one slug per id, both engines.
    id_of, slug_of = {}, {}
    for r in kept + gem:
        cid = r["check_id"].strip()
        if not cid:
            refuse("check_id_blank", "corpus line %d has a blank check_id" % r["_line"])
        if id_of.setdefault(r["_niche"], cid) != cid or slug_of.setdefault(cid, r["_niche"]) != r["_niche"]:
            refuse("check_id_mismatch", "corpus line %d: check_id %s and question %s are not one-to-one across the window" % (r["_line"], cid, r["_niche"]))

    # One kept answer per (date, question); the question set comes from the data.
    keys = collections.Counter((r["_day"], r["_niche"]) for r in kept)
    dups = sorted(k for k, c in keys.items() if c > 1)
    if dups:
        refuse("duplicate_key", "%d (date, question) keys have more than one kept Perplexity row, first %s %s x%d" % (len(dups), dups[0][0], dups[0][1], keys[dups[0]]))
    gkeys = collections.Counter((r["_day"], r["_niche"]) for r in gem if not scd.is_failed(r["flags"]))
    gdups = sorted(k for k, c in gkeys.items() if c > 1)
    if gdups:
        refuse("duplicate_key", "gemini (date, question) %s %s has more than one kept row" % gdups[0])
    run_days = sorted({r["_day"] for r in kept})
    questions = sorted({r["_niche"] for r in kept})
    # The question set must equal the explicit roster, not whatever rows survived.
    absent = sorted(set(roster) - set(questions))
    extra = sorted(set(questions) - set(roster))
    if absent or extra:
        refuse("question_roster_mismatch", "kept questions differ from the %d-question roster: missing %s; unexpected %s" % (
            len(roster), ", ".join(absent[:3]) + (" and %d more" % (len(absent) - 3) if len(absent) > 3 else "") if absent else "none",
            ", ".join(extra[:3]) + (" and %d more" % (len(extra) - 3) if len(extra) > 3 else "") if extra else "none"))
    failed_keys = {(r["_day"], r["_niche"]) for r in pw if scd.is_failed(r["flags"])}
    missing_keys = [(d, q) for d in run_days for q in questions if (d, q) not in keys]
    if missing_keys:
        d, q = missing_keys[0]
        refuse("missing_answer", "%d (date, question) answers are missing, first %s %s (%s)" % (
            len(missing_keys), d, q, "only a FAILED row exists" if (d, q) in failed_keys else "no row"))

    # Window must match the data.
    first, last = run_days[0], run_days[-1]
    if first != start:
        refuse("window_start_mismatch", "first run day in the data is %s but --start is %s" % (first, start))
    gap = (datetime.date.fromisoformat(end) - datetime.date.fromisoformat(last)).days
    if gap not in (0, 1):
        refuse("window_end_mismatch", "last run day in the data is %s but --end is %s; --end must be the last run day or the day after it" % (last, end))
    late = [r for r in win if r["_day"] > last]
    if late:
        refuse("rows_after_last_run_day", "%s row on %s has no kept Perplexity answers that day" % (late[0]["_eng"], late[0]["_day"]))
    w0, w1 = datetime.date.fromisoformat(first), datetime.date.fromisoformat(last)
    allday = [(w0 + datetime.timedelta(days=i)).isoformat() for i in range((w1 - w0).days + 1)]
    run_set = set(run_days)
    missing_days = [d for d in allday if d not in run_set]
    for d in missing_days:
        stray = [r for r in win if r["_day"] == d]
        if stray:
            refuse("missing_day", "%s has %d %s rows but no kept Perplexity answer, so it is not a no-run day" % (d, len(stray), stray[0]["_eng"]))

    # Every question must be classified into a topic; none may drop out of the topic table.
    for q in questions:
        if group_of(q) == "other":
            refuse("unclassified_niche", "question %r is not in any topic group; add it to GROUPS before building" % q)

    # Cities: market column when present, else the slug remainder after the topic prefix.
    markets = collections.defaultdict(set)
    for r in kept:
        if r["market"].strip():
            markets[r["_niche"]].add(" ".join(r["market"].split()))
    for q, ms in markets.items():
        if len(ms) > 1 and group_of(q) != PRODUCT_TOPIC:
            refuse("inconsistent_market", "question %r has more than one market value" % q)
    city_qs = [q for q in questions if group_of(q) != PRODUCT_TOPIC]
    with_market = [q for q in city_qs if markets.get(q)]
    if with_market and len(with_market) != len(city_qs):
        refuse("mixed_city_source", "some city questions have a market value and some do not")
    cities = {city_key(q, markets.get(q)) for q in city_qs}

    # Preset claim: every kept Perplexity row in the window carries the preset flag as a COMPLETE
    # token (pplx:agent-fast-v2 and xpplx:agent-fast are not the preset).
    if any(PRESET_FLAG not in scd.flag_tokens(r["flags"]) for r in kept):
        refuse("preset_flag_missing", "a kept Perplexity row lacks flag %s; the page says every kept row is from that setting" % PRESET_FLAG)
    preset_since = min(preset_days)

    # Source parsing.
    analyzed = []
    empty = 0
    for r in kept:
        info = scd.read_sources(r["sources_cited"])
        if info["dropped"] or info["malformed"]:
            tok = (info["dropped"] + info["malformed"])[0]
            refuse("malformed_source", "corpus line %d has a source token that is not a usable http(s) URL with a public host: %r" % (r["_line"], tok[:60]))
        if not info["urls"]:
            empty += 1
            continue
        if any(dom == scd.UNRESOLVED for _, _, dom in info["urls"]):
            refuse("perplexity_redirect_source", "corpus line %d: a Perplexity source is a Gemini grounding redirect" % r["_line"])
        analyzed.append((r, [u for u, _, _ in info["urls"]], [dom for _, _, dom in info["urls"]]))
    if not analyzed:
        refuse("no_analyzable_rows", "window %s to %s has no kept Perplexity row with a source list" % (first, last))

    # Gemini side: only claims the data supports.
    gem_kept = [r for r in gem if not scd.is_failed(r["flags"])]
    gem_failed = [r for r in gem if scd.is_failed(r["flags"])]
    gem_redirect_days = []
    for r in gem_kept:
        info = scd.read_sources(r["sources_cited"])
        if not info["urls"] and not info["dropped"] and not info["malformed"]:
            continue
        if info["dropped"] or info["malformed"] or any(dom != scd.UNRESOLVED for _, _, dom in info["urls"]):
            refuse("gemini_non_redirect_source", "corpus line %d: a Gemini source is not a vertexaisearch grounding redirect; the page text says Gemini lists redirects only" % r["_line"])
        gem_redirect_days.append(r["_day"])
    if gem_failed and any(scd.http_status(r["flags"]) != 402 for r in gem_failed):
        refuse("gemini_failure_not_billing", "a Gemini FAILED row does not record HTTP status 402 exactly; the page text names a billing error only")

    n = len(analyzed)
    cite = collections.Counter()
    url_cites = collections.Counter()
    by_group = collections.defaultdict(list)
    answers_per_q = collections.Counter(r["_niche"] for r, _, _ in analyzed)
    for r, urls, doms in analyzed:
        for d in set(doms):
            cite[d] += 1
        for d in doms:
            url_cites[d] += 1
        by_group[group_of(r["_niche"])].append(set(doms))
    group_qs = collections.defaultdict(set)
    for q in questions:
        group_qs[group_of(q)].add(q)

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
        groups.append({"label": label, "segments": len(group_qs[label]), "answers": len(sets), "top3": top3})
        seg_mix_parts.append("%s %d" % (label, len(group_qs[label])))
    listed = sorted(((d, k) for d, k in cite.items() if scd.type_of(d) in LISTED_TYPES), key=lambda kv: (-kv[1], kv[0]))
    top_listed = [(d, k, url_cites[d], scd.type_of(d)) for d, k in listed[:15]]
    nb_days = {r["_day"] for r, _, doms in analyzed if scd.NAMEBEAM in doms}
    nb_answers = sum(1 for _, _, doms in analyzed if scd.NAMEBEAM in doms)
    law_groups = [g for g in groups if g["label"] == LAW_TOPIC]
    law_lead_directory = bool(law_groups and law_groups[0]["top3"] and scd.type_of(law_groups[0]["top3"][0][0]) == "directory")
    justia_in_legal = sum(1 for st in by_group.get(LAW_TOPIC, []) if "justia.com" in st)
    if cite.get("justia.com", 0) != justia_in_legal:
        refuse("justia_outside_law_topic", "justia.com is listed in %d answers but only %d are in the law topic" % (cite.get("justia.com", 0), justia_in_legal))

    return {
        "n": n, "cite": cite, "urls": sum(len(u) for _, u, _ in analyzed), "first": first, "last": last,
        "segments": len(questions), "legal_segments": len(group_qs.get(LAW_TOPIC, ())), "justia_in_legal": justia_in_legal,
        "law_lead_directory": law_lead_directory, "cities": len(cities),
        "product_segments": len(group_qs.get(PRODUCT_TOPIC, ())),
        "top_listed": top_listed, "groups": groups, "segment_mix": "; ".join(seg_mix_parts),
        "run_days": len(run_days), "calendar_days": len(allday),
        "missing_days": (missing_days[0] if len(missing_days) == 1 else ", ".join(missing_days[:-1]) + " or " + missing_days[-1]) if missing_days else "none",
        "missing_day_list": list(missing_days),
        "nb_answers": nb_answers, "nb_days": len(nb_days),
        "window_tag": "%s_to_%s" % (first, last), "sha": sha, "perp_rows": len(kept), "empty": empty,
        "preset_since": preset_since,
        "gem_rows": len(gem), "gem_redirect": len(gem_redirect_days), "gem_failed": len(gem_failed),
        "gem_first": min(gem_redirect_days) if gem_redirect_days else "n/a",
        "gem_last": max(gem_redirect_days) if gem_redirect_days else "n/a",
        "gem_failed_first": min(r["_day"] for r in gem_failed) if gem_failed else "n/a",
        "segs": [(q, answers_per_q.get(q, 0)) for q in questions], "domain_rows": sorted(cite.items(), key=lambda kv: (-kv[1], kv[0])),
        "url_cites": url_cites,
        # one (question, day, sorted distinct domains) per analyzed answer, for the by-city builder
        "answer_sets": [(r["_niche"], r["_day"], tuple(sorted(set(doms)))) for r, _u, doms in analyzed],
    }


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
    title = "Which websites did Perplexity list as sources for local-business questions, %s to %s?" % (res["first"], res["last"])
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
    if res["empty"] == 0:
        listed_clause = "Perplexity returned a source list for all %d of those answers" % n
    else:
        listed_clause = "Perplexity returned a source list for %d of its %d answers" % (n, res["perp_rows"])
    if top:
        overall = res["domain_rows"][0] if res["domain_rows"] else None
        if overall is not None and (overall[0] != top[0][0] and overall[1] > top[0][1]):
            most = "The most often listed site that could be named was %s, in %d of %d answers (%s)." % (esc(top[0][0]), top[0][1], n, pct(top[0][1], n))
        else:
            most = "The most often listed site was %s, in %d of %d answers (%s)." % (esc(top[0][0]), top[0][1], n, pct(top[0][1], n))
    else:
        most = "No site in this window could be classified as a directory, publisher, review site or government site, so none is named."
    gem_intro = " Gemini, the other engine in this collection, lists its sources as redirect links that do not name the site (see limits)." if res["gem_redirect"] else ""
    a('<p>We counted the websites Perplexity listed as sources in %d answers to %d fixed questions about local services and consumer products, %s to %s. %s (%s URLs, %d distinct sites). %s All domain counts are Perplexity only.%s'
      % (n, res["segments"], res["first"], res["last"], listed_clause, "{:,}".format(res["urls"]), len(cite), most, gem_intro))
    if res["legal_segments"]:
        law = "%s of the %d questions were about law." % (num_word(res["legal_segments"]).capitalize(), res["segments"])
        if cite.get("justia.com", 0):
            law += " All %d answers listing justia.com were in that topic." % cite["justia.com"]
        law += " Those questions are personal injury and family law"
        law += ", and legal directories lead those answers." if res["law_lead_directory"] else "."
        law += " Read the by-topic table before you read the overall table."
        a('<p>%s</p>' % law)
    a('<h2>Most-listed sites eligible to be named, all questions</h2>')
    if top:
        a('<p>Share is the number of answers that listed the site at least once, divided by %d answers, %s to %s. The table shows up to 15 of the most-listed sites eligible to be named, which are the sites we could classify as a directory, publisher, review site or government site; individual business websites are counted but not named here.</p>' % (n, res["first"], res["last"]))
        a('<table>')
        a('<thead><tr><th>Rank</th><th>Site</th><th>Type</th><th>Answers listing it</th><th>Share of answers</th><th>URLs listed</th></tr></thead>')
        a('<tbody>')
        for i, (d, k, u, t) in enumerate(top, 1):
            a('<tr><td>%d</td><td>%s</td><td>%s</td><td>%d of %d</td><td>%s</td><td>%d</td></tr>' % (i, esc(d), esc(t), k, n, pct(k, n), u))
        a('</tbody>')
        a('</table>')
    else:
        a('<p>No table is shown because no site could be classified as a directory, publisher, review site or government site. Individual business websites are counted but not named here.</p>')
    if res["missing_days"] == "none":
        runs = "%d run days out of %d calendar days; a run on every day" % (res["run_days"], res["calendar_days"])
    else:
        runs = "%d run days out of %d calendar days; no run on %s" % (res["run_days"], res["calendar_days"], res["missing_days"])
    a('<p>Source: Namebeam citation collection, Perplexity Agent API preset fast, %s to %s (%s). Counted %s CT by tools/study_cited_domains_page.py.</p>' % (res["first"], res["last"], runs, res["stamp"]))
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
    # These two claims cannot be checked by a script; they print only from the dated flags.
    a('<p>The Namebeam public record is free and the same for everyone. It never takes money, and no payment changes it. The Namebeam Monitor is a separate paid tool for private tracking: <a href="https://namebeam.ai/monitor/?utm_source=study&amp;utm_medium=page&amp;utm_campaign=monitor_from_study_1201">namebeam.ai/monitor/</a>, live %s.</p>' % esc(res["monitor_live_read"]))
    a('<p>Source: wall text printed on namebeam.ai/monitor/, read %s.</p>' % esc(res["wall_read"]))
    a('')
    a('<h2 id="limits">What these counts do not show</h2>')
    a('<p>Window of every figure on this page: %s to %s.</p>' % (res["first"], res["last"]))
    a('<h3>Which engines</h3>')
    eng = "This page covers Perplexity only."
    if res["gem_redirect"]:
        eng += " Gemini answers in the same collection list their sources as redirect links from Google, so the collection does not identify the destination sites: %d Gemini answers were redirect-only, %s to %s." % (res["gem_redirect"], res["gem_first"], res["gem_last"])
    if res["gem_failed"]:
        eng += " Gemini calls also failed with a billing error from %s, which left %d failed rows." % (res["gem_failed_first"], res["gem_failed"])
    if res["gem_rows"]:
        eng += " No Gemini site share can be computed, and a zero for Gemini would mean unreadable, not none."
    a('<p>%s</p>' % eng)
    a('<h3>Questions and sample</h3>')
    a('<p>From %s to %s, on each of the %d run days, the record asked %d fixed questions and collected one Perplexity answer per question: %d name a city (%d cities) and %d ask about products with no city. We chose them. They are not a sample of all searches or all markets, and shares would differ with other questions. The mix is printed above.</p>' % (res["first"], res["last"], res["run_days"], res["segments"], res["segments"] - res["product_segments"], res["cities"], res["product_segments"]))
    a('<h3>Run days and the engine setting</h3>')
    if res["missing_days"] == "none":
        days = "There are %d run days out of %d calendar days; a run on every day." % (res["run_days"], res["calendar_days"])
    else:
        days = "There are %d run days out of %d calendar days; no run on %s." % (res["run_days"], res["calendar_days"], res["missing_days"])
    a('<p>%s Perplexity answers come from the Agent API with the fast preset since %s, and rows from that setting are all kept. One answer per question per day means a day-to-day change in a share can reflect run-to-run variation. We did not measure that variation for this series.</p>' % (days, res["preset_since"]))
    a('<h3>What "listed as a source" means</h3>')
    a('<p>The count is of sites returned in the answer\'s source list. We did not test which of them the answer text quotes or links. A listing does not show that the site influenced the answer, that a person visited it, or that its owner paid for or asked for the listing. Nothing here rates a site or a business.</p>')
    a('<h3>Site types</h3>')
    a('<p>Types come from a hand list built from the sites seen in this window. A site not on the list is not classified and can be a directory or a publisher we did not label. Individual business websites sit in the unclassified remainder and are not named. Listicle and lead-generation sites are counted under directory or publisher by our judgment.</p>')
    a('<h3>Counting rules</h3>')
    a('<p>A site is counted once per answer however many of its pages appear. Sites are grouped by registrable domain with www removed. Only answers with a non-empty source list count (%d of %d Perplexity answers in the window). The raw source lists stay private under our release policy, so the table cannot be recounted from public rows; the CSV files carry counts only and the method scripts are linked below. CC BY 4.0 covers this compilation and its derived columns. Provider answers and search-result rows are outside that license.</p>' % (n, res["perp_rows"]))
    # res["sha"] is the sha256 of the exact corpus bytes that the counts above were parsed from.
    a('<p>Source: Namebeam citation collection, %s to %s; corpus file sha256 %s. Method scripts: <a href="study_cited_domains_page.py">study_cited_domains_page.py</a> and <a href="study_cited_domains.py">study_cited_domains.py</a> (counting helpers). Corrections to this page are added and dated, never removed.</p>' % (res["first"], res["last"], res["sha"]))
    a('</div>')
    a('</main>')
    a('')
    a('</body>')
    a('</html>')
    return "\n".join(lines) + "\n"


def csv_bytes(header, rows):
    """CSV as bytes with LF endings; every text cell is formula-neutralized."""
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([scd.safe_cell(h) for h in header])
    for row in rows:
        w.writerow([scd.safe_cell(v) for v in row])
    return buf.getvalue().encode("utf-8")


def build_files(corpus, start, end, stamp, monitor_live_read, wall_read, roster=None):
    """Return (res, {file name: bytes}) for the three outputs. Writes nothing."""
    res = analyze(corpus, start, end, roster)
    res["stamp"] = stamp
    res["monitor_live_read"] = monitor_live_read
    res["wall_read"] = wall_read
    n, tag = res["n"], res["window_tag"]
    dom_rows = []
    for d, k in res["domain_rows"]:
        t = scd.type_of(d)
        if t in LISTED_TYPES or d == scd.NAMEBEAM:  # ordinary unclassified sites are suppressed
            dom_rows.append([d, t, k, n, "%.4f" % (k / n), res["url_cites"][d]])
    seg_rows = [[group_of(s), s, k] for s, k in sorted(res["segs"], key=lambda kv: (group_of(kv[0]), kv[0]))]
    files = {
        "index.html": render(res).encode("utf-8"),
        "domains_perplexity_%s.csv" % tag: csv_bytes(["domain", "type", "answers_listing", "analyzed_answers", "share_of_answers", "urls_listed"], dom_rows),
        "segments_perplexity_%s.csv" % tag: csv_bytes(["topic", "question_slug", "answers"], seg_rows),
    }
    for name, data in files.items():
        try:
            data.decode("ascii")
        except UnicodeDecodeError:
            refuse("non_ascii_output", "%s contains non-ASCII text; outputs must be ASCII" % name)
    return res, files


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read_bytes(path):
    with open(path, "rb") as fh:
        return fh.read()


def parse_day(value, what):
    try:
        day = datetime.date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        refuse("bad_date_argument", "%s %r is not YYYY-MM-DD" % (what, value))
    if day > scd.now_ct()[:10]:
        refuse("date_in_future", "%s %s is after today's date on the Central clock" % (what, day))
    return day


def parse_stamp(value):
    if not re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$", value or ""):
        refuse("bad_counted_at", "--counted-at %r is not 'YYYY-MM-DD HH:MM' (Central time)" % value)
    try:
        datetime.datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        refuse("bad_counted_at", "--counted-at %r is not a real time" % value)
    if value > scd.now_ct()[:16]:
        refuse("date_in_future", "--counted-at %s is after the Central clock now" % value)
    return value


# The by-city builder sets these two before it publishes its two files (index.html and one cell CSV).
STALE_PREFIXES = ("domains_", "segments_")
ROLE_SET = ("domains", "index.html", "segments")


def stale_files(out_dir, names):
    if not os.path.isdir(out_dir):
        return []
    return sorted(f for f in os.listdir(out_dir)
                  if f.lower().startswith(STALE_PREFIXES) and f.lower().endswith(".csv") and f not in names)


# Dated corrections. The page says "Corrections to this page are added and dated, never
# removed", so a rebuild may not drop one. Rule implemented here (printed on every replace):
# a dated correction line is a <p> or <li> element of index.html whose text, with tags removed
# and whitespace collapsed, starts with YYYY-MM-DD, then optional space, colon, comma, period
# or hyphen, then the word Correction (any case). Every such line in the existing published
# index.html must appear, with identical text, in the new index.html. A missing line is copied
# into the new page under a Corrections heading before the closing </div></main>, and promotion
# refuses if any line is still absent afterwards.
CORRECTION_RULE = ("a dated correction line is a <p> or <li> of index.html whose text (tags removed, whitespace collapsed) starts with "
                   "YYYY-MM-DD, optional separators, then the word Correction; each one in the existing page must appear with identical "
                   "text in the new page (copied in under a Corrections heading if the rebuild lacks it), else promotion refuses")
_ELEMENT_RE = re.compile(r"<(p|li)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
_CORRECTION_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\b[ :,.\-]*correction\b", re.I)
_PAGE_END = "</div>\n</main>"


def _norm_raw(raw):
    """The element html with whitespace collapsed: two lines with equal text but different links differ."""
    return " ".join(raw.split())


def _plain(inner):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", inner)).split())


_LOOSE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\b[ :,.\-]*correction\b", re.I)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


def correction_lines(page_text):
    """[(raw element html, normalized text)] for every dated correction line in a page.
    Refuses when a dated correction hides in an HTML comment or sits outside a <p> or <li>,
    because such a line would be dropped or revived without anyone noticing."""
    for cm in _COMMENT_RE.finditer(page_text):
        if _LOOSE_RE.search(_plain(cm.group(0)[4:-3])):
            refuse("correction_in_comment", "a dated correction sits inside an HTML comment; remove the comment or make it a visible <p> or <li> line")
    live = _COMMENT_RE.sub("", page_text)
    out = []
    for m in _ELEMENT_RE.finditer(live):
        txt = _plain(m.group(2))
        if _CORRECTION_RE.match(txt):
            out.append((m.group(0), txt))
    if len(_LOOSE_RE.findall(_plain(live))) != len(out):
        refuse("correction_outside_element", "a dated correction is not a plain <p> or <li> line (for example it sits in a <div>, a table cell or nested markup), so a rebuild could not carry it")
    return out


def carry_corrections(new_bytes, old_bytes):
    """Return (index.html bytes with every dated correction of the old page present, number copied in,
    number of dated corrections in the old page). Refuses when one cannot be carried."""
    old = correction_lines(old_bytes.decode("utf-8", "replace"))
    if not old:
        return new_bytes, 0, 0
    page = new_bytes.decode("utf-8")
    have = {_norm_raw(raw) for raw, _ in correction_lines(page)}
    missing = [(raw, t) for raw, t in old if _norm_raw(raw) not in have]
    if missing:
        paras = [raw for raw, _ in missing if not raw.lower().startswith("<li")]
        items = [raw for raw, _ in missing if raw.lower().startswith("<li")]
        block = ["<h3>Corrections</h3>"] + paras + (["<ul>"] + items + ["</ul>"] if items else [])
        if page.count(_PAGE_END) != 1:
            refuse("correction_not_carried", "cannot find the single page end marker to carry %d dated correction line(s) into the new page" % len(missing))
        page = page.replace(_PAGE_END, "\n".join(block) + "\n" + _PAGE_END)
    try:
        out = page.encode("ascii")
    except UnicodeEncodeError:
        refuse("correction_not_carried", "a dated correction line holds non-ASCII text; the page must stay ASCII, so the replacement is refused")
    still = {_norm_raw(raw) for raw, _ in correction_lines(out.decode("ascii"))}
    lost = [t for raw, t in old if _norm_raw(raw) not in still]
    if lost:
        refuse("correction_not_carried", "dated correction line not present in the new page: %s" % lost[0][:60])
    return out, len(missing), len(old)


def promote(files, names, todo, out_dir, expected_old=None):
    """Stage the complete set in a fresh sibling directory, verify it, back up the originals,
    then os.replace each changed file in one pass; on any failure restore the originals from
    the staging backup. Returns the names written."""
    out_dir = os.path.abspath(out_dir)
    parent = os.path.dirname(out_dir)
    os.makedirs(parent, exist_ok=True)
    created_dir = not os.path.isdir(out_dir)
    stage = tempfile.mkdtemp(prefix=os.path.basename(out_dir) + ".stage-", dir=parent)
    keep_stage = False
    newd, bak = os.path.join(stage, "new"), os.path.join(stage, "backup")
    os.makedirs(newd)
    os.makedirs(bak)
    try:
        print("staging the complete three-file set in %s" % newd)
        for name in names:
            with open(os.path.join(newd, name), "wb") as fh:
                fh.write(files[name])
        for name in names:  # verify the staged set before anything in out-dir is touched
            got = read_bytes(os.path.join(newd, name))
            if got != files[name] or sha(got) != sha(files[name]) or len(got) != len(files[name]):
                refuse("stage_verify_failed", "staged %s does not match the rebuilt bytes" % name)
            print("  staged %s %d bytes sha256 %s" % (name, len(got), sha(got)))
        roles = collections.Counter("index.html" if n == "index.html" else n.split("_")[0] for n in names)
        if sorted(roles) != sorted(ROLE_SET) or any(v != 1 for v in roles.values()) or len(names) != len(ROLE_SET):
            refuse("stage_verify_failed", "the staged set is not exactly one file per role %s: %s" % (", ".join(sorted(ROLE_SET)), ", ".join(names)))
        for name in names:
            files[name].decode("ascii")
        originals = {}
        for name in todo:  # back up every original that will be replaced
            dest = os.path.join(out_dir, name)
            if os.path.exists(dest):
                data = read_bytes(dest)
                with open(os.path.join(bak, name), "wb") as fh:
                    fh.write(data)
                if read_bytes(os.path.join(bak, name)) != data:
                    refuse("stage_verify_failed", "backup of %s does not match the original" % name)
                originals[name] = sha(data)
                if expected_old and name in expected_old and expected_old[name] != originals[name]:
                    refuse("published_changed_during_build", "%s in out-dir changed after its dated corrections were read (read sha256 %s, now %s); nothing was replaced; rebuild" % (name, expected_old[name], originals[name]))
        os.makedirs(out_dir, exist_ok=True)
        done = []
        try:
            for name in todo:  # single pass; nothing else runs between the replaces
                os.replace(os.path.join(newd, name), os.path.join(out_dir, name))
                done.append(name)
        except BaseException as exc:
            problems = []
            for name in reversed(done):
                dest = os.path.join(out_dir, name)
                try:
                    if name in originals:
                        os.replace(os.path.join(bak, name), dest)
                    else:
                        os.remove(dest)
                except OSError as e2:
                    problems.append("%s: %s" % (name, e2))
            ok = [n for n in done if n in originals and os.path.exists(os.path.join(out_dir, n)) and sha(read_bytes(os.path.join(out_dir, n))) == originals[n]]
            for n in done:
                if n in originals and n not in ok:
                    problems.append("%s: restored bytes do not match the original sha256 %s" % (n, originals[n]))
            for n in ok:
                print("  rollback verified: %s is back to its original sha256 %s" % (n, originals[n]))
            if created_dir:
                try:
                    os.rmdir(out_dir)
                except OSError:
                    pass
            if problems:
                keep_stage = True
                refuse("promote_failed_rollback_incomplete", "replace failed (%s) and restoring failed for %s; originals are in %s" % (exc, "; ".join(problems), bak))
            if isinstance(exc, Exception):
                refuse("promote_failed_rolled_back", "replace failed (%s: %s) after %d of %d file(s); every original was restored and no published file changed" % (type(exc).__name__, exc, len(done), len(todo)))
            raise
        return todo
    finally:
        if not keep_stage:
            shutil.rmtree(stage, ignore_errors=True)


def publish(files, out_dir, replace, reason, expected_old=None):
    """Compare against the out-dir, refuse or replace; all three files or none (see promote)."""
    names = sorted(files)
    stale = stale_files(out_dir, names)
    if stale:
        refuse("stale_study_files", "out-dir holds study files with other names: %s" % ", ".join(stale))
    differing = []
    for name in names:
        p = os.path.join(out_dir, name)
        if os.path.lexists(p) and not os.path.isfile(p):
            refuse("published_not_a_file", "%s in out-dir exists but is not a regular file" % name)
        if os.path.exists(p) and read_bytes(p) != files[name]:
            differing.append(name)
    if differing and not replace:
        refuse("published_files_differ", "out-dir already holds different bytes for %s; use --replace-published --reason \"<text>\" to replace them" % ", ".join(differing))
    if differing:
        print("replacing published files; reason: %s" % reason)
        for name in differing:
            print("  %s old sha256 %s new sha256 %s" % (name, sha(read_bytes(os.path.join(out_dir, name))), sha(files[name])))
    todo = [nm for nm in names if nm in differing or not os.path.exists(os.path.join(out_dir, nm))]
    if not todo:
        print("outputs identical to the files in %s; nothing written" % out_dir)
        return []
    return promote(files, names, todo, out_dir, expected_old)


def check_only(files, out_dir):
    ok = True
    names = sorted(files)
    stale = stale_files(out_dir, names)
    for f in stale:
        print("STALE %s (not one of the three outputs)" % f)
        ok = False
    for name in names:
        p = os.path.join(out_dir, name)
        if os.path.lexists(p) and not os.path.isfile(p):
            refuse("published_not_a_file", "%s in out-dir exists but is not a regular file (a directory or a dangling link)" % name)
        if not os.path.exists(p):
            print("MISSING %s" % name)
            ok = False
            continue
        old = read_bytes(p)
        same = old == files[name]
        print("%s %s rebuilt sha256 %s published sha256 %s" % ("IDENTICAL" if same else "DIFFERENT", name, sha(files[name]), sha(old)))
        ok = ok and same
    return 0 if ok else 1


def run_build(a, roster=None):
    for flag, val in (("--monitor-live-read", a.monitor_live_read), ("--wall-read", a.wall_read)):
        if not val:
            refuse("missing_flag", "%s DATE is required: the page prints a claim a script cannot verify, so a person supplies the date they checked it" % flag)
    monitor, wall = parse_day(a.monitor_live_read, "--monitor-live-read"), parse_day(a.wall_read, "--wall-read")
    if a.replace_published and not (a.reason or "").strip():
        refuse("reason_required", "--replace-published needs --reason \"<text>\"")
    if a.reason and not a.replace_published:
        refuse("reason_without_replace", "--reason only goes with --replace-published")
    if a.check_only and a.replace_published:
        refuse("conflicting_flags", "--check-only never writes; do not combine it with --replace-published")
    out_dir = os.path.abspath(a.out_dir)
    for name in ("index.html",):  # a directory (or anything else) in place of a published file refuses before it is read
        pth = os.path.join(out_dir, name)
        if os.path.exists(pth) and not os.path.isfile(pth):
            refuse("published_not_a_file", "%s in out-dir exists but is not a regular file" % name)
    if a.counted_at:
        stamp = parse_stamp(a.counted_at)
    elif a.check_only:
        idx = os.path.join(out_dir, "index.html")
        m = re.search(r"Counted (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) CT by", read_bytes(idx).decode("utf-8", "replace")) if os.path.exists(idx) else None
        if not m:
            refuse("counted_at_required", "--check-only needs --counted-at when the out-dir has no index.html with a Counted stamp")
        stamp = parse_stamp(m.group(1))
    else:
        stamp = scd.now_ct().replace(" CT", "")
    with tempfile.TemporaryDirectory(prefix="study_page_build_") as tmp:
        res, files = build_files(a.corpus, a.start, a.end, stamp, monitor, wall, roster)
        pin = getattr(a, "expect_corpus_sha256", None)
        if pin and res["sha"] != pin.strip().lower():
            refuse("corpus_sha_mismatch", "corpus sha256 is %s but --expect-corpus-sha256 is %s" % (res["sha"], pin.strip().lower()))
        nrd = getattr(a, "expect_no_run_days", None)
        if nrd is not None:
            want = [] if nrd.strip().lower() == "none" else sorted(x.strip() for x in nrd.split(",") if x.strip())
            if want != sorted(res["missing_day_list"]):
                refuse("no_run_days_mismatch", "the data has no run on %s but --expect-no-run-days says %s" % (", ".join(res["missing_day_list"]) or "no day", ", ".join(want) or "none"))
        built = {}
        for name, data in files.items():  # build all three in the temp dir first
            with open(os.path.join(tmp, name), "wb") as fh:
                fh.write(data)
            built[name] = read_bytes(os.path.join(tmp, name))
        old_idx = os.path.join(out_dir, "index.html")
        expected_old = {}
        if os.path.exists(old_idx):  # dated corrections in the published page are carried into the rebuilt page (read only)
            old_bytes = read_bytes(old_idx)
            expected_old["index.html"] = sha(old_bytes)
            built["index.html"], copied, found = carry_corrections(built["index.html"], old_bytes)
            if found or a.replace_published:
                print("dated corrections in the published page: %d, copied into the new page: %d; rule: %s" % (found, copied, CORRECTION_RULE))
        if a.check_only:
            if not os.path.isdir(out_dir):
                print("MISSING out-dir %s" % out_dir)
                return 1
            return check_only(built, out_dir)
        wrote = publish(built, out_dir, a.replace_published, (a.reason or "").strip(), expected_old)
    print("wrote %s answers %d domains %d run_days %d files %s" % (out_dir, res["n"], len(res["cite"]), res["run_days"], ",".join(wrote) if wrote else "none"))
    return 0


# ----------------------------------------------------------------- selftest
SCOLS = ["date_utc", "check_id", "business", "niche", "market", "engine", "prompt_variant", "run",
         "business_mentioned", "competitors_named", "sources_cited", "run_channel", "flags"]
VERT = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AUZIYQabc123"
QS = ["segment_hvac_atlanta", "segment_roofing_dallas", "segment_personal_injury_law_dallas", "segment_ecommerce_skincare"]
QSRC = {
    "segment_hvac_atlanta": "https://forbes.com/y; https://acme-hvac.com/z",
    "segment_roofing_dallas": "https://theroofingbrief.com/a; https://yelp.com/h",
    "segment_personal_injury_law_dallas": "https://www.justia.com/a; https://justia.com/b; https://avvo.com/x",
    "segment_ecommerce_skincare": "https://reddit.com/r/x; https://markets.namebeam.ai/q",
}


def srow(d, niche, eng, src, flags="", variant="1", run="1", market=""):
    return dict(zip(SCOLS, [d, "CIT-" + hashlib.sha1(niche.encode("ascii", "replace")).hexdigest()[:6], "", niche, market, eng, variant, run, "false", "", src, "api", flags]))


def sbase(days=("2026-11-01", "2026-11-02"), niches=QS, gemini=True):
    rows = []
    for d in days:
        for q in niches:
            rows.append(srow(d, q, "perplexity", QSRC.get(q, "https://forbes.com/y; https://yelp.com/h"), PRESET_FLAG))
            if gemini:
                rows.append(srow(d, q, "gemini", VERT))
    return rows


def swrite(path, rows, crlf=False, bom=False):
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=SCOLS, lineterminator="\r\n" if crlf else "\n")
    w.writeheader()
    w.writerows(rows)
    with open(path, "wb") as fh:
        fh.write((b"\xef\xbb\xbf" if bom else b"") + buf.getvalue().encode("utf-8"))


def selftest():
    global REQUIRE_GEMINI
    REQUIRE_GEMINI = False  # small fixtures have no Gemini rows; one case below turns it back on
    c = scd.Checks()
    STAMP, LIVE = "2026-12-01 22:40", "2026-12-01"
    with tempfile.TemporaryDirectory(prefix="study_page_selftest_") as tmp:
        counter = [0]

        def corpus(rows, **kw):
            counter[0] += 1
            p = os.path.join(tmp, "c%d.csv" % counter[0])
            swrite(p, rows, **kw)
            return p

        def build(rows, start="2026-11-01", end="2026-11-02", roster="auto", **kw):
            # The selftest fixtures are small, so their roster is the question set of the fixture itself;
            # the explicit-roster tests below pass roster=QS or use the real 21-question roster.
            if roster == "auto":
                roster = sorted({r["niche"].strip() for r in rows})
            return build_files(corpus(rows, **kw), start, end, STAMP, LIVE, LIVE, roster)

        def run_build_t(ns_, roster=QS):
            return run_build(ns_, roster)

        def refused(rows, needle, name, start="2026-11-01", end="2026-11-02"):
            c.refusal(lambda: build(rows, start, end), needle, name)

        # Normal build.
        res, files = build(sbase())
        page = files["index.html"].decode("ascii")
        dcsv = [v for k, v in files.items() if k.startswith("domains_")][0].decode("ascii")
        c.check(res["n"] == 8, "eight answers (4 questions x 2 days)")
        c.check(res["cite"]["justia.com"] == 2, "justia counted once per answer")
        c.check(res["cite"]["forbes.com"] == 2, "forbes counted in 2 answers")
        c.check(res["nb_answers"] == 2, "namebeam in 2 answers")
        c.check(res["gem_redirect"] == 8, "eight redirect-only Gemini answers")
        c.check(res["top_listed"][0][0] == "avvo.com", "top listed site is avvo.com (ties sort by name)")
        c.check(res["cities"] == 2 and res["product_segments"] == 1, "two cities (atlanta, dallas) and one product question")
        c.check("acme-hvac.com" not in page and "acme-hvac.com" not in dcsv, "business site suppressed from page and CSV")
        c.check("%s to %s" % ("2026-11-01", "2026-11-02") in page.split("<title>")[1], "title window comes from the data")
        c.check("live 2026-12-01" in page and "read 2026-12-01" in page, "dated flags print")
        c.check(all(v.decode("ascii") is not None for v in files.values()), "all three outputs are ASCII")

        # Unclassified suppression over 24 hostnames: named, business-looking, unclassified.
        hosts = ["acme-hvac.com", "joesroofing.net", "smithlaw.com", "brightsmiles.dental", "coolair.biz", "bestplumbing.us",
                 "atlantaheatcool.com", "roofpros.io", "dallasinjurylawyers.com", "denverdivorce.law", "charlottedental.com",
                 "tampahvac.co", "skincarelab.shop", "dogfoodco.pet", "runfast.store", "coffeegear.coffee", "kcinsure.agency",
                 "phoenixcool.com", "miamiroofing.org", "chicagolegal.net", "houzzz-not.com", "unlisted-news.com", "localblog.xyz",
                 "randomsite.info"]
        named = ["forbes.com", "yelp.com", "avvo.com"]
        rows = sbase(niches=["segment_hvac_atlanta", "segment_personal_injury_law_dallas"])
        for r in rows:
            if r["engine"] == "perplexity":
                r["sources_cited"] = "; ".join("https://%s/p" % h for h in hosts + named)
        r2, f2 = build(rows)
        p2 = f2["index.html"].decode("ascii")
        d2 = [v for k, v in f2.items() if k.startswith("domains_")][0].decode("ascii")
        c.check(len(hosts) >= 20, "suppression test uses at least 20 hostnames")
        c.check(not [h for h in hosts if h in p2 or h in d2], "no unclassified hostname appears in page or domain CSV")
        c.check(all(h in p2 and h in d2 for h in named), "classified hostnames do appear in page and domain CSV")
        c.check(r2["cite"]["acme-hvac.com"] == 4 and len(r2["cite"]) == len(hosts) + len(named), "unclassified sites are still counted in the denominator and distinct-site count")

        # Row integrity refusals, each with its specific name.
        rows = sbase()
        dup = [r for r in rows if r["date_utc"] == "2026-11-01" and r["niche"] == "segment_hvac_atlanta" and r["engine"] == "perplexity"][0]
        rows_d = [r for r in rows if not (r["date_utc"] == "2026-11-01" and r["niche"] == "segment_roofing_dallas" and r["engine"] == "perplexity")] + [dict(dup)]
        refused(rows_d, "REFUSE duplicate_key", "duplicate HVAC answer plus a removed roofing answer refused")
        rows_m = [r for r in sbase() if not (r["date_utc"] == "2026-11-01" and r["niche"] == "segment_roofing_dallas" and r["engine"] == "perplexity")]
        refused(rows_m, "REFUSE missing_answer", "missing (date, question) answer refused")
        rows_f = sbase()
        for r in rows_f:
            if r["date_utc"] == "2026-11-02" and r["engine"] == "perplexity":
                r["flags"], r["sources_cited"] = "FAILED: HTTP Error 500", ""
        refused(rows_f, "REFUSE rows_after_last_run_day", "failed-only last day refused, not turned into no run")
        rows_f2 = sbase(days=("2026-11-01", "2026-11-02", "2026-11-03"))
        for r in rows_f2:
            if r["date_utc"] == "2026-11-02" and r["engine"] == "perplexity":
                r["flags"], r["sources_cited"] = "FAILED: HTTP Error 500", ""
        refused(rows_f2, "REFUSE missing_day", "failed-only middle day refused, not turned into no run", end="2026-11-03")
        rows_v = sbase()
        rows_v[0]["prompt_variant"] = "2"
        refused(rows_v, "REFUSE unknown_prompt_variant", "unknown prompt_variant refused")
        rows_r = sbase()
        rows_r[0]["run"] = "2"
        refused(rows_r, "REFUSE unknown_run", "unknown run refused")
        refused(sbase(niches=QS + ["segment_plumbing_seattle"]), "REFUSE unclassified_niche", "unclassified niche refused, not dropped from the topic table")
        rows_g = sbase()
        rows_g[1]["date_utc"] = "2026-11-03"
        refused(rows_g, "REFUSE rows_after_last_run_day", "Gemini row on a day after the last run day refused", end="2026-11-03")
        rows_gm = sbase(days=("2026-11-01", "2026-11-03")) + [srow("2026-11-02", QS[0], "gemini", VERT)]
        refused(rows_gm, "REFUSE missing_day", "day with Gemini rows but no Perplexity answers is not a no-run day", end="2026-11-03")
        refused(sbase(days=("2026-11-02",)), "REFUSE window_start_mismatch", "Nov-2-only corpus under Nov 1 start refused")
        c.check(build(sbase(days=("2026-11-01", "2026-11-02", "2026-11-03")), end="2026-11-02")[0]["last"] == "2026-11-02", "rows after the requested end are outside the window")
        refused(sbase(days=("2026-11-01", "2026-11-02")), "REFUSE window_end_mismatch", "end more than a day after the last run day refused", end="2026-11-09")
        res_e, _ = build(sbase(days=("2026-11-01", "2026-11-02")), end="2026-11-03")
        c.check(res_e["last"] == "2026-11-02", "end one day after the last run day gives a window ending on the data day")
        rows_x = sbase(niches=["segment_hvac_atlanta", "segment_roofing_dallas"], days=("2026-11-01", "2026-11-02", "2026-11-03"))
        rows_x = [r for r in rows_x if r["date_utc"] != "2026-11-02"]
        res_x, _ = build(rows_x, end="2026-11-03")
        c.check(res_x["missing_days"] == "2026-11-02" and res_x["calendar_days"] == 3, "a day with no rows at all is a documented no-run day")
        refused(sbase(days=()), "REFUSE empty_window", "empty window refused with empty_window")
        c.refusal(lambda: build(sbase(), "2027-01-01", "2027-01-31"), "REFUSE empty_window", "window with no rows refused with empty_window")
        c.refusal(lambda: build(sbase(), "2026-11-30", "2026-11-01"), "REFUSE reversed_window", "reversed window refused")

        # Explicit question roster (Counter J1202-31 cut 1): the set is checked against a hard-coded
        # list, so a question removed from every day cannot shrink the grid and pass.
        c.check(len(QUESTION_ROSTER) == 21 and len(set(QUESTION_ROSTER)) == 21 and all(q.startswith("segment_") for q in QUESTION_ROSTER), "published roster is 21 distinct questions")
        rows21 = sbase(niches=list(QUESTION_ROSTER), gemini=False)
        r21, _ = build_files(corpus(rows21), "2026-11-01", "2026-11-02", STAMP, LIVE, LIVE)
        c.check(r21["segments"] == 21 and r21["n"] == 42, "a 21-question corpus builds against the real roster")
        rows20 = [r for r in rows21 if r["niche"] != "segment_dental_charlotte"]
        c.refusal(lambda: build_files(corpus(rows20), "2026-11-01", "2026-11-02", STAMP, LIVE, LIVE), "REFUSE question_roster_mismatch", "one of 21 questions removed from every day refused")
        c.refusal(lambda: build_files(corpus(sbase()), "2026-11-01", "2026-11-02", STAMP, LIVE, LIVE), "REFUSE question_roster_mismatch", "4-question corpus refused against the real roster")
        rows_q3 = sbase(niches=QS[:3])
        c.refusal(lambda: build(rows_q3, roster=QS), "REFUSE question_roster_mismatch", "question removed from every day refused against an explicit roster")
        rows_q5 = sbase(niches=QS + ["segment_hvac_tampa"])
        c.refusal(lambda: build(rows_q5, roster=QS), "REFUSE question_roster_mismatch", "extra classified question refused against an explicit roster")
        c.check(build(sbase(), roster=QS)[0]["segments"] == 4, "the exact roster builds")

        # Preset flag is matched as a complete token (cut 1).
        for bad_flag in ("pplx:agent-fast-v2", "xpplx:agent-fast", "pplx:agent-fast2"):
            rows_pv = sbase()
            rows_pv[0]["flags"] = bad_flag
            refused(rows_pv, "REFUSE preset_flag_missing", "preset flag %s refused" % bad_flag)
        rows_pok = sbase()
        rows_pok[0]["flags"] = "pplx:agent-fast; note"
        c.check(build(rows_pok)[0]["n"] == 8, "complete preset token beside another token is accepted")

        # Gemini FAILED rows must record HTTP status 402 exactly (cut 3).
        for bad_flag in ("FAILED: HTTP Error 500; request 402", "FAILED: HTTP Error 4020: odd", "FAILED: request 402", "FAILED: HTTP Error 402: Payment Required; HTTP Error 500"):
            rows_h = sbase()
            for r in rows_h:
                if r["engine"] == "gemini" and r["date_utc"] == "2026-11-02":
                    r["flags"], r["sources_cited"] = bad_flag, ""
            refused(rows_h, "REFUSE gemini_failure_not_billing", "Gemini FAILED %s is not a 402" % bad_flag[:34])

        # Justia outside the law topic: a normal-run refusal that python -O keeps.
        rows_j = sbase()
        for r in rows_j:
            if r["niche"] == "segment_hvac_atlanta" and r["engine"] == "perplexity":
                r["sources_cited"] = "https://justia.com/a; https://forbes.com/y"
        refused(rows_j, "REFUSE justia_outside_law_topic", "justia in an HVAC answer refused")

        # URL handling at page level.
        for src, needle, nm in (("https:///x; https://forbes.com/y", "REFUSE malformed_source", "blank host refused"),
                                ("https://[bad; https://forbes.com/y", "REFUSE malformed_source", "unparsable URL refused"),
                                ("https://nodot/x; https://forbes.com/y", "REFUSE malformed_source", "host with no dot refused"),
                                ("https://.gov/x; https://forbes.com/y", "REFUSE malformed_source", "https://.gov refused"),
                                ("https://example.com:bad/x; https://forbes.com/y", "REFUSE malformed_source", "non-numeric port refused as malformed"),
                                ("https://example.com:99999/x; https://forbes.com/y", "REFUSE malformed_source", "out-of-range port refused as malformed"),
                                ("https://example.com:0/x; https://forbes.com/y", "REFUSE malformed_source", "port 0 refused as malformed")):
            rows_u = sbase()
            for r in rows_u:
                if r["niche"] == "segment_hvac_atlanta" and r["engine"] == "perplexity":
                    r["sources_cited"] = src
            refused(rows_u, needle, nm)
        rows_s = sbase()
        for r in rows_s:
            if r["niche"] == "segment_hvac_atlanta" and r["engine"] == "perplexity":
                r["sources_cited"] = "https://a.com/1;https://shop.example.co.kr/a; https://example.co.kr/b; https://other.co.kr/c"
        rows_pt = sbase()
        for r in rows_pt:
            if r["niche"] == "segment_hvac_atlanta" and r["engine"] == "perplexity":
                r["sources_cited"] = "https://example.com:8080/x; https://forbes.com/y"
        c.check("example.com" in build(rows_pt)[0]["cite"], "a valid port still counts as a source")
        res_s, _ = build(rows_s)
        c.check(res_s["urls"] == build(sbase())[0]["urls"] + 4 and "a.com" in res_s["cite"], "no-space semicolon splits into two URLs")
        c.check("example.co.kr" in res_s["cite"] and "co.kr" not in res_s["cite"] and "other.co.kr" in res_s["cite"] and res_s["cite"]["example.co.kr"] == 2, "shop.example.co.kr and example.co.kr are one site; other.co.kr is another")

        # Gemini claims print only when the data supports them.
        r_ng, f_ng = build(sbase(gemini=False))
        p_ng = f_ng["index.html"].decode("ascii")
        c.check("Gemini" not in p_ng and "billing" not in p_ng, "no Gemini rows: no Gemini or billing sentence prints")
        rows_gf = sbase()
        for r in rows_gf:
            if r["engine"] == "gemini" and r["date_utc"] == "2026-11-02":
                r["flags"], r["sources_cited"] = "FAILED: HTTP Error 402: Payment Required", ""
        r_gf, f_gf = build(rows_gf)
        p_gf = f_gf["index.html"].decode("ascii")
        c.check("billing error from 2026-11-02, which left 4 failed rows" in p_gf and "4 Gemini answers were redirect-only, 2026-11-01 to 2026-11-01" in p_gf, "billing date and counts come from the data")
        rows_gp = sbase()
        for r in rows_gp:
            if r["engine"] == "gemini" and r["niche"] == "segment_hvac_atlanta":
                r["sources_cited"] = "https://forbes.com/x"
        refused(rows_gp, "REFUSE gemini_non_redirect_source", "Gemini plain forbes.com URL is not counted as a redirect")
        rows_g2 = sbase()
        for r in rows_g2:
            if r["engine"] == "gemini" and r["date_utc"] == "2026-11-02":
                r["flags"], r["sources_cited"] = "FAILED: HTTP Error 500", ""
        refused(rows_g2, "REFUSE gemini_failure_not_billing", "non-402 Gemini failure refused")
        rows_pr = sbase()
        rows_pr[0]["flags"] = ""
        refused(rows_pr, "REFUSE preset_flag_missing", "Perplexity row without the preset flag refused")

        # Unverifiable claims need the dated flags.
        ns = argparse.Namespace(corpus=corpus(sbase()), start="2026-11-01", end="2026-11-02", out_dir=os.path.join(tmp, "o_noflag"),
                                counted_at=STAMP, monitor_live_read=None, wall_read=None, check_only=False, replace_published=False, reason=None)
        c.refusal(lambda: run_build_t(ns), "REFUSE missing_flag", "build refuses without --monitor-live-read and --wall-read")
        c.check(not os.path.exists(os.path.join(tmp, "o_noflag")), "refused build wrote nothing")

        # Single domain, no listable site, 13 law questions, number words.
        rows_1 = sbase(niches=["segment_hvac_atlanta"], gemini=False)
        for r in rows_1:
            r["sources_cited"] = "https://example.com/a"
        r1, f1 = build(rows_1)
        c.check("none is named" in f1["index.html"].decode("ascii") and r1["top_listed"] == [], "single-domain corpus builds without crashing")
        laws = ["segment_personal_injury_law_c%d" % i for i in range(13)]
        rl, fl = build(sbase(niches=laws, gemini=False))
        c.check("Thirteen of the 13 questions were about law." in fl["index.html"].decode("ascii"), "13 law questions print as Thirteen")
        c.check(num_word(21) == "twenty-one" and num_word(99) == "ninety-nine" and num_word(100) == "100" and num_word(0) == "zero" and num_word(12) == "twelve", "number words to 99, digits beyond")

        # Cities from the market column.
        rows_c = sbase(niches=["segment_hvac_boise", "segment_roofing_dallas", "segment_personal_injury_law_dallas"], gemini=False)
        for r in rows_c:
            if r["niche"] == "segment_hvac_boise":
                r["market"] = "Boise ID US"
            else:
                r["market"] = "Dallas TX US"
        c.check(build(rows_c)[0]["cities"] == 2, "cities counted from the market column")
        rows_c2 = sbase(niches=["segment_hvac_boise", "segment_roofing_dallas", "segment_personal_injury_law_dallas"], gemini=False)
        c.check(build(rows_c2)[0]["cities"] == 2, "cities counted from the slug with no market and no hard-coded token")
        rows_c3 = sbase(niches=["segment_hvac_boise", "segment_roofing_dallas"], gemini=False)
        rows_c3[0]["market"] = rows_c3[2]["market"] = "Boise ID US"
        refused(rows_c3, "REFUSE mixed_city_source", "mixed market and slug city sources refused")

        # CSV safety in the writer used for both CSVs.
        cb = csv_bytes(["=h", "x"], [["=1+1", 5], ["+a", "-b"], ["@c", "\td"], ["\re", "ok"]]).decode("ascii")
        c.check("'=h" in cb and "'=1+1" in cb and "'+a" in cb and "'-b" in cb and "'@c" in cb and "'\td" in cb and "'\re" in cb and ",5\n" in cb, "formula cells neutralized, numbers untouched")

        # CRLF and BOM corpus: same counts, hash is of the exact bytes.
        rows = sbase()
        pl, pc, pb = corpus(rows), corpus(rows, crlf=True), corpus(rows, bom=True)
        rl_, _ = build_files(pl, "2026-11-01", "2026-11-02", STAMP, LIVE, LIVE, QS)
        rc_, _ = build_files(pc, "2026-11-01", "2026-11-02", STAMP, LIVE, LIVE, QS)
        rb_, _ = build_files(pb, "2026-11-01", "2026-11-02", STAMP, LIVE, LIVE, QS)
        c.check(rl_["n"] == rc_["n"] == rb_["n"] == 8, "LF, CRLF and BOM corpora give the same counts")
        c.check(rl_["sha"] == sha(read_bytes(pl)) and rc_["sha"] == sha(read_bytes(pc)) and rb_["sha"] == sha(read_bytes(pb)) and len({rl_["sha"], rc_["sha"], rb_["sha"]}) == 3, "printed hash is the hash of the exact bytes read")

        # Output safety: identical rerun, different bytes, stale files, check-only, replace.
        def ns_for(corp, out, **kw):
            d = dict(corpus=corp, start="2026-11-01", end="2026-11-02", out_dir=out, counted_at=STAMP, monitor_live_read=LIVE,
                     wall_read=LIVE, check_only=False, replace_published=False, reason=None)
            d.update(kw)
            return argparse.Namespace(**d)

        pc1 = corpus(sbase())
        out = os.path.join(tmp, "pub")
        c.check(run_build_t(ns_for(pc1, out)) == 0 and len(os.listdir(out)) == 3, "first build writes exactly the three files")
        before = {f: read_bytes(os.path.join(out, f)) for f in os.listdir(out)}
        c.check(run_build_t(ns_for(pc1, out)) == 0 and {f: read_bytes(os.path.join(out, f)) for f in os.listdir(out)} == before, "identical rerun is accepted")
        c.check(run_build_t(ns_for(pc1, out, check_only=True)) == 0, "check-only exits 0 on identical bytes")
        out_dir_idx = os.path.join(tmp, "pub_idx_dir")
        os.makedirs(os.path.join(out_dir_idx, "index.html"))
        c.refusal(lambda: run_build_t(ns_for(pc1, out_dir_idx, check_only=True)), "REFUSE published_not_a_file", "a directory named index.html refuses under check-only")
        c.refusal(lambda: run_build_t(ns_for(pc1, out_dir_idx, replace_published=True, reason="selftest")), "REFUSE published_not_a_file", "a directory named index.html refuses under replace")
        rows_ch = sbase()
        rows_ch[0]["sources_cited"] = "https://forbes.com/changed"
        pc2 = corpus(rows_ch)
        c.refusal(lambda: run_build_t(ns_for(pc2, out)), "REFUSE published_files_differ", "different bytes refused without --replace-published")
        c.check({f: read_bytes(os.path.join(out, f)) for f in os.listdir(out)} == before, "refusal left the published files untouched")
        c.check(run_build_t(ns_for(pc2, out, check_only=True)) == 1, "check-only exits 1 on different bytes")
        c.refusal(lambda: run_build_t(ns_for(pc2, out, replace_published=True)), "REFUSE reason_required", "--replace-published without --reason refused")
        c.refusal(lambda: run_build_t(ns_for(pc2, out, reason="x")), "REFUSE reason_without_replace", "--reason without --replace-published refused")
        c.check(run_build_t(ns_for(pc2, out, replace_published=True, reason="selftest correction")) == 0 and {f: read_bytes(os.path.join(out, f)) for f in os.listdir(out)} != before, "--replace-published with a reason replaces the files")
        c.check(not [f for f in os.listdir(out) if ".tmp" in f], "no temp files left in the out-dir")

        # Atomic, safe --replace-published (cut 4). Corpus A and corpus B differ in all three outputs.
        def snap(d):
            return {f: read_bytes(os.path.join(d, f)) for f in sorted(os.listdir(d))}

        def stage_dirs():
            return [f for f in os.listdir(tmp) if ".stage-" in f]

        rows_b = sbase()
        rows_b[0]["sources_cited"] = "https://forbes.com/changed; https://yelp.com/changed"
        for r in rows_b:
            if r["niche"] == "segment_roofing_dallas" and r["date_utc"] == "2026-11-02" and r["engine"] == "perplexity":
                r["sources_cited"] = ""
        pcb = corpus(rows_b)
        out_a = os.path.join(tmp, "atomic")
        run_build_t(ns_for(pc1, out_a))
        orig = snap(out_a)
        new_b = {}
        out_b = os.path.join(tmp, "atomic_b")
        run_build_t(ns_for(pcb, out_b))
        new_b = snap(out_b)
        c.check(sorted(orig) == sorted(new_b) and all(orig[f] != new_b[f] for f in orig), "corpus B changes the domain CSV, the page and the segments CSV")
        parent_before = sorted(os.listdir(tmp))
        mtimes = {f: os.stat(os.path.join(out_a, f)).st_mtime_ns for f in orig}
        c.check(run_build_t(ns_for(pcb, out_a, check_only=True)) == 1 and snap(out_a) == orig and sorted(os.listdir(tmp)) == parent_before
                and {f: os.stat(os.path.join(out_a, f)).st_mtime_ns for f in orig} == mtimes, "check-only on changed corpus writes nothing (no files, no stage dir, same mtimes)")
        real_replace = os.replace
        for locked_prefix in ("segments_", "index.html", "domains_"):
            def locked(src, dst, *a_, _p=locked_prefix, **k_):
                if os.path.basename(str(dst)).startswith(_p) and os.sep + "new" + os.sep in str(src):
                    raise PermissionError(13, "simulated lock", str(dst))
                return real_replace(src, dst, *a_, **k_)
            os.replace = locked
            try:
                c.refusal(lambda: run_build_t(ns_for(pcb, out_a, replace_published=True, reason="selftest lock")), "REFUSE promote_failed_rolled_back", "locked %s: replace refused with a rollback message" % locked_prefix.strip("_."))
            finally:
                os.replace = real_replace
            c.check(snap(out_a) == orig, "locked %s: domain CSV, page and segments CSV unchanged after the failure" % locked_prefix.strip("_."))
            c.check(not stage_dirs() and not [f for f in os.listdir(out_a) if ".tmp" in f or ".stage" in f], "locked %s: no staging directory or temp file left" % locked_prefix.strip("_."))
        c.check(run_build_t(ns_for(pcb, out_a, replace_published=True, reason="selftest promote")) == 0 and snap(out_a) == new_b and not stage_dirs(), "unlocked replace promotes the verified three-file set and removes staging")

        # Dated corrections are carried forward, never dropped (cut 4).
        CORR = "<p>2026-12-05 Correction: the HVAC count above was off by one.</p>"
        ix = os.path.join(out_a, "index.html")
        with_corr = read_bytes(ix).replace(b"</div>\n</main>", CORR.encode("ascii") + b"\n</div>\n</main>")
        with open(ix, "wb") as fh:
            fh.write(with_corr)
        run_build_t(ns_for(pc1, out_a, replace_published=True, reason="selftest carry"))
        page_c = read_bytes(ix).decode("ascii")
        c.check(CORR in page_c and "<h3>Corrections</h3>" in page_c and snap(out_a)["index.html"] != orig["index.html"], "replace carries the dated correction line into the new page")
        c.check(run_build_t(ns_for(pc1, out_a, check_only=True)) == 0, "check-only is identical for a page whose corrections were carried")
        c.check(len(correction_lines(page_c)) == 1 and not correction_lines("<p>Corrections to this page are added and dated, never removed.</p><p>2026-12-05 note</p><p>Correction 2026-12-05</p>"), "only a YYYY-MM-DD then Correction line counts as a dated correction")
        with_bad = read_bytes(ix).replace(b"</div>\n</main>", "<p>2026-12-06 Correction: caf\u00e9 was misspelled.</p>\n</div>\n</main>".encode("utf-8"))
        with open(ix, "wb") as fh:
            fh.write(with_bad)
        held = snap(out_a)
        c.refusal(lambda: run_build_t(ns_for(pcb, out_a, replace_published=True, reason="selftest drop")), "REFUSE correction_not_carried", "a correction that cannot be carried blocks promotion")
        c.check(snap(out_a) == held and not stage_dirs(), "refused promotion left all three published files untouched")
        out2 = os.path.join(tmp, "stale")
        os.makedirs(out2)
        with open(os.path.join(out2, "domains_perplexity_2026-10-01_to_2026-10-31.csv"), "w") as fh:
            fh.write("old\n")
        c.refusal(lambda: run_build_t(ns_for(pc1, out2)), "REFUSE stale_study_files", "stale study CSV with another name refused")
        c.check(os.listdir(out2) == ["domains_perplexity_2026-10-01_to_2026-10-31.csv"], "stale refusal wrote nothing")
        c.check(run_build_t(ns_for(pc1, os.path.join(tmp, "nodir"), check_only=True)) == 1, "check-only on a missing out-dir exits 1")

        # No assert statements in either script.
        c.check(scd._no_assert_in_source(os.path.abspath(__file__)) and scd._no_assert_in_source(os.path.join(HERE, "study_cited_domains.py")), "no assert statement in either script")

        # zoneinfo failure is loud, never a UTC stamp labeled CT.
        saved = scd.ZoneInfo
        scd.ZoneInfo = None
        try:
            ns_z = ns_for(pc1, os.path.join(tmp, "oz"), counted_at=None)
            c.refusal(lambda: run_build_t(ns_z), "REFUSE zoneinfo_unavailable", "missing zoneinfo refuses the build, no UTC stamp")
        finally:
            scd.ZoneInfo = saved
        c.refusal(lambda: run_build_t(ns_for(pc1, out, counted_at="2026-12-01 25:99")), "REFUSE bad_counted_at", "bad --counted-at refused")
        # Counter J1203-13 round 2 controls.
        REQUIRE_GEMINI = True
        try:
            c.refusal(lambda: build(sbase(gemini=False)), "gemini_rows_missing", "a window with no Gemini rows refuses (a renamed engine would drop its controls)")
        finally:
            REQUIRE_GEMINI = False
        blank = sbase()
        blank[0]["check_id"] = ""
        refused(blank, "check_id_blank", "a blank check_id refuses")
        swapped = sbase()
        swapped[0]["check_id"] = swapped[2]["check_id"]
        refused(swapped, "check_id_mismatch", "a check_id shared by two questions refuses")
        c.refusal(lambda: run_build_t(ns_for(pc1, os.path.join(tmp, "ofut"), counted_at="2099-01-01 00:00")), "REFUSE date_in_future", "a future --counted-at refuses")
        c.refusal(lambda: run_build_t(ns_for(pc1, os.path.join(tmp, "ofut2"), monitor_live_read="2099-01-01")), "REFUSE date_in_future", "a future read date refuses")
        pin_out = os.path.join(tmp, "pin")
        c.refusal(lambda: run_build_t(ns_for(pc1, pin_out, expect_corpus_sha256="0" * 64)), "REFUSE corpus_sha_mismatch", "a wrong pinned corpus hash refuses")
        c.refusal(lambda: run_build_t(ns_for(pc1, pin_out, expect_no_run_days="2026-11-02")), "REFUSE no_run_days_mismatch", "a wrong list of no-run days refuses")
        c.check(not os.path.exists(pin_out), "pin refusals wrote nothing")
        c.check(run_build_t(ns_for(pc1, pin_out, expect_corpus_sha256=sha(read_bytes(pc1)), expect_no_run_days="none")) == 0, "the right pins build")
        up = os.path.join(tmp, "upper")
        os.makedirs(up)
        with open(os.path.join(up, "DOMAINS_OLD.CSV"), "w") as fh:
            fh.write("old\n")
        c.refusal(lambda: run_build_t(ns_for(pc1, up)), "REFUSE stale_study_files", "an upper-case stale CSV name refuses")
        dcsv = os.path.join(tmp, "dircsv")
        shutil.copytree(out, dcsv)
        victim = [f for f in os.listdir(dcsv) if f.endswith(".csv")][0]
        os.remove(os.path.join(dcsv, victim))
        os.makedirs(os.path.join(dcsv, victim))
        c.refusal(lambda: run_build_t(ns_for(pc1, dcsv, check_only=True)), "REFUSE published_not_a_file", "a directory in place of a CSV refuses under check-only")
        base_html = files["index.html"].decode("ascii")
        old_c = base_html.replace(_PAGE_END, "<h3>Corrections</h3>\n<p>2026-12-03 Correction: x <a href=\"https://a.example/1\">s</a></p>\n" + _PAGE_END)
        new_c = base_html.replace(_PAGE_END, "<h3>Corrections</h3>\n<p>2026-12-03 Correction: x <a href=\"https://b.example/2\">s</a></p>\n" + _PAGE_END)
        merged, copied, found = carry_corrections(new_c.encode("ascii"), old_c.encode("ascii"))
        c.check(copied == 1 and b"a.example/1" in merged and b"b.example/2" in merged, "equal text with a different source link is not collapsed")
        cm = base_html.replace(_PAGE_END, "<!-- <p>2026-12-03 Correction: hidden</p> -->\n" + _PAGE_END)
        c.refusal(lambda: carry_corrections(base_html.encode("ascii"), cm.encode("ascii")), "correction_in_comment", "a dated correction inside a comment refuses")
        dv = base_html.replace(_PAGE_END, "<div>2026-12-03 Correction: lost</div>\n" + _PAGE_END)
        c.refusal(lambda: carry_corrections(base_html.encode("ascii"), dv.encode("ascii")), "correction_outside_element", "a dated correction outside a p or li refuses")
        racef = os.path.join(tmp, "race")
        shutil.copytree(out, racef)
        c.refusal(lambda: publish(dict(files_raw := {f: read_bytes(os.path.join(out, f)) + b"\n" for f in os.listdir(out)}), racef, True, "selftest", {"index.html": "0" * 64}), "published_changed_during_build", "an index.html that changed after the corrections were read blocks the replace")
        c.check(all(read_bytes(os.path.join(racef, f)) == read_bytes(os.path.join(out, f)) for f in os.listdir(out)), "the blocked replace left every published file untouched")
        tmp_seen = tmp
    c.check(not os.path.exists(tmp_seen), "selftest removed its temp directory")

    if c.failed or c.n == 0:
        print("SELFTEST FAIL (%d of %d checks failed: %s)" % (len(c.failed), c.n, "; ".join(c.failed)))
        return 1
    print("SELFTEST PASS (%d checks)" % c.n)
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description="Perplexity cited-domains page builder; see the module docstring for the quoted-path commands.")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--corpus", help="path to citation_corpus.csv (required)")
    ap.add_argument("--expect-corpus-sha256", help="refuse unless the corpus bytes hash to this value (pins the snapshot; required)")
    ap.add_argument("--expect-no-run-days", help="comma list of the run days that had no run (the page prints them), or none; refuses if the data differs (required)")
    ap.add_argument("--start", help="first run day, YYYY-MM-DD; must equal the first run day in the data (required)")
    ap.add_argument("--end", help="last run day or the day after it, YYYY-MM-DD (required)")
    ap.add_argument("--out-dir", help="folder that holds index.html and the two CSVs (required)")
    ap.add_argument("--counted-at", help="Central time stamp 'YYYY-MM-DD HH:MM' to print; default is the clock now (check-only default: the stamp in the existing index.html)")
    ap.add_argument("--monitor-live-read", help="DATE the Monitor was seen live (required for a build)")
    ap.add_argument("--wall-read", help="DATE the wall text on namebeam.ai/monitor/ was read (required for a build)")
    ap.add_argument("--check-only", action="store_true", help="rebuild in a temp dir and compare byte for byte with --out-dir; exit 0 identical, 1 not")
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
