import json
from datetime import datetime, timedelta, timezone

import pytest

from pipeline import classify, compare, fetch, insights, llm, paths, run, store, textrules
from tests.fake_llm import fake_call

NOW = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)
TEXTS = [(1, "Withdrawal stuck for three days and no update from the app at all"),
         (2, "Customer support never replies to my ticket about the refund problem"),
         (5, "Great app but the brokerage charges are too high for small traders"),
         (5, "Very good app for beginners, easy to use and clean"),
         (1, "App is slow and crashes every morning when market opens"),
         (4, "The GR-1 ai assistant is useful but sometimes wrong"),
         (5, "nice"), (3, "Mutual fund SIP setup was easy but NAV shows late")]
WATCHLIST = {"focus": "groww", "apps": [
    {"key": "groww", "name": "Groww", "short": "Groww", "play_id": "g", "accent": "#00D09C", "launches": ["GR-1"],
     "aliases": ["groww"]},
    {"key": "kite", "name": "Zerodha Kite", "short": "Kite", "play_id": "k", "accent": "#387ED1", "launches": [],
     "aliases": ["zerodha", "kite"]}]}


def fake_store(skip_support=False):
    s = {}
    for d in range(1, 36):
        for i, (stars, text) in enumerate(TEXTS * 3):
            if skip_support and "support" in text:
                continue
            at = (NOW - timedelta(days=d, minutes=i * 7)).strftime("%Y-%m-%dT%H:%M:%SZ")
            rid = f"{d}-{i}"
            body = text if stars == 5 and len(text.split()) < 3 else f"{text}, day {d} note {i}"
            s[rid] = {"id": rid, "at": at, "stars": stars, "text": body, "version": None, "thumbs": i % 4,
                      "replied": i % 2 == 0, "replied_at": at if i % 2 == 0 else None}
    return s


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "DATA", tmp_path)
    monkeypatch.setattr(run, "DATA", tmp_path)
    for mod in (run, store, classify, compare):
        monkeypatch.setattr(mod, "app_dir", lambda key: tmp_path / key)
    monkeypatch.setattr(paths, "watchlist", lambda: WATCHLIST)
    for mod in (run, compare):
        monkeypatch.setattr(mod, "watchlist", lambda: WATCHLIST)
    monkeypatch.setattr(llm, "CALLERS", {"groq": fake_call, "gemini": fake_call})
    monkeypatch.setattr(classify, "PAUSE", 0)
    monkeypatch.setenv("GROQ_API_KEY", "test")
    for k in ("ALERT_EMAIL", "SMTP_USER", "BREVO_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(run.brief, "make_pdf", lambda report, out, better=None: out.write_bytes(b"%PDF-fake"))
    stores = {"groww": fake_store(), "kite": fake_store(skip_support=True)}
    monkeypatch.setattr(store, "load_all", lambda key: dict(stores[key]))
    monkeypatch.setattr(fetch, "fetch_since", lambda pid, since: [{"id": "x"}])
    monkeypatch.setattr(store, "upsert", lambda *a, **k: 0)
    monkeypatch.setattr("sys.argv", ["run", "--trigger", "schedule"])

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW
    monkeypatch.setattr(run, "datetime", Clock)
    return tmp_path


def test_full_run_for_all_apps(env):
    assert run.main() == 0
    for key in ("groww", "kite"):
        rep = json.loads((env / key / "latest.json").read_text())
        ai = rep["ai"]
        assert ai["status"] == "ok" and ai["coverage"]["labelled"] == ai["coverage"]["eligible"] > 0
        assert len(ai["top_pains"]) >= 3 and all(p["quote"] and p["complaints"] == sum(p["weeks"]) for p in ai["top_pains"])
        assert rep["window"] == {"start": "2026-12-13", "end": "2026-12-19"} and rep["headline"].startswith(rep["app_name"])
        assert sum(c["complaint_share"] for c in ai["categories"]) == pytest.approx(1, abs=0.02)
        assert (env / key / "brief.pdf").exists()
    assert "Stability" in (env / "groww" / "spotcheck.md").read_text()
    assert "Stability" not in (env / "kite" / "spotcheck.md").read_text()
    comp = json.loads((env / "compare.json").read_text())
    groww = next(a for a in comp["apps"] if a["key"] == "groww")
    # Kite has no reviews about the refund ticket, so it clearly does better on withdrawals.
    assert any(b["key"] == "withdrawal" and b["rival"] == "Zerodha Kite" for b in groww["better"])
    assert len({a["data_through"] for a in comp["apps"]}) == 1


def test_one_app_failing_keeps_its_last_report_and_runs_the_rest(env, monkeypatch):
    run.main()
    before = (env / "groww" / "latest.json").read_text()
    real = run.run_app

    def flaky(key, trigger, focus):
        if key == "groww":
            raise fetch.FetchError("simulated Play Store outage")
        return real(key, trigger, focus)

    monkeypatch.setattr(run, "run_app", flaky)
    monkeypatch.setattr("sys.argv", ["run"])
    assert run.main() == 1
    assert (env / "groww" / "latest.json").read_text() == before
    status = json.loads((env / "groww" / "status.json").read_text())
    assert status["ok"] is False and "simulated" in status["last_error"]
    assert json.loads((env / "kite" / "status.json").read_text())["ok"] is True


def test_model_failure_keeps_last_report(env, monkeypatch):
    run.main()
    monkeypatch.setattr("sys.argv", ["run"])
    before = (env / "groww" / "latest.json").read_text()
    monkeypatch.setattr(llm, "CALLERS", {"groq": lambda m, p, **how: "not json", "gemini": lambda m, p, **how: "{}"})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(classify, "load_labels", lambda key: {})     # force fresh labelling
    assert run.main() == 1
    assert (env / "groww" / "latest.json").read_text() == before


def test_labels_are_cached(env, monkeypatch):
    run.main()
    monkeypatch.setattr("sys.argv", ["run"])
    calls = []
    counting = lambda m, p, **how: calls.append("labels" if '"labels"' in p else "write") or fake_call(m, p)
    monkeypatch.setattr(llm, "CALLERS", {"groq": counting, "gemini": counting})
    run.main()
    # Only the focus app's stability check re-labels its 50 reviews; nothing else is labelled again.
    assert calls.count("labels") == 2


def test_the_monday_backup_runs_only_what_the_first_run_could_not(env, monkeypatch):
    real, ran = run.run_app, []

    def first(key, *a):
        if key == "kite":
            raise fetch.FetchError("outage")
        return real(key, *a)
    monkeypatch.setattr(run, "run_app", first)
    assert run.main() == 1
    monkeypatch.setattr(run, "run_app", lambda key, *a: ran.append(key) or real(key, *a))
    assert run.main() == 0 and ran == ["kite"]
    assert run.main() == 0 and ran == ["kite"]                  # both apps are done, so a third run does nothing


def test_the_first_week_works_next_to_reports_in_the_old_format(env, monkeypatch):
    """31 Dec 2026: one app was run alone, and the PDFs of the other four, still in last week's format, failed the run."""
    from pipeline import emailer
    run.main()
    old = json.loads((env / "groww" / "latest.json").read_text())
    ai = old["ai"]
    ai["headline"] = old.pop("headline")
    ai.pop("problem_shares"), ai.pop("unlisted")
    ai["top_pains"] = [{k: v for k, v in p.items() if k not in ("signal", "trend", "weeks", "version")} for p in ai["top_pains"]]
    (env / "groww" / "latest.json").write_text(json.dumps(old))
    (env / "groww" / "brief.pdf").write_bytes(b"last week")
    monkeypatch.setattr("sys.argv", ["run", "--app", "kite"])
    assert run.main() == 0
    assert (env / "groww" / "brief.pdf").read_bytes() == b"last week"
    monkeypatch.setattr(paths, "app_dir", lambda key: env / key)
    subject, html, _ = emailer.weekly(json.loads((env / "compare.json").read_text()), "")
    assert ai["headline"] in html.replace("&#x27;", "'").replace("&quot;", '"')


def test_only_reviews_marked_new_are_read_again_when_the_list_grows(env, monkeypatch):
    rows = [{"id": str(i), "stars": 1, "text": f"complaint number {i} here"} for i in range(4)]
    lab = lambda i, **x: {"id": str(i), "h": classify.text_hash(rows[i]["text"]), "category": "speed", "feeling": "complaint", "topic": "t", "list": 1, **x}
    saved = {"0": lab(0, problems=["slow"]), "1": lab(1, problems=["new"]), "2": lab(2, problems=[]), "3": {**lab(3), "feeling": "praise"}}
    asked = []
    monkeypatch.setattr(classify, "load_labels", lambda key: dict(saved))
    monkeypatch.setattr(classify, "save_labels", lambda *a: None)
    monkeypatch.setattr(classify, "label_batch", lambda app, batch: (asked.extend(r["id"] for r in batch) or [{**saved[r["id"]], "list": run.problems.version()} for r in batch], "m"))
    classify.label({"key": "groww"}, rows)
    assert asked == []
    monkeypatch.setattr(run.problems, "version", lambda: 2)
    classify.label({"key": "groww"}, rows)
    assert asked == ["1"]


def test_late_replies_and_edits_are_always_collected_again():
    age = lambda since: (datetime.now(timezone.utc) - since).days
    assert age(fetch.default_since(datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))) == 36
    old = datetime.now(timezone.utc) - timedelta(days=60)
    assert age(fetch.default_since(old.strftime("%Y-%m-%dT%H:%M:%SZ"))) == 62      # after a long break nothing is skipped


def test_ai_numbers_are_rejected():
    with pytest.raises(ValueError):
        textrules.no_numbers("Complaints rose 40% this week", ["GR-1"])
    textrules.no_numbers("GR-1 got mixed reactions", ["GR-1"])


def test_invented_quote_fails():
    with pytest.raises(ValueError):
        insights.verify_quotes(["a quote nobody wrote"], {"a": {"text": "real text"}})


def test_unhappy_and_long_happy_reviews_are_read_and_short_happy_ones_sampled():
    report = {"topic_window": {"start": "2026-11-22", "end": "2026-12-19"}}
    revs = {f"{s}-{i}": {"id": f"{s}-{i}", "at": "2026-12-10T10:00:00Z", "stars": s, "text": f"review number {i} with {s} stars"}
            for s in (1, 3, 5) for i in range(900)}
    revs |= {f"long-{i}": {"id": f"long-{i}", "at": "2026-12-10T10:00:00Z", "stars": 5,
                           "text": f"great app but why did you remove the brother option {i}"} for i in range(80)}
    rows, weights, sample = run.topic_rows(report, revs)
    assert sum(r["stars"] <= 3 for r in rows) == 1800 == sample["unhappy"]
    assert sum(r["id"].startswith("long") for r in rows) == 80
    assert 60 < sample["happy_read"] - 80 < 150
    assert sum(weights.values()) == pytest.approx(1800 + 900 + 80)          # nothing is over or under counted


def test_shares_undo_the_sampling():
    rows = [{"id": f"u{i}", "stars": 1, "text": "bad charges here"} for i in range(10)]
    rows += [{"id": f"h{i}", "stars": 5, "text": "good but slow app"} for i in range(5)]
    labels = {r["id"]: {"category": "charges" if r["stars"] == 1 else "speed",
                        "feeling": "complaint" if r["stars"] == 1 else "mixed"} for r in rows}
    t = {c["key"]: c for c in insights.category_table(rows, labels, {r["id"]: 1 if r["stars"] == 1 else 2 for r in rows})}
    assert t["charges"]["complaint_share"] == t["speed"]["complaint_share"] == 0.5 and t["speed"]["complaints"] == 5
