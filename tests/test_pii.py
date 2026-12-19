from pipeline.pii import MASK, scrub


def test_removes_contact_details():
    t = "Mail me at ravi.k@gmail.com or call +91 98765 43210, UPI ravi@okaxis"
    out = scrub(t)
    assert "gmail" not in out and "98765" not in out and "okaxis" not in out
    assert out.count(MASK) == 3


def test_removes_ids_and_names():
    out = scrub("My PAN ABCDE1234F, client id 1234567890123. my name is Ravi Kumar")
    assert "ABCDE1234F" not in out and "1234567890123" not in out and "Ravi" not in out


def test_keeps_ordinary_text_and_amounts():
    t = "Withdrawal of 5000 is stuck for 3 days, charges are 20 per order"
    assert scrub(t) == t
