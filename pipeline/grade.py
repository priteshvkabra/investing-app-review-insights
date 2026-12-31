"""Grade the AI against reviews sorted by hand (tests/gold/problems.json).

python -m pipeline.grade      writes data/grade.md

For each hand-sorted problem it finds the AI problem that shares the most reviews, then reports:
- found: how many of the hand-picked reviews the AI also put there
- right: how many of the AI's reviews were hand-picked too
"""
import sys

from pipeline import problems, store
from pipeline.paths import DATA, ROOT, app_config, load_json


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
    tables, want, both, ai = [], 0, 0, 0
    for key, answer in gold["apps"].items():
        reviews = store.load_all(key)
        ids = sorted({i for p in answer for i in p["reviews"]}, key=lambda i: (reviews[i]["at"], i))
        found, _ = problems.group(app_config(key), [reviews[i] for i in ids])
        rows = score(answer, [{"name": p["name"], "reviews": [r["id"] for r in p["reviews"]]} for p in found])
        tables += [f"## {app_config(key)['name']}", "", "| By hand | By AI | Hand | AI | Both |", "|---|---|---|---|---|"]
        tables += [f"| {r['name']} | {r['ai_name']} | {r['hand']} | {r['ai']} | {r['both']} |" for r in rows] + [""]
        want += sum(r["hand"] for r in rows)
        ai += sum(r["ai"] for r in rows)
        both += sum(r["both"] for r in rows)
    result = (f"Found {both / want:.0%} of the hand-sorted reviews. "
              f"{both / max(ai, 1):.0%} of the AI's picks were right. The target is at least 80% for both.")
    head = ["# How well the AI sorts problems", "", f"Hand-sorted reviews from the 4 weeks to {gold['end']}, sorted again by the AI.", "", result, ""]
    (DATA / "grade.md").write_text("\n".join(head + tables), encoding="utf-8")
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
