"""Model adapters receive only an identifier, user text and a trial number."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .cases import Case, decode


@dataclass(frozen=True)
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class ProviderError(Exception):
    """A sanitized operational failure safe to include in a report."""


class Provider(Protocol):
    def __call__(self, key: str, prompt: str, trial: int) -> Reply: ...


def replay(path: Path, cases: list[Case], repeats: int) -> Provider:
    return replay_bytes(path.read_bytes(), cases, repeats)


def replay_bytes(data: bytes, cases: list[Case], repeats: int) -> Provider:
    answers = decode(data.decode("utf-8"))
    if not isinstance(answers, dict):
        raise ValueError("expected a replay object indexed by case id")
    for case in cases:
        values = answers.get(case.id)
        if isinstance(values, str):
            values = [values]
        if (not isinstance(values, list) or len(values) != repeats
                or not all(isinstance(v, str) for v in values)):
            raise ValueError(f"{case.id} needs exactly {repeats} text response(s)")
        answers[case.id] = values

    def lookup(key: str, prompt: str, trial: int) -> Reply:
        return Reply(answers[key][trial - 1])

    return lookup


class TransientError(ProviderError):
    """Request may succeed if attempted again."""


def retry(provider: Provider, retries: int) -> Provider:
    import time

    if not 0 <= retries <= 5:
        raise ValueError("retries must be between 0 and 5")

    def request(key: str, prompt: str, trial: int) -> Reply:
        for attempt in range(retries + 1):
            try:
                return provider(key, prompt, trial)
            except TransientError:
                if attempt == retries:
                    raise
                time.sleep(0.5 * 2 ** attempt)

    return request
