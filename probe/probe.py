"""Throwaway probe: can GitHub's runners reach the scraper, SMTP and AI hosts? How many Groww reviews per day?"""
import json, socket, time, collections, datetime as dt, urllib.request, urllib.error
out = {"started": dt.datetime.utcnow().isoformat() + "Z"}

def tcp(host, port):
    try:
        s = socket.create_connection((host, port), timeout=10)
        banner = s.recv(120).decode(errors="ignore").strip() if port == 587 else "connected"
        s.close(); return banner
    except Exception as e:
        return "FAIL " + repr(e)

out["smtp"] = {"gmail_587": tcp("smtp.gmail.com", 587), "gmail_465": tcp("smtp.gmail.com", 465), "brevo_587": tcp("smtp-relay.brevo.com", 587)}

def http(url):
    try:
        urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "probe"}), timeout=15)
        return "200"
    except urllib.error.HTTPError as e:
        return f"HTTP {e.code} (reachable)"
    except Exception as e:
        return "FAIL " + repr(e)

out["hosts"] = {u: http(u) for u in ["https://api.groq.com/openai/v1/models", "https://generativelanguage.googleapis.com/v1beta/models", "https://api.brevo.com/v3/account"]}

try:
    from google_play_scraper import reviews, Sort
    t0 = time.time()
    rows, tok = [], None
    cutoff = dt.datetime.now() - dt.timedelta(days=36)
    while len(rows) < 9000:
        res, tok = reviews("com.nextbillion.groww", lang="en", country="in", sort=Sort.NEWEST, count=200, continuation_token=tok)
        if not res: break
        rows += res
        if min(r["at"] for r in res) < cutoff or tok is None: break
    out["scraper"] = {"ok": True, "seconds": round(time.time() - t0, 1), "fetched": len(rows)}
    ds = sorted(r["at"] for r in rows)
    out["scraper"]["oldest"], out["scraper"]["newest"] = ds[0].isoformat(), ds[-1].isoformat()
    per_day = collections.Counter(r["at"].date().isoformat() for r in rows)
    star = collections.defaultdict(lambda: [0]*6)
    for r in rows: star[r["at"].date().isoformat()][r["score"]] += 1
    out["per_day"] = {d: {"n": per_day[d], "stars": star[d][1:]} for d in sorted(per_day)}
    out["words_ge5_share"] = round(sum(1 for r in rows if len((r["content"] or "").split()) >= 5) / len(rows), 3)
except Exception as e:
    out["scraper"] = {"ok": False, "error": repr(e)}
json.dump(out, open("probe/result.json", "w"), indent=1)
print(json.dumps(out)[:3000])
