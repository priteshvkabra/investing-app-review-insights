"""Ask an AI model for JSON. Groq and Gemini back each other up.

Ported from the old Groq/Gemini callers (retries, fallback chain), using plain
HTTP so there are no SDKs to break. Every answer is checked by `validate`;
an answer that fails the check counts as a failure and the next try runs.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request

from pipeline.paths import CONFIG, load_json


class LLMError(RuntimeError):
    pass


class MissingKey(LLMError):
    pass


def _post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def _groq(model, prompt):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise MissingKey("GROQ_API_KEY is not set")
    data = _post("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {key}"}, {
        "model": model, "temperature": 0, "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}]})
    return data["choices"][0]["message"]["content"]


def _gemini(model, prompt):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise MissingKey("GEMINI_API_KEY is not set")
    data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                 {"x-goog-api-key": key}, {
                     "contents": [{"parts": [{"text": prompt}]}],
                     "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})
    return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])


CALLERS = {"groq": _groq, "gemini": _gemini}   # tests swap these for fakes


def configured() -> bool:
    return bool(os.environ.get("GROQ_API_KEY") or os.environ.get("GEMINI_API_KEY"))


def _parse(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    return json.loads(m.group(1) if m else text)


def ask_json(task: str, prompt: str, validate, pause: float = 0) -> tuple[dict, str]:
    """Return (answer, model used). Raises LLMError when every model in the chain fails."""
    errors = []
    for step in load_json(CONFIG / "models.json")[task]:
        name = f"{step['provider']}/{step['model']}"
        for attempt in range(2):
            try:
                obj = _parse(CALLERS[step["provider"]](step["model"], prompt))
                validate(obj)
                if pause:
                    time.sleep(pause)
                return obj, name
            except MissingKey as e:
                errors.append(str(e))
                break
            except urllib.error.HTTPError as e:
                errors.append(f"{name}: HTTP {e.code}")
                if e.code in (400, 401, 403, 404):
                    break                       # bad key or retired model: try the next one
                retry_after = e.headers.get("retry-after") if e.headers else None
                time.sleep(min(float(retry_after or 0) or 15 * (attempt + 1), 60))
            except Exception as e:              # bad JSON, failed check, network
                errors.append(f"{name}: {str(e)[:160]}")
                time.sleep(2)
    raise LLMError("Every model failed. " + " | ".join(errors[-6:]))
