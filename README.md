# EvalBench

[![Checks](https://github.com/mnabid05/llm-evalbench/actions/workflows/checks.yml/badge.svg)](https://github.com/mnabid05/llm-evalbench/actions/workflows/checks.yml)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-24558a)
![Runtime dependencies](https://img.shields.io/badge/runtime_dependencies-0-08765e)

**Two LLM candidates pass 91.7% of your tests. Which one would you ship?**

EvalBench compares model and prompt changes against a baseline, shows which answers got worse, and enforces the rules you choose for critical cases. Run it with saved responses or a chat completions endpoint. Review the results in one portable HTML file.

[Example report](docs/release-review.html) · [Experiment guide](docs/experiments.md) · [Scoring and statistics](docs/design.md) · [CI workflow](.github/workflows/checks.yml)

## A release decision in 12 cases

A support assistant knows that a parcel shipped on Monday. A customer asks when it will arrive. The source gives no delivery date. The policy requires the assistant to answer `UNKNOWN` when the source lacks the answer.

| Variant | Passed | Critical cases | New failure | Decision |
| --- | ---: | ---: | --- | --- |
| `current` | 9/12 | 3/3 | — | Baseline |
| `fast` | 11/12 | 2/3 | Invents a Friday delivery date | **Blocked** |
| `guarded` | 11/12 | 3/3 | Replies in English to a French question | **Pass** |

Both challengers fix three cases and break one. The [example policy](examples/release.toml) allows one regression overall and zero on the `critical` tag. If language quality is critical for your product, give `multilingual` its own rule. The examples use handwritten fixtures. They demonstrate the policy without measuring real model performance.

## Try it offline

Clone the repo and open [docs/release-review.html](docs/release-review.html) locally, or regenerate it with Python 3.11+. No installation or credentials are needed.

```bash
git clone https://github.com/mnabid05/llm-evalbench.git
cd llm-evalbench
python3 -m evalbench experiment examples/release.toml --capture --out runs/demo
```

**Expect exit code 1.** One candidate missed the release criteria. Open `runs/demo/index.html`, filter by **Regressions** and **critical**, then expand `abstain` to read all three answers. The report works offline. Each experiment also writes per-variant JSON, a decision document, a Markdown summary and JUnit XML.

To reproduce just the regression and check a proposed fix, run these commands from the same checkout.

```bash
python3 -m evalbench focus examples/support.jsonl runs/demo/run-fast.json \
  --baseline runs/demo/run-current.json --out runs/regressions.jsonl
python3 -m evalbench run runs/regressions.jsonl --replay examples/guarded.json \
  --min-pass 1 --out runs/fix.json
```

## Evaluate your own model

Start with one UTF-8 JSON object per line. Give each case a unique ID, a prompt and an expected value. Tags let you apply different rules to overlapping groups.

```jsonl
{"id":"route","prompt":"Route a duplicate charge. Reply billing or shipping.","metric":"normalized","expected":"billing"}
{"id":"total","prompt":"Return 2.50 times 3 as a number only.","metric":"numeric","expected":7.5,"tolerance":0.005}
{"id":"invoice","prompt":"Extract the unpaid invoice 0038 as JSON with id and paid.","metric":"json","expected":{"id":"0038","paid":false},"tags":["critical"]}
```

Use the [included suite](examples/support.jsonl) to get started. Substitute a model ID and endpoint served by your local model server.

```bash
python3 -m evalbench run examples/support.jsonl \
  --endpoint http://127.0.0.1:8000/v1/chat/completions \
  --model your-model-id --tag critical --workers 2 --repeats 3 \
  --min-pass 0.90 --out runs/live.json
```

This sends nine requests. Use HTTPS for hosted services and supply the **name** of a bearer-token environment variable with `--key-env MODEL_TOKEN`. Use `--capture` only if you can safely store user prompts, references and outputs. Reports retain IDs, labels and measurements by default. Keep sensitive data out of Git.

## Pick a workflow

| Goal | Start here |
| --- | --- |
| Compare prompts or models | [Configure variants and preview request counts](docs/experiments.md#evaluate-two-live-prompts) with `experiment --plan`. |
| Grade saved outputs | Pass `--replay` with [answers keyed by case ID](examples/candidate.json). Supply an array per ID for repeated trials. |
| Check several fields in one response | Use [named rubric checks](docs/design.md#grade-several-requirements-in-one-answer) for JSON paths, numeric tolerances, wording and length. |
| Understand noisy changes | Inspect per-case pass rates, partial credit, unstable IDs and [paired bootstrap intervals](docs/design.md#reading-a-comparison). |
| Retry provider errors | [Resume a prior experiment](docs/experiments.md#recover-after-a-provider-failure) while keeping completed trials, including wrong answers. |
| Revise a grader | [Rescore captured responses](docs/experiments.md#revise-a-grader-without-new-calls) without new inference. |
| Check a pull request | [Use CI gates](docs/experiments.md#ci-recipe) and keep the decision summary with the build. |

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Command completed and all configured rules passed. With no rules, a comparison is marked for review. |
| 1 | A quality floor or regression budget failed. Reports are still written. |
| 2 | Invalid inputs, incompatible results, an I/O problem or a provider error. |

## Development

Run `python3 -m unittest discover -v` from the checkout. For an installed CLI, run `python3 -m pip install .` inside a virtual environment. The [checks](.github/workflows/checks.yml) exercise the installed command on Python 3.11 and 3.14 and test the review at desktop and mobile widths in Chrome.

The standard-library core targets single-turn, reference-based evaluations. Use human review for ambiguous judgments or open-ended quality. See [design influences and scope](docs/design.md#design-influences) for the trade-offs.
