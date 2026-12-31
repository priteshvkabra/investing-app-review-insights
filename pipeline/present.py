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
    return f"{s['reviews']:,} written reviews · {s['avg_rating']:.2f} average stars · {pct(s['one_star_share'])} gave 1 star"


def plural(n: int, word: str = "review") -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


def problem_numbers(p) -> str:
    """"6 this week, 1 in the 3 weeks before · early signal, 7 reviews"."""
    return f"{p['weeks'][3]} this week, {sum(p['weeks'][:3])} in the 3 weeks before · {p['signal']} signal"


def lower_first(name: str) -> str:
    """"App hangs" reads as "app hangs" inside a sentence; "KYC fails" and "US stocks" stay as they are."""
    first = name.split(" ")[0]
    return name if len(first) > 1 and first.isupper() else name[0].lower() + name[1:]


def day_list(days: list[str]) -> str:
    """"22 to 25 Dec" for days in a row, otherwise "3 Dec and 9 Dec"."""
    span = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days + 1
    if len(days) > 2 and span == len(days):
        return f"{d(days[0]).split()[0] if days[0][:7] == days[-1][:7] else d(days[0])} to {d(days[-1])}"
    names = [d(x) for x in days]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def bad_days(b) -> str:
    """"22 to 25 Dec: 17% gave 1 star, usually 9%. Reported most: app hangs or runs slowly (6)."""
    out = f"{day_list(b['days'])}: {pct(b['one_star_share'])} gave 1 star, usually {pct(b['usual_share'])}."
    if b["problems"]:
        out += " Reported most: " + ", ".join(f"{lower_first(p['name'])} ({p['reviews']})" for p in b["problems"]) + "."
    return out


def verdict(report) -> str:
    """The week in two sentences, written by code, so it can never claim more than the numbers do."""
    name, c = report["app_name"], report.get("change")
    avg = report["summary"]["avg_rating"]
    if c and c["real"]:
        out = f"{name} {'rose' if c['delta'] > 0 else 'fell'} from {c['before']:.2f} to {c['now']:.2f} average stars this week."
    elif c:
        out = f"{name} held steady at {avg:.2f} average stars this week."
    else:
        out = f"{name} averaged {avg:.2f} stars this week."
    top = next(iter((report.get("ai") or {}).get("problems", [])), None)
    if top and top["rising"] and top["weeks"][3] >= 5:       # three reviews are worth a card, not the headline
        out += f" What rose most: {lower_first(top['name'])} ({plural(top['weeks'][3])})."
    return out


def h(x) -> str:
    return escape(str(x), quote=True)
