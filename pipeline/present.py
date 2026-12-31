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


def plural(n: int, word: str = "review") -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


def mention(n: int) -> str:
    return f"{plural(n)} {'mentions' if n == 1 else 'mention'} it"


def stats_line(report) -> str:
    s = report["summary"]
    return (f"{s['reviews']:,} people wrote a review this week. They gave {s['avg_rating']:.2f} stars on average, "
            f"and {pct(s['one_star_share'])} of them gave 1 star.")


SIGNAL = {"strong": "This is a strong signal.", "medium": "This is a fair signal.", "early": "This is an early signal."}


def problem_numbers(p) -> str:
    now = "No review mentions it" if p["weeks"][3] == 0 else mention(p["weeks"][3])
    before = sum(p["weeks"][:3])
    return f"{now} this week, compared with {before if before else 'none'} in the 3 weeks before. {SIGNAL[p['signal']]}"


def join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def day_list(days: list[str]) -> str:
    """"22 to 25 Dec" for days in a row, otherwise "3 Dec and 9 Dec"."""
    span = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days + 1
    if len(days) > 2 and span == len(days):
        return f"{d(days[0]).split()[0] if days[0][:7] == days[-1][:7] else d(days[0])} to {d(days[-1])}"
    return join([d(x) for x in days])


def bad_days(b) -> str:
    out = (f"Reviews were worse than usual on {day_list(b['days'])}. On {'that day' if len(b['days']) == 1 else 'those days'}, "
           f"{pct(b['one_star_share'])} of reviews gave 1 star, and the usual share is {pct(b['usual_share'])}.")
    if b["problems"]:
        out += f" The most common {'complaint was' if len(b['problems']) == 1 else 'complaints were'} " + join([f"“{p['name']}” ({plural(p['reviews'])})" for p in b["problems"]]) + "."
    return out.replace(".” (", "” (")


def verdict(report) -> str:
    """The week in plain sentences, written by code, so it can never claim more than the numbers do."""
    name, c = report["app_name"], report.get("change")
    avg = report["summary"]["avg_rating"]
    if c and c["real"]:
        out = f"{name}'s average {'rose' if c['delta'] > 0 else 'fell'} from {c['before']:.2f} to {c['now']:.2f} stars this week."
    elif c:
        out = f"{name}'s average stayed about the same this week, at {avg:.2f} stars."
    else:
        out = f"{name}'s average this week was {avg:.2f} stars."
    top = next(iter((report.get("ai") or {}).get("problems", [])), None)
    if top and top["rising"] and top["weeks"][3] >= 5:       # three reviews are worth a card, not the headline
        out += f" The complaint growing fastest is “{top['name']}” {mention(top['weeks'][3])} this week."
    return out


def h(x) -> str:
    return escape(str(x), quote=True)
