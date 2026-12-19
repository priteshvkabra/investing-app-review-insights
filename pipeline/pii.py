"""Remove personal details from review text before it is stored or sent to any AI.

Ported from the old phase1/pii_scrubber.py, with Indian identifiers added.
Limit: a name typed in free text is only caught after phrases like "my name is".
"""
import re

MASK = "[removed]"

_PATTERNS = [
    re.compile(r"https?://\S+|www\.\S+", re.I),                         # links
    re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"),                    # email
    re.compile(r"\b[\w.-]{2,}@(?:ok)?[a-z]{2,}\b", re.I),               # UPI ID, e.g. name@ybl
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),                              # PAN
    re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),                     # Aadhaar-like 12 digits
    re.compile(r"(?:\+?91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b"),           # Indian mobile
    re.compile(r"\b\d{9,18}\b"),                                        # account, client or order numbers
    re.compile(r"(?<!\w)@\w{3,}"),                                      # @handles
]
_NAME_AFTER = re.compile(
    r"\b(my name is|i am|i'm|this is|name:)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
)


def scrub(text: str) -> str:
    if not text:
        return ""
    out = text
    for pat in _PATTERNS:
        out = pat.sub(MASK, out)
    out = _NAME_AFTER.sub(lambda m: f"{m.group(1)} {MASK}", out)
    return out
