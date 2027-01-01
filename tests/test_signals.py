from pipeline import signals

APPS = [{"key": "groww", "name": "Groww", "aliases": ["groww"]},
        {"key": "zerodha", "name": "Zerodha Kite", "aliases": ["zerodha", "kite"]},
        {"key": "dhan", "name": "Dhan", "aliases": ["dhan"]}]


def rev(i, text, stars=3, day="2026-12-10", **kw):
    return {"id": str(i), "at": f"{day}T10:00:00Z", "stars": stars, "text": text, "thumbs": kw.pop("thumbs", 0), **kw}


def test_copy_paste_campaign_is_flagged_and_counted_once():
    rows = [rev(i, "Dhan makes portfolio monitoring straightforward and easy", 5) for i in range(20)]
    rows += [rev(100 + i, f"real review number {i} about charges and support") for i in range(40)]
    c = signals.campaign(rows)
    assert c["flag"] and c["duplicate_share"] >= 0.3
    assert len(signals.dedupe(rows)) == 41


def test_normal_app_is_not_flagged():
    rows = [rev(i, f"distinct complaint {i} about withdrawals taking long") for i in range(60)]
    rows += [rev(99, "very good app"), rev(98, "very good app")]
    assert signals.campaign(rows)["flag"] is False


def test_public_quotes_skip_names_and_abuse():
    assert signals.safe_quote("Withdrawal took three days and support did not reply at all")
    assert signals.safe_quote("Groww Team please fix the Customer Care response time")
    assert not signals.safe_quote("Called support and Ravi Kumar never called back about my refund")
    assert not signals.safe_quote("This shit app lost my money during market hours today")


def test_rival_mentions_ignore_own_name_and_spot_switching():
    rows = [rev(1, "Groww is fine but I switched to Zerodha because charts never load properly"),
            rev(2, "Groww app works well for mutual funds and SIP every month"),
            rev(3, "Kite has better charts than this app, honestly thinking about it"),
            rev(4, "dhanyavad for the quick support on my withdrawal issue")]
    out = signals.rival_mentions(rows, APPS[0], APPS)
    kite = next(x for x in out if x["rival"] == "zerodha")
    assert kite["reviews"] == 2 and kite["switching"] == 2
    assert all(x["rival"] != "groww" for x in out)
    assert all(x["rival"] != "dhan" for x in out)        # "dhanyavad" is thanks, not Dhan


def test_rating_drag_points_at_the_topic_that_costs_stars():
    rows, labels = [], {}
    for i in range(40):
        bad = i < 10
        rows.append(rev(i, "x y z", 1 if bad else 5))
        labels[str(i)] = {"category": "payments" if bad else "design"}
    drag = signals.rating_drag(rows, labels, ["payments", "design", "kyc"])
    assert drag["payments"] == 1.0 and drag["design"] < 0 and drag["kyc"] is None


def test_reply_rate_skips_the_last_days_and_old_rows_without_data():
    end = "2026-12-18"
    rows = [rev(i, "bad", 1, "2026-12-05", replied=i % 2 == 0,
                replied_at="2026-12-06T10:00:00Z" if i % 2 == 0 else None) for i in range(20)]
    rows += [rev(100 + i, "bad", 1, "2026-12-17", replied=False, replied_at=None) for i in range(20)]   # too recent
    rows += [rev(200 + i, "bad", 1, "2026-12-05") for i in range(5)]                                   # no reply data
    r = signals.replies(rows, end)
    assert r["reviews"] == 20 and r["rate"] == 0.5 and r["median_hours"] == 24.0


def test_sample_is_stable():
    ids = [str(i) for i in range(2000)]
    a = [i for i in ids if signals.in_sample(i, 0.3)]
    b = [i for i in ids if signals.in_sample(i, 0.3)]
    assert a == b and 450 < len(a) < 750


def test_quotes_with_masked_swearing_are_never_shown():
    from pipeline import signals
    assert not signals.safe_quote("suddenly the app crashes and then b********** again")
    assert signals.safe_quote("suddenly the app crashes and then it opens again")
