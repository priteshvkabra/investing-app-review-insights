"""One run: fetch, store, number-crunch, AI insights, save, PDF, email.

python -m pipeline.run --app groww --trigger schedule|manual

Trust and failure rules:
- Numbers come from code. Quotes are picked by code and checked word for word.
- If fetching or the AI fails, the last good report stays untouched, status.json
  says what happened, you get an alert email, and the run is marked failed.
- If only the PDF or the email fails, the new report is still published and
  the run is marked failed so you hear about it.
"""
import argparse
import os
import sys
import time
import traceback
from datetime import date, datetime, timezone

# The scraper turns review times into this machine's local time, so pin it to UTC
# here as well as in the workflow. Then a run anywhere stores the same times.
os.environ["TZ"] = "UTC"
time.tzset()

from pipeline import brief, classify, emailer, fetch, insights, llm, metrics, store  # noqa: E402
from pipeline.metrics import ist_day  # noqa: E402
from pipeline.paths import app_config, app_dir, load_json, save_json  # noqa: E402


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def day_label(iso: str) -> str:
    x = date.fromisoformat(iso)
    return f"{x.strftime('%a')} {x.day} {x.strftime('%b')}"


def category_trend(app_key: str, current: dict) -> dict:
    """Each category's share of complaints, week by week, from saved weekly reports."""
    weeks = []
    for f in sorted((app_dir(app_key) / "weeks").glob("*.json"))[-5:]:
        rep = load_json(f)
        if rep.get("ai", {}).get("status") == "ok" and rep["data_through"] != current["data_through"]:
            weeks.append(rep)
    weeks.append(current)
    names = {c["key"]: c["name"] for c in classify.categories()["categories"]}
    rows = []
    for key, name in names.items():
        shares = []
        for rep in weeks:
            match = [c for c in rep["ai"]["categories"] if c["key"] == key]
            shares.append(match[0]["complaint_share"] if match else None)
        rows.append({"key": key, "name": name, "shares": shares})
    return {"weeks": [w["data_through"] for w in weeks], "rows": rows}


def add_ai(app: dict, report: dict, reviews: dict) -> dict:
    start, end = report["window"]["start"], report["window"]["end"]
    rows = [r for r in reviews.values() if start <= ist_day(r["at"]) <= end]
    labels, models = classify.label(app, rows)
    eligible = [r for r in rows if classify.eligible(r)]
    table = insights.category_table(rows, labels)
    pains = insights.top_pains(table)
    for p in pains:
        p["quote"] = insights.pick_quote(rows, labels, p["key"])

    spike = None
    if report["unusual_days"]:
        u = report["unusual_days"][-1]
        that_day = [(r, labels[r["id"]]) for r in rows if ist_day(r["at"]) == u["day"] and r["id"] in labels]
        top = {}
        for _, l in that_day:
            if l["feeling"] in insights.COMPLAINT and l["category"] != "other":
                top[l["category"]] = top.get(l["category"], 0) + 1
        names = {c["key"]: c["name"] for c in table}
        spike = {"day": u["day"], "label": day_label(u["day"]), "reasons": u["reasons"],
                 "top_categories": [{"name": names[k], "complaints": n}
                                    for k, n in sorted(top.items(), key=lambda x: -x[1])[:2]]}

    text, write_model = insights.write(app, rows, labels, pains, spike)
    by_key = {p["key"]: p for p in text["pains"]}
    for p in pains:
        p["summary"], p["idea"] = by_key[p["key"]]["summary"], by_key[p["key"]]["idea"]
    if spike:
        spike["summary"] = text["spike_summary"]

    insights.verify_quotes([p["quote"]["text"] for p in pains if p.get("quote")], reviews)
    return {
        "status": "ok",
        "models": sorted(models | {write_model}),
        "coverage": {"labelled": sum(1 for r in eligible if r["id"] in labels), "eligible": len(eligible)},
        "headline": text["headline"],
        "categories": table,
        "top_pains": pains,
        "launches": insights.launch_table(rows, labels, app.get("launches", [])),
        "spike": spike,
        "ideas": text["ideas"],
    }, rows, labels


def run(app_key: str, trigger: str) -> tuple[dict, list[str]]:
    app = app_config(app_key)
    folder = app_dir(app_key)
    reviews = store.load_all(app_key)
    since = fetch.default_since(store.newest_at(reviews))
    fresh = fetch.fetch_since(app["play_id"], since)
    changed = store.upsert(app_key, reviews, fresh)

    report = {
        "app": app["key"], "app_name": app["name"], "trigger": trigger,
        "generated_at": now_iso(), "fetched": len(fresh), "new_or_edited": changed,
        "baseline_label": "previous four weeks",
        **metrics.build(reviews),
    }
    if llm.configured():
        report["ai"], rows, labels = add_ai(app, report, reviews)
        report["category_trend"] = category_trend(app_key, report)
    else:
        report["ai"] = {"status": "not_configured"}
        rows = labels = None

    # Publish. Every check above has passed, so the new report can replace the old one.
    save_json(folder / "latest.json", report)
    if trigger == "schedule":
        save_json(folder / "weeks" / f"{report['data_through']}.json", report)

    problems = []
    if report["ai"]["status"] == "ok":
        (folder / "spotcheck.md").write_text(
            insights.spot_check(app, rows, labels, report["data_through"]), encoding="utf-8")
        try:
            brief.make_pdf(report, folder / "brief.pdf")
        except Exception as e:
            problems.append(f"PDF brief: {e}")
    if trigger == "schedule" and emailer.configured():
        try:
            emailer.send(*emailer.weekly(report, os.environ.get("SITE_URL", "")))
        except Exception as e:
            problems.append(f"Weekly email: {e}")
    return report, problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="groww")
    ap.add_argument("--trigger", choices=["schedule", "manual"], default="manual")
    args = ap.parse_args()
    status_path = app_dir(args.app) / "status.json"
    status = load_json(status_path, {}) or {}
    status["last_attempt"] = now_iso()
    try:
        report, problems = run(args.app, args.trigger)
    except Exception as e:
        status.update(ok=False, last_error=f"{type(e).__name__}: {e}"[:500])
        save_json(status_path, status)
        traceback.print_exc()
        print(f"FAILED {args.app}: {e}. The last good report was kept.", file=sys.stderr)
        if emailer.configured():
            run_url = (f"{os.environ.get('GITHUB_SERVER_URL')}/{os.environ.get('GITHUB_REPOSITORY')}"
                       f"/actions/runs/{os.environ.get('GITHUB_RUN_ID')}") if os.environ.get("GITHUB_RUN_ID") else ""
            try:
                emailer.send(*emailer.failure(app_config(args.app)["name"], str(e), status.get("last_success"), run_url))
            except Exception as mail_err:
                print(f"Alert email also failed: {mail_err}", file=sys.stderr)
        return 1

    status.update(ok=True, last_success=report["generated_at"], last_error=None,
                  warnings=problems or None, ai=report["ai"]["status"])
    save_json(status_path, status)
    s = report["summary"]
    print(f"OK {args.app}: fetched {report['fetched']}, window {s['reviews']} reviews, avg {s['avg_rating']}, "
          f"1-star {s['one_star_share']}, unusual days {len(report['unusual_days'])}, AI {report['ai']['status']}")
    for p in problems:
        print(f"WARNING {p}", file=sys.stderr)
    return 2 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
