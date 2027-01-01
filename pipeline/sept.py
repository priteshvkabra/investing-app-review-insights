"""One-time rehearsal: the whole weekly process, from an empty folder, as if today were Tuesday 29 September 2026.

python -m pipeline.sept fetch     collect and clean only (no AI)
python -m pipeline.sept           everything
"""
import sys
from datetime import datetime, timezone

from pipeline import fetch, run, store
from pipeline.metrics import ist_day
from pipeline.paths import watchlist

TODAY = datetime(2026, 9, 29, 4, 0, tzinfo=timezone.utc)
SINCE = datetime(2026, 8, 1, tzinfo=timezone.utc)
LAST = "2026-09-28"                       # nothing written after this day may be used
fetch.MAX_PAGES = 900


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return TODAY.astimezone(tz) if tz else TODAY.replace(tzinfo=None)


real = fetch.fetch_since


def until(play_id, since):
    rows = [r for r in real(play_id, SINCE) if ist_day(r["at"]) <= LAST]
    if not rows:
        raise fetch.FetchError("no reviews from that time")
    return rows


if __name__ == "__main__":
    if sys.argv[1:] == ["fetch"]:
        bad = 0
        for app in watchlist()["apps"]:
            try:
                rows = until(app["play_id"], None)
                store.upsert(app["key"], {}, rows)
                days = sorted(ist_day(r["at"]) for r in rows)
                print("OK", app["key"], len(rows), days[0], days[-1], flush=True)
            except Exception as e:
                bad = 1
                print("FAILED", app["key"], repr(e)[:300], flush=True)
        sys.exit(bad)
    run.datetime = Clock
    fetch.fetch_since = lambda play_id, since: [r for r in KEPT[play_id]]
    KEPT = {a["play_id"]: list(store.load_all(a["key"]).values()) for a in watchlist()["apps"]}
    sys.argv = ["run"]
    sys.exit(run.main())
