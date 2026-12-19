"""Your emails: the weekly summary and the failure alert. They go only to ALERT_EMAIL.

Gmail SMTP with an App Password first; Brevo's free API as the fallback.
Ported from the old phase6/email_sender.py with the order fixed.
"""
import json
import os
import smtplib
import urllib.request
from email.message import EmailMessage

from pipeline.present import GREEN, INK, INK_STRONG, LINE, MUTED, h, pain_numbers, period, stats_line

FONT = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def recipient() -> str:
    """ALERT_EMAIL if set, otherwise the Gmail address itself."""
    return os.environ.get("ALERT_EMAIL") or os.environ.get("SMTP_USER") or ""


def configured() -> bool:
    return bool(recipient() and (
        (os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASSWORD")) or os.environ.get("BREVO_API_KEY")))


def send(subject: str, html: str, text: str) -> str:
    to = recipient()
    user, pw = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD")
    errors = []
    if user and pw:
        try:
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = subject, f"Review Pulse <{user}>", to
            msg.set_content(text)
            msg.add_alternative(html, subtype="html")
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
                s.login(user, pw)
                s.send_message(msg)
            return "gmail"
        except Exception as e:
            errors.append(f"Gmail: {e}")
    key = os.environ.get("BREVO_API_KEY")
    if key:
        try:
            body = {"sender": {"name": "Review Pulse", "email": user or to}, "to": [{"email": to}],
                    "subject": subject, "htmlContent": html, "textContent": text}
            req = urllib.request.Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(body).encode(),
                                         headers={"api-key": key, "content-type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=30).read()
            return "brevo"
        except Exception as e:
            errors.append(f"Brevo: {e}")
    raise RuntimeError("Email not sent. " + " | ".join(errors))


def _wrap(title: str, inner: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{h(title)}</title></head>
<body style="margin:0;padding:0;background:#FFFFFF;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#FFFFFF;"><tr><td align="center" style="padding:24px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;font-family:{FONT};color:{INK};font-size:16px;line-height:1.5;">
{inner}
<tr><td style="padding-top:24px;border-top:1px solid {LINE};font-size:12px;color:{MUTED};">Review Pulse by Pritesh Vijay Kabra. Unofficial, built on public Play Store reviews.</td></tr>
</table></td></tr></table></body></html>"""


def weekly(report: dict, site_url: str) -> tuple[str, str, str]:
    ai = report.get("ai") or {}
    subject = f"{report['app_name']} reviews, {period(report)}: average {report['summary']['avg_rating']:.2f}"
    rows = [f'<tr><td style="padding-bottom:8px;font-size:20px;font-weight:600;color:{INK_STRONG};">{h(report["app_name"])} reviews, {h(period(report))}</td></tr>',
            f'<tr><td style="padding-bottom:24px;font-size:14px;color:{MUTED};">{h(stats_line(report))}</td></tr>']
    text = [subject, stats_line(report), ""]
    if ai.get("status") == "ok":
        rows.append(f'<tr><td style="padding-bottom:24px;">{h(ai["headline"])}</td></tr>')
        text += [ai["headline"], ""]
        for i, p in enumerate(ai["top_pains"], 1):
            rows.append(f'<tr><td style="padding-bottom:16px;"><div style="font-weight:600;color:{INK_STRONG};">{i}. {h(p["name"])}</div>'
                        f'<div style="font-size:14px;color:{MUTED};">{h(pain_numbers(p))}</div>'
                        f'<div style="padding-top:4px;">{h(p["summary"])}</div></td></tr>')
            text += [f"{i}. {p['name']}: {pain_numbers(p)}", p["summary"], ""]
        if ai.get("spike"):
            sp = ai["spike"]
            rows.append(f'<tr><td style="padding-bottom:16px;"><div style="font-weight:600;color:{INK_STRONG};">Unusual day: {h(sp["label"])}</div>'
                        f'<div>{h(sp["summary"])}</div></td></tr>')
            text += [f"Unusual day: {sp['label']}. {sp['summary']}", ""]
    else:
        rows.append(f'<tr><td style="padding-bottom:24px;">The AI summary is not set up yet, so this email has the numbers only.</td></tr>')
    if site_url:
        rows.append(f'<tr><td style="padding:8px 0 24px;"><a href="{h(site_url)}" style="display:inline-block;background:{GREEN};color:#FFFFFF;'
                    f'font-weight:600;font-size:16px;text-decoration:none;padding:12px 24px;border-radius:8px;">Open the full report</a></td></tr>')
        text += [f"Full report: {site_url}"]
    return subject, _wrap(subject, "\n".join(rows)), "\n".join(text)


def failure(app_name: str, error: str, last_good: str | None, run_url: str) -> tuple[str, str, str]:
    subject = f"{app_name} review report failed"
    kept = f"The site still shows the last good report, from {last_good[:10]}." if last_good else "There is no earlier report to show yet."
    rows = [f'<tr><td style="padding-bottom:16px;font-size:20px;font-weight:600;color:{INK_STRONG};">{h(subject)}</td></tr>',
            f'<tr><td style="padding-bottom:16px;">{h(kept)} Nothing was overwritten.</td></tr>',
            f'<tr><td style="padding-bottom:16px;font-size:14px;color:{MUTED};">Reason: {h(error[:400])}</td></tr>']
    if run_url:
        rows.append(f'<tr><td style="padding-bottom:24px;"><a href="{h(run_url)}" style="color:#00875F;font-weight:600;">See the run on GitHub</a></td></tr>')
    return subject, _wrap(subject, "\n".join(rows)), f"{subject}\n{kept}\nReason: {error}\n{run_url}"
