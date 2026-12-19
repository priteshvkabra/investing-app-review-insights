import json

from pipeline import fetch, paths, run, store


def test_scraper_failure_keeps_last_good_report(tmp_path, monkeypatch):
    folder = tmp_path / "groww"
    folder.mkdir()
    good = {"generated_at": "2026-12-14T02:40:00Z", "summary": {"reviews": 800}}
    (folder / "latest.json").write_text(json.dumps(good))
    for mod in (run, store):
        monkeypatch.setattr(mod, "app_dir", lambda key: tmp_path / key)

    def broken(*a, **k):
        raise fetch.FetchError("simulated Play Store outage")

    monkeypatch.setattr(fetch, "fetch_since", broken)
    monkeypatch.setattr("sys.argv", ["run", "--app", "groww", "--trigger", "schedule"])
    assert run.main() == 1
    assert json.loads((folder / "latest.json").read_text()) == good
    status = json.loads((folder / "status.json").read_text())
    assert status["ok"] is False and "simulated" in status["last_error"]
