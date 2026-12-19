"""Run format v1. Rebuild summaries when reading a report from disk."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import __version__
from .cases import decode
from .suite import fingerprint
from .summary import summarize


def build(cases, rows, config):
    return dict(schema=1, version=__version__, created=datetime.now(timezone.utc).isoformat(),
                suite=fingerprint(cases), config=config, ids=[c.id for c in cases],
                results=rows, summary=summarize(rows))


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as tmp:
        try:
            tmp.write(text)
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def save(path, run):
    write(path, json.dumps(run, indent=2, allow_nan=False) + "\n")


def read(path: Path):
    run = decode(path.read_text(encoding="utf-8"))
    try:
        if run["schema"] != 1 or not run["suite"] or not run["version"]:
            raise ValueError("unsupported report")
        repeats = run["config"]["repeats"]
        ids, rows = run["ids"], run["results"]
        if (type(repeats) is not int or not 1 <= repeats <= 100 or not ids
                or len(set(ids)) != len(ids) or len(rows) != len(ids) * repeats):
            raise ValueError("invalid trial count")
        pairs = {(key, i) for key in ids for i in range(1, repeats + 1)}
        for row in rows:
            pairs.remove((row["id"], row["trial"]))
            score, threshold = row["score"], row["threshold"]
            if (type(score) not in (float, int) or not 0 <= score <= 1
                    or not 0 < threshold <= 1 or (row["error"] is not None and score != 0)
                    or row["passed"] is not (row["error"] is None and score >= threshold)):
                raise ValueError("invalid score or outcome")
        run["summary"] = summarize(rows)
    except (TypeError, KeyError, AttributeError, IndexError) as exc:
        raise ValueError("malformed report or duplicate trial") from exc
    return run
