"""Main evaluation entry point. Assumption: swarm_sentinel exposes
EvalEngine(config).normalize_baseline/normalize_swarm/.score, TaskRecord with the
keyword fields shown below, and write_scorecard emitting results.json."""
from __future__ import annotations
import argparse
import json  # noqa: F401  (kept for parity with the deliverable spec)
import os
import sys
import time
import uuid

import config
from facade.swarm_api import (
    build_forge_config, build_sentinel_config, build_tracer,
    initialize_swarm, run_swarm_task,
)
from harness import dataset, baseline
from harness.verifier import LiveSQLBenchVerifier

from swarm_forge import OpenRouterClient
from swarm_sentinel import (
    Sentinel, TaskRecord, EvalEngine, compare, classify_all, write_scorecard,
)
from swarm_atlas import render_all, AtlasConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="harness.evaluate")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--output", type=str, default=config.get_results_dir())
    parser.add_argument("--dataset", type=str, default=config.get_dataset_path())
    args = parser.parse_args(argv)

    limit = args.limit if args.limit is not None else config.get_task_limit()
    results_dir = args.output
    os.makedirs(results_dir, exist_ok=True)
    traces_dir = config.get_traces_dir()
    os.makedirs(traces_dir, exist_ok=True)

    run_id = uuid.uuid4().hex[:12]
    started_at = time.time()

    try:
        tasks = dataset.load_tasks(args.dataset, limit=limit)
    except FileNotFoundError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    if not tasks:
        print("ERROR: no tasks loaded.", file=sys.stderr)
        return 2

    print(f"[{run_id}] Loaded {len(tasks)} tasks")

    api_key = os.environ.get("OPENROUTER_API_KEY", "")
    if not api_key:
        print("ERROR: OPENROUTER_API_KEY not set in environment.", file=sys.stderr)
        return 2
    client = OpenRouterClient(api_key=api_key, config=build_forge_config())

    verifier = LiveSQLBenchVerifier()

    # --- Baseline phase ---
    print(f"[{run_id}] Running baseline on {len(tasks)} tasks...")
    baseline_records: list[TaskRecord] = []
    engine = EvalEngine(build_sentinel_config())
    for i, task in enumerate(tasks, 1):
        result = baseline.run_baseline_task(
            task, client=client, verifier=verifier,
            run_meta={"run_id": run_id},
        )
        baseline_records.append(engine.normalize_baseline(task, result))
        status = "PASS" if result["passed"] else "FAIL"
        print(f"  [{i}/{len(tasks)}] {task['task_id']}  {status}")

    # --- Swarm phase ---
    print(f"[{run_id}] Initializing swarm...")
    sentinel = Sentinel(build_sentinel_config())
    tracer = build_tracer(traces_dir)

    orchestrator, gate_error = initialize_swarm(
        run_id=run_id, verifier=verifier,
        client=client, sentinel=sentinel, tracer=tracer,
    )

    swarm_records: list[TaskRecord] = []
    swarm_available = gate_error is None

    if not swarm_available:
        print(f"[{run_id}] WARNING: swarm initialization skipped: {gate_error}")
        for task in tasks:
            swarm_records.append(TaskRecord(
                task_id=task["task_id"], system="swarm", passed=False,
                calls=0, tokens_in=0, tokens_out=0, cost_usd=0.0,
                latency_ms=0.0, wallclock_s=0.0, final_sql="",
                error=gate_error, error_kind="blocked",
                choice=None, rounds_used=None, raw={},
            ))
    else:
        print(f"[{run_id}] Running swarm on {len(tasks)} tasks...")
        runner = orchestrator  # _swarm_factory returns a callable
        for i, task in enumerate(tasks, 1):
            try:
                result = run_swarm_task(
                    task, run_id=run_id, client=client, sentinel=sentinel,
                    tracer=tracer, verifier=verifier, runner=runner,
                )
                swarm_records.append(engine.normalize_swarm(task, result))
                status = "PASS" if result.get("passed") else "FAIL"
                print(f"  [{i}/{len(tasks)}] {task['task_id']}  {status}")
            except Exception as e:
                print(
                    f"  [{i}/{len(tasks)}] {task['task_id']}  ERROR: {e}",
                    file=sys.stderr,
                )
                swarm_records.append(TaskRecord(
                    task_id=task["task_id"], system="swarm", passed=False,
                    calls=0, tokens_in=0, tokens_out=0, cost_usd=0.0,
                    latency_ms=0.0, wallclock_s=0.0, final_sql="",
                    error=str(e), error_kind="runtime",
                    choice=None, rounds_used=None, raw={},
                ))

    # --- Score ---
    all_records = baseline_records + swarm_records
    report = engine.score(all_records)
    comparison = compare(report)
    failures = classify_all(all_records)

    notes = {
        "swarm_available": swarm_available,
        "run_id": run_id,
        "model": config.get_model(),
        "task_limit": len(tasks),
    }

    write_scorecard(
        results_dir,
        report=report,
        comparison=comparison,
        records=all_records,
        failures=failures,
        notes=notes,
    )

    # --- Render ---
    render_all(
        run_dir=traces_dir,
        results_json_path=os.path.join(results_dir, "results.json"),
        out_dir=results_dir,
        run_meta={
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": time.time(),
            "model": config.get_model(),
            "benchmark": "livesqlbench-sqlite",
            "config": {
                "max_rounds": config.get_max_rounds(),
                "max_calls_per_task": config.get_max_calls_per_task(),
                "max_usd_per_run": config.get_max_usd_per_run(),
                "task_limit": len(tasks),
                "redact_traces": config.get_redact_traces(),
            },
        },
        config=AtlasConfig(),
    )

    print(f"\n[{run_id}] Done. Results written to {results_dir}/")
    print(f"  summary: {results_dir}/summary.md")
    print(f"  note:    {results_dir}/note.md")
    print(f"  index:   {results_dir}/index.md")
    print(f"  data:    {results_dir}/results.json")
    if not swarm_available:
        print("\nWARNING: swarm could not initialize; only baseline results are shown.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
