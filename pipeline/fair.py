"""One-time accuracy test: label the unseen reviews with the normal code, and save the labels. Nothing else runs."""
import json
from pipeline import classify, store
from pipeline.paths import ROOT, app_config
key = json.loads((ROOT / "tests/gold/new_week.json").read_text())
for app, ids in key["read"].items():
    R = store.load_all(app)
    rows = sorted((R[i] for i in ids), key=lambda r: (r["at"], r["id"]))
    labels, models = classify.label(app_config(app), rows)
    print("OK", app, sum(i in labels for i in ids), "of", len(ids), sorted(models), flush=True)
