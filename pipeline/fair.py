"""One-time accuracy test: label the unseen reviews with the normal code, and save the labels. Nothing else runs."""
import json
from pipeline import classify, store
from pipeline.paths import ROOT, app_config
keys = [json.loads((ROOT / f"tests/gold/{f}.json").read_text()) for f in ("november", "new_week")]
for app, ids in [x for k in keys for x in k["read"].items()]:
    R = store.load_all(app)
    rows = sorted((R[i] for i in ids), key=lambda r: (r["at"], r["id"]))
    labels, models = classify.label(app_config(app), rows)
    print("OK", app, sum(i in labels for i in ids), "of", len(ids), sorted(models), flush=True)
