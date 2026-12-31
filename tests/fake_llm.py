"""A stand-in for Groq and Gemini, so the whole pipeline can be tested without keys."""
import json
import re

KEYWORDS = [("payments", "withdraw|refund|upi|bank|money stuck"), ("support", "support|customer care|response"),
            ("charges", "charge|brokerage|fee|dp "), ("speed", "slow|crash|lag|hang|not working|login|otp"),
            ("kyc", "kyc|account open|verification"), ("mf", "mutual|sip|nav"), ("orders", "order|intraday|f&o|option"),
            ("launches", "gr-1|ai "), ("design", "ui|interface|chart|feature|font")]


def fake_call(model, prompt):
    if '"labels"' in prompt:
        out = []
        for rid, stars, text in re.findall(r"^(r\d+) \((\d) stars\): (.*)$", prompt, flags=re.M):
            cat = next((k for k, pat in KEYWORDS if re.search(pat, text, re.I)), "other")
            feel = "praise" if int(stars) >= 4 and not re.search(r"but|worst|bad|problem|issue", text, re.I) else (
                "mixed" if int(stars) >= 4 else "complaint")
            topic = "gr-1" if cat == "launches" else f"{cat} issue"
            out.append({"id": rid, "category": cat, "feeling": feel, "topic": topic})
        return json.dumps({"labels": out})
    if '"plain"' in prompt:
        return json.dumps({"plain": {k: {"name": f"Plain words about {n}.", "idea": "Show a clear status.", "quote": 0}
                                     for k, n in re.findall(r"^(p\d+): There is trouble with (\w+)\.", prompt, flags=re.M)}})
    if '"same"' in prompt:
        return json.dumps({"same": {k: True for k in re.findall(r"^(p\d+ (?:name|idea))$", prompt, flags=re.M)}})
    if '"sorted"' in prompt:
        menu = dict(re.findall(r"^(p\d+): There is trouble with (\w+)\.", prompt, flags=re.M))
        reviews = re.findall(r"^(r\d+) \(\d stars\): (.*)$", prompt, flags=re.M)
        return json.dumps({"sorted": {rid: [p for p, k in menu.items() if re.search(dict(KEYWORDS)[k], text, re.I)][:1]
                                      for rid, text in reviews}})
    if '"problems"' in prompt:
        if 'already listed' in prompt:
            return json.dumps({"problems": []})
        return json.dumps({"problems": [{"topic": k, "name": f"There is trouble with {k}.", "covers": "Anything about it.",
                                         "idea": "Show a clear status for every request."} for k, _ in KEYWORDS]})
    raise AssertionError("unexpected prompt")
