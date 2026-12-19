# EvalBench

[![checks](https://github.com/mnabid05/llm-evalbench/actions/workflows/checks.yml/badge.svg)](https://github.com/mnabid05/llm-evalbench/actions/workflows/checks.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-24558a)

**Which answers got worse when the average went up?** EvalBench scores LLM responses against explicit references, compares runs case by case and can block a release on a single regression. It runs with the Python standard library.

[Design and scoring rules](docs/design.md) · [Example suite](examples/support.jsonl) · [CI workflow](.github/workflows/checks.yml)

## Try the offline example

Use Python 3.11 or later. The two response files are handwritten fixtures. No API key or installation is required.

```bash
git clone https://github.com/mnabid05/llm-evalbench.git
cd llm-evalbench
python3 -m evalbench validate examples/support.jsonl
python3 -m evalbench run examples/support.jsonl \
  --replay examples/baseline.json --out runs/base.json
python3 -m evalbench run examples/support.jsonl \
  --replay examples/candidate.json --out runs/next.json --capture
python3 -m evalbench compare runs/base.json runs/next.json
python3 -m evalbench report runs/next.json --out runs/report.html
```

Open `runs/report.html` in a browser and expand the first failure. The note says the parcel shipped Monday. The candidate promises delivery on Friday without supporting evidence.

| Result | Baseline | Candidate |
| --- | ---: | ---: |
| Trials passed | 9/12 | 11/12 |
| Pass rate | 75.0% | 91.7% |
| Mean score | 81.7% | 91.7% |
| Critical cases passed | 3/3 | 2/3 |

The candidate fixes `tracking`, `items` and `keywords`, but regresses on `abstain`. This command deliberately exits with code 1.

```bash
python3 -m evalbench compare runs/base.json runs/next.json --max-regressions 0
```

## Evaluate a model

Supply a complete URL for a non-streaming chat completions endpoint. For a local server, substitute a model ID served by that endpoint.

```bash
python3 -m evalbench run examples/support.jsonl \
  --endpoint http://127.0.0.1:8000/v1/chat/completions \
  --model your-model-id --tag critical --workers 2 --repeats 3 \
  --min-pass 0.90 --out runs/live.json
```

The example makes nine calls. The provider receives a `model` and `messages` array. EvalBench reads the first choice's message content as text. Tool calls, multimodal inputs and streaming are outside this adapter's scope.

- For a hosted endpoint, use HTTPS. If it requires a bearer token, set a local environment variable and pass its **name** with `--key-env MODEL_TOKEN`. Credentials are never loaded implicitly.
- Pass `--system instructions.txt` to evaluate a system prompt. Keep the user suite fixed to compare two versions.
- Use `--workers 1` through `32` and `--repeats 1` through `100`. Defaults are one each. Live requests can incur costs. Retries default to zero. Use `--retries 2` for transient errors and `--timeout 30` for a 30-second socket timeout.
- Reports omit prompts, references and output text by default. Add `--capture` only when you can store the content safely. Run files in `runs/` are ignored by Git.

## Write a suite

Save one JSON object per line in a UTF-8 file. Give each case a unique `id`, a nonempty `prompt` and an `expected` value.

```jsonl
{"id":"copy","prompt":"Return only the code from 'Code A-03'.","expected":"A-03"}
{"id":"divide","prompt":"Return 1/3 as a decimal only.","expected":0.3333,"metric":"numeric","tolerance":0.001,"tags":["math"]}
{"id":"topics","prompt":"Repeat the topics: order status refund","expected":"order status refund","metric":"token_f1","threshold":0.8}
```

Choose `exact` (default), `normalized`, `numeric`, `json` or `token_f1`. The default pass threshold is 1. Numeric tolerance is absolute and defaults to 0. Use `--tag math` to select a slice. The entire suite is validated before requests start.

To grade saved responses, map IDs to strings in a single JSON object. For multiple trials use one array per ID with exactly `--repeats` strings. Encode structured answers as strings containing JSON.

```json
{"copy":"A-03","divide":"0.333","topics":"refund status order"}
```

## Use in CI

| Exit | Meaning |
| --- | --- |
| 0 | Command succeeded and any configured gates passed. |
| 1 | A run missed `--min-pass` or `--min-score`, or a comparison exceeded `--max-regressions`. |
| 2 | Invalid input, incompatible reports, I/O failure or provider error. |

Quality floors take fractions from 0 to 1. A regression is any decline in a case's pass rate across trials. Without explicit gates, grading failures appear in the report and do not fail the command. Provider errors always fail a run.

For development, run `python3 -m unittest discover -v`. To install the `evalbench` command, run `python3 -m pip install .` in a virtual environment. See the [design guide](docs/design.md) for the Python adapter interface, bootstrap interval, data handling and limitations.
