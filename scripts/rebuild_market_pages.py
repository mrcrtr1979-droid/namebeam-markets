#!/usr/bin/env python3
"""rebuild_market_pages.py [2026-10-22]: regenerate the figures on market_*.html on the 10-22 counting rule.
Source: data/explorer_data_2026-10-22.json, a copy of namebeam-site data/explorer_data.json as rebuilt in namebeam-site PR #62
(scripts/explorer/rebuild_explorer.py). Rule: a business counts for an engine on every answer day whose saved answer text names it
(full name, same capital letters per word); each engine is divided by its own answer days; window per pair runs from the pair's
first to its last row date. The older generator (carter-brain gen_market_pages.py, run 2026-09-08) counted extracted business lists.
Kept as written: page head, style, heading, disclosure, footer, brand line. Replaced: the numbers blocks (meta, engine coverage,
businesses table, niche list) and the two footer lines that named the old file and generator.
Pages whose market is not in the data file keep their body and get their stamp line relabelled Not refreshed (see STALE below) and are listed. Zero model calls, stdlib only.
2026-11-11 (LB40): the build date is an argument, default today in UTC; the data-source footer line names the file passed in and
its window end, so a later copy of explorer_data.json rebuilds the pages with a current stamp and footer.
2026-12-03 (J1203-76, CORR-1203-001 head 2): As of is the newest evidence date (the newest window end among the page's niches), Page built is the build date,
separate stamps; rows are ordered by total namings summed across engines, then engines naming, then name; the count line says Answers recorded (OK) and
names the Perplexity text limit; pages with no pair in the data file are labelled not refreshed; the method page stamp states its dated text.
2026-12-03 (head 3): each page without a pair is decided on its own (a page rebuilt earlier that drops out is relabelled with its own previous date; Tampa and US are relabelled only
when the data file holds no pair for that market, and a data file holding a pair for a market this generator has no page template for is refused before any write);
rows are summed and counted over the four displayed engine keys only and any other engine key is refused.
2026-12-03 (head 4): NOT_BUSINESS names (a place, a procedure or topic term, a generic phrase, a program or tier label, a product name, a government office, a school named without its institution)
are set apart from each table by exact name, with the reason printed under the table; the data file is not touched and the set-apart names are listed, never hidden. The
proper fix stays upstream (namebeam-site guards, then a data rebuild); this list is a page-level stopgap and never adds back a name the data file cut below its top rows.
Usage (repo root): python3 -I -B scripts/rebuild_market_pages.py [DATA_FILE] [BUILT | --built YYYY-MM-DD]
  DATA_FILE default data/explorer_data_2026-10-22.json; BUILT default today (UTC)."""
import json, re, sys, html, datetime, argparse
_ap = argparse.ArgumentParser()
_ap.add_argument('data', nargs='?', default='data/explorer_data_2026-10-22.json')
_ap.add_argument('built_pos', nargs='?', default=None, metavar='BUILT')
_ap.add_argument('--built', default=None, help='YYYY-MM-DD stamp for "Page built"; default today in UTC')
_a = _ap.parse_args()
DATA = _a.data
BUILT = _a.built or _a.built_pos or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d')
if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', BUILT):
    sys.exit('BUILT must be YYYY-MM-DD, got %r' % BUILT)
PAGES = {'Atlanta GA': 'market_atlanta.html', 'Charlotte NC': 'market_charlotte.html', 'Chicago IL': 'market_chicago.html',
         'Dallas TX': 'market_dallas.html', 'Denver CO': 'market_denver.html', 'Houston TX': 'market_houston.html',
         'Kansas City MO': 'market_kansas-city.html', 'Miami FL': 'market_miami.html', 'Phoenix AZ': 'market_phoenix.html',
         'US nationwide': 'market_us-nationwide.html'}
ENG = [('perplexity', 'Perplexity'), ('openai', 'OpenAI'), ('anthropic', 'Anthropic'), ('gemini', 'Gemini')]
def E(x): return html.escape(x, quote=False)   # text nodes only, so an apostrophe prints as an apostrophe
P13 = '<p style="font-size:13px;color:#666;">'
RULE = ('Counts read "answers naming it / answers recorded (status OK)", per engine. Counting rule: a business counts for an engine when its '
        'full name, written with the same capital letters, appears in that engine\'s saved answer text, so a count means named in the answer '
        'text. The matching is the homepage explorer\'s name matching with an added capital-letter check on each word of the name, run over '
        'each niche\'s own window and counted per answer. A business listed as an example counts, and a count does not mean the engine picked '
        'it. Perplexity answer text has been private since 2026-10-25, so after that date a Perplexity answer is recorded but its text cannot be searched for names; Perplexity counts can only come from answers saved before then, so its recorded count is incomplete as evidence of naming and may undercount. Rows overlap (a chain and its locations are separate rows), so rows are not added together.')
DQ5 = ('Until 2026-10-21 this page counted from the extracted business lists, which under-counted plain-text mentions by different amounts per '
       'engine (DQ-5). Details: <a href="https://markets.namebeam.ai/method/#dq-5">Method, DQ-5</a>.')
OLD_F1 = 'Data source: NameBeam AI Visibility Index corpus (citation_corpus.csv), collection rows read for this run.'
F1_FMT = 'Data source: Namebeam public record, %s (window ends %s), saved answer text per engine and day.'
# a page already rebuilt by this script carries the F1 line for an earlier data file; it is replaced the same way
F1_RX = re.compile(r'Data source: Namebeam public record, data/explorer_data_\d{4}-\d{2}-\d{2}\.json \(window ends \d{4}-\d{2}-\d{2}\), saved answer text per engine and day\.')
NEW_F1 = None   # set after the data file is read (names the file and its window end)
OLD_F2 = re.compile(r'Counts above are computed at generation time from the corpus file read for this run and can be reproduced by running gen_market_pages\.py again against the same file\.')
NEW_F2 = 'Counts above are computed from the data file named above and can be reproduced by running scripts/rebuild_market_pages.py against the same file.'

# a market with no pair in the data file is not rebuilt; its stamp is relabelled so a stale date does not read as current
# STALE: a page whose market has no pair in the data file keeps its body; only its stamp line is relabelled, each page on its own date.
# Matches the legacy stamp (As of D.) and the stamp this script writes (As of D (newest evidence date). Page built B.); a relabelled page matches neither, so a rerun changes nothing.
STALE_RX = re.compile(r'<p>(?:As of (\d{4}-\d{2}-\d{2})\.|As of (\d{4}-\d{2}-\d{2}) \(newest evidence date\)\. Page built (\d{4}-\d{2}-\d{2})\.'
                      r'|Not refreshed\. Last evidence (\d{4}-\d{2}-\d{2})\. This page has not been rebuilt on the 2026-12-02 data window and its figures are not current\.)</p>')
# the third form is the head-2 wording, migrated to the Previous snapshot date wording (the date was a snapshot stamp, not proof of evidence)
STALE_FMT = '<p>Not refreshed. Previous snapshot date %s%s. This page was not rebuilt on the data file ending %s and its figures are not current.</p>'
# markets with a page in the repo that this generator cannot render (no entry in PAGES): a data file holding a pair for one is refused, never half-handled
UNRENDERED = {'market_tampa.html': lambda m: m.lower().startswith('tampa'), 'market_us.html': lambda m: m.strip().lower() == 'us'}
# the method page is not rebuilt here; its stamp is made to state the date of its dated text
METHOD = 'method/index.html'
M_OLD = 'Page built 2026-11-26. Namebeam, a Carter Enterprise property.'
M_NEW = 'Page built 2026-11-26. Dated statements on this page (As of 2026-11-24) were last checked on that date and not re-checked in this build. Namebeam, a Carter Enterprise property.'

# Names the data file lists among a niche's top rows that are not businesses. Exact match (same capital letters), applied to every table on every page; the reason is printed.
# Rule for this list: the name cannot identify one organization or one person (a place, a topic, a generic phrase, a tier or program label, a product, an office).
# Names that are truncated or doubtful but could still identify an organization or a person are KEPT.
NOT_BUSINESS = {
    'Computer-Guided Surgery': 'procedure term', 'D CBCT': 'imaging term', 'Full-Mouth Restoration': 'procedure term', 'Full Mouth Restoration': 'procedure term',
    'College of Dentistry': 'school named without its institution', 'School of Dentistry': 'school named without its institution',
    'Coral Gables': 'place name', 'Coconut Grove': 'place name', 'Preston Hollow': 'place name', 'Lake Highlands': 'place name', 'Sugar Land': 'place name',
    'River Oaks': 'place name', 'Old Fourth Ward': 'place name', 'Intown Atlanta': 'place name', 'Magnificent Mile': 'place name', 'Gold Coast': 'place name',
    'Highlands Ranch': 'place name', "Lee's Summit": 'place name',
    'Self-Employed Health Insurance Deduction': 'tax or insurance topic', 'Pre-Existing Conditions': 'tax or insurance topic',
    'Charlotte Offices': 'generic phrase', 'Cosmetic Dentists': 'generic phrase', 'Dental Center': 'generic phrase', 'Implant Centers': 'generic phrase',
    'Car Accident Lawyer': 'generic phrase', 'Lawyer for Your Case': 'generic phrase', 'Dentist for You': 'generic phrase', 'Orthodontist for You': 'generic phrase',
    'One for You': 'generic phrase', 'Mid-Market Companies': 'generic phrase', 'Full-Service Creative': 'generic phrase',
    'Invisalign Tier': 'program or tier label', 'Invisalign I': 'program or tier label', 'Provider Tier': 'program or tier label', 'VIP Diamond': 'program or tier label',
    'VIP Diamond Plus': 'program or tier label', 'AAO Find': 'program or tier label',
    'Happy Meal': 'product name', 'Florida CFO': 'government office', 'Florida DFS': 'government office',
}

def section(p):
    a = p['asked_by_engine']
    s = '<h3 style="font-size:16px;margin:26px 0 8px;">%s, %s to %s</h3>\n' % (E(p['niche']), p['window_start'], p['window_end'])
    s += P13 + 'Answers recorded (status OK): ' + ', '.join('%s %d' % (l, a[k]) for k, l in ENG if k in a) + '.</p>\n'
    allr = sorted(p['top_businesses'], key=lambda b: (-sum(b['by_engine'][k]['named'] for k, _ in ENG), -sum(1 for k, _ in ENG if b['by_engine'][k]['named']), b['business'].casefold(), b['business']))
    if not allr:
        return s + P13 + E(p['finding']) + '</p>\n'
    tb = [b for b in allr if b['business'] not in NOT_BUSINESS]
    apart = [b for b in allr if b['business'] in NOT_BUSINESS]
    if tb:
        s += '<table><thead><tr><th class="seq">No.</th><th>Business</th>' + ''.join('<th class="num">%s</th>' % l for k, l in ENG) + '</tr></thead><tbody>\n'
        for i, b in enumerate(tb, 1):
            s += '<tr><td class="seq">%d</td><td>%s</td>' % (i, E(b['business']))
            for k, l in ENG:
                c = b['by_engine'][k]
                s += '<td class="num">%d/%d</td>' % (c['named'], c['asked'])
            s += '</tr>\n'
        s += '</tbody></table>\n'
    if apart:
        s += P13 + "Set apart, not businesses (%d of the %d rows the data file lists for this niche): %s. The table shows the other %d, numbered in order. The data file is unchanged, and no name was added from below the data file's top %d." % (
            len(apart), len(allr), '; '.join('%s (%s)' % (E(b['business']), NOT_BUSINESS[b['business']]) for b in apart), len(tb), len(allr)) + '</p>\n'
    shown = ('the data file lists the top %d by highest count on any one engine; the table shows those rows minus the names set apart in the note under it' % len(allr)) if apart else ('the top %d by highest count on any one engine are shown' % len(allr))
    s += P13 + '%d businesses named in this niche and window; %s, ordered by total namings summed across the four engines (used only to order the rows; ties go to the business named by more engines, then by name). This is a count, not a ranking and not an endorsement.' % (p['businesses_named_total'], shown) + '</p>\n'
    if p['guarded_not_ranked']:
        s += P13 + '%d generic phrases (directories, review sites, certifications, topic words) were set apart and are not counted as businesses.' % p['guarded_not_ranked'] + '</p>\n'
    return s

def build(t, city, pairs):
    h = t[:t.index('<div class="meta">')]
    disc = re.search(r'<div class="disclosure">.*?</div>', t, re.S).group(0)
    foot = t[t.index('<div class="footer">'):]
    foot = foot.replace(OLD_F1, NEW_F1); foot = F1_RX.sub(NEW_F1, foot); foot = OLD_F2.sub(NEW_F2, foot)
    ws = min(p['window_start'] for p in pairs); we = max(p['window_end'] for p in pairs)
    meta = ('<div class="meta">\n<p>As of %s (newest evidence date). Page built %s.</p>\n<p>%d niche%s for this market, 4 engines asked per niche.</p>\n'
            '<p>Windows run from each niche\'s earliest to its latest row date, within %s to %s.</p>\n</div>\n') % (
            we, BUILT, len(pairs), '' if len(pairs) == 1 else 's', ws, we)
    body = '<h2>Engine coverage</h2>\n<p>Each niche below was asked of Perplexity, OpenAI, Anthropic and Gemini on its own days; the answers recorded (status OK) per engine are stated with each niche.</p>\n'
    body += '<h2>Businesses named, by engine</h2>\n<p style="font-size:13px;color:#666;">' + RULE + '</p>\n<p style="font-size:13px;color:#666;">' + DQ5 + '</p>\n'
    body += ''.join(section(p) for p in pairs)
    body += '<h2>Markets and query segments covered</h2>\n' + P13 + 'Niches rolled into this market page: ' + ', '.join(E(p['niche']) for p in pairs) + '.</p>\n'
    return h + meta + disc + '\n' + body + foot

d = json.load(open(DATA, encoding='utf-8'))
NEW_F1 = F1_FMT % (DATA.replace('\\', '/'), d['window_end'])
def refuse(msg): sys.exit('REFUSED, no page was written: ' + msg)
EK = {k for k, _ in ENG}
for p in d['pairs']:
    if set(p['asked_by_engine']) - EK: refuse('unexpected engine key in asked_by_engine %s (%s, %s)' % (sorted(set(p['asked_by_engine']) - EK), p['market'], p['niche']))
    for b in p['top_businesses']:
        if set(b['by_engine']) != EK: refuse('engine keys %s differ from the four displayed %s (%s, %s, %s)' % (sorted(b['by_engine']), sorted(EK), p['market'], p['niche'], b['business']))
for f, test in UNRENDERED.items():
    bad = sorted({p['market'] for p in d['pairs'] if test(p['market'])})
    if bad: refuse('the data file holds pairs for %s, a market this generator has no page template for (%s); add a template and a PAGES entry first' % (bad, f))
import glob, os
changed, left, relabelled = [], [], []
def relabel(f):
    if not os.path.exists(f): return
    t = open(f, encoding='utf-8', newline='').read()
    if STALE_RX.search(t):
        open(f, 'w', encoding='utf-8', newline='').write(STALE_RX.sub(lambda m: STALE_FMT % (m.group(1) or m.group(2) or m.group(4), ' (page built %s)' % m.group(3) if m.group(3) else '', d['window_end']), t, count=1)); relabelled.append(f)
for mk, f in PAGES.items():
    pairs = sorted([p for p in d['pairs'] if p['market'] == mk], key=lambda p: p['niche'])
    if not pairs: left.append(f); relabel(f); continue
    t = open(f, encoding='utf-8').read()
    open(f, 'w', encoding='utf-8', newline='').write(build(t, mk, pairs)); changed.append(f)
for f in UNRENDERED: left.append(f); relabel(f)
if os.path.exists(METHOD):
    mt = open(METHOD, encoding='utf-8', newline='').read()
    if M_OLD in mt: open(METHOD, 'w', encoding='utf-8', newline='').write(mt.replace(M_OLD, M_NEW))
print('rebuilt', len(changed), sorted(changed)); print('no pair in the data file', sorted(left)); print('stamp relabelled Not refreshed this run', sorted(relabelled))
