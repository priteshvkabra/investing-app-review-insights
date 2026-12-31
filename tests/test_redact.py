"""A key must never reach a saved file, a log line or an email, and pasted keys must work."""
import io
import json
import urllib.error

from pipeline import llm
from pipeline.redact import env, redact

FAKE = "AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKE12345"


def test_env_trims_pasted_line_break(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE + "\n")
    assert env("GEMINI_API_KEY") == FAKE


def test_redact_hides_raw_and_trimmed_values(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secretsecretsecret\n")
    msg = "Invalid header value b'gsk_secretsecretsecret\\n' and gsk_secretsecretsecret"
    assert "secret" not in redact(msg)


def test_redact_hides_key_shapes_even_without_env():
    assert FAKE not in redact(f"boom {FAKE}") and "xkeysib-abcdef123456" not in redact("xkeysib-abcdef123456")


def test_failed_call_error_has_no_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", FAKE)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    def leaky(model, prompt, **how):
        raise ValueError(f"Invalid header value b'{FAKE}\\n'")

    def forbidden(model, prompt, **how):
        body = io.BytesIO(json.dumps({"error": {"message": f"bad key {FAKE}"}}).encode())
        raise urllib.error.HTTPError("u", 403, "Forbidden", {}, body)

    monkeypatch.setattr(llm, "CALLERS", {"groq": forbidden, "gemini": leaky})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_anothersecretvalue")
    try:
        llm.ask_json("classify", "x", lambda o: None)
    except llm.LLMError as e:
        text = str(e)
    assert FAKE not in text and "gsk_anothersecretvalue" not in text
    assert "HTTP 403 bad key [hidden]" in text


def test_dated_quotes_are_skipped():
    from pipeline.textrules import DATED
    assert DATED.search("Today 13th january all time hang system") and DATED.search("order placed on 10 Dec was rejected")
    assert not DATED.search("the march of new features never ends for this app")


def test_quote_prefers_an_unhappy_review():
    from pipeline.problems import pick_quote
    base = {"at": "2026-12-22T06:00:00Z", "thumbs": 0}
    rows = [{**base, "id": "a", "stars": 5, "thumbs": 9, "text": "great app but the charts take very long to load"},
            {**base, "id": "b", "stars": 1, "text": "charts never load when the market is open"}]
    assert pick_quote(rows, "2026-12-26", set(), set())["text"] == rows[1]["text"]
