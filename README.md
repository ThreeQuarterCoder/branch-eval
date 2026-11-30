# Agent swarm vs single-call baseline on LiveSQLBench Base-Lite SQLite

A one-command evaluation of a license-gated agent swarm against a fully visible single-call baseline on LiveSQLBench Base-Lite SQLite. This is submitted for consideration for a Vice President of Model Research and AI at Spynelabs (aka Alphasygnal). 

## What this repo is

This is the public submission for the take-home assignment. The four wheels (`swarm-comms`, `swarm-forge`, `swarm-sentinel`, `swarm-atlas`) implement the swarm. This repo wires them together, ships the fully-visible single-call baseline, the harness (dataset loader, verifier, evaluation loop, scorecard writer, trace renderer), and the one command that runs everything.

## Requirements

- Python 3.10+
- An `OPENROUTER_API_KEY` (used by both baseline and swarm)
- A `SWARM_LICENSE_KEY` (delivered alongside the wheels)
- The four wheels in `vendor/` (delivered separately, pinned at `0.1.0`)
- The dataset (fetchable via `scripts/fetch_data.sh`)

## Setup

1. `cp .env.example .env` — fill in `OPENROUTER_API_KEY` and `SWARM_LICENSE_KEY`.
2. Place the four `.whl` files in `vendor/` (delivered separately alongside the license key).
3. `bash scripts/fetch_data.sh` (pulls ~50–200 MB; requires network).
4. `chmod +x run.sh scripts/fetch_data.sh`.

## Run
bash run.sh

Installs the wheels from `vendor/`, runs the baseline on N tasks, runs the swarm on the same N tasks, and writes `results/summary.md`, `results/note.md`, `results/index.md`, `results/results.json`, and per-task traces under `results/traces/`. If the license gate fails, the baseline still runs and the swarm column reports `"unavailable"`.

## What you will see

| File | Contents |
|---|---|
| `results/summary.md` | Headline success rate, cost, latency, tokens for both systems |
| `results/note.md` | Failure analysis, lessons learned, "what did not work" |
| `results/index.md` | Per-task table + failure taxonomy |
| `results/results.json` | Machine-readable full report + raw records |
| `results/traces/` | Per-task traces (redacted by default) |

Example headline table (illustrative — not actual numbers):

| System | Success | Cost (USD) | Latency p50 (ms) | Tokens in / out |
|---|---|---|---|---|
| baseline | 42% | 0.05 | 720 | 1.2k / 0.1k |
| swarm | 58% | 0.28 | 2.4k | 8.1k / 0.6k |

## Architecture (high level)

- **Baseline** — one model call per task, verified against the gold test data via the shared verifier.
- **Swarm** — two generators, two independent critics, one evaluator, bounded rounds, license-gated. Runs entirely behind the four wheels.
- **Same verifier** scores both systems; nothing about the verifier depends on which system produced the SQL.
- **Sealed**: the swarm's orchestrator, prompts, critic/evaluator policies. **Open**: the baseline, the verifier, the dataset loader, the scorecard writer, the trace renderer.

The four wheels:

- **`swarm-comms`** — message bus, process tree, tracer, ledger, metrics.
- **`swarm-forge`** — LLM client, swarm builder/orchestrator, verifier protocol, SQL execution helpers.
- **`swarm-sentinel`** — license gate, session tokens, task records, evaluation engine, scorecard writer.
- **`swarm-atlas`** — markdown renderer for `summary.md`, `note.md`, `index.md`.

## Cost and runtime

| Task count | Baseline cost | Swarm cost | Wallclock (approx) |
|---|---|---|---|
| 20 | ~$0.05 | ~$0.30 | 3–8 minutes |
| 50 | ~$0.12 | ~$0.75 | 8–20 minutes |
| 270 | ~$0.65 | ~$4.00 | 45–90 minutes |

Actual costs depend on the OpenRouter price sheet for `SWARM_MODEL` and are printed in `results/summary.md`.

## Trace policy

By default (`SWARM_REDACT_TRACES=1`) the model-response content in traces is redacted: any `payload.content` string is replaced with `<N chars, sha256:<first16>>`. The structural trace is preserved in full — sender, recipient, channel, type, timing, tokens, cost, verdict, reason, and final SQL.

`SWARM_REDACT_TRACES=0` disables redaction. This is for the operator's own private analysis and should not be used for submitted traces.

## Known limitations

- **Determinism.** `temperature=0` is set for the baseline and for the generators and evaluator. OpenRouter does not guarantee bit-identical outputs across providers, so run-to-run variation is expected.
- **Verifier format.** The verifier supports the LiveSQLBench Base-Lite `test_cases` format and a gold-SQL comparison fallback. If the delivered dataset release differs, the fallback applies. See `harness/verifier.py` for the exact rules.
- **License gate.** If `SWARM_LICENSE_KEY` fails validation, the baseline still runs and the swarm column reports `"unavailable"`. This is intentional — the baseline is public and auditable; the swarm is license-gated.
- **Benchmark scope.** This repo is wired for LiveSQLBench Base-Lite SQLite only. Other benchmarks require a different dataset loader and verifier.

## Where each assignment requirement is met

- Success rate, cost, latency, tokens for both systems → `results/summary.md`
- Failure analysis → `results/note.md` sections 2 and 3, plus `results/index.md` failure taxonomy table
- One thing that did not work → `results/note.md` section 4
- Reproducible one command → `bash run.sh`
- Committed traces → `results/traces/`

## Assumptions

- OpenRouter model id is overridable via `SWARM_MODEL`.
- `data_root/schema.json`, when present, maps `db_id` → DDL string; unknown db_ids are introspected.
- `test_cases` accepts `test_sql` or `test` for the verification SELECT; `expected` or `expected_result` for expected rows.
- `test_cases` predicted SQL is executed first for validation and rolled back before the test SELECT runs (per the spec's sketch).
- The four wheels are pinned at `0.1.0`.

## Provenance & Evaluation Context

**Date of Original Submission:** 24th of November, 2026

**Context:** This architecture was originally developed over 10 days as a technical take-home assignment for the **VP of Model Research and AI** role at Alphasygnal/Spynelabs. 


**Outcome:** 
Despite the research and the architecture solving the core business requirements for the products sage and sygnal, the company attempted to downgrade the role to a "Platform Engineer" while maintaining the VP-level research and product deliverables. When market-rate compensation and title were requested, the candidacy was rejected. 

**IP Protection Note:** 
During the evaluation process, the proprietary core (`swarm-forge`, `swarm-sentinel`) was delivered as proprietary wheels. Upon rejection, the evaluation license was automatically revoked, and the remote license server keys were invalidated. The company retains no execution rights to the submitted codebase. This repository serves as the public, non-proprietary demonstration of the architecture.  
