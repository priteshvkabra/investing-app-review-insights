import json
from pathlib import Path

from pipeline import emailer

SAMPLE = {"app_name": "Groww", "window": {"start": "2026-12-12", "end": "2026-12-18"},
          "summary": {"reviews": 810, "avg_rating": 4.46, "one_star_share": 0.088},
          "ai": {"status": "ok", "headline": "Withdrawals <worry> users most.",
                 "top_pains": [{"name": "Withdrawals and payments", "complaints": 20, "complaint_share": 0.2,
                                "happy_complaints": 3, "summary": "Money takes days to arrive."}],
                 "spike": None}}


def test_weekly_email_is_escaped_and_linked():
    subject, html, text = emailer.weekly(SAMPLE, "https://review-pulse.vercel.app")
    assert "4.46" in subject and "&lt;worry&gt;" in html and "<worry>" not in html
    assert "https://review-pulse.vercel.app" in html and "Withdrawals and payments" in text


def test_failure_email_says_the_last_report_was_kept():
    subject, html, text = emailer.failure("Groww", "FetchError: outage", "2026-12-14T02:40:00Z", "")
    assert "failed" in subject and "2026-12-14" in text and "Nothing was overwritten" in html


def test_recipient_defaults_to_gmail_address(monkeypatch):
    monkeypatch.delenv("ALERT_EMAIL", raising=False)
    monkeypatch.setenv("SMTP_USER", "me@gmail.com"); monkeypatch.setenv("SMTP_PASSWORD", "x")
    assert emailer.configured() and emailer.recipient() == "me@gmail.com"
