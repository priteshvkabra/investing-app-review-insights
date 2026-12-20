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
    return "–" if x is None else f"{x * 100:.0f}%"


def period(report) -> str:
    return f"{d(report['window']['start'])} to {d(report['window']['end'])}"


def topic_period(report) -> str:
    tw = report.get("topic_window") or report["window"]
    return f"{d(tw['start'])} to {d(tw['end'])}"


def stats_line(report) -> str:
    s = report["summary"]
    return f"{s['reviews']:,} reviews · average {s['avg_rating']:.2f} · {pct(s['one_star_share'])} 1-star"


def pain_numbers(p, better: list | None = None) -> str:
    out = f"{p['complaints']} complaints · {pct(p['complaint_share'])} of all"
    if (p.get("rating_drag") or 0) >= 0.01:
        out += f" · costs {p['rating_drag']:.2f} stars"
    rival = next((b for b in better or [] if b["category"] == p["key"]), None)
    if rival:
        out += f" · {rival['rival_short']} {pct(rival['rival_share'])}"
    elif p["happy_complaints"]:
        out += f" · {p['happy_complaints']} from 4–5 star users"
    return out


def h(x) -> str:
    return escape(str(x), quote=True)
