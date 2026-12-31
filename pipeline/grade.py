"""Grade the AI against reviews sorted by hand (tests/gold/problems.json).

python -m pipeline.grade      writes data/grade.md, and every pick to data/grade.json so it can be read and checked

The AI gets exactly what it gets in a real run: every unhappy review of those 4 weeks, vague ones
included, and no hint of the answers. For each hand-sorted problem this finds the AI problem that
shares the most reviews, then reports:
- found: how many of the hand-picked reviews the AI also put there
- right: how many of the AI's reviews were hand-picked too
"""
import sys

from datetime import date, timedelta

from pipeline import classify, problems, run, store
from pipeline.paths import DATA, ROOT, app_config, load_json, save_json


def score(gold: list[dict], found: list[dict]) -> list[dict]:
    """Both lists look like [{name, reviews: [id, ...]}]."""
    out = []
    for g in gold:
        want = set(g["reviews"])
        best = max(found, key=lambda p: len(want & set(p["reviews"])), default=None)
        both = len(want & set(best["reviews"])) if best else 0
        out.append({"name": g["name"], "ai_name": best["name"] if both else "not found", "hand": len(want),
                    "ai": len(best["reviews"]) if both else 0, "both": both})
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
        picks[key] = [{"name": p["name"], "covers": p["covers"], "reviews": [r["id"] for r in p["reviews"]]} for p in found]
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
