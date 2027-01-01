import json

import pytest

from pipeline import classify, grade, insights, llm, present, problems
from pipeline.textrules import uniform

DAYS = ["2026-12-02", "2026-12-09", "2026-12-16", "2026-12-23"]
APP = {"key": "groww", "name": "Groww", "launches": []}


def rev(i, day, text="the app is slow on my phone every single morning", stars=1, thumbs=0, version=None):
    return {"id": str(i), "at": f"{day}T06:00:00Z", "stars": stars, "text": text, "thumbs": thumbs, "version": version}


def tallied(counts: dict, everyone=None):
    rows = [rev(f"{k}{d}{i}", d) for k, weeks in counts.items() for d, n in zip(DAYS, weeks) for i in range(n)]
    labels = {r["id"]: {"category": "speed", "feeling": "complaint", "problems": [k]} for k in counts for r in rows if r["id"].startswith(k + "2026")}
    return problems.tally(rows, labels, {r["id"]: 1 for r in rows}, "2026-12-26", everyone or rows, {r["id"]: r for r in rows})


def test_the_list_is_clean_and_shared():
    items = problems.listed()
    names = [p["name"] for p in items.values()]
    assert len(items) == len(set(names)) and problems.NEW not in items
    assert all(3 <= len(n.split()) <= 13 and "," not in n and uniform(n) == n and not n.endswith(".") for n in names)
    assert set().union(*json.load(open("tests/gold/problems.json"))["apps"].values()) <= set(items)


def test_the_biggest_problems_come_first():
    out, shares, unlisted = tallied({"charges": [9, 11, 6, 11], "tablet": [5, 7, 7, 5], "missing": [0, 0, 1, 6], "calls": [1, 0, 1, 2], "kyc": [0, 0, 0, 2], "new": [0, 0, 1, 3]})
    assert [x["key"] for x in out] == ["charges", "tablet", "missing", "calls"]           # kyc has under 3 reviews
    assert [x["signal"] for x in out] == ["strong", "strong", "early", "early"]
    assert unlisted["complaints"] == 4 and "new" not in shares and shares["charges"] == pytest.approx(37 / 78, abs=0.001)


def test_trend_words():
    for weeks, word in (([0, 0, 1, 6], "growing"), ([0, 0, 0, 3], "new"), ([0, 0, 0, 2], "steady"), ([15, 15, 14, 16], "steady"),
                        ([18, 11, 9, 2], "falling"), ([8, 3, 2, 7], "steady")):
        assert problems.trend(weeks) == word, weeks


def test_a_growing_problem_is_never_cut():
    keys = list(problems.listed())
    out, _, _ = tallied({**{k: [3, 3, 3, 3] for k in keys[:12]}, keys[20]: [0, 0, 0, 5]})
    assert len(out) == problems.SHOWN and out[-1]["key"] == keys[20]


def test_one_review_can_count_under_two_problems_but_vague_ones_under_none():
    rows = [rev(i, "2026-12-22") for i in range(4)]
    labels = {r["id"]: {"category": "speed", "feeling": "mixed", "problems": ["slow", "charts"]} for r in rows[:3]}
    labels["3"] = {"category": "other", "feeling": "complaint", "problems": []}
    out, shares, _ = problems.tally(rows, labels, {r["id"]: 1 for r in rows}, "2026-12-26", rows, {r["id"]: r for r in rows})
    assert {p["key"]: p["complaints"] for p in out} == {"slow": 3, "charts": 3} and shares["slow"] == 0.75


def versions(on, on_n, other, other_n, day="2026-12-20"):
    """`on` of on_n reviews on the new release report the problem, and `other` of other_n on the old one."""
    store = [rev("old", "2026-11-14", version="3.11.1")]
    new = [rev(f"n{i}", day, version=f"3.12.{i % 2}") for i in range(on_n)]
    old = [rev(f"o{i}", day, version="3.11.14") for i in range(other_n)]
    rows = new + old
    return problems.app_version(new[:on] + old[:other], rows, {r["id"]: r for r in store + rows})


def test_a_version_is_named_only_when_the_link_is_clear():
    v = versions(34, 104, 7, 63)                                    # the real Zerodha numbers of December 2026
    assert v["version"] == "3.12" and v["first_seen"] == "2026-12-20" and present.pct(v["share"]) == "33%"
    assert versions(15, 444, 13, 623) is None                       # Groww: 3% against 2% is not a clear difference
    assert versions(4, 40, 0, 40) is None and versions(8, 10, 0, 40) is None and versions(30, 60, 1, 5) is None      # too few reviews
    line = present.version_line({"version": v})
    assert line == "Mostly on app version 3.12: 33% of its reviews mention this, against 11% on other versions. It first appeared in reviews on 20 Dec."


def test_missing_versions_are_never_guessed():
    rows = [rev(i, "2026-12-20") for i in range(30)]
    assert problems.app_version(rows, rows, {r["id"]: r for r in rows}) is None


def test_quotes_prefer_this_week_skip_names_and_never_repeat():
    text = "the exit button vanished right after my order morning"
    rows = [rev(1, "2026-12-02", "an old complaint about the exit button right here", thumbs=50), rev(2, "2026-12-22", text),
            rev(3, "2026-12-23", "Ravi Kumar from support never called me back about it")]
    used = set()
    assert problems.pick_quote(rows, "2026-12-26", set(), used)["text"] == text
    assert problems.pick_quote(rows, "2026-12-26", set(), used)["text"].startswith("an old")
    assert problems.pick_quote(rows, "2026-12-26", set(), used) is None


def test_a_quote_about_this_problem_only_beats_a_newer_mixed_one():
    rows = [rev(1, "2026-12-22", "the app is slow and the brokerage charges are high too"), rev(2, "2026-12-09", "brokerage charges are far too high for small traders like me")]
    assert problems.pick_quote(rows, "2026-12-26", {"1"}, set())["text"] == rows[1]["text"]


def test_ideas_never_repeat_the_top_three_and_carry_their_number():
    out, _, _ = tallied({"charges": [9, 9, 9, 9], "slow": [8, 8, 8, 8], "support": [7, 7, 7, 7], "charts": [4, 4, 4, 4], "missing": [0, 0, 1, 6]})
    for p in out:
        p["idea"] = f"Fix {p['key']}."
    assert problems.ideas(out) == [
        {"title": "Fix missing", "why": "7 reviews in the last 4 weeks say: “Trades or the exit button are missing on the screen.”"},
        {"title": "Fix charts", "why": "16 reviews in the last 4 weeks say: “Charts do not load or freeze.”"}]


def test_a_share_reads_the_same_on_the_page_and_in_the_pdf():
    assert [present.pct(x) for x in (612 / 742, 0.125, 0.045, 0, 1, None)] == ["82%", "13%", "5%", "0%", "100%", "–"]     # Math.round in the page


def test_headline_claims_only_what_the_numbers_show():
    base = {"app_name": "Groww", "summary": {"avg_rating": 4.28}, "change": {"before": 4.46, "now": 4.28, "delta": -0.18, "real": True}}
    top = {"name": "App hangs or runs slowly", "weeks": [0, 0, 1, 6], "trend": "growing"}
    assert present.headline({**base, "ai": {"top_pains": [top]}}) == (
        "Groww's average rating fell from 4.46 to 4.28 this week. "
        "The complaint growing fastest is “App hangs or runs slowly.” 6 reviews mention it this week.")
    calm = {**base, "change": {**base["change"], "real": False}, "ai": {"top_pains": [{**top, "trend": "steady"}]}}
    assert present.headline(calm) == "Groww's average rating stayed about the same this week, at 4.28."
    slow = {"before": 4.61, "now": 4.28}
    assert present.headline({**calm, "slide": slow}) == (
        "Groww's average rating stayed about the same this week, at 4.28. But it is clearly lower than four weeks ago, when it was 4.61.")
    assert "four weeks ago" not in present.headline({**base, "slide": slow})         # the fall is already in the first sentence


def unusual_report(*days, campaign=False):
    return {"baseline": {"one_star_share": 0.09}, "signals": {"campaign": {"flag": campaign}}, "unusual_days": list(days)}


LOW = {"reviews": 100, "stars": {"1": 17, "4": 10, "5": 60}, "usual_reviews": 90, "reasons": ["1-star share 17% vs usual 9%"]}
BUSY = {"reviews": 500, "stars": {"1": 5, "4": 40, "5": 450}, "usual_reviews": 110, "reasons": ["500 reviews vs usual 110"]}


def test_unusual_days_say_what_happened_and_what_was_said_on_them():
    found = [{"name": "The exit button fails", "reviews": [rev(i, "2026-12-22") for i in range(4)] + [rev(9, "2026-12-27")]}]
    u = problems.unusual(unusual_report({**LOW, "day": "2026-12-22"}, {**LOW, "day": "2026-12-23"}, {**LOW, "day": "2026-12-24"}), found)
    assert u["label"] == "22 to 24 Dec" and u["reasons"] == ["17% of reviews gave 1 star. The usual share is 9%."]
    assert u["summary"] == "The most common complaint was “The exit button fails” (4 reviews)."


def test_days_with_far_more_reviews_are_explained_too():
    """1 Jan 2027: Dhan had 5 times its usual reviews on two days. The page showed it, and the PDF said "No unusual days"."""
    u = problems.unusual(unusual_report({**BUSY, "day": "2026-12-25"}, {**BUSY, "day": "2026-12-26"}, campaign=True), [])
    assert u["label"] == "25 Dec and 26 Dec" and u["reasons"] == ["1,000 reviews came in. The usual number is 220."]
    assert u["summary"] == "98% of these reviews gave 4 or 5 stars. Some reviews repeat the same words, so this may be a review campaign. No single problem stood out."
    both = problems.unusual(unusual_report({**LOW, "day": "2026-12-22"}, {**BUSY, "day": "2026-12-26"}), [])
    assert both["reasons"] == ["On 22 Dec: 17% of reviews gave 1 star. The usual share is 9%.", "On 26 Dec: 500 reviews came in. The usual number is 110."]
    assert problems.unusual(unusual_report(), []) is None                                     # only then may anything say "no unusual days"


# ---------- the AI's part ----------

def ask(monkeypatch, *answers):
    queue = list(answers)
    reply = lambda model, prompt, **how: json.dumps(queue.pop(0))
    monkeypatch.setattr(llm, "CALLERS", {"gemini": reply, "groq": reply})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)


def says(*keys):
    return [{"says": "words from the review", "problem": k} for k in keys]


def test_a_wish_in_a_happy_review_is_counted(monkeypatch):
    """1 Jan 2027: the AI skipped polite requests in happy reviews, so real demand was missed."""
    ask(monkeypatch, {"labels": [{"id": "r1", "category": "design", "feeling": "praise", "topic": "orb indicator", "complaints": says("tools")}]})
    out, _ = classify.label_batch(APP, [rev(1, "2026-12-22", stars=5)], pause=0)
    assert out[0]["feeling"] == "mixed" and out[0]["problems"] == ["tools"]


def test_the_ai_can_pick_only_from_the_list(monkeypatch):
    lab = {"category": "speed", "feeling": "complaint", "topic": "slow app"}
    rows = [rev(i, "2026-12-22") for i in range(4)]
    ask(monkeypatch, {"labels": [{"id": "r1", **lab, "complaints": says("slow", "slow", "made_up")}, {"id": "r2", **lab, "complaints": says("new")},
                                 {"id": "r3", **lab, "complaints": says("new", "charts")}, {"id": "r4", **lab, "complaints": []}]})
    out, _ = classify.label_batch(APP, rows, pause=0)
    assert [x["problems"] for x in out] == [["slow"], ["new"], ["charts"], []] and out[0]["list"] == problems.version()


def test_a_problem_named_as_the_topic_never_fails_the_batch(monkeypatch):
    """1 Jan 2027: one "us_stocks" in the topic box threw away 25 good labels, again and again, until the run failed."""
    cats = {c["key"] for c in classify.categories()["categories"]}
    assert all(p["topic"] in cats for p in problems.listed().values())
    ask(monkeypatch, {"labels": [{"id": "r1", "category": "us_stocks", "feeling": "complaint", "topic": "us stocks", "complaints": says("us_stocks")}]})
    out, _ = classify.label_batch(APP, [rev(1, "2026-12-22")], pause=0)
    assert out[0]["category"] == "design" and out[0]["problems"] == ["us_stocks"]


def test_bad_labels_cost_only_themselves_and_are_asked_again(monkeypatch):
    """1 Jan 2027: one bad label in 25 failed the whole report, twice, in two different ways."""
    rows, saved, asked = [rev(i, "2026-12-22", f"the app is slow again today number {i}") for i in range(10)], {}, []
    good = lambda n: {"id": f"r{n}", "category": "speed", "feeling": "complaint", "topic": "slow app", "complaints": says("slow")}

    def reply(model, prompt, **how):
        n = prompt.count(" stars): ")
        asked.append(n)
        labels = [good(i + 1) for i in range(n)]
        if len(asked) == 1:
            labels[0]["feeling"] = "other"                     # one bad, one missing
            labels.pop()
        return json.dumps({"labels": labels})
    monkeypatch.setattr(llm, "CALLERS", {"gemini": reply, "groq": reply})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(classify, "load_labels", lambda key: {})
    monkeypatch.setattr(classify, "save_labels", lambda key, labels: saved.update(labels))
    labels, _ = classify.label(APP, rows)
    assert asked == [10, 2] and len(labels) == len(saved) == 10


def test_a_report_never_goes_out_with_many_reviews_unread(monkeypatch):
    monkeypatch.setattr(classify, "load_labels", lambda key: {})
    monkeypatch.setattr(classify, "save_labels", lambda *a: None)
    monkeypatch.setattr(classify, "label_batch", lambda app, batch: ([], "m"))
    with pytest.raises(llm.LLMError, match="could not be labelled"):
        classify.label(APP, [rev(i, "2026-12-22") for i in range(10)])


def test_one_faulty_sentence_never_costs_the_whole_report(monkeypatch):
    found = lambda: [{"key": k, "name": k, "reviews": [rev(1, "2026-12-22")]} for k in ("slow", "charts", "charges", "calls")]
    good = [{"key": k, "summary": "The app freezes frequently.", "idea": "Fix the slowest screen first."} for k in ("slow", "charts", "charges")]
    bad = {"pains": good + [{"key": "calls", "summary": "It happened 20 times.", "idea": "Stop the calls."}]}
    ask(monkeypatch, bad, bad)
    out = found()
    insights.write(APP, out)
    assert out[0]["summary"] == "The app freezes." and out[3]["summary"] == "" == out[3]["idea"]
    ask(monkeypatch, *[{"pains": good[:1]}] * 9)                   # but the top 3 must always be explained
    with pytest.raises(llm.LLMError):
        insights.write(APP, found())


def test_an_endless_answer_is_stopped(monkeypatch):
    monkeypatch.setattr(llm, "_post", lambda *a: {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "{"}]}}]})
    monkeypatch.setenv("GEMINI_API_KEY", "x" * 12)
    with pytest.raises(ValueError, match="too long"):
        llm._gemini("m", "p")


def test_code_fixes_small_wording_itself_without_changing_the_meaning():
    for a, b in (("App hangs frequently during trading hours.", "App hangs during trading hours."),
                 ("App does not offer Halal/Shariah filter.", "App does not offer Halal or Shariah filter."),
                 ("An extreme delay blocks orders.", "An extreme delay blocks orders."), ("F&O orders fail.", "F&O orders fail."),
                 ("Users cannot add a brother or sister.", "Users cannot add a brother or sister.")):
        assert uniform(a) == b


def test_grade_counts_shared_reviews():
    labels = {str(i): {"feeling": "complaint", "problems": ["slow"]} for i in range(4)} | {"9": {"feeling": "complaint", "problems": []}}
    assert grade.score({"slow": ["0", "1", "9", "unlabelled"]}, labels) == [{"key": "slow", "hand": 3, "ai": 4, "both": 2}]
