#!/usr/bin/env python3
"""Build the dated citation release page and its versioned download.
Reads only files already public on main under studies/. Deterministic zip."""
import hashlib, os, re, subprocess, sys, zipfile, html
# The publication date is the merge date: it is passed in with --date and never typed ahead.
DATE = VER = OUT = None
def configure(d):
    global DATE, VER, OUT
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or ""):
        raise SystemExit("usage: build_citation_release.py [root] --date YYYY-MM-DD (the actual publication date)")
    DATE = d; VER = "v" + d.replace("-", "."); OUT = "release/" + d
S1 = "studies/three-engines-agreement-2026-10-24-to-11-09/"
S2 = "studies/perplexity-source-lists-and-names-2026-09-28-to-11-08/"
FILES = [
 (S1+"finding.md", "Finding and correction note, three-engines study, dated 2026-11-11"),
 (S1+"method.md", "Method note, three-engines study"),
 (S1+"pairs.csv", "Engine-pair agreement rows, 2026-10-24 to 2026-11-09"),
 (S1+"slice.csv", "Per-answer rows used for the study, 2026-10-24 to 2026-11-09"),
 (S2+"mvc_counts_2026-11-24.csv", "Study counts, archive window 2026-09-28 to 2026-11-23"),
 (S2+"mvc_counts.py", "Script that produced the counts file"),
]
def sha(b): return hashlib.sha256(b).hexdigest()
def build(root="."):
    rows=[]; zpath=os.path.join(root,OUT,f"namebeam-dated-studies-{VER}.zip")
    os.makedirs(os.path.dirname(zpath),exist_ok=True)
    with zipfile.ZipFile(zpath,"w",zipfile.ZIP_DEFLATED) as z:
        for rel,desc in FILES:
            b=open(os.path.join(root,rel),"rb").read()
            zi=zipfile.ZipInfo(os.path.basename(rel),tuple(int(x) for x in DATE.split("-"))+(0,0,0)); zi.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(zi,b); rows.append((os.path.basename(rel),len(b),sha(b),desc,rel))
    zb=open(zpath,"rb").read(); zsha=sha(zb)
    with open(os.path.join(root,OUT,"SHA256SUMS.txt"),"w") as f:
        f.write(f"{zsha}  namebeam-dated-studies-{VER}.zip\n")
        for n,sz,h,_,_r in rows: f.write(f"{h}  {n}\n")
    return rows,zsha,len(zb)
def page(rows,zsha,zsz):
    e=html.escape
    tr="".join(f'<tr><td><a href="/{e(r)}">{e(n)}</a></td><td>{sz:,}</td><td><code>{h}</code></td><td>{e(d)}</td></tr>' for n,sz,h,d,r in rows)
    prov=subprocess.run(["git","log","-1","--format=%h","--",S1,S2],capture_output=True,text=True,check=True).stdout.strip()
    if not prov: raise SystemExit("cannot read the repository commit for the two study directories")
    cite=("Namebeam, a Carter Enterprise property. Namebeam dated studies, release "+VER+". "
          "Published "+DATE+". https://markets.namebeam.ai/release/"+DATE+"/")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Namebeam dated studies, release {VER}, {DATE} | Namebeam</title>
<meta name="description" content="A versioned, checksummed download of two Namebeam studies on AI engine answers, with a copy-ready citation. Published {DATE}.">
<link rel="stylesheet" href="/site.css">
<script src="/posthog.js" defer></script>
</head>
<body>
<main>
<div class="wrap" style="max-width:820px;margin:0 auto;padding:24px">
<p><a href="/studies/">Studies</a></p>
<h1>Namebeam dated studies, release {VER}, published {DATE}</h1>
<p>This release packs the files behind two Namebeam studies into one download, so a reader can cite one version and check it byte for byte. It adds no new analysis. The six files come from the two study directories under /studies/.</p>
<p>Source: repository paths {S1} and {S2} in the namebeam-markets repository, main branch, last changed at commit {prov}, read {DATE}.</p>

<h2>Download, checked {DATE}</h2>
<p><a href="namebeam-dated-studies-{VER}.zip">namebeam-dated-studies-{VER}.zip</a> ({zsz:,} bytes). SHA-256: <code>{zsha}</code>. All checksums: <a href="SHA256SUMS.txt">SHA256SUMS.txt</a>.</p>
<p>Source: SHA-256 computed on {DATE} by tools/build_citation_release.py in this repository.</p>
<p>To check it on your machine on or after {DATE}, run <code>sha256sum namebeam-dated-studies-{VER}.zip</code> and compare with the line above.</p>

<h2>Files in this release, as of {DATE}</h2>
<table>
<thead><tr><th>File</th><th>Bytes</th><th>SHA-256</th><th>What it is</th></tr></thead>
<tbody>{tr}</tbody>
</table>
<p>Source: byte counts and SHA-256 read from the files on {DATE}.</p>

<h2>Cite this release</h2>
<p>Copy the line below.</p>
<pre style="white-space:pre-wrap">{e(cite)}</pre>
<p>The two studies keep their own dated pages and corrections: <a href="/studies/three-engines-agreement-2026-10-24-to-11-09/?utm_source=release&amp;utm_medium=page&amp;utm_campaign=citation_release_1201">three engines agreement, 2026-10-24 to 2026-11-09</a> and <a href="/studies/perplexity-source-lists-and-names-2026-09-28-to-11-08/?utm_source=release&amp;utm_medium=page&amp;utm_campaign=citation_release_1201">Perplexity source lists, 2026-09-28 to 2026-11-08</a>. A dated read of AI crawler requests on the Namebeam account, taken 2026-12-01, is at <a href="https://namebeam.ai/ai-crawler-report/2026-12-01/?utm_source=release&amp;utm_medium=page&amp;utm_campaign=crawler_report_1201">the crawler report</a>. The method for the daily record is at <a href="/method/?utm_source=release&amp;utm_medium=page&amp;utm_campaign=citation_release_1201">the method page</a>, and Edition 1 has its own DOI on Zenodo.</p>
<p>If a number in this release is later corrected, the correction is dated on the study page and a new release version is published. This version stays as it is.</p>
<p>The Namebeam public record is free and the same for everyone. It never takes money, and no payment changes it. The Namebeam Monitor waitlist is for a separate paid tool planned for private tracking: <a href="https://namebeam.ai/monitor/?utm_source=release&amp;utm_medium=page&amp;utm_campaign=monitor_from_release_1201">namebeam.ai/monitor/</a>.</p>
<p>Source: the Monitor waitlist page at namebeam.ai/monitor/, read live 2026-12-02 3:20AM CT by V2 L4 (status/returns/V2_L4/LIVE_READ_1201.md in the Carter Brain repository).</p>
<p style="margin-top:30px">Reuse terms follow the linked studies. Credit: Namebeam (namebeam.ai).</p>
</div>
</main>
</body>
</html>
"""
if __name__=="__main__":
    args=[a for a in sys.argv[1:]]
    d=None
    if "--date" in args:
        i=args.index("--date"); d=args[i+1] if i+1<len(args) else None; del args[i:i+2]
    configure(d)
    root=args[0] if args else "."
    os.chdir(root); root="."
    rows,zsha,zsz=build(root)
    open(os.path.join(root,OUT,"index.html"),"w").write(page(rows,zsha,zsz))
    print(zsha,zsz,len(rows))
