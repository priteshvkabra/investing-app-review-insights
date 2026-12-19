"""Fetch Play Store reviews, newest first, until we reach the reviews we already have."""
import hashlib
import time
from datetime import datetime, timedelta, timezone

from google_play_scraper import Sort, reviews

from pipeline.pii import scrub

PAGE = 200
MAX_PAGES = 80          # about 16,000 reviews, far more than a week needs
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


def to_record(r: dict) -> dict:
    at = r["at"]
    if at.tzinfo is None:          # the scraper gives machine-local time; runners use UTC
        at = at.replace(tzinfo=timezone.utc)
    return {
        "id": review_key(r["reviewId"]),
        "at": at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stars": int(r["score"]),
        "text": scrub((r.get("content") or "").strip()),
        "version": r.get("reviewCreatedVersion") or r.get("appVersion"),
        "thumbs": int(r.get("thumbsUpCount") or 0),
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
    now = datetime.now(timezone.utc)
    if newest_stored is None:
        return now - timedelta(days=36)   # first run: 5 weeks, enough for a 4-week baseline
    newest = datetime.strptime(newest_stored, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return newest - timedelta(days=2)     # small overlap catches edited reviews
