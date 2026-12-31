import json

from pipeline import emailer, paths

PROBLEM = {"name": "Withdrawals take <days>", "idea": "Show the arrival date.", "weeks": [2, 1, 3, 5], "reviews": 11,
           "signal": "medium", "rising": True}
REPORT = {"app_name": "Groww", "window": {"start": "2026-12-13", "end": "2026-12-19"}, "verdict": "Groww held steady.",
          "summary": {"reviews": 810, "avg_rating": 4.46, "one_star_share": 0.088},
          "ai": {"status": "ok", "bad_days": None, "problems": [PROBLEM]}}
COMP = {"focus": "groww", "apps": [
    {"key": "groww", "name": "Groww", "accent": "#00D09C", "summary": REPORT["summary"], "unusual_days": [], "top_problem": PROBLEM},
    {"key": "kite", "name": "Zerodha Kite", "summary": {"avg_rating": 4.1, "one_star_share": 0.12},
     "top_problem": {**PROBLEM, "name": "Charts do not load"}, "unusual_days": [{"day": "2026-12-14", "reasons": []}]}]}


def test_weekly_email_covers_focus_and_rivals(tmp_path, monkeypatch):
    (tmp_path / "groww").mkdir()
    (tmp_path / "groww" / "latest.json").write_text(json.dumps(REPORT))
    monkeypatch.setattr(paths, "app_dir", lambda key: tmp_path / key)
    subject, html, text = emailer.weekly(COMP, "https://investing-app-review-insights.vercel.app")
    assert "4.46 stars on average" in subject and "&lt;days&gt;" in html and "<days>" not in html
    assert "5 reviews mention it this week, compared with 6 in the 3 weeks before." in text and "Zerodha Kite: Charts do not load" in text and "Zerodha Kite on 14 Dec" in text and "https://investing-app-review-insights.vercel.app" in html


def test_failure_email_lists_apps_and_says_nothing_was_overwritten():
    subject, html, text = emailer.failure(["Groww: FetchError: outage"], "")
    assert "failed" in subject and "Groww: FetchError" in text and "Nothing was overwritten" in html


def test_recipient_defaults_to_gmail_address(monkeypatch):
    monkeypatch.delenv("ALERT_EMAIL", raising=False)
    monkeypatch.setenv("SMTP_USER", "me@gmail.com"); monkeypatch.setenv("SMTP_PASSWORD", "x")
    assert emailer.configured() and emailer.recipient() == "me@gmail.com"
