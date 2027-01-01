"""Every number in the report is computed here, in code. The AI never produces numbers."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev

IST = timezone(timedelta(hours=5, minutes=30))
BASELINE_DAYS = 28
TOPIC_DAYS = 28        # topics use 4 weeks, so apps with few reviews still give a steady picture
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
        "one_star_share": round(stars[0] / n, 4) if n else None,
        "happy_share": round((stars[3] + stars[4]) / n, 4) if n else None,
    }


def last_full_week(now: datetime) -> tuple[datetime, datetime]:
    """The last full Sunday to Saturday week (IST), as (start, end), where end is the Sunday after it.

    The week comes from the calendar, never from an app's own newest review. So all five apps,
    late runs and manual runs always describe the same seven days. The Play Store shows reviews
    about a day late, so a week counts as full only one day after it ends.
    """
    day = (now.astimezone(IST) - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = day - timedelta(days=(day.weekday() + 1) % 7)
    return end - timedelta(days=7), end


def by_day(rows):
    days = defaultdict(list)
    for r in rows:
        days[ist_day(r["at"])].append(r)
    return days


def _stats(days: list[dict]):
    return (mean(b["one_star_share"] for b in days), pstdev(b["one_star_share"] for b in days),
            mean(b["avg_rating"] for b in days), pstdev(b["avg_rating"] for b in days),
            mean(b["reviews"] for b in days), pstdev(b["reviews"] for b in days))


def unusual_days(window_rows, baseline_rows) -> list[dict]:
    """Flag a day whose 1-star share, rating or volume is far from normal.
    Weekdays are compared with weekdays and weekends with weekends: markets are shut at
    the weekend, and fewer, different people write reviews then."""
    base = {"weekday": [], "weekend": []}
    for day, rows in by_day(baseline_rows).items():
        s = summarise(rows)
        if s["reviews"] >= 10:
            base["weekend" if datetime.fromisoformat(day).weekday() >= 5 else "weekday"].append(s)
    out = []
    for day, rows in sorted(by_day(window_rows).items()):
        kind = "weekend" if datetime.fromisoformat(day).weekday() >= 5 else "weekday"
        ref = base[kind]
        if len(ref) < (6 if kind == "weekend" else 14):
            continue   # not enough history of this kind of day yet
        s_mean, s_sd, r_mean, r_sd, n_mean, n_sd = _stats(ref)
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
            out.append({"day": day, **s, "usual_reviews": round(n_mean), "reasons": reasons})
    return out


def weekly_trend(all_rows, end: datetime, weeks: int = 12) -> list[dict]:
    """Sunday to Saturday weeks up to the report's last day, oldest first.
    Only whole weeks are shown, so a half-fetched first week never skews the chart."""
    if not all_rows:
        return []
    first = parse(all_rows[0]["at"])
    out = []
    for k in range(weeks):
        b_end = end - timedelta(days=7 * k)
        b_start = b_end - timedelta(days=7)
        if b_start < first:
            break
        rows = [r for r in all_rows if b_start <= parse(r["at"]) < b_end]
        if not rows:
            break
        out.append({"week_ending": (b_end - timedelta(days=1)).date().isoformat(), **summarise(rows)})
    return out[::-1]


def _gap(before: dict, now: dict, sure: float, least: float) -> bool:
    """Whether two weeks' ratings differ by more than chance. With 70 reviews, an average
    can jump by half a star for no reason at all."""
    def spread(w):
        n, m = w["reviews"], sum(int(s) * c for s, c in w["stars"].items()) / w["reviews"]
        return m, sum(c * (int(s) - m) ** 2 for s, c in w["stars"].items()) / n / n
    (m1, v1), (m2, v2) = spread(before), spread(now)
    return abs(m2 - m1) > sure * (v1 + v2) ** 0.5 and round(abs(m2 - m1), 2) >= least


def change(trend: list[dict]) -> dict | None:
    """This week against last week, and whether the change is bigger than chance (95% confidence)."""
    if len(trend) < 2:
        return None
    before, now = trend[-2], trend[-1]
    return {"before": before["avg_rating"], "now": now["avg_rating"],
            "delta": round(now["avg_rating"] - before["avg_rating"], 2), "real": _gap(before, now, 1.96, 0.05)}


def slide(trend: list[dict]) -> dict | None:
    """A fall over four weeks that no single week shows. It is a second test on the same
    rating, so it has to be surer (99% confidence) and bigger (0.1 stars)."""
    if len(trend) < 5:
        return None
    before, now = trend[-5], trend[-1]
    fell = now["avg_rating"] < before["avg_rating"] and _gap(before, now, 2.58, 0.1)
    return {"before": before["avg_rating"], "now": now["avg_rating"]} if fell else None


def build(store: dict, now: datetime) -> dict:
    rows = sorted(store.values(), key=lambda r: r["at"])
    start, end = last_full_week(now)
    b_start = start - timedelta(days=BASELINE_DAYS)
    win = [r for r in rows if start <= parse(r["at"]) < end]
    if not win:
        raise ValueError(f"No reviews found for the week from {start.date()}")
    base = [r for r in rows if b_start <= parse(r["at"]) < start]
    days = [{"day": d, **summarise(v)} for d, v in sorted(by_day(win).items())]
    last_day = (end - timedelta(days=1)).date().isoformat()
    trend = weekly_trend(rows, end)
    return {
        "window": {"start": start.date().isoformat(), "end": last_day},
        "data_through": last_day,
        "topic_window": {"start": (end - timedelta(days=TOPIC_DAYS)).date().isoformat(), "end": last_day},
        "summary": summarise(win),
        "baseline": summarise(base),
        "days": days,
        "unusual_days": unusual_days(win, base),
        "weekly_trend": trend,
        "change": change(trend),
        "slide": slide(trend),
    }
