#!/usr/bin/env python3
"""Selected multi-state brands named by four AI engines in local question cells: builds the study page and its CSV.

Reads ../../data/explorer_data_2026-11-10.json (schema v3, window 2026-08-05 to 2026-11-10), found relative to this
file, and the record files ../../record/<cell>/all.csv for the seven cells in the table, and writes next to this file:
  index.html                            the study page
  national_brands_rows_2026-11-10.csv   one row per brand, cell and engine (file name kept from the first build)

Selection: the script lists every business name the data file holds for a local cell (a market that does not start
with "US nationwide") whose window is exactly PAGE_START to PAGE_END, then keeps the names on the BRANDS list below.
Cells with other windows are not published. Every number on the page is computed here. Nothing reads the clock
(COUNTED is a constant), so running the script twice gives byte-identical files.

Unit: the data file's asked is a count of saved answers with status OK, not of distinct dates. The script checks that
against the record CSVs and prints the page's answers-on-dates sentence from them.

Usage:
  py -I study_national_brands_by_engine.py              write index.html and the CSV
  py -I study_national_brands_by_engine.py --selftest   print PASS or FAIL for four counts re-read by hand and the
                                                        answers-against-dates checks; write nothing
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
RECORD = os.path.join(HERE, "..", "..", "record")
SLUG = "national-brands-by-engine-2026-08-26-to-11-10"
URL = "https://markets.namebeam.ai/studies/" + SLUG + "/"
CSV_NAME = "national_brands_rows_2026-11-10.csv"
SCRIPT_NAME = "study_national_brands_by_engine.py"
PAGE_START = "2026-08-26"   # only cells whose window is exactly PAGE_START to PAGE_END are published
PAGE_END = "2026-11-10"
COUNTED = "2026-12-07"      # the day the counts were made; a constant so the output never changes between runs
UTM = "utm_source=study&amp;utm_medium=page&amp;utm_content=brands_by_engine_1207"
MAIL_SUBJECT = "Study%3A%20national%20brands%20by%20engine"

# Column order on the page and in the CSV. The key is the engine name in the data file.
ENGINES = (("openai", "OpenAI"), ("anthropic", "Anthropic (Claude)"), ("gemini", "Gemini"), ("perplexity", "Perplexity"))

# The record folder that holds each published cell's all.csv (used for the answers-against-dates check).
RECORD_SLUGS = {
    ("Charlotte NC", "tanning salons"): "charlotte-tanning-salons",
    ("Columbus OH", "tanning salons"): "columbus-tanning-salons",
    ("Pleasanton CA", "home care agencies"): "pleasanton-home-care",
    ("Pleasanton CA", "moving companies"): "pleasanton-moving-companies",
    ("Pleasanton CA", "oil change shops"): "pleasanton-oil-change",
    ("Pleasanton CA", "real estate agents"): "pleasanton-real-estate-agents",
    ("Pleasanton CA", "tire shops"): "pleasanton-tire-shops",
}

# The hand-picked list. A name is on it only when it is written in the data file as the bare brand (no branch or city
# added) and we are sure it is a chain or franchise brand with locations in more than one state. Names we were not sure
# of are not on it: a name with a branch or city added, an online-only seller, an agency, and a name that could mean
# something else. Chain status is our reading, not a field in the data file. Only same-window cells are published, so
# brands that appear only in cells with other windows are not on this list.
BRANDS = frozenset([
    # auto care and tires
    "Big O Tires", "Discount Tire", "Firestone Complete Auto Care", "Jiffy Lube", "Pep Boys",
    "SpeeDee Oil Change & Auto Service", "Valvoline Instant Oil Change", "Walmart Auto Care Center",
    # tanning
    "Palm Beach Tan", "Planet Beach",
    # home care
    "Bayada", "BrightStar Care", "Home Instead", "Interim HealthCare", "Right at Home", "Visiting Angels",
    # movers
    "Allied Van Lines", "College HUNKS Hauling Junk",
    # real estate
    "Coldwell Banker", "Keller Williams",
])

# The four counts re-read by hand: (market, trade, business, {engine: (named, asked)}).
EXPECT = (
    ("Pleasanton CA", "oil change shops", "Jiffy Lube",
     {"openai": (70, 71), "anthropic": (76, 76), "gemini": (30, 38), "perplexity": (0, 72)}),
    ("Pleasanton CA", "tire shops", "Discount Tire",
     {"openai": (71, 71), "anthropic": (76, 76), "gemini": (37, 37), "perplexity": (12, 73)}),
    ("Columbus OH", "tanning salons", "Palm Beach Tan",
     {"openai": (15, 71), "perplexity": (55, 73), "gemini": (33, 42), "anthropic": (0, 76)}),
    ("Charlotte NC", "tanning salons", "Palm Beach Tan",
     {"openai": (20, 71), "perplexity": (48, 73), "gemini": (33, 39), "anthropic": (0, 76)}),
)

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


def is_local(market):
    return not market.startswith("US nationwide")


def collect(data):
    """Every top_businesses entry of a local cell with the page window whose name is on BRANDS: one row per brand and cell."""
    rows, seen = [], set()
    for pr in data["pairs"]:
        if not is_local(pr["market"]):
            continue
        if (pr["window_start"], pr["window_end"]) != (PAGE_START, PAGE_END):
            continue
        for b in pr["top_businesses"]:
            name = b["business"]
            if name not in BRANDS:
                continue
            key = (pr["market"], pr["niche"], name)
            if key in seen:
                raise SystemExit("duplicate row " + repr(key))
            seen.add(key)
            by = {}
            for e, _ in ENGINES:
                v = b["by_engine"][e]
                by[e] = (int(v["named"]), int(v["asked"]))
            rows.append({"market": pr["market"], "trade": pr["niche"], "business": name,
                         "window_start": pr["window_start"], "window_end": pr["window_end"], "by_engine": by})
    unused = sorted(BRANDS - set(r["business"] for r in rows))
    if unused:
        raise SystemExit("brands on the list that match no row: " + ", ".join(unused))
    rows.sort(key=lambda r: (r["trade"].lower(), r["market"].lower(), r["business"].lower()))
    return rows


def record_counts(market, trade):
    """{engine: (answers, distinct dates)} from the cell's record all.csv: rows with status OK in the page window."""
    slug = RECORD_SLUGS[(market, trade)]
    out = dict((e, [0, set()]) for e, _ in ENGINES)
    with open(os.path.join(RECORD, slug, "all.csv"), encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if (r["market"], r["niche"]) != (market, trade):
                raise SystemExit("record file %s holds another cell: %s, %s" % (slug, r["market"], r["niche"]))
            if r["status"] != "OK" or r["engine"] not in out or not (PAGE_START <= r["date"] <= PAGE_END):
                continue
            out[r["engine"]][0] += 1
            out[r["engine"]][1].add(r["date"])
    return dict((e, (a, len(d))) for e, (a, d) in out.items())


def cell_asked(rows):
    """{(market, trade): {engine: asked}} from the data file rows."""
    out = {}
    for r in rows:
        out[(r["market"], r["trade"])] = dict((e, r["by_engine"][e][1]) for e, _ in ENGINES)
    return out


def record_checks(rows):
    """[(slug, ok, text)] for each cell: record answers equal the data file's asked, and fall on distinct dates."""
    res = []
    for cell, asked in sorted(cell_asked(rows).items()):
        rc = record_counts(*cell)
        same = all(rc[e][0] == asked[e] for e, _ in ENGINES)
        distinct = all(rc[e][0] == rc[e][1] for e, _ in ENGINES)
        text = "; ".join("%s %d answers on %d dates (data file %d)" % (e, rc[e][0], rc[e][1], asked[e]) for e, _ in ENGINES)
        res.append((RECORD_SLUGS[cell], same and distinct, text))
    return res


def count_text(named, asked):
    if asked == 0:
        return "no answers"
    return "%d of %d" % (named, asked)


def ct(row, engine):
    return count_text(*row["by_engine"][engine])


def find(rows, market, trade, business):
    for r in rows:
        if (r["market"], r["trade"], r["business"]) == (market, trade, business):
            return r
    raise SystemExit("row not found: %s, %s, %s" % (market, trade, business))


def join_and(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def span(values):
    lo, hi = min(values), max(values)
    return str(lo) if lo == hi else "%d to %d" % (lo, hi)


def table_html(rows):
    out = ['<div class="pv-scroll"><table class="pv-t">',
           "<thead><tr><th>Market</th><th>Trade</th><th>Brand</th><th>Window</th>"
           + "".join("<th>%s</th>" % h(label) for _, label in ENGINES) + "</tr></thead>",
           "<tbody>"]
    for r in rows:
        tds = "".join("<td>%s</td>" % h(c) for c in
                      (r["market"], r["trade"], r["business"], "%s to %s" % (r["window_start"], r["window_end"])))
        tds += "".join('<td class="n">%s</td>' % ct(r, e) for e, _ in ENGINES)
        out.append("<tr>" + tds + "</tr>")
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


def build_page(data, rows):
    window1 = "%s to %s" % (PAGE_START, PAGE_END)
    data_window = "%s to %s" % (data["window_start"], data["window_end"])
    n_brands = len(set(r["business"] for r in rows))
    cells = sorted(set((r["market"], r["trade"]) for r in rows))
    markets = sorted(set(r["market"] for r in rows))
    top_n = data["top_n"]
    method_note = data["method_note"]
    checks = record_checks(rows)
    if not all(ok for _, ok, _ in checks):
        raise SystemExit("record answers differ from the data file or fall on repeated dates; the page text assumes they do not")

    jl = find(rows, "Pleasanton CA", "oil change shops", "Jiffy Lube")
    dt = find(rows, "Pleasanton CA", "tire shops", "Discount Tire")
    pb = find(rows, "Columbus OH", "tanning salons", "Palm Beach Tan")

    ranges = {}
    asked = cell_asked(rows)
    for e, label in ENGINES:
        ranges[e] = span([v[e] for v in asked.values()])

    title = "Which selected multi-state brands did four AI engines name in answers to local questions, %s?" % window1
    desc = ("Counts of the answers in which four AI engines named selected multi-state brands, for fixed local questions "
            "by market and trade, %s." % window1)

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
    a('<div class="pv-crumbs"><a href="/">Namebeam</a> / <a href="/data/">Data and API</a> / <span>Study: selected multi-state brands by engine</span></div>')
    a("<h1>%s</h1>" % h(title))
    a("<p>In %s %s, %s, Anthropic (Claude) named %s in %s answers and OpenAI in %s. Gemini named it in %s and Perplexity in %s. "
      "In %s %s over the same window, %s was named in %s answers by Anthropic (Claude), %s by OpenAI, %s by Gemini and %s by Perplexity. "
      "In %s %s, %s, %s was named in %s answers by Perplexity, %s by Gemini, %s by OpenAI and %s by Anthropic (Claude).</p>"
      % (h(jl["market"]), h(jl["trade"]), window1, h(jl["business"]), ct(jl, "anthropic"), ct(jl, "openai"),
         ct(jl, "gemini"), ct(jl, "perplexity"),
         h(dt["market"]), h(dt["trade"]), h(dt["business"]), ct(dt, "anthropic"), ct(dt, "openai"), ct(dt, "gemini"),
         ct(dt, "perplexity"),
         h(pb["market"]), h(pb["trade"]), window1, h(pb["business"]), ct(pb, "perplexity"), ct(pb, "gemini"),
         ct(pb, "openai"), ct(pb, "anthropic")))
    a("<p>We counted the answers in which each engine named selected brands. The answers respond to fixed local questions. "
      "The table uses the cells in data/%s with the window %s. It has %d rows for %d distinct brand names, in %d cells in %d "
      "markets. A cell is one market and one trade with one fixed question, for example %s in %s. An answer is one saved "
      "answer with status OK from that engine for that cell. Most run dates hold one answer per engine; some hold more, so an "
      "engine's answers can outnumber the dates in the window. Each count reads the number of an engine's answers whose text "
      "names the brand, out of all of that engine's answers in the cell.</p>"
      % (DATA_NAME, window1, len(rows), n_brands, len(cells), len(markets), h(jl["trade"]), h(jl["market"])))
    a("<p>In each of the %d cells in the table, %s, every engine's answers fall on distinct dates: the record files hold as many "
      "dates as answers, and each engine's answers equal its total in the data file.</p>" % (len(cells), window1))
    a("<p>Source: record/%s/all.csv and the %d other record files for these cells, rows with status OK, counted %s by %s.</p>"
      % (checks[0][0], len(checks) - 1, COUNTED, SCRIPT_NAME))
    a("<h2>How the rows were chosen</h2>")
    a("<p>The script lists every business name the data file holds for each local cell, which is every cell whose market is not "
      "US nationwide, with up to %d names per cell, %s. It keeps the cells with the window %s; cells with other windows are not "
      "published here. From those names we kept the chains with locations in more than one state. Brands were picked by hand "
      "from the names in the data file; the list is in the script. We kept the bare brand name only. A name with a branch or "
      "city added is not a row here, and location-specific strings are counted separately in the record. A chain outside a "
      "cell's list of %d names is not in this table. A name we could not confirm as a chain with locations in more than one "
      "state was left out.</p>" % (top_n, data_window, window1, top_n))
    a("<p>Rows run by trade, then market, then brand name, and the order carries no meaning about which brand is named more "
      "often.</p>")
    a("<h2>Brands named, cells with the window %s</h2>" % window1)
    a("<p>Window of every row: %s. Each count is the number of the engine's answers whose text names the brand, out of all of "
      "the engine's answers in the cell.</p>" % window1)
    a(table_html(rows))
    a("<p>Source: data/%s, schema v3, rows with the window %s, counted %s by %s.</p>" % (DATA_NAME, window1, COUNTED, SCRIPT_NAME))
    a("<h2>What the table covers</h2>")
    a("<p>The CSV holds one row for each displayed brand, cell and engine, with the columns market, trade, business, engine, "
      "named, asked, window_start and window_end. The engine column uses the data file's names: openai, anthropic, gemini and "
      "perplexity. The column named holds the engine's answers that name the brand, and the column asked holds all of the "
      "engine's answers in the cell, %s.</p>" % window1)
    a('<p><a href="%s">Table rows (CSV)</a> | <a href="%s">Method script</a> | <a href="#limits">Limits</a></p>' % (CSV_NAME, SCRIPT_NAME))
    a('<p>The data file behind this page is free: <a href="/data/%s">%s</a> and <a href="/data/">the data page</a>. '
      "Its window is %s.</p>" % (DATA_NAME, DATA_NAME, data_window))
    a('<h2 id="limits">What these counts do not show</h2>')
    a("<p>The table covers %s. The data file ends on %s, so answers after that date are not in any count here.</p>"
      % (window1, data["window_end"]))
    a("<h3>Questions and sample</h3>")
    a("<p>Each cell has one fixed question in one wording. We chose the questions and asked them through the engines' APIs on run "
      "days, %s. They are not user traffic and not a sample of all searches. Other wordings, other markets or other days could "
      "give other counts. The wording for each cell is on <a href=\"/record/\">the record pages</a>.</p>" % window1)
    a("<h3>Markets</h3>")
    a("<p>The table covers selected questions in %s. This is a few metros, not the country.</p>" % h(join_and(markets)))
    a("<h3>What named means</h3>")
    a("<p>The data file states its rule this way: \"%s\" The note says answer day; the record rows show the unit is a saved "
      "answer, as defined above. The count is not a recommendation by the engine and is not our view of any business. A shorter "
      "form of a name, or a name with a branch or city added, is a different string and is counted separately.</p>"
      % h(method_note))
    a("<h3>Answers by engine</h3>")
    a("<p>Each engine is divided by its own answers. In the table, %s, the cells hold %s answers for OpenAI, %s for "
      "Anthropic (Claude), %s for Gemini and %s for Perplexity. Counts from different engines have different totals, so each count "
      "is read against its own total.</p>"
      % (window1, ranges["openai"], ranges["anthropic"], ranges["gemini"], ranges["perplexity"]))
    a("<h3>Engines and models</h3>")
    a("<p>The engines and models we asked changed during this window. On 2026-09-28 we moved our Perplexity calls from Sonar chat "
      "completions to its Agent API, with web search forced on. On 2026-11-10 we changed the OpenAI model we ask from "
      "gpt-5-mini-2025-08-07 to gpt-5.6-terra. Both changes fall within the table's window. Gemini has its own dated changes. "
      "The dated list is on <a href=\"/method/\">the method page</a>, and corrections are logged on "
      "<a href=\"/corrections/\">the corrections page</a>.</p>")
    a("<p>Source: the method page, Dated method changes, read %s.</p>" % COUNTED)
    a("<h3>Counts, not causes</h3>")
    a("<p>The record shows counts. It does not show why an engine named a brand or left it out. A count is not an order of brands: "
      "the table does not place one brand above another, and a higher count does not make a business better. Nothing here rates a "
      "brand or a business.</p>")
    a("<h3>The brand list</h3>")
    a("<p>Chain status is our reading, not a field in the data file. A name is on the list only when we were sure it is a chain or "
      "franchise brand with locations in more than one state. The list can miss chains that are in the data file. The list is a "
      "constant in <a href=\"%s\">the script</a>.</p>" % SCRIPT_NAME)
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
    """Print PASS or FAIL for each hand-read line, against the rows and against the table row in the page."""
    bad = 0
    for market, trade, business, want in EXPECT:
        got = None
        for r in rows:
            if (r["market"], r["trade"], r["business"]) == (market, trade, business):
                got = r["by_engine"]
        label = "%s, %s, %s" % (market, trade, business)
        if got is None:
            print("FAIL %s: row missing" % label)
            bad += 1
            continue
        want_text = " ".join("%s %d of %d" % (e, n, a) for e, (n, a) in sorted(want.items()))
        got_text = " ".join("%s %d of %d" % (e, got[e][0], got[e][1]) for e in sorted(got))
        row_html = None
        for line in page.splitlines():
            if line.startswith("<tr><td>%s</td><td>%s</td><td>%s</td>" % (market, trade, business)):
                row_html = line
        in_row = row_html is not None and all(
            ('<td class="n">%d of %d</td>' % want[e]) in row_html for e, _ in ENGINES)
        ok = (got_text == want_text) and in_row
        print("%s %s: %s" % ("PASS" if ok else "FAIL", label,
                             ", ".join("%s %d of %d" % (lab, want[e][0], want[e][1]) for e, lab in ENGINES)))
        bad += 0 if ok else 1
    return bad


def print_record_checks(rows):
    bad = 0
    for slug, ok, text in record_checks(rows):
        print("%s record/%s/all.csv, status OK, %s to %s: %s" % ("PASS" if ok else "FAIL", slug, PAGE_START, PAGE_END, text))
        bad += 0 if ok else 1
    return bad


def main(argv):
    data = load()
    rows = collect(data)
    if "--selftest" in argv:
        bad = print_record_checks(rows)
        if not bad:
            bad = check_expect(rows, build_page(data, rows))
        else:
            bad += len(EXPECT)
        total = len(EXPECT) + len(RECORD_SLUGS)
        print("%d of %d lines PASS" % (total - bad, total))
        return 1 if bad else 0
    page = build_page(data, rows)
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
