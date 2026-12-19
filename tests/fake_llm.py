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
    keys = re.findall(r'Pain point key "(\w+)"', prompt)
    spike = "Unusual day" in prompt
    return json.dumps({
        "headline": "Money moving in and out of the app is the main frustration, ahead of charges and support.",
        "pains": [{"key": k, "summary": "Users say this part of the app lets them down when it matters most.",
                   "idea": "Show a clear status and expected time for every request in the app."} for k in keys],
        "ideas": [{"title": "Live status for withdrawals", "why": "Most anger comes from not knowing where money is."},
                  {"title": "Charges shown before every order", "why": "Surprise charges break trust more than the amount."}],
        "spike_summary": "Many users could not log in during market hours." if spike else ""})
