"""Phase 2: put every app's latest report side by side. All numbers come from the reports (code)."""
from pipeline.paths import app_dir, load_json, watchlist

MIN_LABELLED = 30      # an app needs this many categorised reviews before it is compared
CLEAR_GAP = 0.05       # five points of complaint share counts as clearly better


def build() -> dict:
    wl = watchlist()
    apps = []
    for app in wl["apps"]:
        rep = load_json(app_dir(app["key"]) / "latest.json")
        status = load_json(app_dir(app["key"]) / "status.json", {}) or {}
        entry = {k: app[k] for k in ("key", "name", "short", "accent")}
        entry["ok"] = status.get("ok", rep is not None)
        if rep:
            ai = rep.get("ai") or {}
            entry.update({
                "data_through": rep["data_through"], "generated_at": rep["generated_at"],
                "summary": rep["summary"], "baseline": rep["baseline"],
                "weekly_trend": [{k: w[k] for k in ("week_ending", "avg_rating", "reviews")} for w in rep["weekly_trend"]],
                "change": rep.get("change"),
                "unusual_days": [{"day": u["day"], "reasons": u["reasons"]} for u in rep["unusual_days"]],
                "ai_ok": ai.get("status") == "ok" and ai["coverage"]["labelled"] >= MIN_LABELLED,
                "shares": {c["key"]: c["complaint_share"] for c in ai.get("categories", [])},
                "topics": ai.get("top_topics", []),
                "top_problem": next(iter(ai.get("problems", [])), None),
                "topic_window": rep.get("topic_window"),
                **{k: (rep.get("signals") or {}).get(k) for k in ("campaign", "replies", "rivals")},
            })
        apps.append(entry)
    for a in apps:
        a["better"] = better_rivals(a, apps)
    return {"focus": wl["focus"], "apps": apps}


def better_rivals(app: dict, apps: list[dict]) -> list[dict]:
    """For each topic the app's users complain about most, the rival with a clearly lower share of complaints there."""
    if not app.get("ai_ok"):
        return []
    out = []
    for key in app["topics"]:
        mine = app["shares"].get(key)
        rivals = [(r["shares"][key], r) for r in apps
                  if r["key"] != app["key"] and r.get("ai_ok") and key in r["shares"]]
        if mine is None or not rivals:
            continue
        share, best = min(rivals, key=lambda x: (x[0], x[1]["key"]))
        if mine - share >= CLEAR_GAP:
            out.append({"category": key, "share": mine, "rival": best["name"], "rival_short": best["short"],
                        "rival_share": share})
    return out
