"""Stage 6: the one-page brief, as an A4 PDF.

The page is plain HTML printed by headless Chrome (preinstalled on GitHub's
runners). If the content does not fit on exactly one page, the brief fails
loudly instead of spilling onto a second page.
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pipeline.paths import ROOT, watchlist
from pipeline.present import bad_days, h, plural, pct, period, problem_numbers, topic_period

FONT = (ROOT / "site" / "fonts" / "inter.woff2").as_uri()

def css(accent: str) -> str:
    return f"""
@font-face {{ font-family: Inter; src: url('{FONT}') format('woff2'); font-weight: 100 900; }}
@page {{ size: A4; margin: 20mm; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ font-family: Inter, sans-serif; color: #44475B; font-size: 14px; line-height: 1.5;
  font-variant-numeric: tabular-nums; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.page {{ height: 256mm; display: flex; flex-direction: column; justify-content: space-between; gap: 24px; }}
.top {{ display: flex; justify-content: space-between; align-items: center; font-size: 12px; color: #7C7E8C; }}
.brand {{ display: flex; align-items: center; gap: 8px; font-weight: 500; color: #262A3F; }}
.mark {{ width: 16px; height: 16px; border-radius: 4px; background: {accent}; }}
h1 {{ font-size: 28px; line-height: 1.25; font-weight: 600; color: #262A3F; letter-spacing: -0.01em; }}
.sub {{ font-size: 14px; color: #7C7E8C; margin-top: 4px; }}
.stats {{ display: flex; gap: 32px; margin-top: 16px; }}
.stat b {{ display: block; font-size: 20px; font-weight: 600; color: #262A3F; }}
.stat span {{ font-size: 12px; color: #7C7E8C; }}
.lead {{ font-size: 16px; color: #262A3F; max-width: 150mm; }}
h2 {{ font-size: 16px; font-weight: 600; color: #262A3F; padding-bottom: 8px; border-bottom: 1px solid #E9E9EB; margin-bottom: 8px; }}
.item + .item {{ margin-top: 12px; }}
.row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 16px; }}
.name {{ font-weight: 600; color: #262A3F; }}
.nums {{ font-size: 12px; color: #7C7E8C; text-align: right; }}
.nums.left {{ text-align: left; }}
body.compact {{ font-size: 12px; line-height: 1.4; }}
body.compact .nums, body.compact .sub {{ font-size: 11px; }}
body.compact .lead {{ font-size: 14px; }}
body.compact .page {{ gap: 8px; }}
body.compact .item + .item {{ margin-top: 4px; }}
body.compact h2 {{ font-size: 14px; padding-bottom: 4px; margin-bottom: 4px; }}
body.compact .foot {{ font-size: 10px; }}
body.compact h1 {{ font-size: 20px; }}
body.compact .stats {{ margin-top: 8px; }}
.quote {{ border-left: 2px solid #E9E9EB; padding-left: 12px; margin-top: 4px; color: #7C7E8C; }}
.idea {{ margin-top: 4px; }}
.idea::before {{ content: ''; display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: {accent}; margin-right: 8px; vertical-align: 2px; }}
.foot {{ font-size: 12px; color: #7C7E8C; border-top: 1px solid #E9E9EB; padding-top: 8px; }}
"""


def accent_for(report: dict) -> str:
    return next((a["accent"] for a in watchlist()["apps"] if a["key"] == report.get("app")), "#00D09C")


def rivals_block(report: dict, comp: dict | None) -> str:
    rows = [a for a in (comp or {}).get("apps", []) if a["key"] != report.get("app") and a.get("top_problem")]
    return "".join(f'<div class="item"><div class="row"><div><span class="name">{h(a["name"])}.</span> {h(a["top_problem"]["name"])}</div>'
                   f'<div class="nums">{h(plural(a["top_problem"]["weeks"][3]))} this week</div></div></div>' for a in rows)


def html(report: dict, compact: bool = False, comp: dict | None = None) -> str:
    s, ai = report["summary"], report["ai"]
    found = "".join(
        f'<div class="item"><div class="name">{i}. {h(p["name"])}</div><div class="nums left">{h(problem_numbers(p))}</div>'
        + (f'<div class="quote">“{h(p["quote"]["text"])}”</div>' if p.get("quote") else "")
        + f'<div class="idea">Possible fix: {h(p["idea"])}</div></div>'
        for i, p in enumerate(ai.get("problems", [])[:3], 1)) or "<div>There were too few complaints this week to name a clear problem.</div>"
    bad = ai.get("bad_days")
    spike = f'<div><h2>Days worse than usual</h2><div>{h(bad_days(bad))}</div></div>' if bad else ""
    rivals = rivals_block(report, comp)
    smp = ai.get("sample") or {}
    sample_note = (f"The problems come from reviews written from {topic_period(report)}. They include all {smp['unhappy']:,} reviews with 1 to 3 stars, "
                   f"and {smp['happy_read']:,} of the {smp['happy']:,} reviews with 4 or 5 stars. ") if smp else ""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css(accent_for(report))}</style></head><body class="{'compact' if compact else ''}"><div class="page">
<div class="top"><div class="brand"><div class="mark"></div>Investing App Review Insights</div><div>{h(period(report))} {report['window']['end'][:4]}</div></div>
<div><h1>{h(report['app_name'])}: what users told us this week</h1>
<div class="sub">This page covers written Play Store reviews from {h(period(report))}.</div>
<div class="stats"><div class="stat"><b>{s['avg_rating']:.2f}</b><span>Average stars</span></div>
<div class="stat"><b>{s['reviews']:,}</b><span>Written reviews</span></div>
<div class="stat"><b>{pct(s['one_star_share'])}</b><span>Gave 1 star</span></div></div></div>
<div class="lead">{h(report.get('verdict', ''))}</div>
<div><h2>Problems to look at first</h2>{found}</div>
{spike}
{f'<div><h2>The main problem at each rival</h2>{rivals}</div>' if rivals else ''}
<div class="foot">{h(sample_note)}A signal is strong when 20 or more reviews mention the problem, fair for 10 to 19, and early for fewer than 10. The average counts written reviews only, so it differs from the Play Store rating. AI writes the problem names and fixes. Code does all the counting.
This is an unofficial report built on public Play Store reviews. Investing App Review Insights by Pritesh Vijay Kabra.</div>
</div></body></html>"""


def chrome() -> str | None:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)", pdf))


def _print(exe: str, page_html: str) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        src, pdf = Path(tmp) / "brief.html", Path(tmp) / "brief.pdf"
        src.write_text(page_html, encoding="utf-8")
        subprocess.run([exe, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        "--allow-file-access-from-files", f"--print-to-pdf={pdf}", src.as_uri()],
                       check=True, capture_output=True, timeout=120)
        return pdf.read_bytes()


def make_pdf(report: dict, out: Path, comp: dict | None = None) -> None:
    """Print the brief. If a long week does not fit, use the compact type size; never two pages."""
    exe = chrome()
    if not exe:
        raise RuntimeError("Chrome not found, so the PDF was not made")
    for compact in (False, True):
        data = _print(exe, html(report, compact, comp))
        if page_count(data) == 1:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            return
    raise RuntimeError(f"The brief did not fit on one page ({page_count(data)} pages)")
