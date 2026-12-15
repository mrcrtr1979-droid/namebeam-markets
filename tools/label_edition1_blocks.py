#!/usr/bin/env python3
"""label_edition1_blocks (OVS-1214-PUSH item 2, flag 2, rework 2026-12-14): date the three frozen Edition 1 tables on the record pages.

WHY. On the 27 day_pages record pages (record/<slug>/index.html with an all.csv) three tables are frozen Edition 1 text counted from
the Edition 1 files (page footer: "Source files generated 2026-10-08") and ending 2026-10-07: By engine, Names by engine (headed
"whole window") and Who entered and who dropped. The daily job (tools/refresh_pages.py) rewrites only the <!--nb:...--> markers (header
sentence, tiles, downloads), which run to the latest run day. So a page could say "125 run days" at the top while its "whole window"
table counted 60 rows per engine. Both numbers were right; the table's label was wrong. This tool puts the dates each table counts into
its heading and adds one note. No count is changed.

WHAT IT WRITES (exact copy, spelled-out dates, no dashes; X and Y are that page's own first date and 2026-10-07, N its run-day count):
  <h2>By engine</h2>                     ->  <h2>By engine, Edition 1, X to Y, 2026</h2>
                                             + <p class="pv-note" id="edition1-window">The engine and names tables cover N Edition 1 run
                                               days from X to Y, 2026. The changes table shows recent comparisons from that edition. The
                                               page summary covers the current reporting window.</p>
  <h2>Names by engine, whole window</h2> ->  <h2>Names by engine, Edition 1, X to Y, 2026</h2>
  <td><i>OK answers in window</i></td>   ->  <td><i>OK answers, X to Y, 2026</i></td>
  <h2>Who entered and who dropped</h2>   ->  <h2>Who entered and who dropped, recent Edition 1 comparisons through October 7, 2026</h2>
  "The full list is in changes.csv."     ->  Download <a href="/record/<slug>/changes.csv">changes.csv</a>.   (only for slugs in
                                             CHANGES_CSV_SERVED, each read live as 200 text/csv on 2026-12-14)

WHAT IT RECOUNTS BEFORE IT WRITES (from the page's own all.csv rows dated on or before 2026-10-07, and its changes.csv), and refuses on any difference:
  By engine           every numeric column for each of the five engines: OK, EXTRACTION_FAILED, QUOTA_BLOCKED, FAILED, "OK, 0 names", Rows;
                      the five engine rows must be exactly OpenAI, Anthropic, Perplexity, Gemini, Google search once each, in that order. The
                      header row must match exactly (an exact match on the extracted header text, the seven expected headers), and body
                      columns are read in that validated order.
  Names by engine     header exactly the six expected headers; the "OK answers in window" row equals the By engine OK column and the recount; every
                      displayed name row: each of the five counts equals the number of OK answers of that engine whose businesses_named list
                      holds that exact name (businesses_named is split on semicolons, surrounding whitespace is trimmed, and each name counts
                      once per OK answer); names unique
  CSV rows           every record that csv.DictReader yields from all.csv and changes.csv must have exactly as many fields as its header (a
                      short or long record is refused). DictReader skips blank data lines, and the "line N" in the refusal is the record
                      ordinal plus one, which can differ from the physical line number after multiline fields or skipped blank lines. A file
                      that is not valid UTF-8, or has a field over the csv reader's size limit, is refused.
  Table markup       The parser expects the generated table markup, with bare <tr> rows and <th> or <td> cells. It refuses trailing content
                      and unexpected content between rows or cells. It checks header and body cell types, counts, and values within that format.
  Who entered/dropped header exactly the five expected headers; the newest displayed run day is 2026-10-07 and days strictly descend; each row's
                      "Compared with" is the run day just before it in all.csv and equals the next row's run day; "Engines compared" are the
                      engines with an OK answer on both days in all.csv; Entered and Dropped equal the changes.csv names for that day
                      (changes.csv previous_run_day and engines_compared agree where it has rows for the day)
  Cutoff and window   every engine's last eligible all.csv row is dated 2026-10-07 (a file that stops earlier is refused); run-day count is the
                      distinct dates through 2026-10-07; the page header window starts on the same first date; the page footer carries
                      "Source files generated 2026-10-08"; the page is one of the 27 expected slugs; the five engine keys are exactly the expected five
WHAT IT DOES NOT VERIFY: that the displayed names are the top names or that no other name exists (only displayed rows are recounted); what
  the extractor counted as a business (DQ-5); that days after 2026-10-07 appear in the summary, the Every run day table or changes.csv
  (the note says the summary covers the current reporting window, which the daily markers produce, not this tool); the contents of the live
  changes.csv beyond the byte-equality read in the report; the nb: marker content (it is only proven unchanged by this edit).
  Known limits if the tool is reused on pages other than the 27 reviewed ones: the footer phrase and the "Dated window" sentence are
  found by string search, so a copy of either elsewhere on a page (for example in an HTML comment) can satisfy that provenance check;
  equivalent markup (a duplicate note written with single quotes, a heading with attributes) is not recognised; an unmatched <!--nb:
  opener can escape the marker check; the cell pattern ends a cell at the first closing tag, so a quoted attribute containing ">" gives a
  wrong cell boundary (a later value check may then refuse a correct row), and an omitted closing tag can let one regex cell absorb two
  browser cells when the cell count still fits. For this release the provenance of the page edits is the byte-for-byte comparison against
  the base commit (the packet), and the exact 27 pages are recounted, not these string checks.

HOW IT WRITES: --write checks every page first and writes nothing if any page or the expected page set is refused; it keeps each file's
line endings (files are read and written without newline translation). Each page is replaced atomically (temp file in the same folder,
then os.replace). If a later write raises, the tool attempts to restore earlier pages. The final scan reports verification failures after
the writes. --write is for an isolated checkout with a single writer: the replacement text comes from the preflight, so a page that
another process changes between the preflight and the write is overwritten. It edits only the five strings above, none of which sits
inside a <!--nb:...--> marker (proven per page: the marker blocks are byte identical before and after, and unlabel(label(page)) == page).

Usage (repository root):
  py -3 -I -B tools/label_edition1_blocks.py --selftest
  py -3 -I -B tools/label_edition1_blocks.py --check      (exit 1 unless all 27 pages are exactly the expected labeled page)
  py -3 -I -B tools/label_edition1_blocks.py --write      (preflight all, then write; refuses as a whole)
  py -3 -I -B tools/label_edition1_blocks.py --report     (the per-page recount evidence)
ASCII only. No network. No model calls.
"""
import csv
import html as htmlmod
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

E1_LAST = "2026-10-07"
FOOTER_PROOF = "Source files generated 2026-10-08"
NOTE_ID = 'id="edition1-window"'

EXPECTED_SLUGS = (
    "atlanta-hvac", "atlanta-personal-injury", "branson-short-term-rental", "charlotte-tanning-salons",
    "chicago-personal-injury", "columbus-tanning-salons", "dallas-personal-injury", "dallas-roofing",
    "denver-roofing", "houston-hvac", "houston-personal-injury", "kansas-city-health-insurance", "miami-roofing",
    "nashville-short-term-rental", "phoenix-hvac", "pleasanton-dentists", "pleasanton-home-care",
    "pleasanton-moving-companies", "pleasanton-oil-change", "pleasanton-real-estate-agents",
    "pleasanton-tanning-salons", "pleasanton-tire-shops", "santa-cruz-short-term-rental", "tyler-tanning-salons",
    "us-short-term-rental-booking-platforms", "us-short-term-rental-business-model", "us-short-term-rental-software",
)
# Read live 2026-12-14 (GET with a cache-busting query): 200, text/csv, bytes equal to the checkout file, for all 27.
CHANGES_CSV_SERVED = EXPECTED_SLUGS

ENGINES = (("OpenAI", "openai"), ("Anthropic", "anthropic"), ("Perplexity", "perplexity"),
           ("Gemini", "gemini"), ("Google search", "google_serp"))
STATUSES = ("OK", "EXTRACTION_FAILED", "QUOTA_BLOCKED", "FAILED")
BY_HEADER = ["Engine", "OK", "EXTRACTION_FAILED", "QUOTA_BLOCKED", "FAILED", "OK, 0 names", "Rows"]
NAMES_HEADER = ["Name as extracted", "OpenAI", "Anthropic", "Perplexity", "Gemini", "Google search"]
CHG_HEADER = ["Run day", "Compared with", "Engines compared", "Entered", "Dropped"]
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")

H_BY_OLD = "<h2>By engine</h2>"
H_NAMES_OLD = "<h2>Names by engine, whole window</h2>"
H_CHG_OLD = "<h2>Who entered and who dropped</h2>"
OKROW_OLD = "<td><i>OK answers in window</i></td>"
TAIL_OLD = "The full list is in changes.csv."
OLD_ANCHORS = (H_BY_OLD, H_NAMES_OLD, H_CHG_OLD, OKROW_OLD, TAIL_OLD)


class Refused(Exception):
    pass


# ---------------------------------------------------------------- copy

def pretty(iso):
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", iso)
    if not m or not 1 <= int(m.group(2)) <= 12:
        raise Refused("not a date: %r" % iso)
    return "%s %d" % (MONTHS[int(m.group(2)) - 1], int(m.group(3)))


def span(first):
    if not first.startswith("2026-") or not E1_LAST.startswith("2026-"):
        raise Refused("copy is written for 2026 dates only, got %s to %s" % (first, E1_LAST))
    return "%s to %s, 2026" % (pretty(first), pretty(E1_LAST))


def new_strings(slug, first, run_days, link):
    """The five replacement strings for one page: {old_anchor: new_text}. The By engine one carries the note after the heading."""
    s = span(first)
    note = ('<p class="pv-note" %s>The engine and names tables cover %d Edition 1 run days from %s. The changes table shows '
            'recent comparisons from that edition. The page summary covers the current reporting window.</p>' % (NOTE_ID, run_days, s))
    out = {
        H_BY_OLD: "<h2>By engine, Edition 1, %s</h2>" % s + note,
        H_NAMES_OLD: "<h2>Names by engine, Edition 1, %s</h2>" % s,
        OKROW_OLD: "<td><i>OK answers, %s</i></td>" % s,
        H_CHG_OLD: "<h2>Who entered and who dropped, recent Edition 1 comparisons through %s, 2026</h2>" % pretty(E1_LAST),
    }
    if link:
        out[TAIL_OLD] = 'Download <a href="/record/%s/changes.csv">changes.csv</a>.' % slug
    return out


def marker_blocks(html):
    return [m.group(0) for m in re.finditer(r"<!--nb:([A-Za-z0-9_-]+)-->.*?<!--/nb:\1-->", html, flags=re.S)]


def marker_spans(html):
    return [(m.start(), m.end()) for m in re.finditer(r"<!--nb:([A-Za-z0-9_-]+)-->.*?<!--/nb:\1-->", html, flags=re.S)]


def label(old_html, slug, first, run_days, link):
    """Pure. The labeled page. Refuses unless every anchor is present exactly once and outside every nb: marker."""
    spans = marker_spans(old_html)
    rep = new_strings(slug, first, run_days, link)
    for anchor in rep:
        n = old_html.count(anchor)
        if n != 1:
            raise Refused("anchor %r found %d times, expected exactly 1" % (anchor, n))
        at = old_html.index(anchor)
        if any(a <= at < b for a, b in spans):
            raise Refused("anchor %r sits inside an nb: marker" % anchor)
    new = old_html
    for anchor, text in rep.items():
        new = new.replace(anchor, text)
    if marker_blocks(new) != marker_blocks(old_html):
        raise Refused("an nb: marker block changed")
    return new


def unlabel(new_html, slug, first, run_days, link):
    """Pure inverse of label(): each new string must be present exactly once, else Refused."""
    rep = new_strings(slug, first, run_days, link)
    old = new_html
    for anchor, text in rep.items():
        n = old.count(text)
        if n != 1:
            raise Refused("expected labeled string not found exactly once (%d times): %s" % (n, text[:90]))
        old = old.replace(text, anchor)
    return old


# ---------------------------------------------------------------- parsing

def sections(html):
    pos = [m.start() for m in re.finditer(r"<h2>", html)]
    out = []
    for i, p in enumerate(pos):
        end = pos[i + 1] if i + 1 < len(pos) else len(html)
        m = re.match(r"<h2>(.*?)</h2>", html[p:end], flags=re.S)
        out.append((p, end, m.group(1) if m else ""))
    return out


def one_section(html, prefix):
    hits = [(p, e, t) for p, e, t in sections(html) if t.startswith(prefix)]
    if len(hits) != 1:
        raise Refused("expected exactly one h2 starting %r, found %d" % (prefix, len(hits)))
    p, e, _ = hits[0]
    return html[p:e], p


def text_of(raw):
    return htmlmod.unescape(re.sub(r"<[^>]+>", "", raw)).strip()


def parse_table(section, want_header, what):
    tables = re.findall(r'<table class="pv-t">(.*?)</table>', section, flags=re.S)
    if len(tables) != 1:
        raise Refused("%s: expected one table, found %d" % (what, len(tables)))
    # The parser expects the generated table markup: bare <tr> rows and <th> or <td> cells. Trailing content and unexpected content
    # between rows or cells is refused, never skipped. It checks cell types, counts and values within that format.
    row_pattern = re.compile(r"<tr>(.*?)</tr>", re.S)
    cell_pattern = re.compile(r"<t([hd])(?: [^>]*)?>(.*?)</t\1>", re.S)
    rows = []
    remaining = tables[0].lstrip()
    while remaining:
        row = row_pattern.match(remaining)
        if row is None:
            raise Refused("%s: unexpected table markup outside a row" % what)
        cells = []
        content = row.group(1).lstrip()
        while content:
            cell = cell_pattern.match(content)
            if cell is None:
                raise Refused("%s: unexpected markup outside a cell" % what)
            cells.append((cell.group(1), cell.group(2)))
            content = content[cell.end():].lstrip()
        rows.append(cells)
        remaining = remaining[row.end():].lstrip()
    if not rows:
        raise Refused("%s: no rows" % what)
    header = rows[0]
    if any(k != "h" for k, _ in header) or [text_of(r) for _, r in header] != want_header:
        raise Refused("%s: header is %s, expected %s" % (what, [text_of(r) for _, r in header], want_header))
    body = []
    for r in rows[1:]:
        if len(r) != len(want_header) or any(k != "d" for k, _ in r):
            raise Refused("%s: a body row has %d cells (or a th cell), expected %d" % (what, len(r), len(want_header)))
        body.append([(raw, text_of(raw)) for _, raw in r])
    return body


def as_int(text, what):
    if not re.fullmatch(r"\d+", text):
        raise Refused("%s: %r is not a whole number" % (what, text))
    return int(text)


# ---------------------------------------------------------------- recount

def read_csv(path, need):
    if not Path(path).is_file():
        raise Refused("missing file %s" % path)
    try:
        with open(path, encoding="utf-8", newline="") as f:
            rd = csv.DictReader(f)
            if not set(need) <= set(rd.fieldnames or ()):
                raise Refused("%s lacks columns %s" % (path, sorted(set(need) - set(rd.fieldnames or ()))))
            rows = list(rd)
    except (UnicodeDecodeError, csv.Error) as e:   # invalid UTF-8, or a field over the csv reader's size limit
        raise Refused("%s is not readable as a utf-8 csv file: %s" % (path, e))
    # n is the record ordinal plus one (DictReader skips blank data lines and a quoted field can span lines), not always the physical line
    for n, r in enumerate(rows, 2):
        if None in r or any(v is None for v in r.values()):   # DictReader fills a short record with None and puts extra fields under None
            raise Refused("%s line %d has the wrong number of fields" % (path, n))
    return rows


def facts_for(root, slug):
    """Everything the page's frozen tables must equal, recounted from the page's own all.csv (rows dated on or before E1_LAST)."""
    d = Path(root) / "record" / slug
    rows = read_csv(d / "all.csv", ("date", "engine", "status", "names_count", "businesses_named"))
    for r in rows:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", r["date"]):
            raise Refused("all.csv has a row with date %r" % r["date"])
    el = [r for r in rows if r["date"] <= E1_LAST]
    if not el:
        raise Refused("no all.csv rows on or before %s" % E1_LAST)
    keys = {k for _, k in ENGINES}
    seen = {r["engine"] for r in el}
    if seen != keys:
        raise Refused("engine set through %s is %s, expected %s" % (E1_LAST, sorted(seen), sorted(keys)))
    for _, k in ENGINES:
        last = max(r["date"] for r in el if r["engine"] == k)
        if last != E1_LAST:
            raise Refused("engine %s: last eligible all.csv row is dated %s, not %s (cutoff not reached)" % (k, last, E1_LAST))
    dates = sorted({r["date"] for r in el})
    per = {}
    for _, k in ENGINES:
        er = [r for r in el if r["engine"] == k]
        st = Counter(r["status"] for r in er)
        unknown = set(st) - set(STATUSES)
        if unknown:
            raise Refused("engine %s has unknown status %s" % (k, sorted(unknown)))
        try:
            ok0 = sum(1 for r in er if r["status"] == "OK" and int(r["names_count"] or 0) == 0)
        except ValueError:
            raise Refused("engine %s has a non-numeric names_count" % k)
        names = Counter()
        for r in er:
            if r["status"] == "OK":
                for n in {x.strip() for x in r["businesses_named"].split(";") if x.strip()}:
                    names[n] += 1
        per[k] = {"statuses": st, "rows": len(er), "ok0": ok0, "names": names,
                  "ok_dates": {r["date"] for r in er if r["status"] == "OK"}}
    changes = read_csv(d / "changes.csv", ("date", "previous_run_day", "engines_compared", "change", "name"))
    return {"first": dates[0], "dates": dates, "run_days": len(dates), "per": per,
            "changes": [r for r in changes if r["date"] <= E1_LAST]}


def verify_tables(html, slug, f):
    """Recount the three tables of an UNLABELED page against the facts. Returns evidence counts; raises Refused on any difference."""
    ev = {}
    by_sec, by_pos = one_section(html, "By engine")
    nm_sec, nm_pos = one_section(html, "Names by engine")
    ch_sec, ch_pos = one_section(html, "Who entered and who dropped")
    ev_sec = [t for _, _, t in sections(html) if t == "Every run day"]
    if not (by_pos < nm_pos < ch_pos) or len(ev_sec) != 1:
        raise Refused("section order or the Every run day section is not as expected")

    body = parse_table(by_sec, BY_HEADER, "By engine")
    if [r[0][1] for r in body] != [e for e, _ in ENGINES]:
        raise Refused("By engine rows are %s, expected exactly %s in order" % ([r[0][1] for r in body], [e for e, _ in ENGINES]))
    ok_col = []
    for row, (label_, key) in zip(body, ENGINES):
        p = f["per"][key]
        want = [p["statuses"].get(s, 0) for s in STATUSES] + [p["ok0"], p["rows"]]
        if sum(p["statuses"].values()) != p["rows"]:
            raise Refused("%s: status counts do not add to rows" % label_)
        got = [as_int(c[1], "By engine %s" % label_) for c in row[1:]]
        if got != want:
            raise Refused("By engine %s: page %s, recount %s (columns %s)" % (label_, got, want, BY_HEADER[1:]))
        ok_col.append(got[0])
    ev["by_engine"] = {e: (f["per"][k]["statuses"].get("OK", 0), f["per"][k]["rows"]) for e, k in ENGINES}

    nbody = parse_table(nm_sec, NAMES_HEADER, "Names by engine")
    if not nbody or nbody[0][0][1] != "OK answers in window":
        raise Refused("Names by engine: first row is not the OK answers row")
    top = [as_int(c[1], "Names OK row") for c in nbody[0][1:]]
    if top != ok_col:
        raise Refused("Names OK answers row %s differs from the By engine OK column %s" % (top, ok_col))
    seen = set()
    for row in nbody[1:]:
        name = row[0][1]
        if not name or name in seen:
            raise Refused("Names by engine: empty or repeated name %r" % name)
        seen.add(name)
        got = [as_int(c[1], "Names %s" % name) for c in row[1:]]
        want = [f["per"][k]["names"].get(name, 0) for _, k in ENGINES]
        if got != want:
            raise Refused("Names by engine %r: page %s, recount %s" % (name, got, want))
    ev["names_rows"] = len(nbody) - 1

    cbody = parse_table(ch_sec, CHG_HEADER, "Who entered and who dropped")
    if not cbody:
        raise Refused("Who entered and who dropped: no rows")
    dates = f["dates"]
    chg = {}
    for r in f["changes"]:
        chg.setdefault(r["date"], []).append(r)
    # every run-day link is validated first, so a malformed link in any row is a refusal and never an error in the adjacent-day comparison
    shown_days = []
    for i, row in enumerate(cbody):
        m = re.fullmatch(r'<a href="/record/%s/(\d{4}-\d\d-\d\d)/">(\d{4}-\d\d-\d\d)</a>' % re.escape(slug), row[0][0].strip())
        if not m or m.group(1) != m.group(2):
            raise Refused("changes row %d: run-day cell is not a link to its own day page" % (i + 1))
        shown_days.append(m.group(2))
    prev_date = None
    shown = []
    for i, row in enumerate(cbody):
        day = shown_days[i]
        if i == 0 and day != E1_LAST:
            raise Refused("newest displayed comparison is %s, expected %s" % (day, E1_LAST))
        if prev_date is not None and not day < prev_date:
            raise Refused("changes rows do not strictly descend at %s" % day)
        if day not in dates or dates.index(day) == 0:
            raise Refused("changes row %s is not a run day in all.csv with a day before it" % day)
        before = dates[dates.index(day) - 1]
        if row[1][1] != before:
            raise Refused("changes %s: Compared with %s, all.csv previous run day is %s" % (day, row[1][1], before))
        if i + 1 < len(cbody):
            nxt = shown_days[i + 1]
            if nxt != before:
                raise Refused("changes %s: next displayed row is %s, expected the compared day %s (not consecutive)" % (day, nxt, before))
        eng = [lab for lab, k in ENGINES if day in f["per"][k]["ok_dates"] and before in f["per"][k]["ok_dates"]]
        if row[2][1] != ", ".join(eng):
            raise Refused("changes %s: Engines compared %r, all.csv says %r" % (day, row[2][1], ", ".join(eng)))
        rows_for_day = chg.get(day, [])
        for r in rows_for_day:
            if r["previous_run_day"] != before:
                raise Refused("changes.csv %s previous_run_day %s differs from %s" % (day, r["previous_run_day"], before))
            if r["engines_compared"].split() != [k for lab, k in ENGINES if lab in eng]:
                raise Refused("changes.csv %s engines_compared %r differs from the page" % (day, r["engines_compared"]))
        for col, kind in ((3, "entered"), (4, "dropped")):
            names = sorted(r["name"] for r in rows_for_day if r["change"] == kind)
            cell = row[col][1]
            page_names = [] if cell == "none" else sorted(cell.split("; "))
            if page_names != names:
                raise Refused("changes %s %s: page %s, changes.csv %s" % (day, kind, page_names, names))
        shown.append(day)
        prev_date = day
    ev["changes_rows"] = len(shown)
    ev["changes_days"] = (shown[-1], shown[0])
    return ev


def prove_unlabeled(root, slug, html):
    """Raise Refused unless this unlabeled page is exactly what the tool may label. Returns (facts, evidence)."""
    if slug not in EXPECTED_SLUGS:
        raise Refused("%s is not one of the 27 expected pages" % slug)
    if NOTE_ID in html:
        raise Refused("the Edition 1 note id is already present on the page that should be unlabeled (repeated or stray note)")
    if html.count(FOOTER_PROOF) != 1:
        raise Refused("page footer does not carry %r exactly once (not shown to be Edition 1)" % FOOTER_PROOF)
    for anchor in OLD_ANCHORS:
        if html.count(anchor) != 1:
            raise Refused("the unlabeled page carries %r %d times, expected exactly once" % (anchor, html.count(anchor)))
    f = facts_for(root, slug)
    m = re.search(r"Dated window (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d), (\d+) run days", html)
    if not m or m.group(1) != f["first"]:
        raise Refused("page header window starts %s, all.csv first date is %s" % (m.group(1) if m else None, f["first"]))
    ev = verify_tables(html, slug, f)
    ev.update(first=f["first"], run_days=f["run_days"])
    return f, ev


def analyse(root, slug, html):
    """(state, new_html, detail, evidence): state is NEEDS, LABELED or REFUSED. new_html is the page as it must read once labeled."""
    try:
        if slug not in EXPECTED_SLUGS:
            raise Refused("%s is not one of the 27 expected pages" % slug)
        f = facts_for(root, slug)
        link = slug in CHANGES_CSV_SERVED
        labeled = any(a not in html for a in (H_BY_OLD, H_NAMES_OLD, H_CHG_OLD, OKROW_OLD))
        base = unlabel(html, slug, f["first"], f["run_days"], link) if labeled else html
        f2, ev = prove_unlabeled(root, slug, base)
        expected = label(base, slug, f["first"], f["run_days"], link)
        if unlabel(expected, slug, f["first"], f["run_days"], link) != base:
            raise Refused("label then unlabel does not return the original page")
        if labeled:
            # label(unlabel(page)) is the page by construction once every labeled string was found exactly once and the unlabeled page proved
            return "LABELED", expected, "%s, %d run days" % (span(f["first"]), f["run_days"]), ev
        return "NEEDS", expected, "%s, %d run days" % (span(f["first"]), f["run_days"]), ev
    except Refused as e:
        return "REFUSED", None, str(e), {}


def read_page(path):
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def scan(root):
    """([(slug, state, detail, new_html, evidence)], [set-level problems]). Folders are found by their page, not by a list."""
    root = Path(root)
    problems = []
    found = {}
    for d in sorted(p for p in (root / "record").iterdir() if p.is_dir()):
        page = d / "index.html"
        if not page.is_file():
            continue
        html = read_page(page)
        if any(a in html for a in (H_BY_OLD, H_NAMES_OLD, H_CHG_OLD, OKROW_OLD)) or NOTE_ID in html:
            found[d.name] = html
    if set(found) != set(EXPECTED_SLUGS):
        problems.append("pages with Edition 1 tables are not exactly the 27 expected: missing %s, extra %s"
                        % (sorted(set(EXPECTED_SLUGS) - set(found)), sorted(set(found) - set(EXPECTED_SLUGS))))
    out = []
    for slug in sorted(found):
        state, new, detail, ev = analyse(root, slug, found[slug])
        out.append((slug, state, detail, new, ev))
    return out, problems


def atomic_write(path, text):
    path = str(path)
    fd, tmp = tempfile.mkstemp(prefix=".edition1-", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write(root):
    """Preflight every page, then write. Returns (pages written, problems). Writes nothing if any page or the page set is refused."""
    root = Path(root)
    results, problems = scan(root)
    refused = ["%s: %s" % (s, d) for s, st, d, _, _ in results if st == "REFUSED"]
    if problems or refused:
        return 0, problems + refused
    todo = [(s, new) for s, st, _, new, _ in results if st == "NEEDS"]
    originals = {}
    done = []
    try:
        for slug, new in todo:
            page = root / "record" / slug / "index.html"
            originals[slug] = read_page(page)
            atomic_write(page, new)
            done.append(slug)
    except BaseException as e:
        for slug in done:
            atomic_write(root / "record" / slug / "index.html", originals[slug])
        return 0, ["write failed after %d page(s), those pages were restored: %r" % (len(done), e)]
    results, problems = scan(root)
    bad = ["%s: %s" % (s, st) for s, st, _, _, _ in results if st != "LABELED"]
    return len(done), problems + bad


def selftest():
    ok = True

    def check(name, cond):
        nonlocal ok
        print("%s  %s" % ("PASS" if cond else "FAIL", name))
        ok = ok and cond

    check("pretty date", pretty("2026-08-09") == "August 9" and pretty("2026-10-07") == "October 7")
    check("span", span("2026-08-09") == "August 9 to October 7, 2026")
    ns = new_strings("dallas-roofing", "2026-08-09", 59, True)
    check("five replacements", len(ns) == 5 and all(a in ns for a in OLD_ANCHORS))
    check("ascii and no dashes in new copy", all(v.isascii() and "-" not in re.sub(r"<[^>]*>", "", v) for v in ns.values()))
    page = ("<!--nb:x-->m<!--/nb:x-->\n" + H_BY_OLD + "|" + H_NAMES_OLD + OKROW_OLD + "|" + H_CHG_OLD + "<p>" + TAIL_OLD + "</p>\r\n")
    new = label(page, "dallas-roofing", "2026-08-09", 59, True)
    check("label then unlabel returns the page", unlabel(new, "dallas-roofing", "2026-08-09", 59, True) == page)
    check("CRLF kept", new.endswith("</p>\r\n") and new.count("\r\n") == page.count("\r\n"))
    try:
        label(page.replace(TAIL_OLD, "x"), "s", "2026-08-09", 59, True)
        refused = False
    except Refused:
        refused = True
    check("refuses a missing anchor", refused)
    try:
        label("<!--nb:x-->" + H_BY_OLD + "<!--/nb:x-->" + H_NAMES_OLD + OKROW_OLD + H_CHG_OLD + TAIL_OLD, "s", "2026-08-09", 59, True)
        refused = False
    except Refused:
        refused = True
    check("refuses an anchor inside an nb: marker", refused)
    print("%s label_edition1_blocks selftest" % ("GREEN" if ok else "RED"))
    return 0 if ok else 1


def report(root):
    results, problems = scan(root)
    for p in problems:
        print("SET PROBLEM  " + p)
    for slug, state, detail, _, ev in results:
        if state == "REFUSED":
            print("REFUSED  %-40s %s" % (slug, detail))
            continue
        by = " ".join("%s=%d/%d" % (e.split()[0][:4], a, b) for e, (a, b) in ev["by_engine"].items())
        print("%-8s %-40s first %s run_days %d | By engine OK/rows %s | names rows recounted %d | changes rows recounted %d (%s to %s)"
              % (state, slug, ev["first"], ev["run_days"], by, ev["names_rows"], ev["changes_rows"], ev["changes_days"][0], ev["changes_days"][1]))
    return results, problems


def main(argv):
    if "--selftest" in argv:
        return selftest()
    root = Path.cwd()
    if "--write" in argv:
        n, bad = write(root)
        for b in bad:
            print("REFUSED  " + b)
        print("pages written: %d" % n)
        return 0 if not bad else 1
    results, problems = report(root)
    bad = [r for r in results if r[1] != "LABELED"]
    state = "GREEN" if not bad and not problems else "RED"
    print("%s label_edition1_blocks: %d of %d pages exactly labeled, %d need attention or refused, %d set problems"
          % (state, len(results) - len(bad), len(results), len(bad), len(problems)))
    return 0 if state == "GREEN" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
