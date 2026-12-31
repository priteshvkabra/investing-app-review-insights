"""Stage 3: find the exact problems, such as "Brother and sister option removed".

Broad topics ("Features and design: 53 complaints") do not tell a product team what to fix.
AI does three small jobs, because one big job made it merge different problems and skip small ones:
  1. read all unhappy reviews, topic by topic, and name the problems, with one suggested fix each;
     code refuses an answer that leaves out a topic with several complaints
  2. go through the reviews in small batches and say which problems each one describes;
     reviews that fit nowhere go through 1 and 2 once more, so a missed problem still gets a name
  3. re-read every match and drop the wrong ones
Code does: every count, the order, the signal strength, and picking the quote.
"""
import re
from datetime import date, timedelta

from pipeline import llm, signals
from pipeline.metrics import ist_day
from pipeline.textrules import DATED, no_numbers, short

COMPLAINT = {"complaint", "mixed"}
MIN_REVIEWS = 3       # fewer than this in 4 weeks is one person's bad day, not a problem to report
MAX_PROBLEMS = 16
MUST_NAME = 5        # a topic with this many complaints must get at least one problem
BATCH = 50           # reviews sorted per call
PAUSE = 7            # seconds between calls, to stay under the free requests-per-minute limits
STRONG, MEDIUM = 20, 10


# ---------- AI: name, sort, check ----------

def _listing(rows, ids) -> str:
    return "\n".join(f"{i} ({r['stars']} stars): {' '.join(r['text'].split())[:240]}" for i, r in zip(ids, rows))


def _by_topic(rows: list[dict], labels: dict) -> dict:
    topics = {}
    for r in rows:
        topics.setdefault(labels[r["id"]]["category"], []).append(r)
    return dict(sorted(topics.items(), key=lambda x: (x[0] == "other", -len(x[1]), x[0])))


def name_prompt(app: dict, topics: dict, must: list[str], known: list[dict]) -> str:
    listed = "; ".join(p["name"] for p in known)
    second = f"""These problems are already listed, and none of the reviews below fit them: {listed}.
Name only further problems. Do not repeat or reword a listed one. If there are none, return an empty list.
""" if known else ""
    needed = f"""- These topics have many complaints, so each needs at least one problem: {", ".join(must)}.
""" if must else ""
    n, blocks = 0, []
    for topic, rows in topics.items():
        blocks.append(f"Topic: {topic}\n" + _listing(rows, [f"r{n + k}" for k in range(1, len(rows) + 1)]))
        n += len(rows)
    return f"""You are a senior product manager at {app['name']}, an Indian investing app.
Below are its unhappy Play Store reviews from the last 4 weeks, grouped by topic. Some are in Hinglish or Hindi.

{second}Go through every topic and list the exact problems users describe, so an engineer would know where to look.
- A good name says what goes wrong and where, such as "Nominee cannot be changed" or "Dark mode resets after every update".
- A bad name is a broad topic or a feeling, such as "Features and design", "Bad experience" or "App issues".
- Different fix means different problem. If two complaints would need different fixes or go to different teams, list them
  separately. Never join two problems with "and" to save space.
- If something was removed, broke suddenly or changed in an update, give it its own problem.
{needed}- Include small problems too: anything at least {MIN_REVIEWS} different reviews describe. List at most {MAX_PROBLEMS}.
- "topic": the topic it belongs to, copied from the headings.
- "name": at most 8 words, simple English, no digits, no names of people. It must say what goes wrong: "New menu hides the
  order button", never just the area, such as "New menu and layout".
- "covers": at most 25 words saying what belongs here and what does not.
- "idea": one concrete fix the team could ship, at most 14 words, starting with a verb, no digits.

Return only JSON:
{{"problems": [{{"topic": "...", "name": "...", "covers": "...", "idea": "..."}}]}}

Reviews:
{chr(10).join(blocks)}
"""


def sort_prompt(app: dict, found: list[dict], rows: list[dict], ids: list[str]) -> str:
    menu = "\n".join(f"p{n}: {p['name']}. {p['covers']}" for n, p in enumerate(found, 1))
    return f"""Sort these Play Store reviews of {app['name']}, an Indian investing app, by the problems they describe.

Problems:
{menu}

For every review, list every problem it describes, in any language and however short or badly spelled. Most reviews have one,
some have two or three. Read to the end: a second complaint often comes last. Naming the same area is not enough: "worst
charts" does not say that charts fail to load. Use an empty list only when no problem fits.

Return only JSON with one entry for every review id:
{{"sorted": {{"r1": ["p2"], "r2": [], "r3": ["p1", "p4"]}}}}

Reviews:
{_listing(rows, ids)}
"""


def check_prompt(app: dict, found: list[dict], by_id: dict) -> str:
    blocks = "\n\n".join(f'Problem "p{n}": {p["name"]}\n{_listing([by_id[i] for i in p["reviews"]], p["reviews"])}'
                         for n, p in enumerate(found, 1))
    return f"""Check this sorting of {app['name']} Play Store reviews. Each problem is followed by the reviews placed under it.
For each problem, list the ids of reviews that do NOT say this goes wrong. A review that only names the same area, is only
angry, or describes a different fault is wrong. Short but clear reviews are right. Use an empty list if all are right.

{blocks}

Return only JSON with one entry for every problem:
{{"wrong": {{"p1": [], "p2": ["r7"]}}}}
"""


def _validate_names(allowed: list[str], must: list[str] = (), known: list[dict] = ()):
    def validate(obj):
        got = obj.get("problems")
        if not isinstance(got, list) or len(got) > MAX_PROBLEMS:
            raise ValueError(f"problems must be a list of at most {MAX_PROBLEMS}")
        for p in got:
            short(p.get("name"), 12)           # a little more than asked for: one extra word is not a failure
            no_numbers(p["name"], allowed)
            short(p.get("idea"), 22)
            no_numbers(p["idea"], allowed)
            short(p.get("covers"), 60)
        names = [p["name"].strip().lower() for p in list(got) + list(known)]
        if len(set(names)) != len(names):
            raise ValueError("two problems share a name")
        missing = [t for t in must if t not in {p.get("topic") for p in got}]
        if missing:
            raise ValueError(f"no problem was named for these topics: {', '.join(missing)}")
    return validate


def _validate_sorted(ids: list[str], count: int):
    known = {f"p{n}" for n in range(1, count + 1)}

    def validate(obj):
        got = obj.get("sorted")
        if not isinstance(got, dict) or set(got) != set(ids):
            raise ValueError("need one entry for every review")
        for i, ps in got.items():
            if not isinstance(ps, list) or not set(ps) <= known:
                raise ValueError(f"{i} lists an unknown problem")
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


def _name(app: dict, rows: list[dict], labels: dict, known: list[dict]) -> tuple[list[dict], str]:
    topics = _by_topic(rows, labels)
    must = [] if known else [t for t, x in topics.items() if t != "other" and len(x) >= MUST_NAME]
    obj, model = llm.ask_json("problems", name_prompt(app, topics, must, known),
                              _validate_names(app.get("launches", []) + [app["name"]], must, known), pause=PAUSE)
    return [{"name": p["name"].strip(), "covers": p["covers"].strip(), "idea": p["idea"].strip(), "reviews": []}
            for p in obj["problems"]], model


def _sort(app: dict, found: list[dict], by_id: dict, ids: list[str]) -> set:
    models = set()
    for i in range(0, len(ids), BATCH):
        part = ids[i:i + BATCH]
        obj, model = llm.ask_json("sort", sort_prompt(app, found, [by_id[x] for x in part], part),
                                  _validate_sorted(part, len(found)), pause=PAUSE)
        models.add(model)
        for x in part:
            for p in dict.fromkeys(obj["sorted"][x]):
                found[int(p[1:]) - 1]["reviews"].append(x)
    return models


def group(app: dict, rows: list[dict], labels: dict) -> tuple[list[dict], set]:
    """[{name, idea, reviews: [review, ...]}], plus the models used."""
    if len(rows) < MIN_REVIEWS:
        return [], set()
    ids = [f"r{i}" for i in range(1, len(rows) + 1)]
    by_id, found, models, left = dict(zip(ids, rows)), [], set(), ids
    # Second look: whatever fits none of the problems is read again on its own, so a problem
    # missed among hundreds of reviews still gets a name.
    for _ in range(2):
        if len(left) < MIN_REVIEWS:
            break
        new, model = _name(app, [by_id[x] for x in left], labels, found)
        models.add(model)
        if new:
            models |= _sort(app, new, by_id, left)
        found += new
        placed = {x for p in found for x in p["reviews"]}
        left = [x for x in ids if x not in placed]
    found = [p for p in found if len(p["reviews"]) >= MIN_REVIEWS]
    if not found:
        return [], models
    obj, model = llm.ask_json("check", check_prompt(app, found, by_id), _validate_check(found), pause=PAUSE)
    for n, p in enumerate(found, 1):
        wrong = set(obj["wrong"][f"p{n}"])
        p["dropped"] = [by_id[x] for x in p["reviews"] if x in wrong]
        p["reviews"] = [by_id[x] for x in p["reviews"] if x not in wrong]
    return found, models | {model}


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


def unhappy(rows: list[dict], labels: dict) -> list[dict]:
    return sorted((r for r in rows if labels.get(r["id"], {}).get("feeling") in COMPLAINT), key=lambda r: (r["at"], r["id"]))


def find(app: dict, rows: list[dict], labels: dict) -> tuple[list[dict], set]:
    return group(app, unhappy(rows, labels), labels)
