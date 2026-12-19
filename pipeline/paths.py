"""Where files live. Everything is plain JSON in the repo, so history builds up in git."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"


def app_dir(app_key: str) -> Path:
    return DATA / app_key


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")
    tmp.replace(path)  # atomic: a half-written file never replaces a good one


def watchlist() -> dict:
    return load_json(CONFIG / "watchlist.json")


def app_config(app_key: str) -> dict:
    for app in watchlist()["apps"]:
        if app["key"] == app_key:
            return app
    raise KeyError(f"Unknown app '{app_key}' in config/watchlist.json")
