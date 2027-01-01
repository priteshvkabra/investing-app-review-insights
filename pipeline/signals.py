"""Signals computed in code only, no AI: campaigns, duplicates, rating drag,
rival mentions and how fast each company replies to bad reviews."""
import hashlib
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median

CAMPAIGN_SHARE = 0.03      # share of 6+ word reviews repeated word for word. Real apps: 0% in Dec 2026; Dhan: 3% to 24%
CAMPAIGN_WORDS = 6         # shorter texts ("very good app") repeat naturally, so they are left out
REPLY_GRACE_DAYS = 3       # a review from yesterday has not had a fair chance of a reply yet

_PROFANITY = re.compile(
    r"\b(f+u+c+k\w*|shit\w*|bitch\w*|bastard\w*|asshole\w*|dick\w*|chutiy\w*|madarchod\w*|bhenchod\w*|"
    r"behenchod\w*|gandu\w*|harami\w*|bsdk|mc|bc|lodu\w*|randi\w*)\b", re.I)
_PAIR = re.compile(r"\b([A-Z][a-z]{2,})\s([A-Z][a-z]{2,})\b")
_COMMON = set("""app apps very good bad worst best nice great awesome excellent poor super customer care support service
mutual fund funds please team account accounts stock stocks market markets option options chain charges charge the this
that not working work worked money bank banking trading trade trader investment investing invest platform experience
user users interface update new old easy simple useful thank thanks sir madam hello dear kindly why what when how
groww zerodha kite angel one upstox dhan google play store india indian rupee rupees amazing love like""".split())
_SWITCH = re.compile(
    r"\b(switch(ed|ing)?|shift(ed|ing)?\s+(to|from)|mov(ed|ing)\s+(to|from)|came\s+from|coming\s+from|"
    r"migrat\w*|better\s+(\w+\s+){0,3}than|compared?\s+to|transfer(red)?\s+(my\s+)?(shares|holdings|stocks|portfolio)|"
    r"clos(e|ed|ing)\s+my\s+account|leav(e|ing)\s+for)\b", re.I)


def normalise(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split())


def words(text: str) -> int:
    return len([w for w in text.split() if w != "[removed]"])


def campaign(rows: list[dict]) -> dict:
    """Share of longer reviews whose exact text appears more than once. Copy-paste is the campaign tell."""
    texts = [normalise(r["text"]) for r in rows if words(r["text"]) >= CAMPAIGN_WORDS]
    if len(texts) < 30:
        return {"flag": False, "duplicate_share": None}
    counts = Counter(texts)
    share = sum(c for c in counts.values() if c > 1) / len(texts)
    return {"flag": share >= CAMPAIGN_SHARE, "duplicate_share": round(share, 4)}


def dedupe(rows) -> list[dict]:
    """Keep the first review of each repeated text, so copy-paste cannot tilt the topics."""
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: (r["at"], r["id"])):
        key = normalise(r["text"])
        if key and key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def in_sample(review_id: str, rate: float) -> bool:
    """A stable random sample: the same review is always in or out at the same rate."""
    return rate >= 1 or int(hashlib.sha256(review_id.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < rate


def safe_quote(text: str) -> bool:
    """The site is public: no abuse and nothing that looks like a person's name."""
    if "**" in text:                # swearing that the writer or the Play Store masked
        return False
    if _PROFANITY.search(text):
        return False
    # Two capitalised words in a row, neither of them a common word, looks like a name ("Ravi Kumar").
    return not any(a.lower() not in _COMMON and b.lower() not in _COMMON for a, b in _PAIR.findall(text))


def _mean(rows: list[dict], weights: dict) -> float:
    return sum(r["stars"] * weights.get(r["id"], 1) for r in rows) / sum(weights.get(r["id"], 1) for r in rows)


def star_cost(mine: list[dict], rest: list[dict], weights: dict) -> float | None:
    """(Share of reviews in `mine`) x (average of the rest - average of `mine`), with sampled reviews weighted back."""
    if len(mine) < 5 or not rest:
        return None
    a, b = (sum(weights.get(r["id"], 1) for r in part) for part in (mine, rest))
    return round(a / (a + b) * (_mean(rest, weights) - _mean(mine, weights)), 3)


def rating_drag(rows: list[dict], labels: dict, keys: list[str], weights: dict | None = None) -> dict:
    """How many stars each topic costs: (its share of reviews) x (other reviews' average - its average).
    0.10 means the app's average would be about 0.10 higher if that topic's reviews scored like the rest."""
    lab = [(r, labels[r["id"]]) for r in rows if r["id"] in labels]
    return {key: star_cost([r for r, l in lab if l["category"] == key], [r for r, l in lab if l["category"] != key], weights or {})
            for key in keys}


def _alias_pattern(aliases: list[str]) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(re.escape(a) for a in aliases) + r")\b", re.I)


def rival_mentions(rows: list[dict], app: dict, apps: list[dict]) -> list[dict]:
    """Reviews of `app` that name a rival; the switching ones are where users explain a move."""
    out = []
    for rival in apps:
        if rival["key"] == app["key"]:
            continue
        pat = _alias_pattern(rival["aliases"])
        hits = [r for r in rows if pat.search(r["text"])]
        if not hits:
            continue
        switching = [r for r in hits if _SWITCH.search(r["text"])]
        quotes = [r for r in sorted(switching or hits, key=lambda r: (-r["thumbs"], r["at"]))
                  if 8 <= words(r["text"]) <= 40 and "[removed]" not in r["text"] and safe_quote(r["text"])][:2]
        out.append({"rival": rival["key"], "name": rival["name"], "reviews": len(hits), "switching": len(switching),
                    "quotes": [{"text": q["text"], "stars": q["stars"], "day": q["at"][:10]} for q in quotes]})
    return sorted(out, key=lambda x: -x["reviews"])


def replies(rows: list[dict], end_day: str) -> dict:
    """Share of 1 and 2 star reviews the company replied to, and the median time to reply."""
    cutoff = (datetime.fromisoformat(end_day) - timedelta(days=REPLY_GRACE_DAYS - 1)).strftime("%Y-%m-%d")
    bad = [r for r in rows if r["stars"] <= 2 and "replied" in r and r["at"][:10] < cutoff]
    if len(bad) < 10:
        return {"reviews": len(bad), "rate": None, "median_hours": None}
    done = [r for r in bad if r["replied"]]
    hours = []
    for r in done:
        if r.get("replied_at"):
            t0 = datetime.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            t1 = datetime.strptime(r["replied_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            hours.append(max(0.0, (t1 - t0).total_seconds() / 3600))
    return {"reviews": len(bad), "rate": round(len(done) / len(bad), 4),
            "median_hours": round(median(hours), 1) if hours else None}
