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
from datetime import date, datetime, timezone

# The scraper turns review times into this machine's local time, so pin it to UTC.
os.environ["TZ"] = "UTC"
time.tzset()

from pipeline import brief, classify, compare, emailer, fetch, insights, llm, metrics, signals, store  # noqa: E402
from pipeline.metrics import ist_day  # noqa: E402
from pipeline.paths import DATA, app_config, app_dir, load_json, save_json, watchlist  # noqa: E402
from pipeline.redact import redact  # noqa: E402


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def day_label(iso: str) -> str:
    x = date.fromisoformat(iso)
    return f"{x.strftime('%a')} {x.day} {x.strftime('%b')}"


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


LABEL_CAP = 600   # most reviews labelled per app per 4 weeks; larger apps use a stable random sample


def topic_rows(report: dict, reviews: dict) -> tuple[list[dict], dict]:
    """The reviews used for topics: last 4 weeks, each repeated text once, at most LABEL_CAP with text."""
    tw = report["topic_window"]
    rows = signals.dedupe([r for r in reviews.values() if tw["start"] <= ist_day(r["at"]) <= tw["end"]])
    eligible = [r for r in rows if classify.eligible(r)]
    rate = min(1.0, LABEL_CAP / len(eligible)) if eligible else 1.0
    picked = [r for r in eligible if signals.in_sample(r["id"], rate)]
    return picked, {"eligible": len(eligible), "picked": len(picked), "sampled": rate < 1}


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
    rows, sample = topic_rows(report, reviews)
    labels, models = classify.label(app, rows)
    eligible = rows
    table = insights.category_table(rows, labels)
    pains = insights.top_pains(table)
    for p in pains:
        p["quote"] = insights.pick_quote(rows, labels, p["key"])

    spike, spike_rows = None, []
    if report["unusual_days"]:
        u = report["unusual_days"][-1]
        # The unusual day is labelled in full (up to 200), not sampled, so its story is complete.
        spike_rows = [r for r in signals.dedupe(r for r in reviews.values() if ist_day(r["at"]) == u["day"])
                      if classify.eligible(r)][:200]
        labels, more = classify.label(app, spike_rows)
        models |= more
        counts = {}
        for r in spike_rows:
            lab = labels.get(r["id"])
            if ist_day(r["at"]) == u["day"] and lab and lab["feeling"] in insights.COMPLAINT and lab["category"] != "other":
                counts[lab["category"]] = counts.get(lab["category"], 0) + 1
        names = {c["key"]: c["name"] for c in table}
        spike = {"day": u["day"], "label": day_label(u["day"]), "reasons": u["reasons"],
                 "top_categories": [{"name": names[k], "complaints": n}
                                    for k, n in sorted(counts.items(), key=lambda x: -x[1])[:2]]}

    text, write_model = insights.write(app, rows, labels, pains, spike, spike_rows)
    by_key = {p["key"]: p for p in text["pains"]}
    for p in pains:
        p["summary"], p["idea"] = by_key[p["key"]]["summary"], by_key[p["key"]]["idea"]
    if spike:
        spike["summary"] = text["spike_summary"]
    insights.verify_quotes([p["quote"]["text"] for p in pains if p.get("quote")], reviews)

    ai = {
        "status": "ok",
        "models": sorted(models | {write_model}),
        "coverage": {"labelled": sum(1 for r in eligible if r["id"] in labels), "eligible": len(eligible)},
        "sample": sample,
        "other_share": next((c["complaint_share"] for c in table if c["key"] == "other"), None),
        "headline": text["headline"],
        "categories": table,
        "top_pains": pains,
        "launches": insights.launch_table(rows, labels, app.get("launches", [])),
        "spike": spike,
        "ideas": text["ideas"],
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
        **metrics.build(reviews),
    }
    report["signals"] = code_signals(app, report, reviews)
    spot = None
    if llm.configured():
        report["ai"], spot = add_ai(app, report, reviews, stability=app_key == focus)
        report["category_trend"] = category_trend(app_key, report)
    else:
        report["ai"] = {"status": "not_configured"}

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
                brief.make_pdf(rep, app_dir(a["key"]) / "brief.pdf", a["better"])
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
