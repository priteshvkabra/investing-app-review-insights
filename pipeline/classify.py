"""Stage 2: give each review one category, a feeling, a short topic and the exact problems it reports.

Labels are cached in data/<app>/labels.jsonl, keyed by review ID and a hash of
its text. A review is labelled once, so the same reviews always give the same
picture, and only new reviews cost AI calls. Edited reviews are labelled again.
"""
import hashlib
import json

from pipeline import llm, problems
from pipeline.paths import CONFIG, app_dir, load_json

BATCH = 25
PAUSE = 7       # seconds between batches, to stay under the free requests-per-minute limits


def categories() -> dict:
    return load_json(CONFIG / "categories.json")


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:10]


def eligible(r: dict) -> bool:
    words = [w for w in r["text"].split() if w != "[removed]"]
    return len(words) >= 3


def load_labels(app_key: str) -> dict:
    path = app_dir(app_key) / "labels.jsonl"
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                lab = json.loads(line)
                out[lab["id"]] = lab
    return out


def save_labels(app_key: str, labels: dict) -> None:
    path = app_dir(app_key) / "labels.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for _, v in sorted(labels.items())), encoding="utf-8")
    tmp.replace(path)


def build_prompt(app: dict, batch: list[dict]) -> str:
    cfg = categories()
    cats = "\n".join(f"- {c['key']}: {c['name']}. {c['about']}" for c in cfg["categories"])
    rules = "\n".join(f"- {t}" for t in cfg["tie_breaks"])
    menu = "\n".join(f"- {k}: {p['name']}. {p['about']}" for k, p in problems.listed().items())
    launches = ", ".join(f'"{x.lower()}"' for x in app.get("launches", []))
    reviews = "\n".join(f"r{i + 1} ({r['stars']} stars): {r['text']}" for i, r in enumerate(batch))
    return f"""You label Play Store reviews of {app['name']}, an Indian investing app.

For each review choose:
1. category: exactly one key from this short list, never a key from the list in step 4
{cats}
2. feeling: "praise", "complaint" or "mixed". Judge by the words, not the stars. A 5-star review that complains about something is "mixed".
3. topic: 2 to 5 lowercase English words for the specific issue or praise, such as "withdrawal delay", "crash on login", "low brokerage". For category "launches", the topic must be one of {launches} or "other ai tool".
4. problems: every problem from this list that the review clearly reports, as a list of keys. Most have one, some have two or three.
{menu}
- {problems.NEW}: use this alone, only when the review reports a clear and exact problem or wish that is not on the list.

Rules:
{rules}
- For problems, read to the end of the review: a second complaint often comes last. The review must report that exact problem.
  Naming the same area is not enough: "worst charts" does not say that charts fail to load.
- Use an empty list for praise and for vague anger with no exact problem, such as "worst app", "fraud" or "not working".
- Reviews may be in English or Hinglish. Do not guess beyond what the review says.

Return only JSON in this shape, with one entry for every review id:
{{"labels": [{{"id": "r1", "category": "...", "feeling": "...", "topic": "...", "problems": ["..."]}}]}}

Reviews:
{reviews}
"""


def make_validator(n: int):
    cfg = categories()
    keys = {c["key"] for c in cfg["categories"]}
    feelings, known = set(cfg["feelings"]), problems.listed()

    def validate(obj):
        labels = obj.get("labels")
        if not isinstance(labels, list):
            raise ValueError("no labels list")
        ids = [x.get("id") for x in labels]
        if sorted(ids) != sorted(f"r{i + 1}" for i in range(n)):
            raise ValueError(f"expected {n} labels with ids r1..r{n}, got {len(ids)}")
        for x in labels:
            if x.get("category") in known and x["category"] not in keys:      # a problem was named as the topic: use its topic
                x["category"] = known[x["category"]]["topic"]
            if x.get("category") not in keys:
                raise ValueError(f"unknown category {x.get('category')!r}")
            if x.get("feeling") not in feelings:
                raise ValueError(f"unknown feeling {x.get('feeling')!r}")
            if not isinstance(x.get("topic"), str) or not 0 < len(x["topic"]) <= 60:
                raise ValueError("bad topic")
            if not isinstance(x.get("problems"), list):
                raise ValueError("every label needs a problems list, which may be empty")
    return validate


def label_batch(app: dict, batch: list[dict], pause: float | None = None) -> tuple[list[dict], str]:
    obj, model = llm.ask_json("classify", build_prompt(app, batch), make_validator(len(batch)),
                              pause=PAUSE if pause is None else pause)
    by_id, known = {x["id"]: x for x in obj["labels"]}, problems.listed()
    out = []
    for i, r in enumerate(batch):
        x = by_id[f"r{i + 1}"]
        out.append({"id": r["id"], "h": text_hash(r["text"]), "category": x["category"],
                    "feeling": x["feeling"], "topic": x["topic"].strip().lower(),
                    "problems": [k for k in dict.fromkeys(map(str, x["problems"])) if k in known][:3] or ([problems.NEW] if problems.NEW in x["problems"] else []),
                    "list": problems.version(), "model": model})
    return out, model


def label(app: dict, rows: list[dict]) -> tuple[dict, set]:
    """Make sure every eligible review in `rows` has a current label. Returns (labels, models used)."""
    labels, latest = load_labels(app["key"]), problems.version()

    def current(r):
        lab = labels.get(r["id"], {})
        if lab.get("h") != text_hash(r["text"]):
            return False
        if lab["feeling"] not in problems.COMPLAINT:
            return True                             # praise reports no problem
        # A longer list matters only to reviews that fitted nothing on the old one.
        return "problems" in lab and (lab["problems"] != [problems.NEW] or lab["list"] == latest)
    todo = [r for r in rows if eligible(r) and not current(r)]
    models = set()
    for i in range(0, len(todo), BATCH):
        new, model = label_batch(app, todo[i:i + BATCH])
        models.add(model)
        for lab in new:
            labels[lab["id"]] = lab
        save_labels(app["key"], labels)      # progress survives a later failure
    return labels, models
