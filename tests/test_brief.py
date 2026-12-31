import pytest

from pipeline import brief

IDEA = " ".join(["Show"] + ["clear"] * 20 + ["status."])
PROBLEM = {"name": "Twelve words that name one exact problem as clearly as they can", "idea": IDEA, "weeks": [10, 12, 9, 18], "reviews": 49,
           "signal": "strong", "rising": True, "quote": {"text": " ".join(["wording"] * 30)}}
REPORT = {
    "app": "groww", "app_name": "Groww", "window": {"start": "2026-12-13", "end": "2026-12-19"},
    "summary": {"reviews": 810, "avg_rating": 4.46, "one_star_share": 0.088, "happy_share": 0.872},
    "topic_window": {"start": "2026-11-22", "end": "2026-12-19"},
    "verdict": "Groww fell from 4.46 to 4.28 average stars this week. What rose most: " + PROBLEM["name"] + ", in 18 reviews.",
    "ai": {"sample": {"unhappy": 350, "happy": 720, "happy_read": 300}, "problems": [PROBLEM] * 7,
           "bad_days": {"days": ["2026-12-14", "2026-12-16"], "one_star_share": 0.17, "usual_share": 0.09,
                        "problems": [{"name": PROBLEM["name"], "reviews": 12}] * 3}},
}
COMP = {"apps": [{"key": k, "name": "Zerodha Kite", "top_problem": PROBLEM} for k in ("groww", "a", "b", "c", "d")]}


@pytest.mark.skipif(brief.chrome() is None, reason="Chrome not installed here")
def test_longest_allowed_brief_fits_one_page(tmp_path):
    out = tmp_path / "brief.pdf"
    brief.make_pdf(REPORT, out, COMP)
    data = out.read_bytes()
    assert data.startswith(b"%PDF") and brief.page_count(data) == 1


def test_brief_html_escapes_text():
    assert "<script>x" not in brief.html({**REPORT, "verdict": "<script>x</script>"})


def test_brief_lists_rivals_but_not_the_app_itself():
    assert brief.rivals_block(REPORT, COMP).count("Zerodha Kite.") == 4
