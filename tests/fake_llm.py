"""A stand-in for Groq and Gemini, so the whole pipeline can be tested without keys."""
import json
import re

EXACT = {"payments": "withdrawal", "support": "support", "charges": "charges", "speed": "slow"}
KEYWORDS = [("payments", "withdraw|refund|upi|bank|money stuck"), ("support", "support|customer care|response"),
            ("charges", "charge|brokerage|fee|dp "), ("speed", "slow|crash|lag|hang|not working|login|otp"),
            ("kyc", "kyc|account open|verification"), ("mf", "mutual|sip|nav"), ("orders", "order|intraday|f&o|option"),
            ("launches", "gr-1|ai "), ("design", "ui|interface|chart|feature|font")]


def fake_call(model, prompt, **how):
    if '"labels"' in prompt:
        out = []
        for rid, stars, text in re.findall(r"^(r\d+) \((\d) stars\): (.*)$", prompt, flags=re.M):
            cat = next((k for k, pat in KEYWORDS if re.search(pat, text, re.I)), "other")
            feel = "praise" if int(stars) >= 4 and not re.search(r"but|worst|bad|problem|issue", text, re.I) else (
                "mixed" if int(stars) >= 4 else "complaint")
            topic = "gr-1" if cat == "launches" else f"{cat} issue"
            out.append({"id": rid, "category": cat, "feeling": feel, "topic": topic,
                        "complaints": [{"says": k, "problem": EXACT[k]} for k, pat in KEYWORDS if k in EXACT and re.search(pat, text, re.I)] if feel != "praise" else []})
        return json.dumps({"labels": out})
    if '"pains"' in prompt:
        return json.dumps({"pains": [{"key": k, "summary": "Users wait for days and get no clear answer.", "idea": "Show a clear status for every request."}
                                     for k in re.findall(r'^Problem key "(\w+)"', prompt, flags=re.M)]})
    raise AssertionError("unexpected prompt")
