"""Stage 3: topics, launches, the AI's short explanations and the spot check.

Code does every count. The AI only explains the problems that code found, with no numbers allowed."""
import random

from pipeline import classify, llm, signals
from pipeline.metrics import ist_day
from pipeline.problems import COMPLAINT
from pipeline.textrules import no_numbers, sentence, short, uniform


# ---------- numbers (code only) ----------

def category_table(rows: list[dict], labels: dict, weights: dict) -> list[dict]:
    """Counts are the reviews actually read. In the shares, a sampled review stands for `weights[id]` reviews."""
    cats = classify.categories()["categories"]
    drag = signals.rating_drag(rows, labels, [c["key"] for c in cats], weights)
    lab_rows = [(r, labels[r["id"]]) for r in rows if r["id"] in labels and classify.eligible(r)]
    weigh = lambda pairs: sum(weights[r["id"]] for r, _ in pairs)
    all_complaints = weigh([(r, l) for r, l in lab_rows if l["feeling"] in COMPLAINT]) or 1
    out = []
    for c in cats:
        mine = [(r, l) for r, l in lab_rows if l["category"] == c["key"]]
        comp = [(r, l) for r, l in mine if l["feeling"] in COMPLAINT]
        out.append({
            "key": c["key"], "name": c["name"],
            "mentions": len(mine),
            "complaints": len(comp),
            "praise": sum(1 for _, l in mine if l["feeling"] == "praise"),
            "complaint_share": round(weigh(comp) / all_complaints, 4),
            "happy_complaints": sum(1 for r, _ in comp if r["stars"] >= 4),
            "rating_drag": drag[c["key"]],
        })
    return out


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


# ---------- trust rule ----------

def verify_quotes(quotes: list[str], store: dict) -> None:
    """Every quote must exist word for word in the fetched reviews."""
    texts = {r["text"] for r in store.values()}
    for q in quotes:
        if q not in texts:
            raise ValueError(f"Quote not found word for word in the reviews: {q[:60]!r}")


# ---------- AI writing (no numbers allowed) ----------

def write(app: dict, found: list[dict], n: int = 8) -> str:
    """Add a one-sentence summary and one idea to each problem, from its own reviews. Returns the model used."""
    blocks = []
    for p in found:
        pick = sorted(p["reviews"], key=lambda r: (ist_day(r["at"]), r["thumbs"]), reverse=True)[:n]
        blocks.append(f'Problem key "{p["key"]}": {p["name"]}.\n' + "\n".join(f"  - {' '.join(r['text'].split())[:240]}" for r in pick))
    prompt = f"""You are a senior product manager at {app['name']}, an Indian investing app, writing for your team.
Below are the problems users report in Play Store reviews, each with some of its reviews.

{chr(10).join(blocks)}

For every problem write, in simple plain English and complete sentences:
- "summary": one sentence, at most 22 words, with the exact things users run into: which screen, step, product or time.
  The reader already knows the problem's name, so do not repeat it, and do not add what it leads to, such as "causing frustration".
  Good: "Users say the limit price box takes only one price, and the sell button moved to another tab."
- "idea": one sentence, at most 16 words, starting with a verb: one exact change to one screen or step that the team could build.
  Good: "Show every fee in rupees on the order screen before the user confirms."
  Bad, because they fit any app: "Optimize app performance." "Improve customer support." "Ensure timely execution."
- Use everyday words: "show" and not "display", "faster" and not "expedite", "make sure" and not "ensure".
Rules: no digits and no numbers. No quotes and no names of people. Say only what the reviews say. Never guess a technical cause, such as "memory leaks".

Return only JSON with every problem key, in the same order:
{{"pains": [{{"key": "...", "summary": "...", "idea": "..."}}]}}
"""
    allowed, keys = app.get("launches", []) + [app["name"]], [p["key"] for p in found]

    def validate(obj):
        good, wrong = {}, []
        for x in obj.get("pains") or []:
            try:
                for field, words in (("summary", 26), ("idea", 20)):
                    short(x.get(field), words)
                    x[field] = uniform(sentence(x[field]))
                    no_numbers(x[field], allowed)
                if x.get("key") in keys:
                    good[x["key"]] = x
            except ValueError as e:
                wrong.append(f"{x.get('key')}: {e}")
        if any(k not in good for k in keys[:3]):
            raise ValueError("; ".join(wrong)[:300] or f"pains must have the keys {keys}")
        obj["pains"] = list(good.values())
        if len(good) < len(keys):
            raise llm.Usable("; ".join(wrong)[:300] or "some problems are missing", obj)

    if not found:
        return ""
    obj, model = llm.ask_json("write", prompt, validate)
    text = {x["key"]: x for x in obj["pains"]}
    for p in found:
        p["summary"], p["idea"] = (text[p["key"]][f] if p["key"] in text else "" for f in ("summary", "idea"))
    return model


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
            again = [r for r in pick if r["id"] in fresh]
            agree = sum(1 for r in again if fresh[r["id"]]["category"] == labels[r["id"]]["category"])
            same = sum(1 for r in again if set(fresh[r["id"]]["problems"]) == set(labels[r["id"]].get("problems") or []))
        except Exception as e:
            print(f"Stability re-label skipped: {e}")
    lines = [f"# Category spot check: {app['name']}", "",
             f"{len(pick)} random reviews from the 4 weeks to {seed}. Mark each row right or wrong; the target is at least 45 of 50.", ""]
    if agree is not None:
        lines += [f"Stability: labelling the same {len(again)} reviews again gave the same category for {agree} and the same exact problems for {same}.", ""]
    lines += ["| # | Stars | Review | Category | Feeling | Topic | Problems | Right? |", "|---|---|---|---|---|---|---|---|"]
    names = {c["key"]: c["name"] for c in classify.categories()["categories"]}
    for i, r in enumerate(pick, 1):
        lab = labels[r["id"]]
        text = r["text"].replace("|", "/").replace("\n", " ")
        text = text if len(text) <= 160 else text[:157] + "..."
        lines.append(f"| {i} | {r['stars']} | {text} | {names[lab['category']]} | {lab['feeling']} | {lab['topic']} | {', '.join(lab.get('problems') or [])} | |")
    return "\n".join(lines) + "\n"
