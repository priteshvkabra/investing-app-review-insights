"""Ask an AI model for JSON. Groq and Gemini back each other up.

Ported from the old Groq/Gemini callers (retries, fallback chain), using plain
HTTP so there are no SDKs to break. Every answer is checked by `validate`;
an answer that fails the check counts as a failure and the next try runs.
"""
import json
import re
import sys
import time
import urllib.error
import urllib.request

from pipeline.paths import CONFIG, load_json
from pipeline.redact import env, redact


TRIES = 3           # per model, before the next one takes over
LONGEST = 32768     # tokens in one answer, thinking included. A model that starts repeating itself must be stopped.


class LLMError(RuntimeError):
    pass


class MissingKey(LLMError):
    pass


class Usable(ValueError):
    """The answer is right but could read better. One more try is allowed; if that fails, `answer` is used."""

    def __init__(self, why, answer):
        super().__init__(why)
        self.answer = answer


def _post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "investing-app-review-insights/1.0", **headers})
    with urllib.request.urlopen(req, timeout=240) as r:
        return json.loads(r.read())


def _groq(model, prompt, schema=None, heat=0):
    key = env("GROQ_API_KEY")
    if not key:
        raise MissingKey("GROQ_API_KEY is not set")
    data = _post("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {key}"}, {
        "model": model, "temperature": heat, "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": prompt}]})
    return data["choices"][0]["message"]["content"]


def _gemini(model, prompt, schema=None, heat=0):
    key = env("GEMINI_API_KEY")
    if not key:
        raise MissingKey("GEMINI_API_KEY is not set")
    data = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                 {"x-goog-api-key": key}, {
                     "contents": [{"parts": [{"text": prompt}]}],
                     "generationConfig": {"temperature": heat, "responseMimeType": "application/json", "maxOutputTokens": LONGEST,
                                          **({"responseSchema": schema} if schema else {})}})
    answer = data["candidates"][0]
    if answer.get("finishReason") == "MAX_TOKENS":
        raise ValueError("the answer was far too long and repeated itself")
    return "".join(p.get("text", "") for p in answer["content"]["parts"])


def _reason(e) -> str:
    """The provider's short explanation of an HTTP error, keys removed."""
    try:
        body = e.read().decode("utf-8", "replace")
        msg = json.loads(body).get("error", body) if body.strip().startswith("{") else body
        limit = "".join(f"[{x}] " for x in dict.fromkeys(re.findall(r'"quotaId":\s*"(\w+)"', body)))     # per minute or per day
        if isinstance(msg, dict):
            msg = msg.get("message", "")
        return limit + redact(" ".join(str(msg).split()))[:120]
    except Exception:
        return ""


CALLERS = {"groq": _groq, "gemini": _gemini}   # tests swap these for fakes


def configured() -> bool:
    return bool(env("GROQ_API_KEY") or env("GEMINI_API_KEY"))


def _parse(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    return json.loads(m.group(1) if m else text)


def ask_json(task: str, prompt: str, validate, pause: float = 0, schema: dict | None = None) -> tuple[dict, str]:
    """Return (answer, model used). Raises LLMError when every model in the chain fails."""
    errors, spare = [], None
    for step in load_json(CONFIG / "models.json")[task]:
        if spare:
            break
        name = f"{step['provider']}/{step['model']}"
        ask = prompt
        for attempt in range(TRIES):
            if spare and attempt > spare[2]:
                break
            try:
                obj = _parse(CALLERS[step["provider"]](step["model"], ask, schema=schema, heat=0.3 * attempt))
                validate(obj)
                if errors:                      # a backup answered: say why the first choice did not
                    print(redact(f"NOTE {task} used {name} after: " + " | ".join(errors[-4:])), file=sys.stderr)
                if pause:
                    time.sleep(pause)
                return obj, name
            except Usable as e:
                if spare:
                    return e.answer, name       # asked twice, right twice: good enough
                spare = (e.answer, name, attempt + 1)
                errors.append(f"{name}: {redact(e)[:160]}")
                ask = f"{prompt}\nYour last answer was good, with one thing to fix: {redact(e)[:400]}. Answer again in full."
                time.sleep(pause or 2)
            except MissingKey as e:
                errors.append(str(e))
                break
            except urllib.error.HTTPError as e:
                errors.append(f"{name}: HTTP {e.code} {_reason(e)}".strip())
                if e.code in (400, 401, 403, 404, 413):
                    break                       # bad key, retired model or too much text: try the next one
                retry_after = e.headers.get("retry-after") if e.headers else None
                if attempt < TRIES - 1:
                    time.sleep(min(float(retry_after or 0) or 20 * (attempt + 1), 60))
            except Exception as e:              # bad JSON, failed check, network
                errors.append(f"{name}: {redact(e)[:160]}")
                # The same question gets the same answer, so say what was wrong, and let the next try vary a little.
                ask = f"{prompt}\nYour last answer was refused: {redact(e)[:160]}. Fix that and answer again."
                time.sleep(2)
    if spare:
        return spare[:2]
    raise LLMError(redact("Every model failed. " + " | ".join(errors[-6:])))
