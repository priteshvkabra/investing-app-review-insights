import json

import pytest

from pipeline import grade, llm, present, problems

APP = {"name": "Groww", "launches": []}


def rev(i, day, text="the exit button vanished after my order", stars=1, thumbs=0):
    return {"id": str(i), "at": f"{day}T06:00:00Z", "stars": stars, "text": text, "thumbs": thumbs}


def test_weeks_are_counted_from_the_last_day():
    rows = [rev(1, "2026-12-26"), rev(2, "2026-12-20"), rev(3, "2026-12-19"), rev(4, "2026-11-29"), rev(5, "2026-11-28")]
    assert problems.weekly_counts(rows, "2026-12-26") == [1, 0, 1, 2]


def problem(name, weeks):
    days = ["2026-12-02", "2026-12-09", "2026-12-16", "2026-12-23"]
    return {"name": name, "idea": f"Fix {name}.", "reviews": [rev(f"{name}{d}{i}", d) for d, n in zip(days, weeks) for i in range(n)]}


def tallied(found, weights=None):
    rows = list({r["id"]: r for p in found for r in p["reviews"]}.values())
    labels = {r["id"]: {"category": "orders", "feeling": "complaint"} for r in rows}
    return problems.tally(found, rows, labels, weights or {}, "2026-12-26")


def test_the_biggest_problems_come_first():
    out = tallied([problem("Charges", [9, 11, 6, 11]), problem("Small", [1, 0, 1, 2]), problem("Exit button", [0, 0, 1, 6]),
                   problem("Tablets", [5, 7, 7, 5]), problem("Rare", [0, 0, 0, 2])])
    assert [x["name"] for x in out] == ["Charges", "Tablets", "Exit button", "Small"]      # "Rare" is under 3 reviews
    assert [x["signal"] for x in out] == ["strong", "strong", "early", "early"] and out[2]["growing"]
    assert sum(x["complaint_share"] for x in out) == pytest.approx(72 / 74, abs=0.01)        # the two "Rare" reviews are complaints too


def test_growing_means_above_every_week_before():
    assert problems.growing([0, 0, 1, 6]) and not problems.growing([0, 0, 0, 4])       # four reviews are too few
    assert not problems.growing([8, 3, 2, 7])                                           # it was higher three weeks ago


def test_ideas_never_repeat_the_top_three_and_the_growing_problem_leads():
    out = tallied([problem(n, w) for n, w in (("A", [9, 9, 9, 9]), ("B", [8, 8, 8, 8]), ("C", [7, 7, 7, 7]), ("D", [4, 4, 4, 4]), ("E", [0, 0, 1, 6]))])
    assert [x["title"] for x in problems.ideas(out)] == ["Fix E", "Fix D"]


def test_a_share_reads_the_same_on_the_page_and_in_the_pdf():
    assert [present.pct(x) for x in (612 / 742, 0.125, 0.045, 0, 1, None)] == ["82%", "13%", "5%", "0%", "100%", "–"]     # Math.round in the page


def test_a_growing_problem_is_never_cut():
    out = tallied([problem(f"Problem {i}", [3, 3, 3, 3]) for i in range(12)] + [problem("New", [0, 0, 0, 5])])
    assert len(out) == problems.SHOWN and out[-1]["name"] == "New"


def test_the_page_never_shows_more_than_ten():
    assert len(tallied([problem(f"Problem {i}", [0, 0, 0, 3]) for i in range(25)])) == problems.SHOWN == 10


def test_quotes_prefer_this_week_skip_names_and_never_repeat():
    text = "the exit button vanished right after my order today morning".replace("today ", "")
    rows = [rev(1, "2026-12-02", "an old complaint about the exit button right here", thumbs=50), rev(2, "2026-12-22", text),
            rev(3, "2026-12-23", "Ravi Kumar from support never called me back about it")]
    used = set()
    assert problems.pick_quote(rows, "2026-12-26", set(), used)["text"] == text
    assert problems.pick_quote(rows, "2026-12-26", set(), used)["text"].startswith("an old")
    assert problems.pick_quote(rows, "2026-12-26", set(), used) is None


def test_ideas_carry_the_number_behind_them():
    out = problems.ideas(tallied([problem("Charges are high", [9, 11, 6, 11]), problem("Exit button fails", [0, 0, 1, 6])]))
    assert {"title": "Fix Charges are high", "why": "37 reviews in the last 4 weeks say: “Charges are high.”"} in out


def ask(monkeypatch, *answers):
    queue = list(answers)
    reply = lambda model, prompt, **how: json.dumps(queue.pop(0))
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


def test_headline_claims_only_what_the_numbers_show():
    base = {"app_name": "Groww", "summary": {"avg_rating": 4.28},
            "change": {"before": 4.46, "now": 4.28, "delta": -0.18, "real": True}}
    top = {"name": "Trades do not appear on the screen", "weeks": [0, 0, 1, 6], "growing": True}
    assert present.headline({**base, "ai": {"top_pains": [top]}}) == (
        "Groww's average rating fell from 4.46 to 4.28 this week. "
        "The complaint growing fastest is “Trades do not appear on the screen.” 6 reviews mention it this week.")
    calm = {**base, "change": {**base["change"], "real": False}, "ai": {"top_pains": [{**top, "growing": False}]}}
    assert present.headline(calm) == "Groww's average rating stayed about the same this week, at 4.28."


def test_grade_counts_shared_reviews():
    out = grade.score([{"name": "A", "reviews": ["1", "2", "3"]}, {"name": "B", "reviews": ["9"]}],
                      [{"name": "x", "reviews": ["1", "2", "7"]}])
    assert out[0]["both"] == 2 and out[0]["ai"] == 3 and out[1]["ai_name"] == "not found"
    split = grade.score([{"name": "A", "reviews": ["1", "2", "3"]}], [{"name": "x", "reviews": ["1", "2"]}, {"name": "y", "reviews": ["3"]}])
    assert split[0]["both"] == 3                                    # a finer split is fine
    merged = grade.score([{"name": "A", "reviews": ["1", "2"]}, {"name": "B", "reviews": ["3"]}], [{"name": "x", "reviews": ["1", "2", "3"]}])
    assert [r["both"] for r in merged] == [2, 0]                    # joining two problems is not rewarded


def test_unusual_days_count_only_what_was_said_on_them():
    day = {"reviews": 100, "stars": {"1": 17}, "reasons": ["1-star share 17% vs usual 9%"]}
    report = {"baseline": {"one_star_share": 0.09}, "unusual_days": [
        {**day, "day": "2026-12-22"}, {**day, "day": "2026-12-23"}, {**day, "day": "2026-12-24"},
        {**day, "day": "2026-12-26", "reasons": ["586 reviews vs usual 123"]}]}
    found = [{"name": "The exit button fails", "reviews": [rev(i, "2026-12-22") for i in range(4)] + [rev(9, "2026-12-26")]},
             {"name": "Rare", "reviews": [rev(20, "2026-12-23")]}]
    u = problems.unusual(report, found)
    assert u["label"] == "22 to 24 Dec" and u["reasons"] == ["17% of reviews gave 1 star. The usual share is 9%."]
    assert u["summary"] == "The most common complaints were “The exit button fails” (4 reviews)."
    assert problems.unusual({**report, "unusual_days": report["unusual_days"][3:]}, found) is None
    assert present.day_list(["2026-12-03", "2026-12-09"]) == "3 Dec and 9 Dec"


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

    def reply(model, prompt, **how):
        if answers:
            return json.dumps(answers.pop(0))
        raise RuntimeError("busy")
    monkeypatch.setattr(llm, "CALLERS", {"gemini": reply, "groq": reply})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    found, _ = problems.group(APP, rows, labelled(rows))
    assert [len(p["reviews"]) for p in found] == [3]


def test_style_never_costs_a_right_answer(monkeypatch):
    """31 Dec 2026: a run failed because good answers were thrown away over one word."""
    clumsy = {"problems": [{**NAMED["problems"][0], "name": "Backend latency blocks the exit button."}]}
    plain = {"problems": [{**NAMED["problems"][0], "name": "Slow servers block the exit button."}]}
    rules = lambda: problems._validate_names(["Groww"])
    ask(monkeypatch, clumsy, plain)
    assert llm.ask_json("problems", "x", rules())[0] == plain                     # one polite request for plainer words
    ask(monkeypatch, clumsy, clumsy)
    assert llm.ask_json("problems", "x", rules())[0] == clumsy                    # then the right answer is kept
    ask(monkeypatch, clumsy, {"nonsense": 1})
    assert llm.ask_json("problems", "x", rules())[0] == clumsy                    # even when the next try breaks


def test_a_faulty_name_costs_only_itself():
    good = NAMED["problems"][0]
    with pytest.raises(llm.Usable) as e:
        problems._validate_names([])({"problems": [dict(good), {**good, "name": "It failed 20 times."}, {**good, "name": "Trades missing, exit failing"}]})
    assert [p["name"] for p in e.value.answer["problems"]] == [good["name"]]


def test_code_fixes_small_wording_itself_without_changing_the_meaning():
    from pipeline.textrules import uniform
    for a, b in (("App hangs frequently during trading hours.", "App hangs during trading hours."),
                 ("Users experience frequent app hangs.", "Users face app hangs."),
                 ("App does not offer Halal/Shariah filter.", "App does not offer Halal or Shariah filter."),
                 ("An extreme delay blocks orders.", "An extreme delay blocks orders."),
                 ("F&O orders fail.", "F&O orders fail."),
                 ("Users cannot add a brother or sister.", "Users cannot add a brother or sister.")):
        assert uniform(a) == b


def test_when_the_whole_list_fails_the_backup_names_one_topic_at_a_time(monkeypatch):
    asked = []

    def gemini(model, prompt, **how):
        asked.append(how["heat"])
        raise ValueError("the answer was far too long and repeated itself")

    def groq(model, prompt, **how):
        topics = [line[7:] for line in prompt.splitlines() if line.startswith("Topic: ")]
        if len(topics) > 1:
            raise ValueError("too much text")
        return json.dumps({"problems": [{**NAMED["problems"][0], "topic": topics[0], "name": f"The {topics[0]} page does not open."}]})
    monkeypatch.setattr(llm, "CALLERS", {"gemini": gemini, "groq": groq})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    rows = [rev(i, "2026-12-22") for i in range(12)]
    labels = {r["id"]: {"category": "orders" if i < 6 else "charges", "feeling": "complaint"} for i, r in enumerate(rows)}
    got, model = problems._name({"name": "Groww", "launches": []}, rows, labels, [])
    assert {p["name"] for p in got} == {"The orders page does not open.", "The charges page does not open."}
    assert "groq" in model and asked[:3] == [0, 0.3, 0.6]      # each retry varies, so a stuck model can get unstuck


def test_an_endless_answer_is_stopped(monkeypatch):
    sent = {}

    def post(url, headers, body):
        sent.update(body["generationConfig"])
        return {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]}
    monkeypatch.setattr(llm, "_post", post)
    monkeypatch.setenv("GEMINI_API_KEY", "x" * 12)
    with pytest.raises(ValueError, match="too long"):
        llm._gemini("m", "p", schema=problems.SHAPE)
    assert sent["maxOutputTokens"] == llm.LONGEST and sent["responseSchema"]["properties"]["problems"]["maxItems"] == 16
