"""Shared wording and formatting for the email and the PDF, so both say the same thing."""
from datetime import date
from html import escape

INK = "#44475B"
INK_STRONG = "#262A3F"
MUTED = "#7C7E8C"
LINE = "#E9E9EB"


def d(iso: str) -> str:
    x = date.fromisoformat(iso[:10])
    return f"{x.day} {x.strftime('%b')}"


def pct(x) -> str:
    """Half goes up, exactly as the web page does it, so the same share never shows as two numbers."""
    return "–" if x is None else f"{int(x * 100 + 0.5)}%"


def period(report) -> str:
    return f"{d(report['window']['start'])} to {d(report['window']['end'])}"


def topic_period(report) -> str:
    tw = report.get("topic_window") or report["window"]
    return f"{d(tw['start'])} to {d(tw['end'])}"


def stats_line(report) -> str:
    s = report["summary"]
    return f"{s['reviews']:,} reviews · average {s['avg_rating']:.2f} · {pct(s['one_star_share'])} 1-star"


def plural(n: int) -> str:
    return "1 review" if n == 1 else f"{n:,} reviews"


def join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def day_list(days: list[str]) -> str:
    """"22 to 25 Dec" for days in a row, otherwise "3 Dec and 9 Dec"."""
    span = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days + 1
    if len(days) > 2 and span == len(days):
        return f"{d(days[0]).split()[0] if days[0][:7] == days[-1][:7] else d(days[0])} to {d(days[-1])}"
    return join([d(x) for x in days])


def headline(report) -> str:
    """The week in plain sentences, written by code, so it can never claim more than the numbers do."""
    name, c, avg = report["app_name"], report.get("change"), report["summary"]["avg_rating"]
    if c and c["real"]:
        out = f"{name}'s average rating {'rose' if c['delta'] > 0 else 'fell'} from {c['before']:.2f} to {c['now']:.2f} this week."
    elif c:
        out = f"{name}'s average rating stayed about the same this week, at {avg:.2f}."
    else:
        out = f"{name}'s average rating this week was {avg:.2f}."
    slow = report.get("slide")
    if slow and not (c and c["real"] and c["delta"] < 0):       # a fall this week is already in the first sentence
        out += f" But it is clearly lower than four weeks ago, when it was {slow['before']:.2f}."
    rising = [p for p in (report.get("ai") or {}).get("top_pains", []) if p["trend"] in ("new", "growing") and p["weeks"][3] >= 5]
    if rising:
        top = max(rising, key=lambda p: (p["weeks"][3] - max(p["weeks"][:3]), p["weeks"][3]))
        now = top["weeks"][3]
        out += f" The complaint growing fastest is “{top['name']}.” {plural(now)} {'mentions' if now == 1 else 'mention'} it this week."
    return out


def version_line(p) -> str:
    """Which app version the problem is mostly on, in plain words. Empty when there is no clear link."""
    v = p.get("version")
    if not v:
        return ""
    since = f" It first appeared in reviews on {d(v['first_seen'])}." if v["first_seen"] else ""
    return (f"Mostly on app version {v['version']}: {pct(v['share'])} of its reviews mention this, "
            f"against {pct(v['other_share'])} on other versions.{since}")


def pain_numbers(p, better: list | None = None) -> str:
    out = f"{p['complaints']} complaints · {pct(p['complaint_share'])} of all"
    if p.get("signal"):                 # a report from before the shared problem list has no signal
        out += f" · {p['signal']} signal{'' if p['trend'] == 'steady' else ' · ' + p['trend']}"
    if (p.get("rating_drag") or 0) >= 0.01:
        out += f" · costs {p['rating_drag']:.2f} stars"
    rival = next((b for b in better or [] if b["key"] == p["key"]), None)
    if rival:
        out += f" · {rival['rival_short']} {pct(rival['rival_share'])}"
    elif p["happy_complaints"]:
        out += f" · {p['happy_complaints']} from 4–5 star users"
    return out


def h(x) -> str:
    return escape(str(x), quote=True)
