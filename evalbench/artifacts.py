"""Run format v1. Rebuild summaries when reading a report from disk."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import __version__
from .cases import decode
from .suite import _label, fingerprint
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


def _evidence(row, capture):
    keys = {"prompt", "expected", "output"}
    present = keys.intersection(row)
    if (present and present != keys) or (capture is not None and capture is not bool(present)):
        raise ValueError("capture setting and evidence disagree")
    if present and (not isinstance(row["prompt"], str)
                    or (row["error"] is None and not isinstance(row["output"], str))
                    or (row["error"] is not None and row["output"] is not None)):
        raise ValueError("invalid trial evidence")
    checks = row.get("checks", [])
    needs_checks = row["metric"] == "rubric" and row["error"] is None
    if not isinstance(checks, list) or bool(checks) != needs_checks:
        raise ValueError("missing or unexpected rubric details")
    names = set()
    for item in checks:
        if (not _label(item["name"]) or item["name"] in names
                or not isinstance(item["metric"], str) or type(item["passed"]) is not bool
                or type(item["score"]) not in (int, float) or not 0 <= item["score"] <= 1
                or (item["reason"] is not None and not isinstance(item["reason"], str))
                or item["passed"] != (item["reason"] is None)):
            raise ValueError("invalid rubric details")
        names.add(item["name"])
    if checks and row["score"] != sum(item["passed"] for item in checks) / len(checks):
        raise ValueError("rubric details disagree with score")


def _check_row(row):
    if (not _label(row["id"]) or type(row["trial"]) is not int
            or not isinstance(row["metric"], str)
            or not isinstance(row["tags"], list)
            or not all(map(_label, row["tags"])) or len(set(row["tags"])) != len(row["tags"])
            or type(row["threshold"]) not in (int, float)
            or type(row["latency_ms"]) not in (int, float) or row["latency_ms"] < 0
            or (row["error"] is not None and not isinstance(row["error"], str))):
        raise ValueError("invalid trial metadata")
    for key in ("input_tokens", "output_tokens"):
        if row[key] is not None and (type(row[key]) is not int or row[key] < 0):
            raise ValueError("invalid usage")


def read(path: Path):
    run = decode(path.read_text(encoding="utf-8"))
    try:
        if (run["schema"] != 1 or not re.fullmatch("[a-f0-9]{64}", run["suite"])
                or not isinstance(run["created"], str) or not isinstance(run["version"], str)
                or not isinstance(run["ids"], list) or not isinstance(run["results"], list)
                or not all(isinstance(run["config"].get(k, ""), str) for k in ("file", "model"))):
            raise ValueError("unsupported report")
        repeats = run["config"]["repeats"]
        ids, rows = run["ids"], run["results"]
        if (type(repeats) is not int or not 1 <= repeats <= 100 or not ids
                or len(set(ids)) != len(ids) or len(rows) != len(ids) * repeats):
            raise ValueError("invalid trial count")
        pairs = {(key, i) for key in ids for i in range(1, repeats + 1)}
        definitions = {}
        for row in rows:
            _check_row(row)
            _evidence(row, run["config"].get("capture"))
            definition = row["metric"], row["tags"], row["threshold"], row.get("prompt")
            if definitions.setdefault(row["id"], definition) != definition:
                raise ValueError("inconsistent case metadata across trials")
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


def rescore(run, cases, capture=False):
    """Recompute grades from recorded evidence, never dispatch a generation."""
    from .providers import Reply
    from .runner import result

    by_id = {case.id: case for case in cases}
    if set(run["ids"]) != by_id.keys():
        raise ValueError("rescoring requires the same case IDs")
    rows = []
    for old in run["results"]:
        case = by_id[old["id"]]
        if "prompt" not in old or "output" not in old:
            raise ValueError("rescoring requires a source run with --capture")
        if old["prompt"] != case.prompt:
            raise ValueError(f"user prompt changed for {case.id}")
        if old["error"] is None and not isinstance(old["output"], str):
            raise ValueError("missing captured output")
        reply = Reply(old["output"] or "", old["input_tokens"], old["output_tokens"])
        rows.append(result(case, old["trial"], reply, old["latency_ms"], old["error"], capture))
    parent = {k: run[k] for k in ("version", "suite", "created")}
    return build(cases, rows, dict(run["config"], capture=capture, rescored_from=parent))
