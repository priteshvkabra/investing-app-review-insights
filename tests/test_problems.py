import json

import pytest

from pipeline import grade, llm, present, problems, textrules

APP = {"name": "Groww", "launches": []}


def rev(i, day, text="the exit button vanished after my order", stars=1, thumbs=0):
    return {"id": str(i), "at": f"{day}T06:00:00Z", "stars": stars, "text": text, "thumbs": thumbs}


def test_weeks_are_counted_from_the_last_day():
    rows = [rev(1, "2026-12-26"), rev(2, "2026-12-20"), rev(3, "2026-12-19"), rev(4, "2026-11-29"), rev(5, "2026-11-28")]
    assert problems.weekly_counts(rows, "2026-12-26") == [1, 0, 1, 2]


def test_rising_problems_come_first_then_the_biggest():
    def p(name, weeks):
        days = ["2026-12-02", "2026-12-09", "2026-12-16", "2026-12-23"]
        return {"name": name, "idea": "Fix it.",
                "reviews": [rev(f"{name}{d}{i}", d) for d, n in zip(days, weeks) for i in range(n)]}
    out = problems.tally([p("Charges", [9, 11, 6, 11]), p("Small", [1, 0, 1, 2]), p("Exit button", [0, 0, 1, 6]),
                          p("Tablets", [5, 7, 7, 5]), p("Rare", [0, 0, 0, 2])], "2026-12-26")
    assert [x["name"] for x in out] == ["Exit button", "Charges", "Tablets", "Small"]      # "Rare" is under 3 reviews
    assert [x["signal"] for x in out] == ["early", "strong", "strong", "early"] and out[0]["rising"]


def test_growing_means_above_every_week_before():
    assert problems.rising([0, 0, 1, 6]) and not problems.rising([0, 0, 0, 4])       # four reviews are too few
    assert not problems.rising([8, 3, 2, 7])                                          # it was higher three weeks ago


def test_the_page_never_shows_more_than_ten():
    many = [{"name": f"Problem {i}", "idea": "x", "reviews": [rev(f"{i}-{k}", "2026-12-22") for k in range(3)]} for i in range(25)]
    assert len(problems.tally(many, "2026-12-26")) == problems.SHOWN == 10


def test_quotes_prefer_this_week_and_skip_names():
    rows = [rev(1, "2026-12-02", "old complaint about the exit button here", thumbs=50), rev(2, "2026-12-22"),
            rev(3, "2026-12-23", "Ravi Kumar from support never called me back")]
    assert [r["id"] for r in problems.quotes(rows, "2026-12-26")] == ["2", "1"]


def ask(monkeypatch, *answers):
    queue = list(answers)
    reply = lambda model, prompt: json.dumps(queue.pop(0))
    monkeypatch.setattr(llm, "CALLERS", {"gemini": reply, "groq": reply})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)


def labelled(rows, category="orders"):
    return {r["id"]: {"category": category} for r in rows}


NAMED = {"problems": [{"topic": "orders", "name": "The exit button fails.", "covers": "Cannot leave a trade.", "idea": "Keep it working."}]}


def test_reviews_are_sorted_in_batches(monkeypatch):
    rows = [rev(i, "2026-12-22") for i in range(5)]
    monkeypatch.setattr(problems, "BATCH", 3)
    ask(monkeypatch, NAMED, {"sorted": {"r1": ["p1"], "r2": ["p1", "p1"], "r3": []}}, {"sorted": {"r4": ["p1"], "r5": []}})
    found, _ = problems.group(APP, rows, labelled(rows))
    assert [r["id"] for r in found[0]["reviews"]] == ["0", "1", "3"]


def test_leftover_reviews_get_a_second_look(monkeypatch):
    rows = [rev(i, "2026-12-22") for i in range(6)]
    more = {"problems": [{"topic": "orders", "name": "Support never replies.", "covers": "No answer.", "idea": "Show a waiting time."}]}
    ask(monkeypatch, NAMED, {"sorted": {f"r{i}": ["p1"] if i < 4 else [] for i in range(1, 7)}},
        more, {"sorted": {"r4": ["p1"], "r5": ["p1"], "r6": ["p1"]}})
    found, _ = problems.group(APP, rows, labelled(rows))
    assert [(p["name"], [r["id"] for r in p["reviews"]]) for p in found] == [
        ("The exit button fails.", ["0", "1", "2"]), ("Support never replies.", ["3", "4", "5"])]
    with pytest.raises(ValueError):
        problems._validate_names([], known=NAMED["problems"])(NAMED)          # a listed problem may not come back


def test_bad_ai_answers_are_refused():
    check = problems._validate_names(["Groww"])
    check(NAMED)
    for bad in ({"name": "It failed 20 times."}, {"name": ""}, {"name": "Trades missing, exit button failing"}, {"name": "App issues"}, {"idea": "one " * 23}):
        with pytest.raises(ValueError):
            check({"problems": [{**NAMED["problems"][0], **bad}]})
    check = problems._validate_sorted(["r1", "r2"], 1)
    check({"sorted": {"r1": ["p1"], "r2": []}})
    for bad in ({"r1": ["p1"]}, {"r1": ["p2"], "r2": []}, {"r1": [], "r2": [], "r3": []}):
        with pytest.raises(ValueError):
            check({"sorted": bad})


def test_verdict_claims_only_what_the_numbers_show():
    base = {"app_name": "Groww", "summary": {"avg_rating": 4.28},
            "change": {"before": 4.46, "now": 4.28, "delta": -0.18, "real": True}}
    top = {"name": "Trades do not appear on the screen.", "weeks": [0, 0, 1, 6], "rising": True}
    assert present.verdict({**base, "ai": {"problems": [top]}}) == (
        "Groww's average fell from 4.46 to 4.28 stars this week. "
        "The complaint growing fastest is “Trades do not appear on the screen.” 6 reviews mention it this week.")
    calm = {**base, "change": {**base["change"], "real": False}, "ai": {"problems": [{**top, "rising": False}]}}
    assert present.verdict(calm) == "Groww's average stayed about the same this week, at 4.28 stars."


def test_problem_numbers_read_as_sentences():
    p = {"weeks": [2, 1, 3, 5], "signal": "medium"}
    assert present.problem_numbers(p) == "5 reviews mention it this week, compared with 6 in the 3 weeks before. This is a fair signal."
    assert present.problem_numbers({"weeks": [0, 0, 3, 1], "signal": "early"}).startswith("1 review mentions it this week")
    assert present.problem_numbers({"weeks": [0, 0, 3, 0], "signal": "early"}).startswith("No review mentions it this week")


def test_grade_counts_shared_reviews():
    out = grade.score([{"name": "A", "reviews": ["1", "2", "3"]}, {"name": "B", "reviews": ["9"]}],
                      [{"name": "x", "reviews": ["1", "2", "7"]}])
    assert out[0]["both"] == 2 and out[0]["ai"] == 3 and out[1]["ai_name"] == "not found"
    split = grade.score([{"name": "A", "reviews": ["1", "2", "3"]}], [{"name": "x", "reviews": ["1", "2"]}, {"name": "y", "reviews": ["3"]}])
    assert split[0]["both"] == 3                                    # a finer split is fine
    merged = grade.score([{"name": "A", "reviews": ["1", "2"]}, {"name": "B", "reviews": ["3"]}], [{"name": "x", "reviews": ["1", "2", "3"]}])
    assert [r["both"] for r in merged] == [2, 0]                    # joining two problems is not rewarded


def test_bad_days_count_problems_on_those_days_only():
    day = {"reviews": 100, "stars": {"1": 17}, "reasons": ["1-star share 17% vs usual 9%"]}
    report = {"baseline": {"one_star_share": 0.09}, "unusual_days": [
        {**day, "day": "2026-12-22"}, {**day, "day": "2026-12-23"}, {**day, "day": "2026-12-24"},
        {**day, "day": "2026-12-26", "reasons": ["586 reviews vs usual 123"]}]}
    found = [{"name": "The exit button fails.", "rows": [rev(i, "2026-12-22") for i in range(4)] + [rev(9, "2026-12-26")]},
             {"name": "Rare", "rows": [rev(20, "2026-12-23")]}]
    b = problems.bad_days(report, found)
    assert present.bad_days(b) == (
        "Reviews were worse than usual on 22 to 24 Dec. On those days, 17% of reviews gave 1 star, and the usual share is 9%. "
        "The most common complaint was “The exit button fails” (4 reviews).")
    assert problems.bad_days({**report, "unusual_days": report["unusual_days"][3:]}, found) is None
    assert present.day_list(["2026-12-03", "2026-12-09"]) == "3 Dec and 9 Dec"


def test_a_quote_is_never_shown_twice():
    shared = rev(1, "2026-12-22", "the app hangs and the charges are far too high", thumbs=9)
    others = [rev(i, "2026-12-22", f"number {i} of many different complaints about this app") for i in range(2, 8)]
    t = problems.tally([{"name": "Hangs", "idea": "x", "reviews": [shared] + others[:3]},
                        {"name": "Charges", "idea": "x", "reviews": [shared] + others[3:]}], "2026-12-26")
    out = problems.public(t, {"p1": 0, "p2": 0})
    assert out[0]["quote"]["text"] == shared["text"] != out[1]["quote"]["text"] and "rows" not in out[0]
    assert problems.public(t, {"p1": 2})[0]["quote"]["text"] == t[0]["choices"][2]["text"]      # the AI's choice, word for word

def test_a_refused_answer_is_explained_on_the_next_try(monkeypatch):
    asked, bad = [], {"problems": [{**NAMED["problems"][0], "name": "It failed 20 times."}]}
    answers = [bad, NAMED]
    monkeypatch.setattr(llm, "CALLERS", {"gemini": lambda m, p: asked.append(p) or json.dumps(answers.pop(0))})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    obj, _ = llm.ask_json("problems", "List them.", problems._validate_names([]))
    assert obj == NAMED and "refused" not in asked[0] and "contains a number" in asked[1]


def test_a_topic_with_many_complaints_cannot_be_skipped(monkeypatch):
    rows = [rev(i, "2026-12-22") for i in range(12)]
    labels = {r["id"]: {"category": "charges" if int(r["id"]) < 6 else "orders" if int(r["id"]) < 10 else "mf"} for r in rows}
    with_charges = {"problems": NAMED["problems"] + [{**NAMED["problems"][0], "topic": "charges", "name": "Charges are too high"}]}
    ask(monkeypatch, NAMED, with_charges)
    monkeypatch.setattr(problems, "MUST_NAME", 5)
    found, _ = problems._name(APP, rows, labels, [])                   # the first answer has no "charges" problem
    assert [p["name"] for p in found] == ["The exit button fails.", "Charges are too high."]


def test_an_answer_that_places_almost_nothing_is_a_failure(monkeypatch):
    rows = [rev(i, "2026-12-22") for i in range(40)]
    empty = lambda a, b: {"sorted": {f"r{i}": [] for i in range(a, b)}}
    ask(monkeypatch, NAMED, empty(1, 31), empty(31, 41), {"problems": []})
    with pytest.raises(llm.LLMError):
        problems.group(APP, rows, labelled(rows))


def test_a_failed_second_look_does_not_stop_the_report(monkeypatch):
    rows = [rev(i, "2026-12-22") for i in range(6)]
    answers = [NAMED, {"sorted": {f"r{i}": ["p1"] if i < 4 else [] for i in range(1, 7)}}]

    def reply(model, prompt):
        if answers:
            return json.dumps(answers.pop(0))
        raise RuntimeError("busy")
    monkeypatch.setattr(llm, "CALLERS", {"gemini": reply, "groq": reply})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    found, _ = problems.group(APP, rows, labelled(rows))
    assert [len(p["reviews"]) for p in found] == [3]


def test_plain_wording_changes_words_but_never_counts(monkeypatch):
    p = {"name": "Users experience extremely long waiting times.", "idea": "Add a queue indicator.", "weeks": [0, 1, 1, 5], "choices": []}
    good = {"name": "Users wait too long for support chat", "idea": "Show the waiting time", "quote": 1}
    ask(monkeypatch, {"plain": {"p1": {**good, "name": "Customers wait too long"}}}, {"plain": {"p1": good}},   # "customers" is refused
        {"same": {"p1 name": True, "p1 idea": True}})
    picked, _ = problems.reword(APP, [p])
    assert p["name"] == "Users wait too long for support chat." and p["weeks"] == [0, 1, 1, 5] and picked == {"p1": 1}
    monkeypatch.setattr(llm, "CALLERS", {"gemini": lambda m, q: "busy", "groq": lambda m, q: "busy"})
    assert problems.reword(APP, [p]) == ({}, set()) and p["name"].startswith("Users wait")


def test_simpler_words_never_change_the_meaning(monkeypatch):
    first = "Users cannot select sibling relationships when adding family members."
    p = {"name": first, "idea": "Restore sibling options.", "weeks": [5, 3, 2, 1], "choices": []}
    vague = {"plain": {"p1": {"name": "Users cannot switch between accounts", "idea": "Let users add a brother or sister", "quote": -1}}}
    ask(monkeypatch, vague, {"same": {"p1 name": False, "p1 idea": True}})
    problems.reword(APP, [p])
    assert p["name"] == first and p["idea"] == "Let users add a brother or sister."
    p["idea"], answers = "Restore sibling options.", [vague]                      # and when the check itself cannot run

    def reply(model, prompt):
        if answers:
            return json.dumps(answers.pop(0))
        raise RuntimeError("busy")
    monkeypatch.setattr(llm, "CALLERS", {"gemini": reply, "groq": reply})
    problems.reword(APP, [p])
    assert p["name"] == first and p["idea"] == "Restore sibling options."
    assert textrules.uniform("The application fails.") == "The app fails."
    assert textrules.uniform("IPO application payments fail.") == "IPO application payments fail."        # not a synonym here
    assert textrules.uniform("The mobile application is slow.") == "The app is slow."
    assert textrules.uniform("Customer support is slow.") == "Customer support is slow."
