"""Your emails: the weekly summary and the failure alert. They go only to ALERT_EMAIL.

Gmail SMTP with an App Password first; Brevo's free API as the fallback.
Ported from the old phase6/email_sender.py with the order fixed.
"""
import json
import smtplib
import urllib.request

from email.message import EmailMessage

from pipeline.redact import env, redact
from pipeline.present import INK, INK_STRONG, LINE, MUTED, bad_days, d, h, join, pct, period, problem_numbers, stats_line

FONT = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def recipient() -> str:
    """ALERT_EMAIL if set, otherwise the Gmail address itself."""
    return env("ALERT_EMAIL") or env("SMTP_USER")


def configured() -> bool:
    return bool(recipient() and (
        (env("SMTP_USER") and env("SMTP_PASSWORD")) or env("BREVO_API_KEY")))


def send(subject: str, html: str, text: str) -> str:
    to = recipient()
    user, pw = env("SMTP_USER"), env("SMTP_PASSWORD")
    errors = []
    if user and pw:
        try:
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = subject, f"Investing App Review Insights <{user}>", to
            msg.set_content(text)
            msg.add_alternative(html, subtype="html")
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
                s.login(user, pw)
                s.send_message(msg)
            return "gmail"
        except Exception as e:
            errors.append(f"Gmail: {redact(e)}")
    key = env("BREVO_API_KEY")
    if key:
        try:
            body = {"sender": {"name": "Investing App Review Insights", "email": user or to}, "to": [{"email": to}],
                    "subject": subject, "htmlContent": html, "textContent": text}
            req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(body).encode(),
                                         headers={"api-key": key, "content-type": "application/json",
                                                  "user-agent": "investing-app-review-insights/1.0"}, method="POST")
            urllib.request.urlopen(req, timeout=30).read()
            return "brevo"
        except Exception as e:
            errors.append(f"Brevo: {redact(e)}")
    raise RuntimeError("Email not sent. " + " | ".join(errors))


def _wrap(title: str, inner: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{h(title)}</title></head>
<body style="margin:0;padding:0;background:#FFFFFF;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#FFFFFF;"><tr><td align="center" style="padding:24px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;font-family:{FONT};color:{INK};font-size:16px;line-height:1.5;">
{inner}
<tr><td style="padding-top:24px;border-top:1px solid {LINE};font-size:12px;color:{MUTED};">Investing App Review Insights by Pritesh Vijay Kabra. Unofficial, built on public Play Store reviews.</td></tr>
</table></td></tr></table></body></html>"""


def weekly(comp: dict, site_url: str) -> tuple[str, str, str]:
    """One email for the week: the focus app in full, then every app side by side."""
    from pipeline.paths import app_dir, load_json
    focus = next(a for a in comp["apps"] if a["key"] == comp["focus"])
    report = load_json(app_dir(focus["key"]) / "latest.json")
    ai = report.get("ai") or {}
    subject = f"{report['app_name']} reviews, {period(report)}: {report['summary']['avg_rating']:.2f} stars on average"
    rows = [f'<tr><td style="padding-bottom:8px;font-size:20px;font-weight:600;color:{INK_STRONG};">{h(report["app_name"])} reviews, {h(period(report))}</td></tr>',
            f'<tr><td style="padding-bottom:24px;font-size:14px;color:{MUTED};">{h(stats_line(report))}</td></tr>']
    rows.append(f'<tr><td style="padding-bottom:24px;">{h(report.get("verdict", ""))}</td></tr>')
    text = [subject, stats_line(report), "", report.get("verdict", ""), ""]
    if ai.get("status") == "ok":
        for i, p in enumerate(ai.get("problems", [])[:3], 1):
            nums = problem_numbers(p)
            rows.append(f'<tr><td style="padding-bottom:16px;"><div style="font-weight:600;color:{INK_STRONG};">{i}. {h(p["name"])}</div>'
                        f'<div style="font-size:14px;color:{MUTED};">{h(nums)}</div><div style="padding-top:4px;">Possible fix: {h(p["idea"])}</div></td></tr>')
            text += [f"{i}. {p['name']}: {nums}", f"Possible fix: {p['idea']}", ""]
        if ai.get("bad_days"):
            line = bad_days(ai["bad_days"])
            rows.append(f'<tr><td style="padding-bottom:16px;"><div style="font-weight:600;color:{INK_STRONG};">Days worse than usual</div><div>{h(line)}</div></td></tr>')
            text += ["Days worse than usual", line, ""]
    else:
        rows.append('<tr><td style="padding-bottom:24px;">The AI summary is not set up yet, so this email has the numbers only.</td></tr>')

    cells = "".join(
        f'<tr><td style="padding:8px 0;border-top:1px solid {LINE};">{h(a["name"])}</td>'
        f'<td align="right" style="padding:8px 0;border-top:1px solid {LINE};">{a["summary"]["avg_rating"]:.2f}</td>'
        f'<td align="right" style="padding:8px 0 8px 16px;border-top:1px solid {LINE};">{pct(a["summary"]["one_star_share"])}</td>'
        f'<td align="right" style="padding:8px 0 8px 16px;border-top:1px solid {LINE};">{pct((a.get("replies") or {}).get("rate"))}</td></tr>'
        for a in comp["apps"] if a.get("summary"))
    openings = [a for a in comp["apps"] if a["key"] != focus["key"] and a.get("top_problem")]
    if openings:
        items = "".join(f'<div style="padding-bottom:4px;"><b style="font-weight:600;">{h(a["name"])}.</b> {h(a["top_problem"]["name"])} {h(problem_numbers(a["top_problem"]))}</div>' for a in openings)
        rows.append(f'<tr><td style="padding:8px 0 16px;font-size:14px;"><div style="font-weight:600;font-size:16px;color:{INK_STRONG};padding-bottom:8px;">The main problem at each rival</div>{items}</td></tr>')
        text += ["The main problem at each rival:"] + [f"- {a['name']}: {a['top_problem']['name']} {problem_numbers(a['top_problem'])}" for a in openings] + [""]
    rows.append(f'<tr><td style="padding:8px 0 24px;"><div style="font-weight:600;color:{INK_STRONG};padding-bottom:8px;">All five apps this week</div>'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px;font-variant-numeric:tabular-nums;">'
                f'<tr><td style="color:{MUTED};font-size:12px;padding-bottom:4px;">App</td><td align="right" style="color:{MUTED};font-size:12px;">Average stars</td>'
                f'<td align="right" style="color:{MUTED};font-size:12px;">Gave 1 star</td>'
                f'<td align="right" style="color:{MUTED};font-size:12px;">Replies to bad reviews</td></tr>{cells}</table></td></tr>')
    text += ["All five apps:"] + [f"- {a['name']}: {a['summary']['avg_rating']:.2f}, {pct(a['summary']['one_star_share'])} gave 1 star"
                                  for a in comp["apps"] if a.get("summary")]
    campaigns = [a["name"] for a in comp["apps"] if (a.get("campaign") or {}).get("flag")]
    if campaigns:
        rows.append(f'<tr><td style="padding-bottom:16px;font-size:14px;">Some reviews of {h(join(campaigns))} may not be genuine this week, because many of them are exact copies. Each copied review counts only once in the problems.</td></tr>')
        text += ["", f"Some reviews of {join(campaigns)} may not be genuine this week, because many of them are exact copies."]
    flags = [f"{a['name']} on {d(u['day'])}" for a in comp["apps"] if a["key"] != focus["key"] for u in a.get("unusual_days", [])]
    if flags:
        rows.append(f'<tr><td style="padding-bottom:24px;font-size:14px;">Rival apps had unusual days this week: {h(join(flags))}.</td></tr>')
        text += ["", f"Rival apps had unusual days this week: {join(flags)}."]
    if site_url:
        rows.append(f'<tr><td style="padding:8px 0 24px;"><a href="{h(site_url)}" style="display:inline-block;background:{focus["accent"]};color:#FFFFFF;'
                    f'font-weight:600;font-size:16px;text-decoration:none;padding:12px 24px;border-radius:999px;">Open the full report</a></td></tr>')
        text += ["", f"Full report: {site_url}"]
    return subject, _wrap(subject, "\n".join(rows)), "\n".join(text)


def failure(failures: list[str], run_url: str) -> tuple[str, str, str]:
    subject = "Investing App Review Insights: part of this week's run failed"
    items = "".join(f"<li style=\"padding-bottom:8px;\">{h(f[:300])}</li>" for f in failures)
    rows = [f'<tr><td style="padding-bottom:16px;font-size:20px;font-weight:600;color:{INK_STRONG};">{h(subject)}</td></tr>',
            '<tr><td style="padding-bottom:16px;">For these apps, the site keeps showing the last good report. Nothing was overwritten.</td></tr>',
            f'<tr><td style="padding-bottom:16px;font-size:14px;color:{MUTED};"><ul style="margin:0;padding-left:20px;">{items}</ul></td></tr>']
    if run_url:
        rows.append(f'<tr><td style="padding-bottom:24px;"><a href="{h(run_url)}" style="color:#00875F;font-weight:600;">See the run on GitHub</a></td></tr>')
    text = "\n".join([subject, "The site keeps the last good report for these apps:"] + failures + [run_url])
    return subject, _wrap(subject, "\n".join(rows)), text
