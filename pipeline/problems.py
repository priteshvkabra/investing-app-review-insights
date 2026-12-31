"""Stage 3: find the exact problems, such as "Brother and sister option removed".

Broad topics ("Features and design: 53 complaints") do not tell a product team what to fix.
AI does two small jobs, because one big job made it merge different problems and skip small ones:
  1. read all unhappy reviews, topic by topic, and name the problems, with one suggested fix each;
     code refuses an answer that leaves out a topic with several complaints
  2. go through the reviews in small batches and say which problems each one describes
Reviews that fit nowhere go through both once more, so a missed problem still gets a name.
Each name is written once, in plain English, and never rewritten, so its meaning cannot drift.
There is no "find the mistakes" pass: tested on hand-sorted reviews, it removed twice as many right matches as wrong ones.
Code does: every count, the order, the signal strength, and picking the quote.
"""
import re
import sys
from collections import Counter
from datetime import date, timedelta

from pipeline import llm, signals
from pipeline.metrics import ist_day
from pipeline.present import day_list, join, pct
from pipeline.textrules import DATED, no_numbers, plain_sentence, sentence, short, uniform

COMPLAINT = {"complaint", "mixed"}
MIN_REVIEWS = 3       # fewer than this in 4 weeks is one person's bad day, not a problem to report
MAX_PROBLEMS = 16
MUST_NAME = 5        # a topic with this many complaints must get at least one problem
SHOWN = 10           # most problems on the page; more than that is noise
GROWING = 5          # a problem needs this many reviews this week before it can be called growing
BATCH = 30           # reviews sorted per call
LEAST_PLACED = 0.2   # if fewer unhappy reviews than this fit any problem, the AI misread the task
PAUSE = 7            # seconds between calls, to stay under the free requests-per-minute limits
STRONG, MEDIUM = 20, 10


# ---------- AI: name, then sort ----------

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
A listed name may have been too narrow, so look for the wider fault these reviews share. Do not repeat a listed name.
If the reviews share no fault, return an empty list.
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
- In each topic, start with the fault that most of its reviews share, and name it widely enough to cover all of them: when
  many reviews dislike a new version, that dislike is the first problem, and one moved button is not. Then list smaller ones.
- Write each name as one short, complete sentence in plain English that anyone would understand, such as "Users cannot change
  their nominee." or "Dark mode switches off after every update."
- A bad name is a broad topic or a feeling, such as "Features and design" or "App issues", or clipped
  phrases, such as "Nominee change failure, no confirmation".
- Use plain everyday words that a new reader understands at once, and always the same ones: "users", "app", "charges",
  "support team", and "stop loss" in full. Write "Users wait too long for support chat." and not "Users experience extremely
  long waiting times to connect with agents." Leave out words that add nothing, such as "severely" or "frequently".
- Keep the exact thing that goes wrong: "Users cannot add a brother or sister to the family account." and not "Users cannot
  switch accounts."
- Different fix means different problem. If two complaints would need different fixes or go to different teams, list them
  separately. Never join two problems with "and" to save space.
- One fix means one problem. Do not split a fault by how strongly, where or how often it is felt: "Brokerage is too high." and
  "Delivery charges are too high." are one problem.
- Make the name fit every review with that fault. Leave out a detail only some of them mention, such as the time of day,
  the kind of trade or one screen: "Users cannot change their nominee.", not
  "Users cannot change their nominee for joint accounts on weekends."
- Never collect unrelated wishes under one vague name, such as "Important tools are missing." Leave them out instead.
- If something was removed, broke suddenly or changed in an update, give it its own problem.
{needed}- Include small problems too: anything at least {MIN_REVIEWS} different reviews describe. List at most {MAX_PROBLEMS}.
- "topic": the topic it belongs to, copied from the headings.
- "name": 4 to 11 words, one sentence with a verb, no commas, no digits, no short forms such as SL or KYC failure, no names
  of people. It must say what goes wrong: "The new menu hides the order button.", never just the area.
- "covers": at most 25 words listing the different ways users describe this fault, short ones included.
- "idea": one plain sentence of at most 14 words that starts with a verb and says exactly what to change, without technical
  words. "Save chart drawings when the app closes." is good. "Improve the charts." is too vague. No digits.

Return only JSON:
{{"problems": [{{"topic": "...", "name": "...", "covers": "...", "idea": "..."}}]}}

Reviews:
{chr(10).join(blocks)}
"""


def sort_prompt(app: dict, found: list[dict], rows: list[dict], ids: list[str]) -> str:
    menu = "\n".join(f"p{n}: {p['name']} {p['covers']}" for n, p in enumerate(found, 1))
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


CLUMSY = re.compile(r"\b(experienc(e|es|ing)|latency|"
                    r"functionality|websockets?|backend|agents?|customers(?! (support|service|care))|people)\b", re.I)


def _validate_names(allowed: list[str], must: list[str] = (), known: list[dict] = ()):
    """A faulty name costs only itself: its reviews get a second look. Style never costs a right answer."""
    def validate(obj):
        got = obj.get("problems")
        if not isinstance(got, list) or len(got) > MAX_PROBLEMS:
            raise ValueError(f"problems must be a list of at most {MAX_PROBLEMS}")
        good, wrong, seen = [], [], {p["name"].strip(" .").lower() for p in known}
        for p in got:
            try:
                short(p.get("name"), 14)
                short(p.get("idea"), 22)
                p["name"], p["idea"] = uniform(p["name"]), uniform(p["idea"])
                no_numbers(p["name"], allowed)
                no_numbers(p["idea"], allowed)
                plain_sentence(p["name"])
                same = p["name"].strip(" .").lower()
                if same in seen:
                    raise ValueError(f"listed twice: {p['name']!r}")
                seen.add(same)
                good.append(p)
            except ValueError as e:
                wrong.append(str(e))
        if got and not good:
            raise ValueError("; ".join(wrong)[:300])
        clumsy = [p["name"] for p in good if CLUMSY.search(p["name"]) or len(p["name"].split()) > 11]
        if clumsy:
            wrong.append(f"say these in plainer and shorter words, without changing the meaning: {'; '.join(clumsy)[:300]}")
        missing = [t for t in must if t not in {p.get("topic") for p in good}]
        if missing:
            wrong.append(f"no problem was named for these topics: {', '.join(missing)}")
        if wrong:
            raise llm.Usable("; ".join(wrong)[:400], {"problems": good})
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


SHAPE = {"type": "OBJECT", "required": ["problems"], "properties": {"problems": {
    "type": "ARRAY", "maxItems": MAX_PROBLEMS, "items": {
        "type": "OBJECT", "required": ["topic", "name", "covers", "idea"], "propertyOrdering": ["topic", "name", "covers", "idea"],
        "properties": {k: {"type": "STRING"} for k in ("topic", "name", "covers", "idea")}}}}}


def _ask_names(app: dict, topics: dict, known: list[dict]) -> tuple[list[dict], str]:
    must = [] if known else [t for t, x in topics.items() if t != "other" and len(x) >= MUST_NAME]
    obj, model = llm.ask_json("problems", name_prompt(app, topics, must, known),
                              _validate_names(app.get("launches", []) + [app["name"]], must, known), pause=PAUSE, schema=SHAPE)
    return obj["problems"], model


def _name(app: dict, rows: list[dict], labels: dict, known: list[dict]) -> tuple[list[dict], str]:
    topics = _by_topic(rows, labels)
    try:
        got, model = _ask_names(app, topics, known)
    except llm.LLMError as e:
        if known or len(topics) < 2:
            raise
        # All the reviews at once are too much for the backup model, so ask it one topic at a time.
        print(f"NOTE naming one topic at a time: {str(e)[:200]}", file=sys.stderr)
        got = []
        for topic, part in topics.items():
            if len(part) >= MIN_REVIEWS:
                new, model = _ask_names(app, {topic: part}, [])
                got += [p for p in new[:4] if p["name"].strip(" .").lower() not in {q["name"].strip(" .").lower() for q in got}]
        if not got:
            raise
    return [{"name": uniform(sentence(p["name"])), "covers": (p.get("covers") or p["name"]).strip(), "idea": uniform(sentence(p["idea"])), "reviews": []}
            for p in got], model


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
        try:
            new, model = _name(app, [by_id[x] for x in left], labels, found)
            models.add(model)
            if new:
                models |= _sort(app, new, by_id, left)
        except llm.LLMError as e:
            if not found:
                raise
            print(f"NOTE the second look was skipped: {str(e)[:200]}", file=sys.stderr)      # a bonus, never a reason to fail
            break
        found += new
        placed = {x for p in found for x in p["reviews"]}
        left = [x for x in ids if x not in placed]
    if len(rows) >= 30 and len(ids) - len(left) < LEAST_PLACED * len(ids):
        raise llm.LLMError(f"Only {len(ids) - len(left)} of {len(ids)} unhappy reviews were placed under a problem")
    for p in found:
        p["reviews"] = [by_id[x] for x in p["reviews"]]
    return [p for p in found if len(p["reviews"]) >= MIN_REVIEWS], models


def unhappy(rows: list[dict], labels: dict) -> list[dict]:
    return sorted((r for r in rows if labels.get(r["id"], {}).get("feeling") in COMPLAINT), key=lambda r: (r["at"], r["id"]))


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
    return "strong" if total >= STRONG else "fair" if total >= MEDIUM else "early"


def rise(weeks: list[int]) -> float:
    """How far this week is above a usual week. Dividing by the square root stops small, jumpy counts from winning."""
    usual = sum(weeks[:3]) / 3
    return (weeks[3] - usual) / (usual + 1) ** 0.5


def growing(weeks: list[int]) -> bool:
    """Clearly above a usual week, and above every one of the 3 weeks before."""
    return weeks[3] >= GROWING and weeks[3] > max(weeks[:3]) and rise(weeks) >= 1


def pick_quote(rows: list[dict], end_day: str, shared: set, used: set) -> dict | None:
    """A real review, word for word. This week's first, then unhappy ones, then those any reader of the English page can
    read, then those about this problem only, then a readable length, then the most liked. No quote shows twice."""
    week = (date.fromisoformat(end_day) - timedelta(days=6)).isoformat()
    ok = [r for r in rows if 8 <= len(r["text"].split()) <= 30 and "[removed]" not in r["text"] and r["id"] not in used
          and signals.safe_quote(r["text"]) and not DATED.search(r["text"])]
    if not ok:
        return None
    best = min(ok, key=lambda r: (ist_day(r["at"]) < week, r["stars"] >= 4, bool(re.search("[\u0900-\u0DFF]", r["text"])),
                                  r["id"] in shared, abs(len(r["text"].split()) - 18) // 6, -r["thumbs"], r["at"]))
    used.add(best["id"])
    return {"text": best["text"], "stars": best["stars"], "day": ist_day(best["at"])}


def tally(found: list[dict], rows: list[dict], labels: dict, weights: dict, end_day: str) -> list[dict]:
    """The numbers for the page, at most SHOWN problems. The biggest come first. A growing one is never cut."""
    everything = sum(weights.get(r["id"], 1) for r in unhappy(rows, labels)) or 1
    seen = Counter(r["id"] for p in found for r in p["reviews"])
    shared, used, out = {i for i, n in seen.items() if n > 1}, set(), []
    for p in found:
        weeks = weekly_counts(p["reviews"], end_day)
        if sum(weeks) < MIN_REVIEWS:
            continue
        mine = {r["id"] for r in p["reviews"]}
        out.append({"name": p["name"].rstrip("."), "idea": p["idea"],
                    "topic": Counter(labels[i]["category"] for i in sorted(mine)).most_common(1)[0][0],
                    "weeks": weeks, "complaints": sum(weeks), "signal": signal(sum(weeks)), "growing": growing(weeks),
                    "complaint_share": round(sum(weights.get(i, 1) for i in mine) / everything, 4),
                    "happy_complaints": sum(r["stars"] >= 4 for r in p["reviews"]),
                    "rating_drag": signals.star_cost(p["reviews"], [r for r in rows if r["id"] not in mine], weights),
                    "reviews": p["reviews"]})
    out = sorted(out, key=lambda p: (not p["growing"], -p["complaints"], p["name"]))[:SHOWN]
    out.sort(key=lambda p: (-p["complaints"], p["name"]))
    for p in out:
        p["quote"] = pick_quote(p["reviews"], end_day, shared, used)
    return out


def ideas(problems: list[dict], n: int = 3) -> list[dict]:
    """Fixes beyond the top 3 problems, which already show theirs. Growing problems first, then the biggest."""
    top = sorted(problems[3:] or problems, key=lambda p: (not p["growing"], -p["complaints"], p["name"]))[:n]
    return [{"title": p["idea"].rstrip("."), "why": f"{p['complaints']} reviews in the last 4 weeks say: “{p['name']}.”"} for p in top]


def unusual(report: dict, problems: list[dict]) -> dict | None:
    """The days when ratings dropped, together, and which of the problems users reported on them."""
    days = [u for u in report["unusual_days"] if any("star" in why or "rating" in why for why in u["reasons"])]
    if not days:
        return None
    dates = {u["day"] for u in days}
    seen = sorted(((sum(ist_day(r["at"]) in dates for r in p["reviews"]), p["name"]) for p in problems), key=lambda x: (-x[0], x[1]))
    common = [f"“{name}” ({n} reviews)" for n, name in seen if n >= MIN_REVIEWS][:2]
    share = sum(u["stars"]["1"] for u in days) / sum(u["reviews"] for u in days)
    return {"label": day_list(sorted(dates)),
            "reasons": [f"{pct(share)} of reviews gave 1 star. The usual share is {pct(report['baseline']['one_star_share'])}."],
            "summary": ("The most common complaints were " + join(common) + ".") if common else "Users reported many different problems.",
            "top_categories": []}


def find(app: dict, rows: list[dict], labels: dict, weights: dict, report: dict) -> tuple[list[dict], dict | None, list[dict], set]:
    """(problems, unusual days or None, ideas, models used), ready for the page."""
    found, models = group(app, unhappy(rows, labels), labels)
    problems = tally(found, rows, labels, weights, report["data_through"])
    spike = unusual(report, problems)
    for p in problems:
        del p["reviews"]
    return problems, spike, ideas(problems), models
