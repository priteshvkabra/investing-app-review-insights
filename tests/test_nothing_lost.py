"""The live page of 20 December 2026 is the standard. Every section, control and note it had must still be there."""
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
HTML, JS = (SITE / "index.html").read_text(encoding="utf-8"), (SITE / "app.js").read_text(encoding="utf-8")


def test_every_section_is_there_in_the_same_order():
    order = ['id="company"', 'id="btn-brief"', 'id="btn-share"', 'id="stats"', 'id="lead"', "<h2>What hurts most</h2>", "<h2>Unusual days</h2>",
             "<h2>How the five apps compare</h2>", "<h2>What users say about rivals</h2>", "<h2>Rating by week</h2>",
             "<h2>AI and new launches</h2>", "<h2>Product ideas</h2>"]
    places = [HTML.index(x) for x in order]
    assert places == sorted(places)


def test_every_control_and_share_option_is_there():
    for x in ("share-native", "share-wa", "share-li", "share-x", "share-mail", "share-copy", "share-pdf", "theme-toggle"):
        assert f'id="{x}"' in HTML and x in JS


def test_every_fact_the_page_showed_is_still_drawn():
    for x in ("Average rating", "1-star reviews", "4 or 5 stars", "Before:", "of all", "Costs the app about", "from 4–5 star users", "does better here",
              "At rivals:", "Reviews this week", "Replies to 1–2 star reviews", "Time to reply (median)", "Possible review campaign",
              "About switching", "users name these apps", "Mentions", "ai.ideas", "This is the last good report"):
        assert x in JS, x


def test_text_from_reviews_or_the_ai_is_always_cleaned_before_it_is_shown():
    """A review can hold HTML. Every text field must pass through esc()."""
    import re
    fields = r"(?:p\.(?:name|idea|signal|summary)|p\.quote\.text|v\.version|extra\.quote\.text|sp\.(?:label|summary)|i\.(?:title|why)|l\.name|r\.rival)"
    raw = re.findall(r"\$\{" + fields + r"\}", JS)
    assert raw == []
