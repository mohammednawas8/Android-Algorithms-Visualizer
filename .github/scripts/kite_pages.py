"""Adds one Kite report to the GitHub Pages site and rebuilds the list of runs.

    python3 kite_pages.py <kite-report dir> <site dir> <run id> <suite> <commit sha> <run url>

The site keeps the newest KEEP runs under runs/<run id>/. Every page gets a top bar:
All runs › Run › Test, with previous / next buttons between the tests of a run.
"""
import datetime
import html
import json
import re
import shutil
import sys
from pathlib import Path

KEEP = 20
ACCENT = "#5b6cc9"

CSS = f"""
.kn{{position:sticky;top:0;z-index:10;display:flex;align-items:center;gap:14px;flex-wrap:wrap;
  margin:-24px -24px 20px;padding:12px 24px;background:#fff;border-bottom:1px solid #e6e8ef;
  font:14px/1.4 -apple-system,Segoe UI,Roboto,sans-serif;box-shadow:0 1px 3px rgba(20,30,60,.05)}}
.kn .brand{{font-weight:700;color:{ACCENT};text-decoration:none;letter-spacing:.2px}}
.kn .crumbs{{display:flex;gap:8px;align-items:center;color:#8a8fa3;min-width:0}}
.kn .crumbs a{{color:#3b4260;text-decoration:none}} .kn .crumbs a:hover{{text-decoration:underline}}
.kn .crumbs .here{{color:#1d1d1f;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:40vw}}
.kn .pager{{margin-left:auto;display:flex;gap:8px}}
.kn .pager a,.kn .pager span{{padding:6px 12px;border:1px solid #d9dcea;border-radius:8px;text-decoration:none;color:#3b4260;font-weight:600}}
.kn .pager a:hover{{border-color:{ACCENT};color:{ACCENT}}} .kn .pager span{{opacity:.35}}
"""


def nav(crumbs, prev=None, nxt=None):
    """crumbs: list of (label, href or None for the current page)."""
    parts = []
    for label, href in crumbs:
        text = html.escape(label)
        parts.append(f"<a href='{href}'>{text}</a>" if href else f"<span class=here>{text}</span>")
    pager = ""
    if prev is not None or nxt is not None:
        p = f"<a href='{prev}' title='Previous test (←)'>← Prev</a>" if prev else "<span>← Prev</span>"
        n = f"<a href='{nxt}' title='Next test (→)'>Next →</a>" if nxt else "<span>Next →</span>"
        pager = f"<div class=pager>{p}{n}</div>"
    keys = ""
    if prev or nxt:
        keys = ("<script>addEventListener('keydown',e=>{if(e.target.closest('input,textarea'))return;"
                + (f"if(e.key==='ArrowLeft')location.href='{prev}';" if prev else "")
                + (f"if(e.key==='ArrowRight')location.href='{nxt}';" if nxt else "")
                + "})</script>")
    return (f"<nav class=kn><a class=brand href='{crumbs[0][1]}'>Kite</a>"
            f"<div class=crumbs>{' <span>›</span> '.join(parts)}</div>{pager}</nav>{keys}")


def inject(page: Path, bar: str):
    text = page.read_text(encoding="utf-8")
    text = re.sub(r"<nav class=kn>.*?</nav>(<script>addEventListener.*?</script>)?", "", text, flags=re.S)
    if "/*kite-nav*/" not in text:
        text = text.replace("</style>", f"/*kite-nav*/{CSS}</style>", 1)
    text = re.sub(r"<body([^>]*)>", lambda m: f"<body{m.group(1)}>{bar}", text, count=1)
    page.write_text(text, encoding="utf-8")


def title_of(page: Path) -> str:
    m = re.search(r"<title>([^<]*)", page.read_text(encoding="utf-8"))
    return html.unescape(m.group(1)) if m else page.parent.name


def add_run(report: Path, site: Path, run_id: str, suite: str, sha: str, url: str):
    dest = site / "runs" / run_id
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(report, dest)
    summary = json.loads((dest / "summary.json").read_text())
    (dest / "meta.json").write_text(json.dumps({
        "run": run_id, "suite": suite, "sha": sha, "url": url,
        "finished": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        **{k: summary[k] for k in ("total", "passed", "failed", "infraErrors")},
    }))
    run_label = f"Run {run_id.split('-')[0]} · {suite}"
    index = dest / "index.html"
    # Test pages in the order the run index lists them.
    tests = list(dict.fromkeys(re.findall(r"href='([^']+)/report\.html'", index.read_text(encoding="utf-8"))))
    inject(index, nav([("All runs", "../../index.html"), (run_label, None)]))
    for i, d in enumerate(tests):
        page = dest / d / "report.html"
        if not page.exists():
            continue
        prev = f"../{tests[i - 1]}/report.html" if i > 0 else None
        nxt = f"../{tests[i + 1]}/report.html" if i + 1 < len(tests) else None
        inject(page, nav([("All runs", "../../../index.html"), (run_label, "../index.html"),
                          (f"{title_of(page)} ({i + 1}/{len(tests)})", None)], prev, nxt))


def prune(site: Path):
    runs = sorted((site / "runs").glob("*/meta.json"), key=lambda m: json.loads(m.read_text())["finished"], reverse=True)
    for old in runs[KEEP:]:
        shutil.rmtree(old.parent)


def home(site: Path, repo: str):
    metas = sorted((json.loads(m.read_text()) for m in (site / "runs").glob("*/meta.json")),
                   key=lambda m: m["finished"], reverse=True)
    rows = []
    for m in metas:
        ok = m["passed"] == m["total"] and m["total"] > 0
        status = "pass" if ok else ("infra" if m["failed"] == 0 and m["infraErrors"] else "fail")
        label = {"pass": "Passed", "fail": "Failed", "infra": "Infra error"}[status]
        pct = 100 * m["passed"] // m["total"] if m["total"] else 0
        when = m["finished"].replace("T", " ").replace("+00:00", " UTC")
        rows.append(f"""
<a class="run {status}" href="runs/{html.escape(m['run'])}/index.html">
  <span class="dot"></span>
  <span class="main"><b>Run {html.escape(m['run'].split('-')[0])}</b><span class="suite">{html.escape(m['suite'])}</span>
    <span class="sub">{when} · commit {html.escape(m['sha'][:7])}</span></span>
  <span class="score"><span class="bar"><i style="width:{pct}%"></i></span>{m['passed']} / {m['total']} passed</span>
  <span class="badge">{label}</span>
</a>""")
    latest = metas[0] if metas else None
    hero = ""
    if latest:
        hero = (f"<p class=lead>Latest: <b>{latest['passed']} of {latest['total']}</b> tests passed on the "
                f"<b>{html.escape(latest['suite'])}</b> suite · <a href='{html.escape(latest['url'])}'>GitHub run</a></p>")
    body = "".join(rows) or "<p class=empty>No runs yet.</p>"
    (site / "index.html").write_text(f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Kite test runs · {html.escape(repo)}</title><style>
*{{box-sizing:border-box}} body{{margin:0;background:#f6f7fb;color:#1d1d1f;font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif}}
header{{background:#fff;border-bottom:1px solid #e6e8ef}} .wrap{{max-width:960px;margin:0 auto;padding:28px 24px}}
h1{{margin:0;font-size:24px}} h1 span{{color:{ACCENT}}} .repo{{color:#8a8fa3;margin-top:2px}} .lead{{margin:14px 0 0}}
a{{color:{ACCENT}}} .list{{display:flex;flex-direction:column;gap:10px}}
.run{{display:grid;grid-template-columns:auto 1fr auto auto;gap:18px;align-items:center;padding:16px 20px;background:#fff;
  border:1px solid #e6e8ef;border-radius:12px;text-decoration:none;color:inherit;transition:.15s}}
.run:hover{{border-color:{ACCENT};box-shadow:0 4px 14px rgba(40,60,140,.08);transform:translateY(-1px)}}
.dot{{width:10px;height:10px;border-radius:50%}} .main{{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:baseline}}
.suite{{font-size:12px;font-weight:600;padding:1px 8px;border-radius:10px;background:#eef0fa;color:{ACCENT}}}
.sub{{flex-basis:100%;color:#8a8fa3;font-size:13px}} .score{{display:flex;gap:10px;align-items:center;font-size:13px;color:#555;white-space:nowrap}}
.bar{{width:110px;height:6px;border-radius:3px;background:#eceef4;overflow:hidden}} .bar i{{display:block;height:100%;background:#1a7f37}}
.badge{{font-size:12px;font-weight:700;padding:3px 10px;border-radius:12px;white-space:nowrap}}
.pass .dot{{background:#1a7f37}} .pass .badge{{background:#e3f6e8;color:#1a7f37}}
.fail .dot{{background:#b42318}} .fail .badge{{background:#fde8e8;color:#b42318}}
.infra .dot{{background:#d98a00}} .infra .badge{{background:#fff4e0;color:#9a5b00}}
.empty{{color:#8a8fa3}} footer{{color:#8a8fa3;font-size:13px}}
@media (max-width:640px){{.run{{grid-template-columns:auto 1fr}} .score,.badge{{grid-column:2}}}}
</style></head><body>
<header><div class=wrap><h1><span>Kite</span> test runs</h1><div class=repo>{html.escape(repo)}</div>{hero}</div></header>
<main class=wrap><div class=list>{body}</div></main>
<footer class=wrap>Newest {KEEP} runs are kept. Each run links to its tests; each test has screenshots, video and logs.</footer>
</body></html>""", encoding="utf-8")


if __name__ == "__main__":
    report, site, run_id, suite, sha, url = sys.argv[1:7]
    site = Path(site)
    add_run(Path(report), site, run_id, suite, sha, url)
    prune(site)
    home(site, url.split("/actions/")[0].split("github.com/")[-1])
    (site / ".nojekyll").touch()
