"""One run: fetch new reviews, store them, compute the report, save it.

python -m pipeline.run --app groww --trigger schedule|manual

If anything fails, the last good report is left untouched, status.json records
the failure honestly, and the process exits non-zero so GitHub marks the run failed.
"""
import argparse
import os
import sys
import time
import traceback

# The scraper turns review times into this machine's local time, so pin it to UTC
# here as well as in the workflow. Then a run anywhere stores the same times.
os.environ["TZ"] = "UTC"
time.tzset()
from datetime import datetime, timezone

from pipeline import fetch, metrics, store
from pipeline.paths import app_config, app_dir, load_json, save_json


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(app_key: str, trigger: str) -> dict:
    app = app_config(app_key)
    reviews = store.load_all(app_key)
    since = fetch.default_since(store.newest_at(reviews))
    fresh = fetch.fetch_since(app["play_id"], since)
    changed = store.upsert(app_key, reviews, fresh)

    report = {
        "app": app["key"],
        "app_name": app["name"],
        "trigger": trigger,
        "generated_at": now_iso(),
        "fetched": len(fresh),
        "new_or_edited": changed,
        **metrics.build(reviews),
        "ai": None,   # categories, quotes and ideas arrive in Stage 2
    }
    folder = app_dir(app_key)
    save_json(folder / "latest.json", report)
    if trigger == "schedule":
        save_json(folder / "weeks" / f"{report['data_through']}.json", report)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="groww")
    ap.add_argument("--trigger", choices=["schedule", "manual"], default="manual")
    args = ap.parse_args()
    status_path = app_dir(args.app) / "status.json"
    status = load_json(status_path, {}) or {}
    status["last_attempt"] = now_iso()
    try:
        report = run(args.app, args.trigger)
        status.update(ok=True, last_success=report["generated_at"], last_error=None)
        save_json(status_path, status)
        s = report["summary"]
        print(f"OK {args.app}: fetched {report['fetched']}, window {s['reviews']} reviews, "
              f"avg {s['avg_rating']}, 1-star {s['one_star_share']}, unusual days {len(report['unusual_days'])}")
        return 0
    except Exception as e:
        status.update(ok=False, last_error=f"{type(e).__name__}: {e}")
        save_json(status_path, status)
        traceback.print_exc()
        print(f"FAILED {args.app}: {e}. The last good report was kept.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
