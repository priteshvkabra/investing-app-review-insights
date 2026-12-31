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


def plain_sentence(text: str) -> None:
    """A problem name is one plain sentence. Clipped phrases joined by commas or slashes are refused."""
    if re.search(r"[,;:/|()&]", text.replace("F&O", "")):
        raise ValueError(f"write this as one plain sentence without commas, slashes or brackets: {text[:80]!r}")
    if len(text.split()) < 3:
        raise ValueError(f"this is a label, not a sentence: {text[:80]!r}")


def sentence(text: str) -> str:
    """Capital letter first, full stop last."""
    t = " ".join(text.split()).rstrip(" .")
    return t[:1].upper() + t[1:] + "."


def uniform(text: str) -> str:
    """The same word for the same thing everywhere on the page. Only true synonyms are swapped, so the meaning stays."""
    for a, b in ((r"\b(the|this) (?:mobile |trading )?application\b", r"\1 app"), (r"\bcustomers(?! (support|service|care))", "users"), (r"\bstoploss\b|\bstop-loss\b", "stop loss")):
        text = re.sub(a, b, text, flags=re.I)
    return text[:1].upper() + text[1:]
