import pytest

from pipeline import brief

LONG = " ".join(["Users"] + ["cannot"] * 20 + ["withdraw."])
IDEA = " ".join(["Show"] + ["clear"] * 14 + ["status."])
REPORT = {
    "app": "groww", "app_name": "Groww", "window": {"start": "2026-12-12", "end": "2026-12-18"},
    "summary": {"reviews": 810, "avg_rating": 4.46, "one_star_share": 0.088, "happy_share": 0.872},
    "topic_window": {"start": "2026-11-21", "end": "2026-12-18"},
    "headline": LONG + " " + LONG, "ai": {"coverage": {"labelled": 600, "eligible": 600}, "sample": {"unhappy": 346, "happy": 721, "happy_read": 304},
           "top_pains": [{"key": f"p{i}", "signal": "strong", "weeks": [5, 5, 5, 5], "trend": "growing", "summary": LONG,
                          "version": {"version": "126.11", "share": 0.32, "other_share": 0.04, "first_seen": "2026-12-10"}, "name": "Eleven words that name one exact problem as clearly as possible", "complaints": 20, "complaint_share": 0.2, "happy_complaints": 2,
                          "idea": IDEA, "rating_drag": 0.123, "quote": {"text": " ".join(["word"] * 30)}} for i in range(3)],
           "spike": {"label": "Mon 14 Dec", "reasons": ["1-star share 12% vs usual 9%"], "summary": LONG},
           "ideas": [{"title": "Eight words in this idea title right here", "why": IDEA}] * 3},
}


@pytest.mark.skipif(brief.chrome() is None, reason="Chrome not installed here")
def test_longest_allowed_brief_fits_one_page(tmp_path):
    out = tmp_path / "brief.pdf"
    better = [{"key": f"p{i}", "rival_short": "Angel", "rival_share": 0.07} for i in range(3)]
    brief.make_pdf(REPORT, out, better)
    data = out.read_bytes()
    assert data.startswith(b"%PDF") and brief.page_count(data) == 1


def test_brief_html_escapes_text():
    r = {**REPORT, "headline": "<script>x</script>"}
    assert "<script>x" not in brief.html(r)
