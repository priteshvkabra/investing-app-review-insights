import json

from pipeline import emailer, paths

REPORT = {"app_name": "Groww", "window": {"start": "2026-12-12", "end": "2026-12-18"},
          "summary": {"reviews": 810, "avg_rating": 4.46, "one_star_share": 0.088},
          "headline": "Withdrawals <worry> users most.", "ai": {"status": "ok", "spike": None,
                 "top_pains": [{"key": "withdrawal", "signal": "strong", "trend": "steady", "summary": "Money takes days to arrive.", "name": "Withdrawals and payments", "complaints": 20,
                                "complaint_share": 0.2, "happy_complaints": 3, "idea": "Show the arrival date."}]}}
COMP = {"focus": "groww", "apps": [
    {"key": "groww", "name": "Groww", "accent": "#00D09C", "summary": REPORT["summary"], "unusual_days": [],
     "better": [{"key": "withdrawal", "rival_short": "Kite", "rival_share": 0.08}]},
    {"key": "kite", "name": "Zerodha Kite", "summary": {"avg_rating": 4.1, "one_star_share": 0.12},
     "unusual_days": [{"day": "2026-12-14", "reasons": []}]}]}


def test_weekly_email_covers_focus_and_rivals(tmp_path, monkeypatch):
    (tmp_path / "groww").mkdir()
    (tmp_path / "groww" / "latest.json").write_text(json.dumps(REPORT))
    monkeypatch.setattr(paths, "app_dir", lambda key: tmp_path / key)
    subject, html, text = emailer.weekly(COMP, "https://investing-app-review-insights.vercel.app")
    assert "average 4.46" in subject and "&lt;worry&gt;" in html and "<worry>" not in html
    assert "Kite 8%" in text and "Zerodha Kite on 14 Dec" in text and "https://investing-app-review-insights.vercel.app" in html


def test_failure_email_lists_apps_and_says_nothing_was_overwritten():
    subject, html, text = emailer.failure(["Groww: FetchError: outage"], "")
    assert "failed" in subject and "Groww: FetchError" in text and "Nothing was overwritten" in html


def test_recipient_defaults_to_gmail_address(monkeypatch):
    monkeypatch.delenv("ALERT_EMAIL", raising=False)
    monkeypatch.setenv("SMTP_USER", "me@gmail.com"); monkeypatch.setenv("SMTP_PASSWORD", "x")
    assert emailer.configured() and emailer.recipient() == "me@gmail.com"
