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
from pipeline.present import h, pain_numbers, pct, period, topic_period, version_line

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
body.compact {{ font-size: 12px; line-height: 1.38; }}
body.compact .lead {{ font-size: 14px; }}
body.compact .page {{ gap: 8px; }}
body.compact .item + .item {{ margin-top: 8px; }}
body.compact h1 {{ font-size: 20px; }}
body.compact .foot {{ font-size: 11px; }}
body.compact h2 {{ font-size: 14px; padding-bottom: 4px; margin-bottom: 6px; }}
body.compact .stats {{ margin-top: 8px; }}
.quote {{ border-left: 2px solid #E9E9EB; padding-left: 12px; margin-top: 4px; color: #7C7E8C; }}
.idea {{ margin-top: 4px; }}
.idea::before {{ content: ''; display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: {accent}; margin-right: 8px; vertical-align: 2px; }}
.foot {{ font-size: 12px; color: #7C7E8C; border-top: 1px solid #E9E9EB; padding-top: 8px; }}
"""


def accent_for(report: dict) -> str:
    return next((a["accent"] for a in watchlist()["apps"] if a["key"] == report.get("app")), "#00D09C")


def html(report: dict, compact: bool = False, better: list | None = None, tight: bool = False) -> str:
    s, ai = report["summary"], report["ai"]
    pains = "".join(
        f'<div class="item"><div class="row"><div class="name">{i}. {h(p["name"])}</div><div class="nums">{h(pain_numbers(p, better))}</div></div>'
        + (f'<div>{h(p["summary"])}</div>' if p.get("summary") and not tight else "")
        + (f'<div>{h(version_line(p))}</div>' if p.get("version") else "")
        + (f'<div class="quote">“{h(p["quote"]["text"])}”</div>' if p.get("quote") else "")
        + (f'<div class="idea">{h(p["idea"])}</div>' if p.get("idea") else "") + "</div>"
        for i, p in enumerate(ai["top_pains"][:3], 1))
    sp = ai.get("spike")
    spike = (f'<div class="item"><div class="row"><div class="name">{h(sp["label"])}</div><div class="nums">{h(" ".join(sp["reasons"]))}</div></div>'
             f'<div>{h(sp["summary"])}</div></div>') if sp else \
        '<div>No unusual days. Daily ratings stayed close to the four weeks before.</div>'
    rival_note = " Rival figures are that app's share of its own complaints about the same problem." if better else ""
    smp = ai.get("sample") or {}
    sample_note = f" (every one with 1 to 3 stars, and {smp['happy_read']:,} of the {smp['happy']:,} with 4 or 5)" if smp else ""
    ideas = "".join(f'<div class="item"><span class="name">{h(x["title"])}.</span> {h(x["why"])}</div>' for x in ai["ideas"])
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css(accent_for(report))}</style></head><body class="{'compact' if compact else ''}"><div class="page">
<div class="top"><div class="brand"><div class="mark"></div>Investing App Review Insights</div><div>{h(period(report))} {report['window']['end'][:4]}</div></div>
<div><h1>{h(report['app_name'])}: what users told us this week</h1>
<div class="sub">From public Play Store reviews, {h(period(report))}</div>
<div class="stats"><div class="stat"><b>{s['reviews']:,}</b><span>Reviews</span></div>
<div class="stat"><b>{s['avg_rating']:.2f}</b><span>Average rating</span></div>
<div class="stat"><b>{pct(s['one_star_share'])}</b><span>1-star reviews</span></div>
<div class="stat"><b>{pct(s['happy_share'])}</b><span>4 or 5 stars</span></div></div></div>
<div class="lead">{h(report['headline'])}</div>
<div><h2>Top 3 pain points, {h(topic_period(report))}</h2>{pains}</div>
<div><h2>Unusual day</h2>{spike}</div>
<div><h2>Product ideas</h2>{ideas}</div>
<div class="foot">This week: {s['reviews']:,} reviews. Pain points: {ai['coverage']['labelled']:,} reviews with text from the last 4 weeks{sample_note}, each copied text counted once. A signal is strong from 20 complaints, fair from 10, early below that. The rating counts written reviews only, so it differs from the Play Store.{rival_note} Every number is computed in code; every quote is word for word.
Unofficial, built on public Play Store reviews. Investing App Review Insights by Pritesh Vijay Kabra.</div>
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


def make_pdf(report: dict, out: Path, better: list | None = None) -> None:
    """Print the brief. If a long week does not fit, use the compact type size; then leave out the
    summaries, because the problem names already say what is wrong. Never two pages."""
    exe = chrome()
    if not exe:
        raise RuntimeError("Chrome not found, so the PDF was not made")
    for compact, tight in ((False, False), (True, False), (True, True)):
        data = _print(exe, html(report, compact, better, tight))
        if page_count(data) == 1:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            return
    raise RuntimeError(f"The brief did not fit on one page ({page_count(data)} pages)")
