"""The weekly run for every app in config/watchlist.json.

python -m pipeline.run --trigger schedule|manual [--app all|groww|...]

For each app: fetch, store, numbers, AI labels and insights, publish.
Then, once for all apps: the comparison, the one-page PDFs and your email.

Trust and failure rules:
- Numbers come from code. Quotes are picked by code and checked word for word.
- If an app's fetch or AI step fails, that app's last good report stays untouched
  and status.json says what happened. The other apps still run.
- Any failure sends you an alert email and marks the GitHub run as failed.
"""
import argparse
import os
import sys
import time
import traceback
from datetime import datetime, timezone

# The scraper turns review times into this machine's local time, so pin it to UTC.
os.environ["TZ"] = "UTC"
time.tzset()

from pipeline import brief, classify, compare, emailer, fetch, insights, llm, metrics, present, problems, signals, store  # noqa: E402
from pipeline.metrics import ist_day  # noqa: E402
from pipeline.paths import DATA, app_config, app_dir, load_json, save_json, watchlist  # noqa: E402
from pipeline.redact import redact  # noqa: E402


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def category_trend(app_key: str, current: dict) -> dict:
    """Each category's share of complaints, week by week, from saved weekly reports."""
    weeks = [r for r in (load_json(f) for f in sorted((app_dir(app_key) / "weeks").glob("*.json"))[-5:])
             if r.get("ai", {}).get("status") == "ok" and r["data_through"] != current["data_through"]]
    weeks.append(current)
    rows = []
    for c in classify.categories()["categories"]:
        shares = []
        for rep in weeks:
            match = [x for x in rep["ai"]["categories"] if x["key"] == c["key"]]
            shares.append(match[0]["complaint_share"] if match else None)
        rows.append({"key": c["key"], "name": c["name"], "shares": shares})
    return {"weeks": [w["data_through"] for w in weeks], "rows": rows}


LONG = 9          # happy reviews this long often hide a complaint ("great app, but why did you remove...")
LONG_CAP = 300    # most long happy reviews read per app per 4 weeks; only an app with a review campaign reaches it
SHORT_CAP = 100   # "good app" and "nice" say little, so a small sample is enough


def topic_rows(report: dict, reviews: dict) -> tuple[list[dict], dict, dict]:
    """The reviews the AI reads: last 4 weeks, each repeated text once. Returns (rows, weights, counts).

    Every 1 to 3 star review is read, so no real problem is lost to sampling. A sampled happy
    review gets a weight, so each app's topic shares stay fair."""
    tw = report["topic_window"]
    rows = signals.dedupe([r for r in reviews.values() if tw["start"] <= ist_day(r["at"]) <= tw["end"]])
    eligible = [r for r in rows if classify.eligible(r)]
    picked = [r for r in eligible if r["stars"] <= 3]
    weights, counts = {r["id"]: 1.0 for r in picked}, {"unhappy": len(picked), "happy": len(eligible) - len(picked)}
    happy = [r for r in eligible if r["stars"] >= 4]
    for part, cap in (([r for r in happy if signals.words(r["text"]) >= LONG], LONG_CAP),
                      ([r for r in happy if signals.words(r["text"]) < LONG], SHORT_CAP)):
        rate = min(1.0, cap / len(part)) if part else 1.0
        chosen = [r for r in part if signals.in_sample(r["id"], rate)]
        weights.update({r["id"]: len(part) / len(chosen) for r in chosen})
        picked += chosen
    return picked, weights, {**counts, "happy_read": len(picked) - counts["unhappy"]}


def code_signals(app: dict, report: dict, reviews: dict) -> dict:
    """Signals that need no AI, so they work even before the AI keys are added."""
    tw = report["topic_window"]
    rows = [r for r in reviews.values() if tw["start"] <= ist_day(r["at"]) <= tw["end"]]
    week = [r for r in rows if report["window"]["start"] <= ist_day(r["at"]) <= report["window"]["end"]]
    return {
        "campaign": signals.campaign(week),
        "replies": signals.replies(rows, report["data_through"]),
        "rivals": signals.rival_mentions(signals.dedupe(rows), app, watchlist()["apps"]),
    }


def add_ai(app: dict, report: dict, reviews: dict, stability: bool):
    rows, weights, sample = topic_rows(report, reviews)
    labels, models = classify.label(app, rows)
    table = insights.category_table(rows, labels, weights)

    found, more = problems.find(app, rows, labels)
    models |= more
    counted = problems.tally(found, report["data_through"])
    insights.verify_quotes([p["quote"]["text"] for p in counted if p["quote"]], reviews)

    bad = problems.bad_days(report, found)
    if bad:
        bad["text"] = present.bad_days(bad)

    ai = {
        "status": "ok",
        "models": sorted(models),
        "coverage": {"labelled": sum(1 for r in rows if r["id"] in labels), "eligible": len(rows)},
        "sample": sample,
        "problems": counted,
        "categories": table,
        "top_topics": insights.top_topics(table),
        "launches": insights.launch_table(rows, labels, app.get("launches", [])),
        "bad_days": bad,
    }
    spot = insights.spot_check(app, rows, labels, report["data_through"], stability=stability)
    return ai, spot


def run_app(app_key: str, trigger: str, focus: str) -> dict:
    app = app_config(app_key)
    folder = app_dir(app_key)
    reviews = store.load_all(app_key)
    newest = store.newest_at(reviews)
    recent = [r for r in reviews.values() if newest and r["at"] >= newest[:8]]   # this month's stored reviews
    backfill = any("replied" not in r for r in recent)                          # stored before reply status was kept
    fresh = fetch.fetch_since(app["play_id"], fetch.default_since(newest, backfill))
    changed = store.upsert(app_key, reviews, fresh)
    report = {
        "app": app["key"], "app_name": app["name"], "trigger": trigger,
        "generated_at": now_iso(), "fetched": len(fresh), "new_or_edited": changed,
        **metrics.build(reviews, datetime.now(timezone.utc)),
    }
    report["signals"] = code_signals(app, report, reviews)
    spot = None
    if llm.configured():
        report["ai"], spot = add_ai(app, report, reviews, stability=app_key == focus)
        report["category_trend"] = category_trend(app_key, report)
    else:
        report["ai"] = {"status": "not_configured"}
    report["verdict"] = present.verdict(report)

    # Every check has passed, so the new report may replace the old one.
    save_json(folder / "latest.json", report)
    if trigger == "schedule":
        save_json(folder / "weeks" / f"{report['data_through']}.json", report)
    if spot:
        (folder / "spotcheck.md").write_text(spot, encoding="utf-8")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="all")
    ap.add_argument("--trigger", choices=["schedule", "manual"], default="manual")
    args = ap.parse_args()
    wl = watchlist()
    keys = [a["key"] for a in wl["apps"]] if args.app == "all" else [args.app]

    failures, problems = [], []
    for key in keys:
        status_path = app_dir(key) / "status.json"
        status = load_json(status_path, {}) or {}
        status["last_attempt"] = now_iso()
        try:
            rep = run_app(key, args.trigger, wl["focus"])
            status.update(ok=True, last_success=rep["generated_at"], last_error=None, ai=rep["ai"]["status"])
            s = rep["summary"]
            print(f"OK {key}: fetched {rep['fetched']}, {s['reviews']} reviews, avg {s['avg_rating']}, "
                  f"unusual days {len(rep['unusual_days'])}, AI {rep['ai']['status']}")
        except Exception as e:
            err = redact(e)
            status.update(ok=False, last_error=f"{type(e).__name__}: {err}"[:500])
            failures.append(f"{app_config(key)['name']}: {err}")
            print(redact(traceback.format_exc()), file=sys.stderr)
            print(f"FAILED {key}: {err}. Its last good report was kept.", file=sys.stderr)
        save_json(status_path, status)

    # Once for all apps: comparison, PDFs, email.
    comp = compare.build()
    save_json(DATA / "compare.json", comp)
    for a in comp["apps"]:
        rep = load_json(app_dir(a["key"]) / "latest.json")
        if rep and rep.get("ai", {}).get("status") == "ok" and a["key"] in keys:
            try:
                brief.make_pdf(rep, app_dir(a["key"]) / "brief.pdf", comp)
            except Exception as e:
                problems.append(f"{a['name']} PDF: {redact(e)}")

    if emailer.configured():
        try:
            if failures:
                emailer.send(*emailer.failure(failures, run_url()))
            if args.trigger == "schedule":
                emailer.send(*emailer.weekly(comp, os.environ.get("SITE_URL", "").strip()))
        except Exception as e:
            problems.append(f"Email: {e}")

    for p in problems:
        print(f"WARNING {p}", file=sys.stderr)
    return 1 if failures else (2 if problems else 0)


def run_url() -> str:
    if not os.environ.get("GITHUB_RUN_ID"):
        return ""
    return f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"


if __name__ == "__main__":
    sys.exit(main())
