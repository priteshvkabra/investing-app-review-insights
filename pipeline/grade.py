"""Grade the AI against reviews sorted by hand (tests/gold/problems.json).

python -m pipeline.grade      writes data/grade.md, and every pick to data/grade.json so it can be read and checked

The AI gets exactly what it gets in a real run: every unhappy review of those 4 weeks, vague ones
included, and no hint of the answers. Each hand-sorted problem is paired with one AI problem, then this
reports:
- found: how many of the hand-picked reviews the AI also put there
- right: how many of the AI's reviews were hand-picked too
"""
import sys

from datetime import date, timedelta

from pipeline import classify, problems, run, store
from pipeline.paths import DATA, ROOT, app_config, load_json, save_json


def score(gold: list[dict], found: list[dict]) -> list[dict]:
    """Both lists look like [{name, reviews: [id, ...]}]. Pairs them one to one, biggest overlap first,
    so an AI problem that swallows two real ones only gets credit for one of them."""
    pairs = sorted(((len(set(g["reviews"]) & set(f["reviews"])), i, j) for i, g in enumerate(gold)
                    for j, f in enumerate(found)), key=lambda x: (-x[0], x[1], x[2]))
    match, taken = {}, set()
    for both, i, j in pairs:
        if both and i not in match and j not in taken:
            match[i] = (both, j)
            taken.add(j)
    out = []
    for i, g in enumerate(gold):
        both, j = match.get(i, (0, None))
        out.append({"name": g["name"], "ai_name": found[j]["name"] if both else "not found",
                    "hand": len(set(g["reviews"])), "ai": len(set(found[j]["reviews"])) if both else 0, "both": both})
    return out


def main() -> int:
    gold = load_json(ROOT / "tests" / "gold" / "problems.json")
    end = date.fromisoformat(gold["end"])
    window = {"start": (end - timedelta(days=27)).isoformat(), "end": gold["end"]}
    tables, picks, want, both, ai = [], {}, 0, 0, 0
    for key, answer in gold["apps"].items():
        app, reviews = app_config(key), store.load_all(key)
        rows, _, _ = run.topic_rows({"topic_window": window}, reviews)
        labels, _ = classify.label(app, rows)
        found, _ = problems.find(app, rows, labels)
        picks[key] = [{"name": p["name"], "covers": p["covers"], "reviews": [r["id"] for r in p["reviews"]],
                       "dropped": [r["id"] for r in p["dropped"]]} for p in found]
        rows = score(answer, [{"name": p["name"], "reviews": [r["id"] for r in p["reviews"]]} for p in found])
        tables += [f"## {app['name']}", "", "| By hand | By AI | Hand | AI | Both |", "|---|---|---|---|---|"]
        matched = {r["ai_name"] for r in rows}
        extra = [f"{p['name']} ({len(p['reviews'])})" for p in found if p["name"] not in matched]
        tables += [f"| {r['name']} | {r['ai_name']} | {r['hand']} | {r['ai']} | {r['both']} |" for r in rows] + [""]
        tables += ["Also found by the AI: " + "; ".join(extra) + ".", ""] if extra else []
        want += sum(r["hand"] for r in rows)
        ai += sum(r["ai"] for r in rows)
        both += sum(r["both"] for r in rows)
    result = (f"Found {both / want:.0%} of the hand-sorted reviews. "
              f"{both / max(ai, 1):.0%} of the AI's picks were right. The target is at least 80% for both.")
    head = ["# How well the AI sorts problems", "", f"Hand-sorted reviews from the 4 weeks to {gold['end']}, sorted again by the AI from every unhappy review, without seeing the answers.", "", result, ""]
    (DATA / "grade.md").write_text("\n".join(head + tables), encoding="utf-8")
    save_json(DATA / "grade.json", picks)
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
