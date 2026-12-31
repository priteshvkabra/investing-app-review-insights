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
from datetime import datetime, timedelta, timezone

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
    window = [r for r in reviews.values() if tw["start"] <= ist_day(r["at"]) <= tw["end"]]
    rows = signals.dedupe(window)
    eligible = [r for r in rows if classify.eligible(r)]
    picked = [r for r in eligible if r["stars"] <= 3]
    weights, counts = {r["id"]: 1.0 for r in picked}, {
        "unhappy": len(picked), "happy": len(eligible) - len(picked),
        "too_short": sum(r["stars"] <= 3 and not classify.eligible(r) for r in window)}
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
    tw = report["topic_window"]
    everyone = [r for r in signals.dedupe(reviews.values()) if tw["start"] <= ist_day(r["at"]) <= tw["end"] and classify.eligible(r)]
    pains, shares, unlisted = problems.tally(rows, labels, weights, report["data_through"], everyone, reviews)
    models.add(insights.write(app, pains))
    spike, ideas = problems.unusual(report, pains), problems.ideas(pains)
    for p in pains:
        del p["reviews"]
    insights.verify_quotes([p["quote"]["text"] for p in [*pains, unlisted] if p["quote"]], reviews)

    ai = {
        "status": "ok",
        "models": sorted(models - {""}),
        "coverage": {"labelled": sum(1 for r in rows if r["id"] in labels), "eligible": len(rows)},
        "sample": sample,
        "other_share": next((c["complaint_share"] for c in table if c["key"] == "other"), None),
        "categories": table,
        "problem_shares": shares,
        "unlisted": unlisted,
        "top_pains": pains,
        "launches": insights.launch_table(rows, labels, app.get("launches", [])),
        "spike": spike,
        "ideas": ideas,
    }
    spot = insights.spot_check(app, rows, labels, report["data_through"], stability=stability)
    return ai, spot


def run_app(app_key: str, trigger: str, focus: str) -> dict:
    app = app_config(app_key)
    folder = app_dir(app_key)
    reviews = store.load_all(app_key)
    fresh = fetch.fetch_since(app["play_id"], fetch.default_since(store.newest_at(reviews)))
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
    report["headline"] = present.headline(report)

    # Every check has passed, so the new report may replace the old one.
    save_json(folder / "latest.json", report)
    if trigger == "schedule":
        save_json(folder / "weeks" / f"{report['data_through']}.json", report)
    if spot:
        (folder / "spotcheck.md").write_text(spot, encoding="utf-8")
    return report


def already_done(app_key: str) -> bool:
    rep, status = (load_json(app_dir(app_key) / f) or {} for f in ("latest.json", "status.json"))
    week = (metrics.last_full_week(datetime.now(timezone.utc))[1] - timedelta(days=1)).date().isoformat()
    return (rep.get("trigger") == "schedule" and rep.get("data_through") == week
            and (rep.get("ai") or {}).get("status") == "ok" and status.get("ok") is True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="all")
    ap.add_argument("--trigger", choices=["schedule", "manual"], default="manual")
    args = ap.parse_args()
    wl = watchlist()
    keys = [a["key"] for a in wl["apps"]] if args.app == "all" else [args.app]

    if args.trigger == "schedule":                 # the backup run on Monday does only what the first run could not
        keys = [k for k in keys if not already_done(k)]
        if not keys:
            print("OK every app already has this week's report")
            return 0

    failures, warnings = [], []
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
        # All five, because each names its rivals. A report from before the shared problem list keeps the PDF it has.
        if rep and "problem_shares" in (rep.get("ai") or {}):
            try:
                brief.make_pdf(rep, app_dir(a["key"]) / "brief.pdf", a["better"])
            except Exception as e:
                warnings.append(f"{a['name']} PDF: {redact(e)}")

    if emailer.configured():
        try:
            if failures:
                emailer.send(*emailer.failure(failures, run_url()))
            if args.trigger == "schedule":
                emailer.send(*emailer.weekly(comp, os.environ.get("SITE_URL", "").strip()))
        except Exception as e:
            warnings.append(f"Email: {e}")

    for p in warnings:
        print(f"WARNING {p}", file=sys.stderr)
    return 1 if failures else (2 if warnings else 0)


def run_url() -> str:
    if not os.environ.get("GITHUB_RUN_ID"):
        return ""
    return f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}"


if __name__ == "__main__":
    sys.exit(main())
