"""Broad topics (for comparing apps), launches and the spot check. The exact problems are in problems.py."""
import random

from pipeline import classify, signals
from pipeline.problems import COMPLAINT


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


def top_topics(table: list[dict], n: int = 3) -> list[str]:
    ranked = sorted((c for c in table if c["key"] != "other" and c["complaints"] >= 3),
                    key=lambda c: (-c["complaint_share"], c["key"]))
    return [c["key"] for c in ranked[:n]]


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
             f"{len(pick)} random reviews from the 4 weeks to {seed}. Mark each row right or wrong; the target is at least 45 of 50.", ""]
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
