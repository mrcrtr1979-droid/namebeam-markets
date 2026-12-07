#!/usr/bin/env python3
"""Names that four AI engines gave for one national question: builds the study page and its CSV.

Reads ../../data/explorer_data_2026-11-10.json (schema v3, window 2026-08-05 to 2026-11-10) and the record file
../../record/us-short-term-rental-software/all.csv, both found relative to this file, and writes next to this file:
  index.html                            the study page
  software_vendors_rows_2026-11-10.csv  one row per name and engine (file name kept from the first build)

The table is the one cell whose market is "US nationwide" and whose trade is "short-term rental software": every
name the data file holds for that cell, none added and none removed. Every number on the page is computed here.
Nothing reads the clock (COUNTED is a constant), so running the script twice gives byte-identical files.

Unit: the data file's asked is a count of saved answers with status OK, not of distinct dates. The page prints, from the
record CSV, each engine's answers and distinct dates in the cell's window; the selftest checks those four pairs.

Usage:
  py -I study_software_vendors_by_engine.py              write index.html and the CSV
  py -I study_software_vendors_by_engine.py --selftest   print PASS or FAIL for three names re-read by hand and for the
                                                         answers-on-dates pairs; write nothing
Stdlib only. ASCII output only.
"""
import csv
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_NAME = "explorer_data_2026-11-10.json"
DATA = os.path.join(HERE, "..", "..", "data", DATA_NAME)
RECORD_SLUG = "us-short-term-rental-software"
RECORD_CSV = os.path.join(HERE, "..", "..", "record", RECORD_SLUG, "all.csv")
SLUG = "software-vendors-by-engine-2026-08-05-to-11-10"
URL = "https://markets.namebeam.ai/studies/" + SLUG + "/"
CSV_NAME = "software_vendors_rows_2026-11-10.csv"
SCRIPT_NAME = "study_software_vendors_by_engine.py"
MARKET = "US nationwide"
TRADE = "short-term rental software"
RECORD_PATH = "/record/" + RECORD_SLUG + "/"
COUNTED = "2026-12-07"      # the day the counts were made; a constant so the output never changes between runs
UTM = "utm_source=study&amp;utm_medium=page&amp;utm_content=vendors_by_engine_1207"
MAIL_SUBJECT = "Study%3A%20software%20vendors%20by%20engine"

# Column order on the page and in the CSV. The key is the engine name in the data file.
ENGINES = (("openai", "OpenAI"), ("anthropic", "Anthropic (Claude)"), ("gemini", "Gemini"), ("perplexity", "Perplexity"))
# Order of the measured answers-on-dates sentence on the page.
SENTENCE_ORDER = (("anthropic", "Anthropic"), ("perplexity", "Perplexity"), ("openai", "OpenAI"), ("gemini", "Gemini"))

# Three names re-read by hand: (name, {engine: (named, asked)}).
EXPECT = (
    ("AirDNA", {"openai": (90, 90), "perplexity": (44, 99), "gemini": (40, 40), "anthropic": (99, 99)}),
    ("Mashvisor", {"openai": (78, 90), "perplexity": (0, 99), "gemini": (11, 40), "anthropic": (85, 99)}),
    ("AllTheRooms", {"openai": (65, 90), "perplexity": (0, 99), "gemini": (0, 40), "anthropic": (4, 99)}),
)
# The four answers-on-dates pairs re-read from the record CSV: {engine: (answers with status OK, distinct dates)}.
EXPECT_DATES = {"anthropic": (99, 97), "perplexity": (99, 94), "openai": (90, 89), "gemini": (40, 40)}

HEADER = """<header>
  <a class="brand" href="/" style="text-decoration:none">
    <img src="https://namebeam.ai/logo_namebeam_avatar.png" alt="Namebeam emblem" style="height:46px;width:auto;display:block;border-radius:10px">
    <div><div class="name">Name<span>beam</span></div><div class="tag">The dated record of who AI names</div></div>
  </a>
  <nav>
    <a href="/record/">The record</a><a href="/agencies/">Agencies</a><a href="/data/">Data and API</a><a href="https://namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink">Namebeam</a><a class="btn" href="/check/" style="padding:8px 14px;margin-left:18px">Free check</a>
  </nav>
</header>"""

FOOTER = """<footer class="ce-foot">
  <div class="ce-net">
    <div class="ce-slogan">Every claim owes the future a receipt.</div>
    <div class="ce-kick">Part of the Carter Enterprise Network</div>
    <div class="ce-parent">CARTER ENTERPRISE LLC</div>
    <nav class="ce-legs" data-xlinks="1021" aria-label="Carter Enterprise network">
      <a href="https://trunkline.money/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">TRUNKLINE</a>
      <a href="https://namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">NAMEBEAM</a>
      <a href="https://markets.namebeam.ai/">NAMEBEAM MARKETS</a>
      <a href="https://check.namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">FREE CHECK</a>
      <a href="https://proof.namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">PROOF RECORD</a>
      <a href="https://thereceiptsindex.com/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">THE RECEIPTS INDEX</a>
      <a href="https://receiptsindex.com/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">THE FILING ROOM</a>
      <a href="https://api.receiptsindex.com/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">RECEIPTS API</a>
      <a href="https://shop.namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">MAKER'S RECEIPT SHOP</a>
      <a href="https://r.namebeam.ai/?utm_source=markets&amp;utm_medium=crosslink" target="_blank" rel="noopener">MAKER'S RECEIPT RECORDS</a>
    </nav>
    <nav class="ce-social">
      <a href="https://x.com/namebeamai" target="_blank" rel="noopener">X</a>
      <a href="https://namebeam.ai/company">Company</a>
      <a href="https://www.youtube.com/channel/UC63mV8l26O0pB6S-tDRVTtg" target="_blank" rel="noopener">YouTube</a>
      <!--email_off--><a href="mailto:terry@namebeam.ai">Contact</a><!--/email_off-->
      <a href="/privacy/">Privacy</a>
    </nav>
    <nav class="ce-legs" id="receipts-links">
      <a href="https://markets.namebeam.ai/report/october-2026/">October 2026 report</a>
      <a href="https://markets.namebeam.ai/ai-picks/">AI Picks chart</a>
      <a href="https://markets.namebeam.ai/sources/">Sources AI engines read</a>
      <a href="https://markets.namebeam.ai/agency/">For agencies</a>
      <a href="https://namebeam.ai/citation-ledger">Citation ledger</a>
      <a href="https://proof.namebeam.ai/ai-visibility-factors" target="_blank" rel="noopener">AI visibility factors</a>
      <a href="https://proof.namebeam.ai/" target="_blank" rel="noopener">Proof record</a>
      <a href="https://api.receiptsindex.com/datasets/" target="_blank" rel="noopener">Public datasets</a>
    </nav>
    <div class="ce-legal">Carter Enterprise LLC &middot; 30 N Gould St, Ste 65270, Sheridan, WY 82801</div>
    <div class="ce-copy">&copy; 2026 Carter Enterprise LLC. Real numbers. No hype. Receipts. Education, not financial advice.</div>
    <div class="ce-fine">Namebeam is an educational and marketing service. Not a guarantee of rankings, traffic, or bookings, and not financial, legal, or tax advice. AI answers vary from run to run and can change without notice. Confirm current results with the dated source linked in each entry.</div>
  </div>
<p class="fine" style="margin:8px 0 0;font-size:13px">Namebeam, a Carter Enterprise property. This is the first leg.</p></footer>"""


def h(s):
    return html.escape(s, quote=False)


def load():
    with open(DATA, encoding="utf-8") as f:
        data = json.load(f)
    if data.get("schema") != "v3":
        raise SystemExit("data file schema is not v3")
    if set(data["engines_counted"]) != set(e for e, _ in ENGINES):
        raise SystemExit("engines in the data file differ from ENGINES")
    return data


def cell_of(data):
    found = [pr for pr in data["pairs"] if pr["market"] == MARKET and pr["niche"] == TRADE]
    if len(found) != 1:
        raise SystemExit("expected one cell for %s, %s; found %d" % (MARKET, TRADE, len(found)))
    return found[0]


def collect(cell):
    rows = []
    for b in cell["top_businesses"]:
        by = {}
        for e, _ in ENGINES:
            v = b["by_engine"][e]
            by[e] = (int(v["named"]), int(v["asked"]))
        rows.append({"market": cell["market"], "trade": cell["niche"], "business": b["business"],
                     "window_start": cell["window_start"], "window_end": cell["window_end"], "by_engine": by})
    rows.sort(key=lambda r: r["business"].lower())
    return rows


def record_counts(cell):
    """{engine: (answers, distinct dates)} from the record all.csv: rows with status OK inside the cell's window."""
    start, end = cell["window_start"], cell["window_end"]
    out = dict((e, [0, set()]) for e, _ in ENGINES)
    with open(RECORD_CSV, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if (r["market"], r["niche"]) != (MARKET, TRADE):
                raise SystemExit("record file holds another cell: %s, %s" % (r["market"], r["niche"]))
            if r["status"] != "OK" or r["engine"] not in out or not (start <= r["date"] <= end):
                continue
            out[r["engine"]][0] += 1
            out[r["engine"]][1].add(r["date"])
    return dict((e, (a, len(d))) for e, (a, d) in out.items())


def count_text(named, asked):
    if asked == 0:
        return "no answers"
    return "%d of %d" % (named, asked)


def ct(row, engine):
    return count_text(*row["by_engine"][engine])


def find(rows, business):
    for r in rows:
        if r["business"] == business:
            return r
    raise SystemExit("row not found: " + business)


def table_html(rows):
    out = ['<div class="pv-scroll"><table class="pv-t">',
           "<thead><tr><th>Name</th>" + "".join("<th>%s</th>" % h(label) for _, label in ENGINES) + "</tr></thead>",
           "<tbody>"]
    for r in rows:
        out.append("<tr><td>%s</td>" % h(r["business"]) + "".join('<td class="n">%s</td>' % ct(r, e) for e, _ in ENGINES) + "</tr>")
    out += ["</tbody>", "</table></div>"]
    return "\n".join(out)


def csv_text(rows):
    import io
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["market", "trade", "business", "engine", "named", "asked", "window_start", "window_end"])
    for r in rows:
        for e, _ in ENGINES:
            named, asked = r["by_engine"][e]
            w.writerow([r["market"], r["trade"], r["business"], e, named, asked, r["window_start"], r["window_end"]])
    return buf.getvalue()


def build_page(data, cell, rows):
    window = "%s to %s" % (cell["window_start"], cell["window_end"])
    data_window = "%s to %s" % (data["window_start"], data["window_end"])
    asked = cell["asked_by_engine"]
    rec = record_counts(cell)
    if any(rec[e][0] != asked[e] for e, _ in ENGINES):
        raise SystemExit("record answers differ from the data file's asked; the unit statement on the page would be wrong")
    nationwide = [pr for pr in data["pairs"] if pr["market"] == MARKET]
    no_names = [pr for pr in nationwide if not pr["top_businesses"]]
    other_named = [pr for pr in nationwide if pr["top_businesses"] and pr is not cell]
    online = [pr for pr in data["pairs"] if pr["market"].startswith(MARKET + ",")]
    starts = sorted(pr["window_start"] for pr in nationwide)
    top_n = data["top_n"]
    method_note = data["method_note"]
    if len(other_named) != 1 or len(online) != 1:
        raise SystemExit("the other nationwide cells changed; re-read them before the page text is trusted")
    air = find(rows, "AirDNA")
    mash = find(rows, "Mashvisor")
    atr = find(rows, "AllTheRooms")
    title = "Which names appeared in AI answers about short-term rental software, %s?" % window
    desc = "Name counts from AI answers to a fixed question about short-term rental software, %s." % window
    measured = ", ".join("%d %s answers on %d dates" % (rec[e][0], label, rec[e][1]) for e, label in SENTENCE_ORDER[:-1])
    last = SENTENCE_ORDER[-1]
    measured += " and %d %s answers on %d dates" % (rec[last[0]][0], last[1], rec[last[0]][1])

    p = []
    a = p.append
    a("<!DOCTYPE html>")
    a('<html lang="en">')
    a("<head>")
    a('<meta charset="UTF-8">')
    a('<meta name="viewport" content="width=device-width, initial-scale=1.0">')
    a("<title>%s | Namebeam</title>" % h(title))
    a('<meta name="description" content="%s">' % html.escape(desc, quote=True))
    a('<link rel="canonical" href="%s">' % URL)
    a('<link rel="stylesheet" href="/site.css">')
    a('<script src="/posthog.js" defer></script>')
    a("</head>")
    a("<body>")
    a("")
    a(HEADER)
    a("")
    a("<main>")
    a('<div class="pv-wrap">')
    a('<div class="pv-crumbs"><a href="/">Namebeam</a> / <a href="/data/">Data and API</a> / <span>Study: names in AI answers about software</span></div>')
    a("<h1>%s</h1>" % h(title))
    a("<p>On the same question over the same window, %s, %s was named in %s answers by Anthropic (Claude), %s by OpenAI and %s by "
      "Gemini, and in %s by Perplexity. %s was named in %s answers by Anthropic (Claude) and %s by OpenAI, and in %s by "
      "Perplexity. %s was named in %s answers by OpenAI, %s by Anthropic (Claude), %s by Gemini and %s by Perplexity.</p>"
      % (window, h(air["business"]), ct(air, "anthropic"), ct(air, "openai"), ct(air, "gemini"), ct(air, "perplexity"),
         h(mash["business"]), ct(mash, "anthropic"), ct(mash, "openai"), ct(mash, "perplexity"),
         h(atr["business"]), ct(atr, "openai"), ct(atr, "anthropic"), ct(atr, "gemini"), ct(atr, "perplexity")))
    a("<p>We counted the answers in which each of four AI engines named each name the data file lists for one fixed question "
      "about short-term rental software, from the data file for %s. The cell is the market %s and the trade %s, with the window "
      "%s. The data file lists %d names for it. The cell holds %d answers for OpenAI, %d for Anthropic (Claude), %d for Gemini and "
      "%d for Perplexity. An answer is one saved answer with status OK from that engine for that cell. Most run dates hold one "
      "answer per engine; some hold more, so an engine's answers can outnumber the dates in the window. Each count reads the "
      "number of an engine's answers whose text names the entry, out of all of that engine's answers in the cell.</p>"
      % (data_window, h(MARKET), h(TRADE), window, len(rows), asked["openai"], asked["anthropic"], asked["gemini"],
         asked["perplexity"]))
    a("<p>In this cell, %s, the record CSV holds %s.</p>" % (window, measured))
    a("<p>Source: record/%s/all.csv, rows with status OK, counted %s.</p>" % (RECORD_SLUG, COUNTED))
    a("<h2>The question</h2>")
    a('<p>The question wording is on the record page: <a href="%s">US nationwide, short-term rental software</a>. In short, it asks '
      "which tool an Airbnb host can use to set nightly pricing and analyze a market before buying. The record's day pages for "
      "%s show one wording on every run day.</p>" % (RECORD_PATH, window))
    a("<h2>Names in the %s %s answers</h2>" % (h(MARKET), h(TRADE)))
    a("<p>Window of every row: %s. Rows run in alphabetical order, and the order carries no meaning about which name is named "
      "more often. Each count is the number of the engine's answers whose text names the entry, out of all of the engine's "
      "answers in the cell.</p>" % window)
    a(table_html(rows))
    a("<p>Source: data/%s, schema v3, cell %s, %s, window %s, counted %s by %s.</p>"
      % (DATA_NAME, h(MARKET), h(TRADE), window, COUNTED, SCRIPT_NAME))
    a("<h2>What else is in the data file</h2>")
    a("<p>The data file has %d cells with the market %s, %s. Their windows start between %s and %s. This page tabulates one of them, "
      "%s. Of the other cells, %d list no business names, because the file reports that no business name survived its name filter "
      "in the window. One, %s, lists %d names; it is not a software category, so it is not tabulated. A separate market label, %s, "
      "holds one cell about online courses; it is not a software category either.</p>"
      % (len(nationwide), h(MARKET), data_window, starts[0], starts[-1], h(TRADE), len(no_names), h(other_named[0]["niche"]),
         len(other_named[0]["top_businesses"]), h(online[0]["market"])))
    a("<h2>What the table covers</h2>")
    a("<p>The CSV holds one row for each name and engine: %d rows in all, with the columns market, trade, business, engine, named, "
      "asked, window_start and window_end, from the data file for %s. The engine column uses the data file's names: openai, "
      "anthropic, gemini and perplexity. The column named holds the engine's answers that name the entry, and the column asked "
      "holds all of the engine's answers in the cell.</p>" % (len(rows) * len(ENGINES), data_window))
    a('<p><a href="%s">Table rows (CSV)</a> | <a href="%s">Method script</a> | <a href="#limits">Limits</a></p>' % (CSV_NAME, SCRIPT_NAME))
    a('<p>The data file behind this page is free: <a href="/data/%s">%s</a> and <a href="/data/">the data page</a>. '
      "Its window is %s.</p>" % (DATA_NAME, DATA_NAME, data_window))
    a('<h2 id="limits">What these counts do not show</h2>')
    a("<p>The short-term rental software cell has a stated window of %s. Other cells in the source file have their own windows. "
      "The data file ends on %s, so answers after that date are not in any count here.</p>" % (window, data["window_end"]))
    a("<h3>Questions and sample</h3>")
    a("<p>This cell has one fixed question in one wording. We chose the question and asked it through the engines' APIs on run days, "
      "%s. It is not user traffic and not a sample of all searches. Other wordings or other days could give other counts. The "
      "cell is one trade at national scale, not a market.</p>" % window)
    a("<h3>Which names</h3>")
    a("<p>The table holds every name the data file lists for this cell, up to %d names, %s. We added none and removed none. A name "
      "outside that list is not in the table. The table does not say that each name is a software vendor or that each is still "
      "trading.</p>" % (top_n, data_window))
    a("<h3>What named means</h3>")
    a("<p>The data file states its rule this way: \"%s\" The note says answer day; the record rows show the unit is a saved "
      "answer, as defined above. The count is not a recommendation by the engine and is not our view of any business. A shorter "
      "form of a name is a different string and is counted separately.</p>" % h(method_note))
    a("<h3>Answers by engine</h3>")
    a("<p>Each engine is divided by its own answers, %s: %d for OpenAI, %d for Anthropic (Claude), %d for Gemini and %d for "
      "Perplexity. Counts from different engines have different totals, so each count is read against its own total.</p>"
      % (window, asked["openai"], asked["anthropic"], asked["gemini"], asked["perplexity"]))
    a("<h3>Engines and models</h3>")
    a("<p>The engines and models we asked changed during this window. On 2026-09-28 we moved our Perplexity calls from Sonar chat "
      "completions to its Agent API, with web search forced on. On 2026-11-10 we changed the OpenAI model we ask from "
      "gpt-5-mini-2025-08-07 to gpt-5.6-terra. Both changes fall within the stated window. Gemini has its own dated changes. "
      "The dated list is on <a href=\"/method/\">the method page</a>, and corrections are logged on "
      "<a href=\"/corrections/\">the corrections page</a>.</p>")
    a("<p>Source: the method page, Dated method changes, read %s.</p>" % COUNTED)
    a("<h3>Counts, not causes</h3>")
    a("<p>The record shows counts. It does not show why an engine named an entry or left it out. A count is not an order of names: "
      "the table does not place one name above another, and a higher count does not make a product better. Nothing here rates a "
      "name or a product.</p>")
    a("<p>Source: data/%s, schema v3, window %s, counted %s by %s. Corrections to this page are added "
      "and dated, never removed. License: CC BY 4.0, credit Namebeam (namebeam.ai), covers these counts and the CSV. Provider "
      "answers are outside that license.</p>" % (DATA_NAME, data_window, COUNTED, SCRIPT_NAME))
    a("<h2>About the data</h2>")
    a('<p><a href="/data/teams/?%s">For data teams: what the record holds and how to write to us</a></p>' % UTM)
    a('<p><!--email_off--><a class="btn" href="mailto:terry@namebeam.ai?subject=%s">Write to us about this table</a><!--/email_off--></p>'
      % MAIL_SUBJECT)
    a("</div>")
    a("</main>")
    a("")
    a(FOOTER)
    a("</body>")
    a("</html>")
    return "\n".join(p) + "\n"


def check_expect(rows, page):
    """Print PASS or FAIL for each hand-read name, against the rows and against the table row in the page."""
    bad = 0
    for vendor, want in EXPECT:
        got = None
        for r in rows:
            if r["business"] == vendor:
                got = r["by_engine"]
        if got is None:
            print("FAIL %s: row missing" % vendor)
            bad += 1
            continue
        want_text = " ".join("%s %d of %d" % (e, n, d) for e, (n, d) in sorted(want.items()))
        got_text = " ".join("%s %d of %d" % (e, got[e][0], got[e][1]) for e in sorted(got))
        row_html = None
        for line in page.splitlines():
            if line.startswith("<tr><td>%s</td>" % vendor):
                row_html = line
        in_row = row_html is not None and all(('<td class="n">%d of %d</td>' % want[e]) in row_html for e, _ in ENGINES)
        ok = (got_text == want_text) and in_row
        print("%s %s: %s" % ("PASS" if ok else "FAIL", vendor,
                             ", ".join("%s %d of %d" % (lab, want[e][0], want[e][1]) for e, lab in ENGINES)))
        bad += 0 if ok else 1
    return bad


def check_dates(cell):
    """Print PASS or FAIL for the four answers-on-dates pairs, and for each engine's answers equalling the data file's asked."""
    bad = 0
    rec = record_counts(cell)
    for e, label in SENTENCE_ORDER:
        want = EXPECT_DATES[e]
        ok = rec[e] == want
        print("%s record CSV, status OK, %s: %s %d answers on %d dates (expected %d on %d)"
              % ("PASS" if ok else "FAIL", "%s to %s" % (cell["window_start"], cell["window_end"]), label, rec[e][0], rec[e][1],
                 want[0], want[1]))
        bad += 0 if ok else 1
    for e, label in SENTENCE_ORDER:
        ok = rec[e][0] == cell["asked_by_engine"][e]
        print("%s data file asked equals record answers: %s %d and %d" % ("PASS" if ok else "FAIL", label,
                                                                          cell["asked_by_engine"][e], rec[e][0]))
        bad += 0 if ok else 1
    return bad


def main(argv):
    data = load()
    cell = cell_of(data)
    rows = collect(cell)
    if "--selftest" in argv:
        bad = check_dates(cell)
        if not bad:
            bad += check_expect(rows, build_page(data, cell, rows))
        else:
            bad += len(EXPECT)
        total = len(EXPECT) + 2 * len(SENTENCE_ORDER)
        print("%d of %d lines PASS" % (total - bad, total))
        return 1 if bad else 0
    page = build_page(data, cell, rows)
    csv_out = csv_text(rows)
    for text in (page, csv_out):
        text.encode("ascii")
    with open(os.path.join(HERE, "index.html"), "w", encoding="ascii", newline="") as f:
        f.write(page)
    with open(os.path.join(HERE, CSV_NAME), "w", encoding="ascii", newline="") as f:
        f.write(csv_out)
    print("wrote index.html (%d rows) and %s (%d rows)" % (len(rows), CSV_NAME, len(rows) * len(ENGINES)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
