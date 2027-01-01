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


def test_every_run_in_a_week_describes_the_same_calendar_week():
    ist = metrics.IST
    for run_time in (datetime(2026, 12, 28, 0, 5, tzinfo=ist), datetime(2026, 12, 28, 16, 0, tzinfo=ist),
                     datetime(2027, 1, 2, 23, 0, tzinfo=ist), datetime(2027, 1, 3, 9, 0, tzinfo=ist)):
        start, end = metrics.last_full_week(run_time)
        assert (start.date().isoformat(), end.date().isoformat()) == ("2026-12-20", "2026-12-27"), run_time
    assert metrics.last_full_week(datetime(2027, 1, 4, 1, 0, tzinfo=ist))[1].date().isoformat() == "2027-01-03"


def week(stars):
    return {"week_ending": "x", **metrics.summarise([{"stars": s} for s in stars])}


def test_a_change_counts_only_when_it_is_bigger_than_chance():
    few = metrics.change([week([5] * 40 + [1] * 26), week([5] * 43 + [1] * 23)])
    many = metrics.change([week([5] * 4000 + [1] * 2600), week([5] * 4300 + [1] * 2300)])
    assert few["delta"] == many["delta"] > 0 and not few["real"] and many["real"]
    assert metrics.change([week([5])]) is None


def test_flags_a_bad_day_only():
    store = {}
    for d in range(1, 36):
        bad = d == 3
        for r in make(d, 5, 90) + make(d, 1, 60 if bad else 10, start_id=500):
            store[r["id"]] = r
    rep = metrics.build(store, NOW)
    flagged = [u["day"] for u in rep["unusual_days"]]
    assert flagged == ["2026-12-18"]
    assert rep["summary"]["reviews"] == sum(d["reviews"] for d in rep["days"])


def test_a_slow_fall_over_four_weeks_is_noticed_even_when_no_single_week_shows_it():
    trend = [week([5] * 53 + [1] * 12), week([5] * 48 + [1] * 17), week([5] * 43 + [1] * 22), week([5] * 38 + [1] * 27), week([5] * 33 + [1] * 32)]
    assert all(not metrics.change(trend[:i])["real"] for i in range(2, 6))
    assert metrics.slide(trend) == {"before": 4.26, "now": 3.03}


def test_no_slow_fall_is_claimed_for_a_rise_a_small_change_few_reviews_or_short_history():
    high, low = week([5] * 53 + [1] * 12), week([5] * 33 + [1] * 32)
    assert metrics.slide([low, low, low, low, high]) is None
    assert metrics.slide([high] * 4) is None
    assert metrics.slide([week([5] * 8 + [1] * 2)] * 4 + [week([5] * 6 + [1] * 4)]) is None
    assert metrics.slide([week([5] * 9000 + [4] * 1000)] * 4 + [week([5] * 8300 + [4] * 1700)]) is None        # sure, but only 0.07 stars
