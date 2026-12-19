# Running an experiment

A TOML file describes the variants, the suite they share and the criteria each challenger must meet. One experiment can compare several models or several system prompts. Use the same user messages and grading rules throughout a comparison.

## Reproduce the release decision

Run from the repository root with Python 3.11 or later. The following example uses three sets of hand-authored responses and makes zero network requests.

```bash
python3 -m evalbench experiment examples/release.toml --plan
python3 -m evalbench experiment examples/release.toml --capture --out runs/demo
```

The second command returns **1** by design. Open `runs/demo/index.html`, choose **Regressions** and filter by **critical**. Expand `abstain`. The note says a parcel shipped on Monday. Only `fast` invents a delivery date. Reset the filters and inspect `locale` to find the trade-off in `guarded`.

| File in the new directory | Contents |
| --- | --- |
| `index.html` | Portable comparison with tag breakdowns, trial details and filters |
| `run-<variant>.json` | Evidence for one variant, including response text only with `--capture` |
| `decision.json` | Plan fingerprints, summary statistics, gate outcomes and paired changes |
| `summary.md` | GitHub job summary with regressions and failed rules |
| `junit.xml` | One test per challenger, with failures, errors or skips |

Use a fresh output directory for each attempt. The terminal displays Markdown by default. Use `--json` for the decision document on stdout. A plan checks inputs and prints the request bound without running the variants. It cannot validate the service, cost or model availability.

## Configure a release

```toml
suite = "support.jsonl"
baseline = "current"
repeats = 1
workers = 3

[variants.current]
replay = "baseline.json"

[variants.next]
replay = "candidate.json"

[gates]
min_pass = 0.90
min_score = 0.85
min_delta = 0
max_regressions = 1

[slices.critical]
max_regressions = 0
min_pass = 1.0
```

Input paths resolve relative to the TOML file. Variant names start with a lowercase ASCII letter and can contain lowercase letters, digits, underscores and hyphens, up to 48 characters. Each variant specifies either a replay file or a model and an optional inline system instruction. The baseline runs first and challengers run in declaration order. Concurrency applies inside each variant.

All configured rules must pass. Use the same rule names under `[gates]` for the entire suite or `[slices.<tag>]` for a specific group. Unknown keys and missing tags stop the run before generation.

| Rule | Meaning |
| --- | --- |
| `min_pass` | Minimum fraction of passing trials, 0 through 1 |
| `min_score` | Minimum average score, including partial credit, 0 through 1 |
| `min_delta` | Minimum candidate pass rate minus baseline pass rate, −1 through 1. Use −0.02 to allow a two percentage point drop. |
| `max_regressions` | Maximum number of distinct IDs with a lower pass rate |
| `max_unstable` | Maximum number of IDs with both passing and failing trials |

A challenger with no configured rules has status `review` and a skipped JUnit test. A provider error invalidates every comparison that depends on that run. The process returns 2 on any such error, otherwise 1 if **any** challenger is blocked, otherwise 0. Gate each candidate separately in deployment automation if they ship independently.

## Evaluate two live prompts

Edit the model IDs in [live.toml](../examples/live.toml) to match a chat completions server. Check the count before running. This plan has two variants, 12 cases, three repeats and one retry, for 72 intended trials and at most 144 requests.

```bash
python3 -m evalbench experiment examples/live.toml --plan
python3 -m evalbench experiment examples/live.toml \
  --endpoint http://127.0.0.1:8000/v1/chat/completions \
  --max-requests 144 --out runs/live
```

All live variants in an experiment share the explicit CLI endpoint. For separate services, run each independently with `run` and use `compare` on the reports. Use HTTPS outside loopback. If authentication is required, populate a local environment variable and add `--key-env MODEL_TOKEN`. The manifest cannot specify a destination or credential variable. Review the suite and manifest before transmitting data.

The adapter sends `model` and `messages` and expects a text response in the first choice. Defaults such as sampling temperature come from the server. `workers` ranges from 1 to 32, `repeats` from 1 to 100, `timeout` from 1 to 600 seconds per socket operation, and `retries` from 0 to 5. The request cap checks the worst case before dispatch. Retries may incur charges. Requests, tokens and dollars are different budgets.

### Recover after a provider failure

```bash
python3 -m evalbench experiment examples/live.toml \
  --endpoint http://127.0.0.1:8000/v1/chat/completions \
  --resume-from runs/live --plan
python3 -m evalbench experiment examples/live.toml \
  --endpoint http://127.0.0.1:8000/v1/chat/completions \
  --resume-from runs/live --out runs/recovered --max-requests 144
```

The request bound shrinks to include only missing trials and provider errors. A wrong answer is a completed trial and stays in the results. Changing policy alone permits re-evaluation of a decision. Reuse requires matching variant name, evaluator version, selected suite, generation settings, replay or endpoint fingerprint and capture setting. A credential rotation is allowed. Use the same provider identity and model revision, since a matching endpoint cannot prove its backend is unchanged.

A run file is written when that variant finishes. If the process stops midway through a variant, its unfinished work must be run again. The new directory preserves the prior run. Use only trusted local artifacts.

## Revise a grader without new calls

Run `experiment` with `--capture` on the synthetic example first. Edit thresholds or references in a copy of the suite. Keep the same IDs and user prompts. Rescore both sides against that copy before comparing.

```bash
cp examples/support.jsonl runs/revised.jsonl
# Edit the references or thresholds in runs/revised.jsonl here.
python3 -m evalbench rescore runs/demo/run-current.json runs/revised.jsonl --out runs/old.json
python3 -m evalbench rescore runs/demo/run-fast.json runs/revised.jsonl --out runs/new.json
python3 -m evalbench compare runs/old.json runs/new.json --out runs/review
```

The new runs retain original generation latency, token counts, errors and parent run identifiers. Captured text is omitted again unless you explicitly pass `--capture` to `rescore`. A changed user prompt requires fresh generations.

## Isolate a regression

```bash
python3 -m evalbench focus examples/support.jsonl runs/demo/run-fast.json \
  --baseline runs/demo/run-current.json --out runs/regressions.jsonl
python3 -m evalbench run runs/regressions.jsonl \
  --replay examples/guarded.json --min-pass 1 --out runs/fix.json
```

This exports only `abstain`. Omit `--baseline` to select every case with at least one failed trial, including operational failures. Use the same `--tag` if you originally selected a subset. The source suite must match the recorded fingerprint. The new JSONL includes prompts and references, even when the original report omitted them. Empty selections return 2 without creating a file. Always run the complete suite again before release.

## CI recipe

Keep a real project policy in version control. A failing gate should still produce evidence. The following GitHub Actions steps assume Python is available and the package is installed.

```yaml
- name: Check candidate
  run: evalbench experiment release.toml --out runs/check --max-requests 0
- name: Summarize results
  if: always() && hashFiles('runs/check/summary.md') != ''
  run: cat runs/check/summary.md >> "$GITHUB_STEP_SUMMARY"
```

The [repository workflow](../.github/workflows/checks.yml) checks the deliberately blocked example, tests the installed package, and exercises the review in desktop and mobile Chrome. Only the synthetic sample is attached to the public workflow. In a private evaluation, review case IDs, tags, check names and other metadata before sharing any exports.
