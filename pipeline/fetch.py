"""Fetch Play Store reviews, newest first, until we reach the reviews we already have."""
import hashlib
import time
from datetime import datetime, timedelta, timezone

from google_play_scraper import Sort, reviews

from pipeline.pii import scrub

PAGE = 200
MAX_PAGES = 120         # about 24,000 reviews, more than 5 busy weeks
RETRIES = 3


class FetchError(RuntimeError):
    pass


def review_key(review_id: str) -> str:
    """Google's review ID is hashed, so nothing in the repo points back to a reviewer."""
    return hashlib.sha256(review_id.encode()).hexdigest()[:16]


def _page(play_id, token):
    last = None
    for attempt in range(RETRIES):
        try:
            return reviews(play_id, lang="en", country="in", sort=Sort.NEWEST,
                           count=PAGE, continuation_token=token)
        except Exception as e:  # network or Play Store hiccup
            last = e
            time.sleep(2 ** attempt * 3)
    raise FetchError(f"Play Store fetch failed after {RETRIES} tries: {last!r}")


def _utc(dt):
    if dt is None:
        return None
    if dt.tzinfo is None:          # the scraper gives machine-local time; runs are pinned to UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_record(r: dict) -> dict:
    replied_at = _utc(r.get("repliedAt"))
    return {
        "id": review_key(r["reviewId"]),
        "at": _utc(r["at"]),
        "stars": int(r["score"]),
        "text": scrub((r.get("content") or "").strip()),
        "version": r.get("reviewCreatedVersion") or r.get("appVersion"),
        "thumbs": int(r.get("thumbsUpCount") or 0),
        "replied": bool(r.get("replyContent")),     # whether the company replied; the reply text is not kept
        "replied_at": replied_at,
    }


def fetch_since(play_id: str, since: datetime) -> list[dict]:
    """All reviews newer than `since` (UTC). Raises FetchError if nothing comes back."""
    out, token = [], None
    for _ in range(MAX_PAGES):
        batch, token = _page(play_id, token)
        if not batch:
            break
        recs = [to_record(r) for r in batch if r.get("score")]
        out.extend(x for x in recs if x["at"] >= since.strftime("%Y-%m-%dT%H:%M:%SZ"))
        oldest = min(x["at"] for x in recs) if recs else ""
        if token is None or oldest < since.strftime("%Y-%m-%dT%H:%M:%SZ"):
            break
    if not out:
        raise FetchError("The Play Store returned no reviews for the period. Treating this as a failure.")
    return out


def default_since(newest_stored: str | None) -> datetime:
    """Always read the last 5 weeks again, so late company replies and edited reviews are never missed.
    After a longer break, start 2 days before the newest review we have."""
    weeks = datetime.now(timezone.utc) - timedelta(days=36)
    if newest_stored is None:
        return weeks
    return min(weeks, datetime.strptime(newest_stored, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) - timedelta(days=2))
