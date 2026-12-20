"""Stage 3: turn labelled reviews into the weekly pulse.

Code does: every count and share, picking quotes, the spot check.
AI does: plain-language summaries and product ideas, with no numbers allowed.
"""
import random
import re
from collections import Counter

from pipeline import classify, llm, signals
from pipeline.metrics import ist_day

COMPLAINT = {"complaint", "mixed"}


# ---------- numbers (code only) ----------

def category_table(rows: list[dict], labels: dict) -> list[dict]:
    cats = classify.categories()["categories"]
    drag = signals.rating_drag(rows, labels, [c["key"] for c in cats])
    lab_rows = [(r, labels[r["id"]]) for r in rows if r["id"] in labels and classify.eligible(r)]
    all_complaints = sum(1 for _, l in lab_rows if l["feeling"] in COMPLAINT) or 1
    out = []
    for c in cats:
        mine = [(r, l) for r, l in lab_rows if l["category"] == c["key"]]
        comp = [(r, l) for r, l in mine if l["feeling"] in COMPLAINT]
        topics = Counter(l["topic"] for _, l in comp).most_common(3)
        out.append({
            "key": c["key"], "name": c["name"],
            "mentions": len(mine),
            "complaints": len(comp),
            "praise": sum(1 for _, l in mine if l["feeling"] == "praise"),
            "complaint_share": round(len(comp) / all_complaints, 3),
            "happy_complaints": sum(1 for r, _ in comp if r["stars"] >= 4),
            "rating_drag": drag[c["key"]],
            "topics": [{"topic": t, "count": n} for t, n in topics if n >= 2],
        })
    return out


def top_pains(table: list[dict], n: int = 3) -> list[dict]:
    ranked = sorted((c for c in table if c["key"] != "other" and c["complaints"] >= 3),
                    key=lambda c: (-c["complaints"], c["key"]))
    return ranked[:n]


def launch_table(rows, labels, launches: list[str]) -> list[dict]:
    out = []
    for name in launches + ["other ai tool"]:
        mine = [(r, labels[r["id"]]) for r in rows
                if r["id"] in labels and labels[r["id"]]["category"] == "launches"
                and labels[r["id"]]["topic"] == name.lower()]
        if mine or name != "other ai tool":
            out.append({"name": name, "mentions": len(mine),
                        "praise": sum(1 for _, l in mine if l["feeling"] == "praise"),
                        "complaints": sum(1 for _, l in mine if l["feeling"] in COMPLAINT)})
    return out


# ---------- quotes (code picks, so they are always word for word) ----------

# A quote that names a date ("13th January", "yesterday") reads as stale or confusing next to the report's own dates.
_DATED = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b\.?\s*\d|\d+(st|nd|rd|th)?\s+"
                    r"(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\b|\b(yesterday|today|tomorrow|last week)\b", re.I)


def pick_quote(rows, labels, category: str) -> dict | None:
    cands = []
    for r in rows:
        lab = labels.get(r["id"])
        if not lab or lab["category"] != category or lab["feeling"] not in COMPLAINT:
            continue
        words = len(r["text"].split())
        if 8 <= words <= 30 and "[removed]" not in r["text"] and signals.safe_quote(r["text"]) \
                and not _DATED.search(r["text"]):
            cands.append(r)
    if not cands:
        return None
    # A pure complaint shows the pain best; a "mixed" review often opens with praise.
    best = sorted(cands, key=lambda r: (labels[r["id"]]["feeling"] != "complaint", -r["thumbs"],
                                        abs(len(r["text"].split()) - 22), r["at"]))[0]
    return {"text": best["text"], "stars": best["stars"], "day": ist_day(best["at"])}


def verify_quotes(quotes: list[str], store: dict) -> None:
    """The trust rule: every quote must exist word for word in the fetched reviews."""
    texts = {r["text"] for r in store.values()}
    for q in quotes:
        if q not in texts:
            raise ValueError(f"Quote not found word for word in the reviews: {q[:60]!r}")


# ---------- AI writing (no numbers allowed) ----------

def _no_numbers(text: str, allowed: list[str]) -> None:
    t = text
    for a in allowed:
        t = re.sub(re.escape(a), "", t, flags=re.I)
    if re.search(r"\d", t):
        raise ValueError(f"AI text contains a number: {text[:80]!r}")


def _short(text, words=32):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty text")
    if len(text.split()) > words:
        raise ValueError(f"text longer than {words} words")


def samples(rows, labels, category, n=12):
    pick = [r for r in rows if labels.get(r["id"], {}).get("category") == category
            and labels[r["id"]]["feeling"] in COMPLAINT]
    pick.sort(key=lambda r: (-r["thumbs"], r["at"]), reverse=False)
    return [r["text"][:300] for r in pick[:n]]


def write(app: dict, rows, labels, pains, spike, spike_rows=None) -> tuple[dict, str]:
    blocks = []
    for p in pains:
        topics = ", ".join(t["topic"] for t in p["topics"]) or "various"
        quotes = "\n".join(f"  - {s}" for s in samples(rows, labels, p["key"]))
        blocks.append(f'Pain point key "{p["key"]}" ({p["name"]}). Common topics: {topics}.\n  Reviews:\n{quotes}')
    spike_block = "None."
    if spike:
        texts = [r["text"][:300] for r in (spike_rows or rows) if ist_day(r["at"]) == spike["day"]
                 and labels.get(r["id"], {}).get("feeling") in COMPLAINT][:15]
        spike_block = f"Unusual day {spike['day']}. Complaints that day:\n" + "\n".join(f"  - {t}" for t in texts)

    prompt = f"""You are a senior product manager at {app['name']}, an Indian investing app, writing for your team.
Below are the week's top user pain points from Play Store reviews, and any unusual day.

{chr(10).join(blocks)}

Spike: {spike_block}

Write in simple, calm English. Strict rules:
- Use no digits and no numbers of any kind. Counts are shown separately.
- Do not quote reviews or name people. Do not invent facts that the reviews do not support.
- Each "summary": one sentence, at most 22 words, saying what users are actually running into.
- Each "idea": one concrete product fix the team could ship, at most 16 words, starting with a verb.
- "headline": one sentence, at most 22 words, the single most important thing this week.
- "ideas": two or three product ideas for the whole app, each with a "title" (at most 8 words) and "why" (at most 16 words).
- "spike_summary": one sentence on what went wrong on the unusual day, or "" if there is none.

Return only JSON:
{{"headline": "...", "pains": [{{"key": "...", "summary": "...", "idea": "..."}}], "ideas": [{{"title": "...", "why": "..."}}], "spike_summary": "..."}}
"""
    allowed = app.get("launches", []) + [app["name"]]
    keys = [p["key"] for p in pains]

    def validate(obj):
        _short(obj.get("headline"), 22)
        _no_numbers(obj["headline"], allowed)
        got = [p.get("key") for p in obj.get("pains", [])]
        if got != keys:
            raise ValueError(f"pains must be {keys} in order, got {got}")
        for p in obj["pains"]:
            _short(p.get("summary"), 22); _short(p.get("idea"), 16)
            _no_numbers(p["summary"], allowed); _no_numbers(p["idea"], allowed)
        ideas = obj.get("ideas", [])
        if not 2 <= len(ideas) <= 3:
            raise ValueError("need two or three ideas")
        for i in ideas:
            _short(i.get("title"), 8); _short(i.get("why"), 16)
            _no_numbers(i["title"], allowed); _no_numbers(i["why"], allowed)
        s = obj.get("spike_summary", "")
        if spike:
            _short(s, 22); _no_numbers(s, allowed)

    return llm.ask_json("write", prompt, validate)


# ---------- spot check (for the reliability gate) ----------

def spot_check(app, rows, labels, seed: str, n: int = 50, stability: bool = True) -> str:
    pool = [r for r in rows if r["id"] in labels and classify.eligible(r)]
    pick = random.Random(seed).sample(pool, min(n, len(pool)))
    agree, fresh = None, {}
    if stability:   # label the same reviews again, ignoring the cache, to measure stability
        try:
            for i in range(0, len(pick), classify.BATCH):
                new, _ = classify.label_batch(app, pick[i:i + classify.BATCH])
                fresh.update({x["id"]: x for x in new})
            agree = sum(1 for r in pick if fresh[r["id"]]["category"] == labels[r["id"]]["category"])
        except Exception as e:
            print(f"Stability re-label skipped: {e}")
    lines = [f"# Category spot check: {app['name']}", "",
             f"{len(pick)} random reviews from the week to {seed}. Mark each row right or wrong; the target is at least 45 of 50.", ""]
    if agree is not None:
        lines += [f"Stability: labelling the same {len(pick)} reviews again gave the same category for {agree} of {len(pick)}.", ""]
    lines += ["| # | Stars | Review | Category | Feeling | Topic | Right? |", "|---|---|---|---|---|---|---|"]
    names = {c["key"]: c["name"] for c in classify.categories()["categories"]}
    for i, r in enumerate(pick, 1):
        lab = labels[r["id"]]
        text = r["text"].replace("|", "/").replace("\n", " ")
        text = text if len(text) <= 160 else text[:157] + "..."
        lines.append(f"| {i} | {r['stars']} | {text} | {names[lab['category']]} | {lab['feeling']} | {lab['topic']} | |")
    return "\n".join(lines) + "\n"
