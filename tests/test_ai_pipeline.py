import json
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import classify, fetch, insights, llm, run, store
from tests.fake_llm import fake_call

NOW = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)
TEXTS = [(1, "Withdrawal stuck for three days and no update from the app at all"),
         (2, "Customer support never replies to my ticket about the refund problem"),
         (5, "Great app but the brokerage charges are too high for small traders"),
         (5, "Very good app for beginners, easy to use and clean"),
         (1, "App is slow and crashes every morning when market opens"),
         (4, "The GR-1 ai assistant is useful but sometimes wrong"),
         (5, "nice"), (3, "Mutual fund SIP setup was easy but NAV shows late")]


def fake_store():
    s = {}
    for d in range(1, 36):
        for i, (stars, text) in enumerate(TEXTS * 3):
            at = (NOW - timedelta(days=d, minutes=i * 7)).strftime("%Y-%m-%dT%H:%M:%SZ")
            rid = f"{d}-{i}"
            s[rid] = {"id": rid, "at": at, "stars": stars, "text": f"{text} {i % 3}" if stars != 5 or i else text,
                      "version": None, "thumbs": i % 4}
    return s


@pytest.fixture
def env(tmp_path, monkeypatch):
    for mod in (run, store, classify):
        monkeypatch.setattr(mod, "app_dir", lambda key: tmp_path / key)
    monkeypatch.setattr(llm, "CALLERS", {"groq": fake_call, "gemini": fake_call})
    monkeypatch.setattr(classify, "PAUSE", 0)
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.delenv("ALERT_EMAIL", raising=False)
    monkeypatch.setattr(run.brief, "make_pdf", lambda report, out: out.write_bytes(b"%PDF-fake"))
    data = fake_store()
    monkeypatch.setattr(store, "load_all", lambda key: dict(data))
    monkeypatch.setattr(fetch, "fetch_since", lambda pid, since: list(data.values())[:5])
    monkeypatch.setattr(store, "upsert", lambda *a, **k: 0)
    return tmp_path


def test_full_run_with_ai(env):
    report, problems = run.run("groww", "schedule")
    ai = report["ai"]
    assert ai["status"] == "ok" and problems == []
    assert ai["coverage"]["labelled"] == ai["coverage"]["eligible"] > 0
    assert len(ai["top_pains"]) == 3 and all(p["quote"] for p in ai["top_pains"])
    assert sum(c["complaint_share"] for c in ai["categories"]) == pytest.approx(1, abs=0.02)
    saved = json.loads((env / "groww" / "latest.json").read_text())
    assert saved["ai"]["headline"] == ai["headline"]
    assert (env / "groww" / "spotcheck.md").read_text().count("\n| ") >= 50


def test_labels_are_cached(env, monkeypatch):
    run.run("groww", "manual")
    calls = []
    monkeypatch.setattr(llm, "CALLERS", {"groq": lambda m, p: calls.append(1) or fake_call(m, p),
                                         "gemini": lambda m, p: calls.append(1) or fake_call(m, p)})
    run.run("groww", "manual")
    classify_calls = len(calls) - 1 - 2      # one writing call, two spot-check re-label batches
    assert classify_calls == 0


def test_ai_numbers_are_rejected():
    with pytest.raises(ValueError):
        insights._no_numbers("Complaints rose 40% this week", ["GR-1"])
    insights._no_numbers("GR-1 got mixed reactions", ["GR-1"])


def test_invented_quote_fails():
    with pytest.raises(ValueError):
        insights.verify_quotes(["a quote nobody wrote"], {"a": {"text": "real text"}})


def test_bad_ai_answer_falls_back_then_fails(monkeypatch):
    monkeypatch.setattr(llm, "CALLERS", {"groq": lambda m, p: "not json", "gemini": lambda m, p: "{}"})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setenv("GROQ_API_KEY", "x"); monkeypatch.setenv("GEMINI_API_KEY", "y")
    with pytest.raises(llm.LLMError):
        llm.ask_json("classify", "prompt", lambda o: o["labels"])
