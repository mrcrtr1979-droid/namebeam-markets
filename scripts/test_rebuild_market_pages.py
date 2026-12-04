#!/usr/bin/env python3
"""test_rebuild_market_pages.py: tests for scripts/rebuild_market_pages.py (J1203-76 head 4). Run from the repo root: py -3 -I -B scripts/test_rebuild_market_pages.py
Works on a temp copy; the repo is not touched. Stdlib only, zero network."""
import json, os, shutil, subprocess, sys, tempfile, glob, hashlib, copy
ROOT = os.getcwd()
DATA = 'data/explorer_data_2026-12-02.json'
fails = []
def check(name, cond, extra=''):
    print(('PASS ' if cond else 'FAIL ') + name + (' ' + extra if (extra and not cond) else ''))
    if not cond: fails.append(name)
def setup():
    t = tempfile.mkdtemp(prefix='rmp_')
    for f in glob.glob(os.path.join(ROOT, 'market_*.html')): shutil.copy(f, t)
    os.makedirs(os.path.join(t, 'method')); shutil.copy(os.path.join(ROOT, 'method', 'index.html'), os.path.join(t, 'method'))
    os.makedirs(os.path.join(t, 'scripts')); shutil.copy(os.path.join(ROOT, 'scripts', 'rebuild_market_pages.py'), os.path.join(t, 'scripts'))
    os.makedirs(os.path.join(t, 'data')); shutil.copy(os.path.join(ROOT, DATA), os.path.join(t, 'data'))
    return t
def run(t, data, built):
    r = subprocess.run([sys.executable, '-I', '-B', 'scripts/rebuild_market_pages.py', data, '--built', built], cwd=t, capture_output=True, text=True, encoding='utf-8')
    return r.returncode, r.stdout + r.stderr
def rd(t, f): return open(os.path.join(t, f), encoding='utf-8', newline='').read()
def wr(t, f, s): open(os.path.join(t, f), 'w', encoding='utf-8', newline='').write(s)
def snap(t): return {f: hashlib.sha256(open(f, 'rb').read()).hexdigest() for f in glob.glob(os.path.join(t, 'market_*.html')) + [os.path.join(t, 'method', 'index.html')]}
def variant(t, name, fn):
    d = json.load(open(os.path.join(t, DATA), encoding='utf-8')); fn(d)
    wr(t, 'data/' + name, json.dumps(d)); return 'data/' + name

# 1 baseline: stamps, Tampa and US labelled, second run identical
t = setup(); rc, out = run(t, DATA, '2026-12-03')
check('baseline exit 0', rc == 0, out)
a = rd(t, 'market_atlanta.html')
check('baseline As of is newest evidence, Page built separate', 'As of 2026-12-02 (newest evidence date). Page built 2026-12-03.' in a)
for f in ('market_tampa.html', 'market_us.html'):
    check('baseline ' + f + ' previous snapshot wording', 'Not refreshed. Previous snapshot date 2026-09-08.' in rd(t, f) and 'Last evidence' not in rd(t, f))
s1 = snap(t); rc, out = run(t, DATA, '2026-12-03'); check('rerun is byte identical', snap(t) == s1)

# 2 a market drops out after a successful rebuild (Atlanta), later snapshot ending 2026-12-04
def drop(d):
    d['pairs'] = [p for p in d['pairs'] if p['market'] != 'Atlanta GA']; d['window_end'] = '2026-12-04'
v = variant(t, 'drop.json', drop); rc, out = run(t, v, '2026-12-04')
a = rd(t, 'market_atlanta.html')
check('dropout exit 0', rc == 0, out)
check('dropped market relabelled with its own previous date and the new data end', 'Not refreshed. Previous snapshot date 2026-12-02 (page built 2026-12-03). This page was not rebuilt on the data file ending 2026-12-04' in a, a[a.find('<div class="meta">'):][:300])
check('dropped market no longer says As of newest evidence', 'newest evidence date' not in a)
check('dropout listed in relabelled', "market_atlanta.html" in out.split('relabelled Not refreshed this run')[1])
check('Tampa not re-relabelled by the dropout run', 'Previous snapshot date 2026-09-08. This page was not rebuilt on the data file ending 2026-12-02' in rd(t, 'market_tampa.html'))
s2 = snap(t); run(t, v, '2026-12-04'); check('dropout rerun is byte identical', snap(t) == s2)
run(t, DATA, '2026-12-05'); check('market returning is rebuilt with a fresh stamp', 'As of 2026-12-02 (newest evidence date). Page built 2026-12-05.' in rd(t, 'market_atlanta.html'))

# 3 legacy Tampa stamp against the later snapshot takes that snapshot's date, not a fixed one; head-2 wording migrates
t3 = setup(); tp = rd(t3, 'market_tampa.html')
wr(t3, 'market_tampa.html', tp.replace(tp[tp.index('<p>Not refreshed.'):tp.index('</p>', tp.index('<p>Not refreshed.')) + 4], '<p>As of 2026-09-08.</p>'))
wr(t3, 'market_us.html', rd(t3, 'market_us.html').replace(rd(t3, 'market_us.html')[rd(t3, 'market_us.html').index('<p>Not refreshed.'):rd(t3, 'market_us.html').index('</p>', rd(t3, 'market_us.html').index('<p>Not refreshed.')) + 4], '<p>Not refreshed. Last evidence 2026-09-08. This page has not been rebuilt on the 2026-12-02 data window and its figures are not current.</p>'))
v = variant(t3, 'later.json', lambda d: d.__setitem__('window_end', '2026-12-04')); rc, out = run(t3, v, '2026-12-04')
check('legacy Tampa stamp takes the later data end', 'Previous snapshot date 2026-09-08. This page was not rebuilt on the data file ending 2026-12-04' in rd(t3, 'market_tampa.html'))
check('head-2 US wording migrates', 'Previous snapshot date 2026-09-08' in rd(t3, 'market_us.html') and 'Last evidence' not in rd(t3, 'market_us.html'))

# 4 and 5 a data file holding only Tampa, or only US, is refused and nothing is written
for mk in ('Tampa FL', 'US'):
    t4 = setup(); before = snap(t4)
    def only(d, mk=mk):
        p = copy.deepcopy(d['pairs'][0]); p['market'] = mk; d['pairs'] = [p]
    v = variant(t4, 'only.json', only); rc, out = run(t4, v, '2026-12-04')
    check('only %s: refused (exit nonzero, REFUSED)' % mk, rc != 0 and 'REFUSED' in out, out)
    check('only %s: no page changed' % mk, snap(t4) == before)
# a Tampa pair next to the supported markets is refused as well (no half handling)
t4 = setup(); before = snap(t4)
v = variant(t4, 'mixed.json', lambda d: d['pairs'].append(dict(copy.deepcopy(d['pairs'][0]), market='Tampa FL')))
rc, out = run(t4, v, '2026-12-04'); check('Tampa pair plus supported markets: refused, nothing written', rc != 0 and snap(t4) == before)

# 6 an engine key beyond the four displayed is refused (it would otherwise change the order the table cannot show)
t6 = setup(); before = snap(t6)
def extra(d):
    for p in d['pairs']:
        if p['top_businesses']:
            p['top_businesses'][0]['by_engine']['extra'] = {'named': 50, 'asked': 50}; return
v = variant(t6, 'extra.json', extra); rc, out = run(t6, v, '2026-12-04')
check('extra engine key refused, nothing written', rc != 0 and 'REFUSED' in out and snap(t6) == before, out)
# 7 head 4: names that are not businesses are set apart by exact name, with the reason, and the data file is untouched
import re
t7 = setup(); rc, out = run(t7, DATA, '2026-12-03')
check('head4 baseline exit 0', rc == 0, out)
d7 = json.load(open(os.path.join(t7, DATA), encoding='utf-8'))
src = open(os.path.join(ROOT, 'scripts', 'rebuild_market_pages.py'), encoding='utf-8').read()
ns = {}
exec(compile(src[src.index('NOT_BUSINESS = {'):src.index('\ndef section(p):')], 'nb', 'exec'), ns)
NB = ns['NOT_BUSINESS']
check('NOT_BUSINESS holds the four names the Counter named', all(n in NB for n in ('Computer-Guided Surgery', 'D CBCT', 'College of Dentistry', 'Coral Gables')))
check('NOT_BUSINESS has no empty reason', all(isinstance(v, str) and v for v in NB.values()))
PGS = {'Atlanta GA': 'market_atlanta.html', 'Charlotte NC': 'market_charlotte.html', 'Chicago IL': 'market_chicago.html', 'Dallas TX': 'market_dallas.html', 'Denver CO': 'market_denver.html', 'Houston TX': 'market_houston.html', 'Kansas City MO': 'market_kansas-city.html', 'Miami FL': 'market_miami.html', 'Phoenix AZ': 'market_phoenix.html', 'US nationwide': 'market_us-nationwide.html'}
tablerows = 0; apart_total = 0; bad = []
import html as _h
for mk, f in PGS.items():
    pg = rd(t7, f)
    for p in d7['pairs']:
        if p['market'] != mk: continue
        names = [b['business'] for b in p['top_businesses']]
        gone = [n for n in names if n in NB]
        sec = pg[pg.index(_h.escape(p['niche'], quote=False) + ', ' + p['window_start']):]
        nxt = sec.find('<h3', 10); sec = sec[:nxt] if nxt > 0 else sec
        shown = [_h.unescape(x) for x in re.findall(r'<tr><td class="seq">\d+</td><td>(.*?)</td>', sec)]
        tablerows += len(shown); apart_total += len(gone)
        if any(n in shown for n in gone): bad.append((mk, p['niche'], 'excluded name shown'))
        if len(shown) != len(names) - len(gone): bad.append((mk, p['niche'], 'row count'))
        if gone and ('Set apart, not businesses (%d of the %d rows' % (len(gone), len(names))) not in sec: bad.append((mk, p['niche'], 'note missing'))
        if not gone and 'Set apart' in sec: bad.append((mk, p['niche'], 'note without names'))
        if [int(x) for x in re.findall(r'<td class="seq">(\d+)</td>', sec)] != list(range(1, len(shown) + 1)): bad.append((mk, p['niche'], 'numbering'))
        for n in gone:
            if (_h.escape(n, quote=False) + ' (' + NB[n] + ')') not in sec: bad.append((mk, p['niche'], 'name or reason missing ' + n))
check('every section: excluded names not in table, note and reasons present, rows renumbered 1..k, no note on a clean section', not bad, str(bad[:5]))
check('head 4 sets apart at least the four named names in the real data', apart_total >= 4, str(apart_total))
check('data file bytes unchanged by the build', hashlib.sha256(open(os.path.join(t7, DATA), 'rb').read()).hexdigest() == hashlib.sha256(open(os.path.join(ROOT, DATA), 'rb').read()).hexdigest())
s7 = snap(t7); run(t7, DATA, '2026-12-03'); check('head 4 rerun is byte identical', snap(t7) == s7)

# 8 a name that is not in the list is shown (the list is exact, case-sensitive, not a substring match)
def addnames(d):
    for p in d['pairs']:
        if p['market'] == 'Atlanta GA' and p['niche'] == 'dentists':
            b = copy.deepcopy(p['top_businesses'][0]); b['business'] = 'Computer-Guided Surgery Associates'; p['top_businesses'].append(b)
            b2 = copy.deepcopy(p['top_businesses'][0]); b2['business'] = 'd cbct'; p['top_businesses'].append(b2)
t8 = setup(); v = variant(t8, 'add.json', addnames); rc, out = run(t8, v, '2026-12-03'); a8 = rd(t8, 'market_atlanta.html')
check('exact match only: a longer name and a lower-case name stay in the table', rc == 0 and '<td>Computer-Guided Surgery Associates</td>' in a8 and '<td>d cbct</td>' in a8, out)
check('exact match: the listed name is still set apart in the same section', 'D CBCT (imaging term)' in a8)

# 9 a section whose every row is set apart prints the note and no empty table
def allgone(d):
    for p in d['pairs']:
        if p['market'] == 'Atlanta GA' and p['niche'] == 'dentists':
            p['top_businesses'] = [b for b in p['top_businesses'] if b['business'] in ('D CBCT', 'Computer-Guided Surgery')]
t9 = setup(); v = variant(t9, 'allgone.json', allgone); rc, out = run(t9, v, '2026-12-03'); a9 = rd(t9, 'market_atlanta.html')
sec9 = a9[a9.index('dentists, 2026-10-08'):]; sec9 = sec9[:sec9.index('<h3', 10)]
check('all rows set apart: exit 0, note says 2 of the 2, no table in that section', rc == 0 and 'Set apart, not businesses (2 of the 2 rows' in sec9 and '<table>' not in sec9, out)

print('FAILED %d' % len(fails) if fails else 'ALL PASSED')
sys.exit(1 if fails else 0)
