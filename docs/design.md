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

Custom adapters should raise `ProviderError` with a sanitized message on expected operational failures. Unexpected programming errors propagate. Each worker executes one call at a time. Providers must support concurrent use when workers exceed one. The runner keeps at most twice the worker count in outstanding futures. Results and the HTML review are held in memory, so split very large workloads into suites.

## Scoring contract

| Metric | Reference | Rule |
| --- | --- | --- |
| `exact` | String | Match every character, including trailing newlines. |
| `normalized` | String | Case-fold Unicode, split on whitespace, rejoin with single spaces, then compare. |
| `numeric` | Finite JSON number | Accept a single decimal or scientific-notation number within the inclusive absolute tolerance. |
| `json` | Any JSON value | Parse the complete output and compare sorted-key serializations. Order matters in arrays. Duplicate keys and non-finite numbers fail. |
| `token_f1` | String | Count overlapping tokens with multiplicity after normalization. Divide twice the overlap by the total token count. Two empty token lists score 1. |
| `contains` | Nonempty string | Find a normalized substring, including matches inside longer words. |
| `excludes` | Nonempty string | Require the normalized substring to be absent. |
| `max_words` | Nonnegative integer | Count whitespace-separated words and enforce the limit. |
| `rubric` | List of named rules | Return the fraction of rules passing their own thresholds. |

JSON numbers follow Python decoding. Integer and floating-point representations such as `1` and `1.0` are distinct under the JSON grader. Use strings for identifiers or high-precision decimals. Token overlap ignores order and preserves punctuation. An answer can contain the right words and still reverse the meaning. Use human review for open-ended quality, factuality and tone.

A trial passes when its score reaches its case threshold and generation succeeds. A provider error scores zero, remains in the denominator and sets the run exit code to 2. A successful generation that violates the output format is an ordinary grading failure. One bad response does not erase other trials.

- **Pass rate** divides passed trials by all trials. Mean score retains partial credit.
- **Unstable cases** have at least one pass and one failure, including provider errors.
- **p95 latency** uses the nearest rank among successful requests, including retry waits. Replay times only measure local lookup overhead.
- **Token totals** cover responses with both counts. Check `usage_trials` before comparing totals. Missing counts are unknown.
- **Tags** can overlap. A trial contributes once to the overall result and once to each of its tags.

## Grade several requirements in one answer

The [rubric suite](../examples/rubric.jsonl) grades return approvals and delivery updates. The `expected` list below checks a numeric field and a reason in the same JSON object.

```json
[
  {"name":"amount","path":["refund"],"metric":"numeric","expected":25,"tolerance":0.005},
  {"name":"cause","path":["reason"],"metric":"contains","expected":"broken"}
]
```

Omit `path` to grade the complete text. An empty path selects the parsed JSON root. A path such as `["items", 0, "price"]` traverses object keys and zero-based array indices. Invalid JSON, missing values and type mismatches fail the corresponding checks. A numeric field must be a JSON number. A quoted numeric string fails. The JSON metric can check arrays, objects, nulls and booleans.

Each check needs a unique name. Choose any metric except another rubric. The optional check threshold defaults to 1. Each passing check earns an equal share of the case score. The case threshold then determines whether the trial passes. Keep the case threshold at 1 when every condition is mandatory. Use separate cases and a protected tag for requirements that should block a release independently.

```bash
python3 -m evalbench run examples/rubric.jsonl --replay examples/trials.json \
  --repeats 3 --capture --out runs/trials.json
python3 -m evalbench report runs/trials.json --out runs/trials.html
```

Four of six trials pass. Two IDs are unstable. One trial uses a quoted refund value. Another promises delivery tomorrow. Expand the rows to inspect their check names and outcomes. Substring checks cannot tell a promise from a negation. Use these as format or wording tests and validate their behavior with positive and negative examples.

## Reading a comparison

Run both versions against the same suite. Keep prompts in the suite fixed and use different `--system` files to compare system instructions. The evaluator hashes the selected case definitions in ID order, including references, tags and grading options. Both reports need the same evaluator version, suite fingerprint, IDs and repeat count. Reports containing provider errors cannot be compared.

For each ID, subtract baseline pass rate from candidate pass rate. Every negative difference counts as one regression. The overall delta averages those paired differences. A change in partial credit that stays on the same side of the pass threshold leaves this statistic unchanged. Use `score_changes` and the Lower scores filter to find these cases. The aggregate `score_delta` tracks mean score separately.

The 95% percentile interval resamples case differences with replacement 2,000 times using seed 42. Each draw keeps a case's repeats together. This estimates sensitivity to the case mix under an independent-case assumption. Related examples, curated suites, tiny samples and model randomness limit the interpretation. A zero-width interval can occur with identical observed differences. The gate uses observed regressions directly.

In the included example, three fixes offset a failure on `abstain`. The net gain is 16.7 percentage points and the interval runs from −16.7 to +50.0 points. A strict gate still blocks release. These handwritten fixtures illustrate the decision rule and provide no evidence about actual model performance.

## Reproducibility and privacy

- Pin the model revision when possible. Record the suite, replay file or generation configuration, evaluator commit and provider defaults alongside your experiment. API defaults can change.
- A replay file is keyed by ID. Keep it with the suite revision that produced it. The loader cannot detect stale outputs if you reuse IDs for edited prompts.
- Reports store IDs, tags, scores, timing, usage, configuration and the replay filename or model label. Live endpoint and system text are represented by SHA-256 digests. New replay runs include a digest of the exact input bytes. Treat all metadata as potentially identifying.
- `--capture` adds user prompts, references and outputs to JSON and HTML. Use synthetic data for public reports. HTML escapes model text and loads no external resources.
- Saving uses a temporary file beside the target and atomic replacement. Use unique output paths to retain old reports. Reports are local experiment records. Validation catches structural mistakes, but does not authenticate their origin.
- A live run sends prompts to the specified endpoint and can incur charges. Each transient retry can repeat a billable request. The socket timeout is per operation. Use `experiment --max-requests` to cap possible attempts in an experiment. There is no dollar cap or per-minute rate limiter.

## Design influences

| Project | Idea used here |
| --- | --- |
| [Promptfoo](https://github.com/promptfoo/promptfoo) and its [assertion guide](https://www.promptfoo.dev/docs/configuration/expected-outputs/) | Declare checks alongside cases and inspect alternatives together. |
| [Inspect AI](https://github.com/UKGovernmentBEIS/inspect_ai) and its [scoring workflow](https://inspect.aisi.org.uk/scoring-workflow.html) | Separate grading from generation so saved responses can be evaluated again. |
| [EleutherAI LM Evaluation Harness](https://github.com/EleutherAI/lm-evaluation-harness) | Keep task definitions reproducible and make per-sample output logging explicit. |
| [Arize Phoenix](https://github.com/Arize-ai/phoenix) | Trace a changed score to individual examples, then turn failures into a focused dataset. |
| [DeepEval](https://github.com/confident-ai/deepeval) | Make evaluations part of the test workflow with actionable failures. |

EvalBench focuses on deterministic, single-turn, reference-based release decisions. The core package has no external runtime dependencies. It does not run model-written code, evaluate agent trajectories, or provide semantic judging. A passing demo demonstrates that the decision logic works on these fixtures. Real release criteria need representative cases and human calibration.

See [Running an experiment](experiments.md) for the configuration reference and recovery procedure.
