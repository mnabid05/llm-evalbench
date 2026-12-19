"""Run one independently graded request per case and trial."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

from .cases import Case
from .providers import Provider, ProviderError, Reply
from .scoring import grade


def evaluate(cases: list[Case], provider: Provider, *, repeats=1, workers=1,
             capture=False, completed=None):
    """Bound queued work and return rows in suite order, including any verified prior rows."""
    reused = completed or {}
    if not cases or not 1 <= repeats <= 100 or not 1 <= workers <= 32:
        raise ValueError("need cases, 1–100 repeats and 1–32 workers")

    def run(job):
        case, trial = job
        if (case.id, trial) in reused:
            return reused[case.id, trial]
        start = perf_counter()
        error = None
        try:
            response = provider(case.id, case.prompt, trial)
        except ProviderError as exc:
            response = Reply("")
            error = str(exc) or "provider error"
        elapsed = (perf_counter() - start) * 1000
        return result(case, trial, response, elapsed, error, capture)

    jobs = ((case, i) for case in cases for i in range(1, repeats + 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending, rows = deque(), []
        for job in jobs:
            pending.append(pool.submit(run, job))
            if len(pending) == 2 * workers:
                rows.append(pending.popleft().result())
        rows.extend(future.result() for future in pending)
        return rows


def result(case: Case, trial: int, response: Reply, elapsed: float, error, capture: bool):
    value, checks = grade(case, response.text) if error is None else (0.0, [])
    row = dict(id=case.id, trial=trial, metric=case.metric, tags=list(case.tags),
               score=value, passed=error is None and value >= case.threshold,
               threshold=case.threshold, error=error, latency_ms=round(elapsed, 3),
               input_tokens=response.input_tokens, output_tokens=response.output_tokens)
    if checks:
        row["checks"] = checks
    if capture:
        row.update(prompt=case.prompt, expected=case.expected,
                   output=response.text if error is None else None)
    return row
