"""Rules every AI sentence and every quote must pass."""
import re

# A quote that names a date ("13th January", "yesterday") reads as stale or confusing next to the report's own dates.
DATED = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b\.?\s*\d|\d+(st|nd|rd|th)?\s+"
                   r"(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b|\b(yesterday|today|tomorrow|last week)\b", re.I)


def no_numbers(text: str, allowed: list[str]) -> None:
    t = text
    for a in allowed:
        t = re.sub(re.escape(a), "", t, flags=re.I)
    if re.search(r"\d", t):
        raise ValueError(f"AI text contains a number: {text[:80]!r}")


def short(text, words: int) -> None:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty text")
    if len(text.split()) > words:
        raise ValueError(f"text longer than {words} words")
