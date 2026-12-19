from pipeline import store
from pipeline.fetch import review_key


def test_upsert_adds_and_replaces_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "app_dir", lambda key: tmp_path / key)
    s = {}
    r = {"id": "a", "at": "2026-12-01T10:00:00Z", "stars": 1, "text": "bad", "version": None, "thumbs": 0}
    assert store.upsert("x", s, [r]) == 1
    assert store.upsert("x", s, [dict(r)]) == 0
    assert store.upsert("x", s, [dict(r, stars=4, text="fixed now")]) == 1
    again = store.load_all.__wrapped__("x") if hasattr(store.load_all, "__wrapped__") else store.load_all("x")
    assert again["a"]["stars"] == 4


def test_review_key_is_hashed():
    k = review_key("gp:AOqpTOE-real-google-id")
    assert len(k) == 16 and "gp:" not in k
