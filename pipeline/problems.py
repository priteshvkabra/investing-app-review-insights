"""Stage 3: find the exact problems, such as "Brother and sister option removed".

Broad topics ("Features and design: 53 complaints") do not tell a product team what to fix.
AI does: names each problem, suggests one fix, and says which reviews describe it. A second
pass re-reads every match and drops the wrong ones.
Code does: every count, the order, the signal strength, and picking the quote.
"""
import re
from datetime import date, timedelta

from pipeline import llm, signals
from pipeline.metrics import ist_day
from pipeline.textrules import DATED, no_numbers, short

COMPLAINT = {"complaint", "mixed"}
MIN_REVIEWS = 3       # fewer than this in 4 weeks is one person's bad day, not a problem to report
MAX_PROBLEMS = 10
STRONG, MEDIUM = 20, 10


# ---------- AI: name the problems, then check every match ----------

def _listing(rows, ids) -> str:
    return "\n".join(f"{i} ({r['stars']} stars): {' '.join(r['text'].split())[:220]}" for i, r in zip(ids, rows))


def group_prompt(app: dict, rows: list[dict], ids: list[str]) -> str:
    return f"""You are a senior product manager at {app['name']}, an Indian investing app.
Below are its unhappy Play Store reviews from the last 4 weeks. Some are in Hinglish or Hindi.

Find the exact problems users describe, so an engineer would know where to look.
- Good names: "Brother and sister option removed", "App does not open on tablets", "Withdrawals take too long".
- Bad names: "Features and design", "Bad experience", "App issues". Never use a broad topic as a name.
- If something was removed, broke suddenly or changed in an update, give it its own problem.
- Keep different problems apart: "Charts do not load" and "App hangs" are two problems.
- Give at most {MAX_PROBLEMS} problems, each described by at least {MIN_REVIEWS} reviews. Fewer is fine.
- "reviews": the id of every review that clearly describes that problem. A review may be in two problems. Leave vague reviews out.
- "name": at most 9 words, simple English, no digits, no names of people.
- "idea": one concrete fix the team could ship, at most 16 words, starting with a verb, no digits.

Return only JSON:
{{"problems": [{{"name": "...", "idea": "...", "reviews": ["r1", "r2"]}}]}}

Reviews:
{_listing(rows, ids)}
"""


def check_prompt(app: dict, found: list[dict], by_id: dict) -> str:
    blocks = "\n\n".join(f'Problem "p{n}": {p["name"]}\n{_listing([by_id[i] for i in p["reviews"]], p["reviews"])}'
                         for n, p in enumerate(found, 1))
    return f"""Check this sorting of {app['name']} Play Store reviews. Each problem is followed by the reviews placed under it.
For each problem, list the ids of reviews that do NOT clearly describe that exact problem. Use an empty list if all are right.

{blocks}

Return only JSON with one entry for every problem:
{{"wrong": {{"p1": [], "p2": ["r7"]}}}}
"""


def _validate_groups(ids: list[str], allowed: list[str]):
    known = set(ids)

    def validate(obj):
        got = obj.get("problems")
        if not isinstance(got, list) or len(got) > MAX_PROBLEMS:
            raise ValueError("problems must be a list of at most ten")
        if not got and len(ids) >= 30:
            raise ValueError("no problems found in many unhappy reviews")
        names = [str(p.get("name", "")).strip().lower() for p in got]
        if len(set(names)) != len(names):
            raise ValueError("two problems share a name")
        for p in got:
            short(p.get("name"), 9); no_numbers(p["name"], allowed)
            short(p.get("idea"), 16); no_numbers(p["idea"], allowed)
            if not isinstance(p.get("reviews"), list) or not set(p["reviews"]) <= known:
                raise ValueError(f"unknown review ids under {p['name']!r}")
    return validate


def _validate_check(found: list[dict]):
    def validate(obj):
        wrong = obj.get("wrong")
        if not isinstance(wrong, dict) or set(wrong) != {f"p{n}" for n in range(1, len(found) + 1)}:
            raise ValueError("need one entry for every problem")
        for n, p in enumerate(found, 1):
            if not isinstance(wrong[f"p{n}"], list) or not set(wrong[f"p{n}"]) <= set(p["reviews"]):
                raise ValueError(f"p{n} lists reviews that were not under it")
    return validate


def group(app: dict, rows: list[dict]) -> tuple[list[dict], set]:
    """[{name, idea, reviews: [review, ...]}], plus the models used."""
    if len(rows) < MIN_REVIEWS:
        return [], set()
    ids = [f"r{i}" for i in range(1, len(rows) + 1)]
    by_id = dict(zip(ids, rows))
    obj, m1 = llm.ask_json("problems", group_prompt(app, rows, ids),
                           _validate_groups(ids, app.get("launches", []) + [app["name"]]))
    found = [{"name": p["name"].strip(), "idea": p["idea"].strip(), "reviews": list(dict.fromkeys(p["reviews"]))}
             for p in obj["problems"]]
    found = [p for p in found if len(p["reviews"]) >= MIN_REVIEWS]
    if not found:
        return [], {m1}
    chk, m2 = llm.ask_json("check", check_prompt(app, found, by_id), _validate_check(found))
    for n, p in enumerate(found, 1):
        wrong = set(chk["wrong"][f"p{n}"])
        p["reviews"] = [by_id[i] for i in p["reviews"] if i not in wrong]
    return found, {m1, m2}


# ---------- code: count, order, quote ----------

def weekly_counts(rows: list[dict], end_day: str) -> list[int]:
    """Reviews in each of the last 4 weeks, oldest first. end_day is the last day of this week."""
    end, out = date.fromisoformat(end_day), [0, 0, 0, 0]
    for r in rows:
        back = (end - date.fromisoformat(ist_day(r["at"]))).days // 7
        if 0 <= back < 4:
            out[3 - back] += 1
    return out


def signal(total: int) -> str:
    return "strong" if total >= STRONG else "medium" if total >= MEDIUM else "early"


def rise(weeks: list[int]) -> float:
    """How far this week is above a usual week. Dividing by the square root stops small, jumpy counts from winning."""
    usual = sum(weeks[:3]) / 3
    return (weeks[3] - usual) / (usual + 1) ** 0.5


def rising(weeks: list[int]) -> bool:
    return weeks[3] >= MIN_REVIEWS and rise(weeks) >= 1


def pick_quote(rows: list[dict], end_day: str) -> dict | None:
    """A real review, word for word. This week's first, then unhappy ones, then those any reader of the
    English page can read, then the most liked, then a readable length."""
    week = (date.fromisoformat(end_day) - timedelta(days=6)).isoformat()
    ok = [r for r in rows if 7 <= len(r["text"].split()) <= 30 and "[removed]" not in r["text"]
          and signals.safe_quote(r["text"]) and not DATED.search(r["text"])]
    if not ok:
        return None
    best = min(ok, key=lambda r: (ist_day(r["at"]) < week, r["stars"] >= 4, bool(re.search("[\u0900-\u0DFF]", r["text"])), -r["thumbs"],
                                  abs(len(r["text"].split()) - 14), r["at"]))
    return {"text": best["text"], "stars": best["stars"], "day": ist_day(best["at"])}


def tally(found: list[dict], end_day: str) -> list[dict]:
    """Counts for the page. Rising problems come first, fastest first; then the rest, biggest first."""
    rows = []
    for p in found:
        weeks = weekly_counts(p["reviews"], end_day)
        if sum(weeks) >= MIN_REVIEWS:
            rows.append(({"name": p["name"], "idea": p["idea"], "weeks": weeks, "reviews": sum(weeks),
                          "signal": signal(sum(weeks)), "rising": rising(weeks)}, p["reviews"]))
    rows.sort(key=lambda x: (not x[0]["rising"], -rise(x[0]["weeks"]) if x[0]["rising"] else 0, -x[0]["reviews"], x[0]["name"]))
    used = set()                       # one review can be in two problems, but its quote shows only once
    for p, reviews in rows:
        p["quote"] = pick_quote([r for r in reviews if r["text"] not in used], end_day)
        if p["quote"]:
            used.add(p["quote"]["text"])
    return [p for p, _ in rows]


def bad_days(report: dict, found: list[dict]) -> dict | None:
    """The days when stars dropped, and which of the problems above people reported on them."""
    days = [u for u in report["unusual_days"] if any("star" in why for why in u["reasons"])]
    if not days:
        return None
    dates = {u["day"] for u in days}
    seen = [{"name": p["name"], "reviews": sum(ist_day(r["at"]) in dates for r in p["reviews"])} for p in found]
    return {"days": sorted(dates),
            "one_star_share": round(sum(u["stars"]["1"] for u in days) / sum(u["reviews"] for u in days), 3),
            "usual_share": report["baseline"]["one_star_share"],
            "problems": sorted((p for p in seen if p["reviews"] >= MIN_REVIEWS), key=lambda p: (-p["reviews"], p["name"]))[:3]}


def find(app: dict, rows: list[dict], labels: dict) -> tuple[list[dict], set]:
    unhappy = sorted((r for r in rows if labels.get(r["id"], {}).get("feeling") in COMPLAINT),
                     key=lambda r: (r["at"], r["id"]))
    return group(app, unhappy)
