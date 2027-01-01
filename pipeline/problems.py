"""The exact problems behind the complaints.

The AI only picks problems for each review, from the fixed list in config/problems.json, while it
labels the review (classify.py). So the names never change from week to week, and no extra AI calls
are needed. Everything here is code: counting, ordering, trends, app versions and quotes.
"""
import re
from collections import Counter
from datetime import date, timedelta

from pipeline import signals
from pipeline.metrics import ist_day
from pipeline.paths import CONFIG, load_json
from pipeline.present import day_list, join, pct
from pipeline.textrules import DATED

COMPLAINT = {"complaint", "mixed"}
NEW = "new"          # the AI's mark for a clear problem that is not on the list
MIN_REVIEWS = 3      # fewer reviews than this is one person's bad day, not a problem
STRONG, FAIR = 20, 10
SHOWN = 10           # most problems on the page; more than that is noise
GROWING = 5          # a problem needs this many reviews this week before it can be called growing
GROUP, LINK, CLEAR = 20, 5, 2.58     # app versions: smallest group, fewest complaints, and 99% confidence


def listed() -> dict:
    """{key: {name, about}} in list order."""
    return {p["key"]: p for p in load_json(CONFIG / "problems.json")["problems"]}


def version() -> int:
    return load_json(CONFIG / "problems.json")["version"]


def unhappy(rows: list[dict], labels: dict) -> list[dict]:
    return sorted((r for r in rows if labels.get(r["id"], {}).get("feeling") in COMPLAINT), key=lambda r: (r["at"], r["id"]))


def weekly_counts(rows: list[dict], end_day: str) -> list[int]:
    """Reviews in each of the last 4 weeks, oldest first. end_day is the last day of this week."""
    end, out = date.fromisoformat(end_day), [0, 0, 0, 0]
    for r in rows:
        back = (end - date.fromisoformat(ist_day(r["at"]))).days // 7
        if 0 <= back < 4:
            out[3 - back] += 1
    return out


def signal(total: int) -> str:
    return "strong" if total >= STRONG else "fair" if total >= FAIR else "early"


def trend(weeks: list[int]) -> str:
    """This week against the 3 weeks before. Dividing by the square root stops small, jumpy counts from winning."""
    now, before = weeks[3], weeks[:3]
    if now >= MIN_REVIEWS and not sum(before):
        return "new"
    usual = sum(before) / 3
    size = (now - usual) / (usual + 1) ** 0.5
    if now >= GROWING and now > max(before) and size >= 1:
        return "growing"
    return "falling" if now < min(before) and size <= -1 else "steady"


def pick_quote(rows: list[dict], end_day: str, shared: set, used: set) -> dict | None:
    """A real review, word for word. Those about this problem only come first, then this week's, then unhappy
    ones, then those any reader of the English page can read, then a readable length, then the most liked. No quote shows twice."""
    week = (date.fromisoformat(end_day) - timedelta(days=6)).isoformat()
    ok = [r for r in rows if 8 <= len(r["text"].split()) <= 30 and "[removed]" not in r["text"] and r["id"] not in used
          and signals.safe_quote(r["text"]) and not DATED.search(r["text"])]
    if not ok:
        return None
    best = min(ok, key=lambda r: (r["id"] in shared, ist_day(r["at"]) < week, r["stars"] >= 4, bool(re.search("[\u0900-\u0DFF]", r["text"])),
                                  abs(len(r["text"].split()) - 18) // 6, -r["thumbs"], r["at"]))
    used.add(best["id"])
    return {"text": best["text"], "stars": best["stars"], "day": ist_day(best["at"])}


def _release(r: dict) -> str | None:
    """"3.12.1" and "3.12.0" are the same release, 3.12."""
    m = re.match(r"(\d+\.\d+)", r.get("version") or "")
    return m and m.group(1)


def app_version(mine: list[dict], everyone: list[dict], store: dict) -> dict | None:
    """The release most of this problem's reviews came from, but only when its users clearly report it more often than
    users of other releases in the same days. A strong clue, not proof, so the page says "mostly on", never "caused by"."""
    counts = Counter(filter(None, map(_release, mine)))
    if not counts:
        return None
    release, _ = counts.most_common(1)[0]
    days = [ist_day(r["at"]) for r in store.values()]
    first = min(ist_day(r["at"]) for r in store.values() if _release(r) == release)
    ids = {r["id"] for r in mine}
    rows = [r for r in everyone if _release(r) and ist_day(r["at"]) >= first]        # the same days for both groups
    on, other = [r for r in rows if _release(r) == release], [r for r in rows if _release(r) != release]
    a, b = sum(r["id"] in ids for r in on), sum(r["id"] in ids for r in other)
    if a < LINK or a <= b or min(len(on), len(other)) < GROUP:
        return None
    p, q, all_ = a / len(on), b / len(other), (a + b) / len(rows)
    if p < 2 * q or (p - q) / (all_ * (1 - all_) * (1 / len(on) + 1 / len(other))) ** 0.5 < CLEAR:
        return None
    known = date.fromisoformat(first) - date.fromisoformat(min(days)) >= timedelta(days=7)     # older than our data: say nothing
    return {"version": release, "share": round(p, 4), "other_share": round(q, 4), "first_seen": first if known else None}


def tally(rows: list[dict], labels: dict, weights: dict, end_day: str, everyone: list[dict], store: dict) -> tuple[list[dict], dict, dict]:
    """(the problems for the page, every problem's share for comparing apps, reviews that fit nothing on the list).
    The biggest come first. A new or growing one is never cut."""
    bad = unhappy(rows, labels)
    everything = sum(weights[r["id"]] for r in bad) or 1
    groups: dict[str, list] = {k: [] for k in [*listed(), NEW]}
    for r in bad:
        for k in labels[r["id"]].get("problems") or []:
            if k in groups:
                groups[k].append(r)
    shared, used, out = {i for i, n in Counter(r["id"] for g in groups.values() for r in g).items() if n > 1}, set(), []
    share = lambda group: round(sum(weights[r["id"]] for r in group) / everything, 4)
    for key, p in listed().items():
        mine = groups[key]
        if len(mine) < MIN_REVIEWS:
            continue
        weeks, ids = weekly_counts(mine, end_day), {r["id"] for r in mine}
        out.append({"key": key, "name": p["name"], "weeks": weeks, "complaints": len(mine), "signal": signal(len(mine)),
                    "trend": trend(weeks), "complaint_share": share(mine),
                    "happy_complaints": sum(r["stars"] >= 4 for r in mine),
                    "rating_drag": signals.star_cost(mine, [r for r in rows if r["id"] not in ids], weights),
                    "version": app_version(mine, everyone, store), "reviews": mine})
    rising = lambda p: p["trend"] in ("new", "growing")
    out = sorted(out, key=lambda p: (not rising(p), -p["complaints"], p["name"]))[:SHOWN]
    out.sort(key=lambda p: (-p["complaints"], p["name"]))
    for p in out:
        p["quote"] = pick_quote(p["reviews"], end_day, shared, used)
    unlisted = {"complaints": len(groups[NEW]), "quote": pick_quote(groups[NEW], end_day, set(), used)}
    return out, {k: share(groups[k]) for k in listed()}, unlisted


def ideas(problems: list[dict], n: int = 3) -> list[dict]:
    """Fixes beyond the top 3 problems, which already show theirs. New and growing problems first, then the biggest."""
    top = sorted((p for p in problems[3:] or problems if p.get("idea")),
                 key=lambda p: (p["trend"] not in ("new", "growing"), -p["complaints"], p["name"]))[:n]
    return [{"title": p["idea"].rstrip("."), "why": f"{p['complaints']} reviews in the last 4 weeks say: “{p['name']}.”"} for p in top]


def unusual(report: dict, problems: list[dict]) -> dict | None:
    """Every unusual day of the week in one card: what was unusual, and what users reported on those days.
    It is None only when no day was unusual, so the page, the PDF and the email always agree."""
    days = report["unusual_days"]
    if not days:
        return None
    low = [u for u in days if any("star" in why or "rating" in why for why in u["reasons"])]
    busy = [u for u in days if any("reviews vs usual" in why for why in u["reasons"])]
    on = lambda part: "" if len(part) == len(days) else f"On {day_list([u['day'] for u in part])}: "      # named only when it was not all of them
    reasons, summary, dates = [], [], {u["day"] for u in days}
    if low:
        share = sum(u["stars"]["1"] for u in low) / sum(u["reviews"] for u in low)
        reasons.append(f"{on(low)}{pct(share)} of reviews gave 1 star. The usual share is {pct(report['baseline']['one_star_share'])}.")
    if busy:
        reasons.append(f"{on(busy)}{sum(u['reviews'] for u in busy):,} reviews came in. The usual number is {sum(u['usual_reviews'] for u in busy):,}.")
        happy = sum(u["stars"]["4"] + u["stars"]["5"] for u in busy) / sum(u["reviews"] for u in busy)
        if not low:
            summary.append(f"{pct(happy)} of these reviews gave 4 or 5 stars.")
        if ((report.get("signals") or {}).get("campaign") or {}).get("flag"):
            summary.append("Some reviews repeat the same words, so this may be a review campaign.")
    seen = sorted(((sum(ist_day(r["at"]) in dates for r in p["reviews"]), p["name"]) for p in problems), key=lambda x: (-x[0], x[1]))
    common = [f"“{name}” ({n} reviews)" for n, name in seen if n >= MIN_REVIEWS][:2]
    summary.append(("The most common complaint was " if len(common) == 1 else "The most common complaints were ") + join(common) + "." if common
                   else "No single problem stood out.")
    return {"label": day_list(sorted(dates)), "reasons": reasons, "summary": " ".join(summary), "top_categories": []}
