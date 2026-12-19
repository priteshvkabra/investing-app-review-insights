"""Reviews are stored per month as JSON lines: data/<app>/reviews/YYYY-MM.jsonl."""
import json

from pipeline.paths import app_dir


def _month_file(app_key, month):
    return app_dir(app_key) / "reviews" / f"{month}.jsonl"


def load_all(app_key: str) -> dict[str, dict]:
    folder = app_dir(app_key) / "reviews"
    out = {}
    if folder.exists():
        for f in sorted(folder.glob("*.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    out[r["id"]] = r
    return out


def newest_at(store: dict) -> str | None:
    return max((r["at"] for r in store.values()), default=None)


def upsert(app_key: str, store: dict, new: list[dict]) -> int:
    """Add new reviews and replace edited ones. Returns how many were new or changed."""
    touched_months, changed = set(), 0
    for r in new:
        if store.get(r["id"]) != r:
            old = store.get(r["id"])
            if old:
                touched_months.add(old["at"][:7])
            store[r["id"]] = r
            touched_months.add(r["at"][:7])
            changed += 1
    for month in touched_months:
        rows = sorted((r for r in store.values() if r["at"][:7] == month), key=lambda r: (r["at"], r["id"]))
        path = _month_file(app_key, month)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        tmp.replace(path)
    return changed
