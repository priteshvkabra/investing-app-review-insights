from datetime import datetime, timedelta, timezone

from pipeline import metrics

NOW = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)   # Monday 08:30 IST


def make(day_offset, stars, n, start_id=0):
    base = NOW - timedelta(days=day_offset)
    return [{"id": f"{day_offset}-{start_id + i}", "at": (base - timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "stars": stars, "text": "some review text here", "version": None, "thumbs": 0} for i in range(n)]


def test_numbers_are_exact():
    rows = make(2, 5, 8) + make(2, 1, 2)
    s = metrics.summarise(rows)
    assert s["reviews"] == 10 and s["avg_rating"] == 4.2 and s["one_star_share"] == 0.2


def test_scheduled_window_is_last_seven_full_days():
    start, end = metrics.window_bounds("schedule", NOW)
    assert (end - start).days == 7 and end.hour == 0


def test_flags_a_bad_day_only():
    store = {}
    for d in range(1, 36):
        bad = d == 3
        for r in make(d, 5, 90) + make(d, 1, 60 if bad else 10, start_id=500):
            store[r["id"]] = r
    rep = metrics.build(store, "schedule", NOW)
    flagged = [u["day"] for u in rep["unusual_days"]]
    assert len(flagged) == 1
    assert rep["summary"]["reviews"] == sum(d["reviews"] for d in rep["days"])
