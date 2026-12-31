"""Keep keys out of anything we save, print or email.

An error from a failed web call can contain the request's own headers, and so
the key. Every error passes through `redact` before it leaves the run.
"""
import os
import re

SECRET_ENV = ("GROQ_API_KEY", "GEMINI_API_KEY", "SMTP_PASSWORD", "BREVO_API_KEY")
KEY_SHAPES = re.compile(r"gsk_[A-Za-z0-9]{10,}|AIza[0-9A-Za-z_\-]{20,}|xkeysib-[A-Za-z0-9\-]{10,}")


def env(name: str) -> str:
    """A key as saved in GitHub Secrets, without stray spaces or line breaks from pasting."""
    return (os.environ.get(name) or "").strip()


def redact(text) -> str:
    text = str(text)
    for name in SECRET_ENV:
        raw = os.environ.get(name) or ""
        for value in {raw, raw.strip()}:
            if len(value) >= 8:
                text = text.replace(value, "[hidden]")
    return re.sub(r"\borg_\w+", "[account]", KEY_SHAPES.sub("[hidden]", text))
