# How EvalBench makes a release decision

Start with a specific failure you want to prevent. For a shipping assistant, that might be promising a delivery date that the source never mentioned. Define the allowed answer, add plausible counterexamples, and assign the cases a shared tag. Choose your release criteria before running the candidate.

## From suite to decision

```mermaid
flowchart TD
    S[JSONL suite] --> V[Validate and select cases]
    V --> R[Schedule case and trial pairs]
    R --> P{Source}
    P --> A[Replay by ID]
    P --> B[Chat endpoint]
    A --> G[Grade each response]
    B --> G
    G --> D[Save run and summaries]
    D --> Q[Check quality floors]
    D --> H[Render HTML]
    D --> C[Compare by case ID]
    L[Baseline run] --> C
    C --> F[Check regression budget]
```

The runner sends the provider a case identifier, user prompt and one-based trial number. Only the prompt and optional system instruction enter chat messages. The grader sees the reference after generation. The provider interface also works with an in-process model or test double.

```python
from evalbench.cases import Case
from evalbench.providers import Reply
from evalbench.runner import evaluate
from evalbench.summary import summarize

def model(case_id, prompt, trial):
    return Reply("billing")  # Substitute your own call here.

cases = [Case("route", "Route a duplicate charge.", "billing")]
rows = evaluate(cases, model, repeats=3)
assert summarize(rows)["overall"]["pass_rate"] == 1
```

Custom adapters should raise `ProviderError` with a sanitized message on expected operational failures. Unexpected programming errors propagate. Each worker executes one call at a time. Providers must support concurrent use when workers exceed one. The runner materializes jobs and results in memory, so split large workloads into suites.

## Scoring contract

| Metric | Reference | Rule |
| --- | --- | --- |
| `exact` | String | Match every character, including trailing newlines. |
| `normalized` | String | Case-fold Unicode, split on whitespace, rejoin with single spaces, then compare. |
| `numeric` | Finite JSON number | Accept a single decimal or scientific-notation number within the inclusive absolute tolerance. |
| `json` | Any JSON value | Parse the complete output and compare sorted-key serializations. Order matters in arrays. Duplicate keys and non-finite numbers fail. |
| `token_f1` | String | Count overlapping tokens with multiplicity after normalization. Divide twice the overlap by the total token count. Two empty token lists score 1. |

JSON numbers follow Python decoding. Integer and floating-point representations such as `1` and `1.0` are distinct under the JSON grader. Use strings for identifiers or high-precision decimals. Token overlap ignores order and preserves punctuation. An answer can contain the right words and still reverse the meaning. Use human review for open-ended quality, factuality and tone.

A trial passes when its score reaches its case threshold and generation succeeds. A provider error scores zero, remains in the denominator and sets the run exit code to 2. A successful generation that violates the output format is an ordinary grading failure. One bad response does not erase other trials.

- **Pass rate** divides passed trials by all trials. Mean score retains partial credit.
- **Unstable cases** have at least one pass and one failure, including provider errors.
- **p95 latency** uses the nearest rank among successful requests, including retry waits. Replay times only measure local lookup overhead.
- **Token totals** cover responses with both counts. Check `usage_trials` before comparing totals. Missing counts are unknown.
- **Tags** can overlap. A trial contributes once to the overall result and once to each of its tags.

## Reading a comparison

Run both versions against the same suite. Keep prompts in the suite fixed and use different `--system` files to compare system instructions. The evaluator hashes the selected case definitions in ID order, including references, tags and grading options. Both reports need the same evaluator version, suite fingerprint, IDs and repeat count. Reports containing provider errors cannot be compared.

For each ID, subtract baseline pass rate from candidate pass rate. Every negative difference counts as one regression. The overall delta averages those paired differences. A change in partial credit that stays on the same side of the pass threshold leaves this statistic unchanged. Inspect mean score separately.

The 95% percentile interval resamples case differences with replacement 2,000 times using seed 42. Each draw keeps a case's repeats together. This estimates sensitivity to the case mix under an independent-case assumption. Related examples, curated suites, tiny samples and model randomness limit the interpretation. A zero-width interval can occur with identical observed differences. The gate uses observed regressions directly.

In the included example, three fixes offset a failure on `abstain`. The net gain is 16.7 percentage points and the interval runs from −16.7 to +50.0 points. A strict gate still blocks release. These handwritten fixtures illustrate the decision rule and provide no evidence about actual model performance.

## Reproducibility and privacy

- Pin the model revision when possible. Record the suite, replay file or generation configuration, evaluator commit and provider defaults alongside your experiment. API defaults can change.
- A replay file is keyed by ID. Keep it with the suite revision that produced it. The loader cannot detect stale outputs if you reuse IDs for edited prompts.
- Reports store IDs, tags, scores, timing, usage, configuration and the replay filename or model label. Live endpoint and system text are represented by SHA-256 digests. Treat all metadata as potentially identifying.
- `--capture` adds user prompts, references and outputs to JSON and HTML. Use synthetic data for public reports. HTML escapes model text and loads no external resources.
- Saving uses a temporary file beside the target and atomic replacement. Use unique output paths to retain old reports. Reports are local experiment records. Validation catches structural mistakes, but does not authenticate their origin.
- A live run sends prompts to the specified endpoint and can incur charges. Each transient retry can repeat a billable request. The socket timeout is per operation. There is no global spending cap or rate limiter.
