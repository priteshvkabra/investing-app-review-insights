"""Stage 3: find the exact problems, such as "Brother and sister option removed".

Broad topics ("Features and design: 53 complaints") do not tell a product team what to fix.
AI does two small jobs, because one big job made it merge different problems and skip small ones:
  1. read all unhappy reviews, topic by topic, and name the problems, with one suggested fix each;
     code refuses an answer that leaves out a topic with several complaints
  2. go through the reviews in small batches and say which problems each one describes
Reviews that fit nowhere go through both once more, so a missed problem still gets a name.
A last small step puts the names and fixes into plain English and picks the clearest quote. It cannot change any count.
There is no "find the mistakes" pass: tested on hand-sorted reviews, it removed twice as many right matches as wrong ones.
Code does: every count, the order, the signal strength, and picking the quote.
"""
import re
import sys
from datetime import date, timedelta

from pipeline import llm, signals
from pipeline.metrics import ist_day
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
- Use everyday words: "The app is slow." and not "Users experience significant latency." Leave out words that add nothing,
  such as "severely", "frequently" or "application".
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
- "name": 4 to 10 words, one sentence with a verb, no commas, no digits, no short forms such as SL or KYC failure, no names
  of people. It must say what goes wrong: "The new menu hides the order button.", never just the area.
- "covers": at most 25 words listing the different ways users describe this fault, short ones included.
- "idea": one concrete fix the team could ship, as one plain sentence of at most 14 words that starts with a verb. No digits.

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


def _validate_names(allowed: list[str], must: list[str] = (), known: list[dict] = ()):
    def validate(obj):
        got = obj.get("problems")
        if not isinstance(got, list) or len(got) > MAX_PROBLEMS:
            raise ValueError(f"problems must be a list of at most {MAX_PROBLEMS}")
        for p in got:
            short(p.get("name"), 13)           # a little more than asked for: one extra word is not a failure
            no_numbers(p["name"], allowed)
            plain_sentence(p["name"])
            short(p.get("idea"), 22)
            no_numbers(p["idea"], allowed)
            short(p.get("covers") or p["name"], 60)          # only a hint for the sorting step, so it may be missing
        names = [p["name"].strip(" .").lower() for p in list(got) + list(known)]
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


def _name(app: dict, rows: list[dict], labels: dict, known: list[dict]) -> tuple[list[dict], str]:
    topics = _by_topic(rows, labels)
    must = [] if known else [t for t, x in topics.items() if t != "other" and len(x) >= MUST_NAME]
    obj, model = llm.ask_json("problems", name_prompt(app, topics, must, known),
                              _validate_names(app.get("launches", []) + [app["name"]], must, known), pause=PAUSE)
    return [{"name": uniform(sentence(p["name"])), "covers": (p.get("covers") or p["name"]).strip(), "idea": uniform(sentence(p["idea"])), "reviews": []}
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
    """Clearly above a usual week, and above every one of the 3 weeks before."""
    return weeks[3] >= GROWING and weeks[3] > max(weeks[:3]) and rise(weeks) >= 1


def quotes(rows: list[dict], end_day: str, n: int = 6) -> list[dict]:
    """Real reviews that are safe to show, best first: this week's, then unhappy ones, then those any reader of
    the English page can read, then the most liked, then a readable length."""
    week = (date.fromisoformat(end_day) - timedelta(days=6)).isoformat()
    ok = [r for r in rows if 7 <= len(r["text"].split()) <= 30 and "[removed]" not in r["text"]
          and signals.safe_quote(r["text"]) and not DATED.search(r["text"])]
    return sorted(ok, key=lambda r: (ist_day(r["at"]) < week, r["stars"] >= 4, bool(re.search("[\u0900-\u0DFF]", r["text"])),
                                     -r["thumbs"], abs(len(r["text"].split()) - 14), r["at"]))[:n]


def tally(found: list[dict], end_day: str) -> list[dict]:
    """Counts for the page, at most SHOWN. Growing problems come first, fastest first; then the rest, biggest first.
    "rows" and "choices" are for the next steps and are removed by `public`."""
    out = []
    for p in found:
        weeks = weekly_counts(p["reviews"], end_day)
        if sum(weeks) >= MIN_REVIEWS:
            out.append({"name": p["name"], "idea": p["idea"], "weeks": weeks, "reviews": sum(weeks), "signal": signal(sum(weeks)),
                        "rising": rising(weeks), "rows": p["reviews"], "choices": quotes(p["reviews"], end_day)})
    return sorted(out, key=lambda p: (not p["rising"], -rise(p["weeks"]) if p["rising"] else 0, -p["reviews"], p["name"]))[:SHOWN]


def public(problems: list[dict], picked: dict) -> list[dict]:
    """The version for the page. Each quote is a real review chosen by its number, and no quote shows twice."""
    out, used = [], set()
    for n, p in enumerate(problems, 1):
        order = sorted(range(len(p["choices"])), key=lambda i: i != picked.get(f"p{n}"))
        quote = next((p["choices"][i] for i in order if p["choices"][i]["id"] not in used), None)
        if quote:
            used.add(quote["id"])
        out.append({**{k: v for k, v in p.items() if k not in ("rows", "choices")},
                    "quote": {"text": quote["text"], "stars": quote["stars"], "day": ist_day(quote["at"])} if quote else None})
    return out


def bad_days(report: dict, problems: list[dict]) -> dict | None:
    """The days when stars dropped, and which of the problems above people reported on them."""
    days = [u for u in report["unusual_days"] if any("star" in why for why in u["reasons"])]
    if not days:
        return None
    dates = {u["day"] for u in days}
    seen = [{"name": p["name"], "reviews": sum(ist_day(r["at"]) in dates for r in p["rows"])} for p in problems]
    return {"days": sorted(dates),
            "one_star_share": round(sum(u["stars"]["1"] for u in days) / sum(u["reviews"] for u in days), 3),
            "usual_share": report["baseline"]["one_star_share"],
            "problems": sorted((p for p in seen if p["reviews"] >= MIN_REVIEWS), key=lambda p: (-p["reviews"], p["name"]))[:2]}


def unhappy(rows: list[dict], labels: dict) -> list[dict]:
    return sorted((r for r in rows if labels.get(r["id"], {}).get("feeling") in COMPLAINT), key=lambda r: (r["at"], r["id"]))


def reword_prompt(app: dict, problems: list[dict]) -> str:
    blocks = "\n\n".join(f"p{n}: {p['name']}\nIdea: {p['idea']}\nReviews:\n"
                         + "\n".join(f"  {k}: {' '.join(r['text'].split())}" for k, r in enumerate(p["choices"]))
                         for n, p in enumerate(problems, 1))
    return f"""These are problems that users of {app['name']}, an investing app, describe in their reviews. Each has a name, an idea
to fix it and some numbered reviews. Prepare each one for a web page that anyone should understand at first reading.

- "name": one complete sentence of 4 to 10 words in plain everyday English, with no commas. Keep the exact thing that goes
  wrong. "Users cannot select sibling relationships when adding family members." becomes "Users cannot add a brother or sister
  to the family account.", not "Users cannot switch accounts."
- "idea": one complete sentence of at most 12 words that starts with a verb and says exactly what to change. "Improve the
  charts" is too vague. "Save chart drawings when the app closes" is good.
- "quote": the number of the review that shows this problem most clearly to a stranger, or -1 if none does.
- Always use the same words: "users", never "people" or "customers"; "app", never "application"; "charges", never "fees";
  "support team", never "agents". Write "stop loss" in full. Say "slow", not "latency".
- Leave out words such as "frequently", "severely", "experience" and "functionality". No digits. No two names may be the same.

Return only JSON with one entry for every problem:
{{"plain": {{"p1": {{"name": "...", "idea": "...", "quote": 0}}}}}}

{blocks}
"""


def meaning_prompt(pairs: dict) -> str:
    lines = "\n".join(f"{key}\n  First: {a}\n  Second: {b}" for key, (a, b) in pairs.items())
    return f"""Compare each pair of sentences about a problem in an investing app, or about how to fix it.
Answer true when the second sentence means the same as the first, only in simpler words.
Answer false when the second one loses a detail that matters, adds something new, is vaguer, or is about something else.
"Users cannot add siblings to the family account." and "Users cannot add a brother or sister to the family account." is true.
"Users cannot add siblings to the family account." and "Users cannot switch accounts." is false.

Return only JSON with one entry for every pair:
{{"same": {{"p1": true, "p2": false}}}}

{lines}
"""


def same_meaning(pairs: dict) -> tuple[dict, set]:
    """{key: True or False}. When the AI cannot answer, nothing counts as the same, so the first wording stays."""
    def validate(obj):
        got = obj.get("same")
        if not isinstance(got, dict) or set(got) != set(pairs) or not all(isinstance(v, bool) for v in got.values()):
            raise ValueError("need true or false for every pair")
    try:
        obj, model = llm.ask_json("meaning", meaning_prompt(pairs), validate, pause=PAUSE)
        return obj["same"], {model}
    except llm.LLMError as e:
        print(f"NOTE the meaning check was skipped, so the first wording stays: {str(e)[:200]}", file=sys.stderr)
        return {key: False for key in pairs}, set()


OTHER_WORDS = re.compile(r"\b(people|customers?|applications?|fees?|agents?|helpers?|latency|functionality)\b", re.I)


def reword(app: dict, problems: list[dict]) -> tuple[dict, set]:
    """Plain English for the reader, and the clearest quote. Runs after the counting, so it cannot change a number.
    If the AI is busy, the first wording and the first quote stay. Returns ({"p1": quote number}, models used)."""
    allowed, keys = app.get("launches", []) + [app["name"]], [f"p{n}" for n in range(1, len(problems) + 1)]

    def validate(obj):
        got = obj.get("plain")
        if not isinstance(got, dict) or set(got) != set(keys):
            raise ValueError("need one entry for every problem")
        for x in got.values():
            short(x.get("name"), 12)
            plain_sentence(x["name"])
            short(x.get("idea"), 16)
            for text in (x["name"], x["idea"]):
                no_numbers(text, allowed)
                if OTHER_WORDS.search(text):
                    raise ValueError(f"use users, app, charges and support team instead: {text[:80]!r}")
            if not isinstance(x.get("quote"), int):
                raise ValueError("quote must be a number")
        if len({x["name"].strip(" .").lower() for x in got.values()}) != len(got):
            raise ValueError("two names are the same")
    try:
        obj, model = llm.ask_json("reword", reword_prompt(app, problems), validate, pause=PAUSE)
    except llm.LLMError as e:
        print(f"NOTE the plain wording was skipped: {str(e)[:200]}", file=sys.stderr)
        return {}, set()
    # Simpler words must never change the meaning. Where they do, the first wording stays.
    pairs = {f"{key} {part}": (p[part], sentence(obj["plain"][key][part])) for key, p in zip(keys, problems) for part in ("name", "idea")}
    same, more = same_meaning(pairs)
    for key, p in zip(keys, problems):
        for part in ("name", "idea"):
            if same[f"{key} {part}"]:
                p[part] = pairs[f"{key} {part}"][1]
            else:
                print(f"NOTE kept the first wording: {p[part]!r}, not {pairs[f'{key} {part}'][1]!r}", file=sys.stderr)
    return {key: obj["plain"][key]["quote"] for key in keys}, {model} | more


def find(app: dict, rows: list[dict], labels: dict, report: dict) -> tuple[list[dict], dict | None, set]:
    """(problems for the page, the bad days or None, models used)."""
    found, models = group(app, unhappy(rows, labels), labels)
    problems = tally(found, report["data_through"])
    picked, more = reword(app, problems) if problems else ({}, set())
    return public(problems, picked), bad_days(report, problems), models | more
