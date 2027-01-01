"""How well does the AI pick problems? Compares its saved labels with reviews sorted by reading (tests/gold/problems.json).

python -m pipeline.grade [key file]     no AI calls: it only reads the labels a normal run has already saved
- found: how many of the key's picks the AI also made
- right: how many of the AI's picks are in the key
"""
import sys
from pathlib import Path

from pipeline import classify, problems
from pipeline.paths import ROOT, load_json


def score(gold: dict, labels: dict, scope: set | None = None) -> list[dict]:
    """gold is {problem: [review id, ...]}. Only problems in the key are scored, on reviews the AI has labelled."""
    picks = {k: {i for i, l in labels.items() if l["feeling"] in problems.COMPLAINT and k in (l.get("problems") or [])
                 and (scope is None or i in scope)} for k in gold}
    return [{"key": k, "hand": len(set(ids) & set(labels)), "ai": len(picks[k]), "both": len(picks[k] & set(ids))} for k, ids in gold.items()]


def main() -> int:
    from datetime import date, timedelta

    from pipeline import store
    from pipeline.metrics import ist_day
    gold = load_json(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "tests" / "gold" / "problems.json")
    start = gold.get("start") or (date.fromisoformat(gold["end"]) - timedelta(days=27)).isoformat()
    rows = []
    for app, key in gold["apps"].items():
        labels = {i: l for i, l in classify.load_labels(app).items() if "problems" in l or l["feeling"] == "praise"}
        scope = {r["id"] for r in store.load_all(app).values() if start <= ist_day(r["at"]) <= gold["end"]}
        for r in score(key, labels, scope):
            rows.append({"app": app, **r})
            print(f"{app:9} {r['key']:12} key {r['hand']:3}  AI {r['ai']:3}  same {r['both']:3}")
    hand, ai, both = (sum(r[k] for r in rows) for k in ("hand", "ai", "both"))
    print(f"Found {both / max(hand, 1):.0%}. Right {both / max(ai, 1):.0%}. The target is at least 80% for both.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
