"""Every number in the report is computed here, in code. The AI never produces numbers."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev

IST = timezone(timedelta(hours=5, minutes=30))
BASELINE_DAYS = 28
MIN_DAY_REVIEWS = 20      # too few reviews in a day is noise, not a signal


def parse(at: str) -> datetime:
    return datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def ist_day(at: str) -> str:
    return parse(at).astimezone(IST).date().isoformat()


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    stars = [0] * 5
    for r in rows:
        stars[r["stars"] - 1] += 1
    return {
        "reviews": n,
        "avg_rating": round(sum(r["stars"] for r in rows) / n, 2) if n else None,
        "stars": {str(i + 1): stars[i] for i in range(5)},
        "one_star_share": round(stars[0] / n, 3) if n else None,
        "happy_share": round((stars[3] + stars[4]) / n, 3) if n else None,
    }


def window_bounds(trigger: str, now: datetime | None = None) -> tuple[datetime, datetime]:
    """Scheduled runs cover the last 7 full days (IST). Manual runs cover the 7 days up to now."""
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    if trigger == "schedule":
        end = now.replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        end = now
    return end - timedelta(days=7), end


def by_day(rows):
    days = defaultdict(list)
    for r in rows:
        days[ist_day(r["at"])].append(r)
    return days


def unusual_days(window_rows, baseline_rows, full_days: set[str]) -> list[dict]:
    """Flag a day whose 1-star share, rating or volume is far from the 4 weeks before."""
    base = [summarise(v) for v in by_day(baseline_rows).values()]
    base = [b for b in base if b["reviews"] >= 10]
    if len(base) < 14:
        return []   # not enough history yet to judge
    s_mean, s_sd = mean(b["one_star_share"] for b in base), pstdev(b["one_star_share"] for b in base)
    r_mean, r_sd = mean(b["avg_rating"] for b in base), pstdev(b["avg_rating"] for b in base)
    n_mean, n_sd = mean(b["reviews"] for b in base), pstdev(b["reviews"] for b in base)
    out = []
    for day, rows in sorted(by_day(window_rows).items()):
        if day not in full_days:
            continue
        s = summarise(rows)
        if s["reviews"] < MIN_DAY_REVIEWS:
            continue
        reasons = []
        if s["one_star_share"] >= s_mean + max(2 * s_sd, 0.05):
            reasons.append(f"1-star share {s['one_star_share']:.0%} vs usual {s_mean:.0%}")
        if s["avg_rating"] <= r_mean - max(2 * r_sd, 0.15):
            reasons.append(f"average rating {s['avg_rating']:.2f} vs usual {r_mean:.2f}")
        if s["reviews"] >= n_mean + max(3 * n_sd, 30):
            reasons.append(f"{s['reviews']} reviews vs usual {n_mean:.0f}")
        if reasons:
            out.append({"day": day, **s, "reasons": reasons})
    return out


def weekly_trend(all_rows, weeks: int = 12) -> list[dict]:
    """Average rating and 1-star share per ISO week (IST), oldest first."""
    groups = defaultdict(list)
    for r in all_rows:
        y, w, _ = parse(r["at"]).astimezone(IST).isocalendar()
        groups[f"{y}-W{w:02d}"].append(r)
    keys = sorted(groups)[-weeks:]
    return [{"week": k, **summarise(groups[k])} for k in keys]


def build(store: dict, trigger: str, now: datetime | None = None) -> dict:
    start, end = window_bounds(trigger, now)
    b_start = start - timedelta(days=BASELINE_DAYS)
    rows = sorted(store.values(), key=lambda r: r["at"])
    win = [r for r in rows if start <= parse(r["at"]) < end]
    base = [r for r in rows if b_start <= parse(r["at"]) < start]
    full_days = {(start + timedelta(days=i)).date().isoformat() for i in range(7)}
    if trigger != "schedule":
        # a rolling window cuts its first and last days, so only whole days are judged
        full_days.discard(start.date().isoformat())
        full_days.add((start + timedelta(days=7)).date().isoformat())
        full_days.discard(end.date().isoformat())
    days = [{"day": d, **summarise(v)} for d, v in sorted(by_day(win).items())]
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "summary": summarise(win),
        "baseline": summarise(base),
        "days": days,
        "unusual_days": unusual_days(win, base, full_days),
        "weekly_trend": weekly_trend(rows),
        "with_text": sum(1 for r in win if len(r["text"].split()) >= 3),
    }
