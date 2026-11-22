"""Facade wiring the four wheels. Assumption: the value returned by `initialize_swarm`
is the per-task runner callable produced by `_swarm_factory`, not a `SwarmOrchestrator`
instance, so it is typed as `Callable[..., dict]` here."""
from __future__ import annotations
import hashlib
import os
import time
from typing import Any, Callable

from swarm_comms import Bus, Ledger, Metrics, ProcessTree, Tracer
from swarm_forge import (
    Config as ForgeConfig,
    OpenRouterClient,
    build_swarm,
    SwarmOrchestrator,
    VerifyResult,
)
from swarm_sentinel import Sentinel, SentinelConfig, SessionToken
import config


def _redactor(record: dict) -> dict:
    """Replace model content with a hash when redaction is on."""
    payload = record.get("payload")
    if isinstance(payload, dict) and "content" in payload:
        content = payload["content"]
        if isinstance(content, str):
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
            payload["content"] = f"<{len(content)} chars, sha256:{digest}>"
    return record


def _maybe_redactor() -> Callable[[dict], dict] | None:
    return _redactor if config.get_redact_traces() else None


def build_forge_config() -> ForgeConfig:
    return ForgeConfig(
        model=config.get_model(),
        max_rounds=config.get_max_rounds(),
        max_llm_calls_per_task=config.get_max_calls_per_task(),
    )


def build_sentinel_config() -> SentinelConfig:
    return SentinelConfig(
        licd_base_url=os.environ.get("SWARM_LICD_BASE_URL", ""),
        token_secret_hex=os.environ.get("SWARM_TOKEN_SECRET_HEX", ""),
        max_calls_per_task=config.get_max_calls_per_task(),
        max_usd_per_run=config.get_max_usd_per_run(),
        max_usd_per_task=config.get_max_usd_per_task(),
        results_dir=config.get_results_dir(),
    )


def initialize_swarm(
    *,
    run_id: str,
    verifier,
    client: OpenRouterClient,
    sentinel: Sentinel,
    tracer: Tracer,
) -> tuple[Callable[..., dict] | None, str | None]:
    """
    Attempt to construct the swarm orchestrator. Returns (orchestrator, None) on
    success, or (None, neutral_error_message) if license validation fails.
    Never raises on license failure — the caller is expected to continue
    with baseline-only results.

    A fresh Bus, ProcessTree, Ledger, and Metrics is created per task by the
    caller via build_swarm; this function only validates the license once.
    """
    try:
        session: SessionToken = sentinel.gate(wheel_tag="swarm-forge-0.1.0")
    except Exception as exc:
        return None, str(exc)

    # Build a placeholder swarm so we have a SwarmOrchestrator object to return.
    # The actual per-task tree/ledger/metrics are built by harness.evaluate.
    return _swarm_factory(), None


def _swarm_factory() -> Callable[..., dict]:
    """
    Returns a callable (task, verifier) -> orchestrator-result dict.
    The caller supplies fresh Bus/Tree/Ledger/Metrics per task so the swarm
    does not accumulate state across tasks.
    """
    def _run_one(
        *,
        task: dict,
        run_id: str,
        client: OpenRouterClient,
        sentinel: Sentinel,
        tracer: Tracer,
        verifier,
    ) -> dict:
        bus = Bus(run_id=run_id)
        tree = ProcessTree(run_id=run_id, task_id=task["task_id"])
        task_trace = tracer.task(task["task_id"])
        ledger = Ledger(task_trace)
        metrics = Metrics()

        sentinel.new_task(task["task_id"])

        swarm: SwarmOrchestrator = build_swarm(
            config=build_forge_config(),
            client=client,
            bus=bus,
            tree=tree,
            ledger=ledger,
            metrics=metrics,
            tracer=tracer,
            sentinel=sentinel,
            verifier=verifier,
            run_id=run_id,
        )
        return swarm.run(task)

    return _run_one


def run_swarm_task(
    task: dict,
    *,
    run_id: str,
    client: OpenRouterClient,
    sentinel: Sentinel,
    tracer: Tracer,
    verifier,
    runner: Callable[..., dict],
) -> dict:
    """One-shot per-task entry point used by harness.evaluate."""
    return runner(
        task=task,
        run_id=run_id,
        client=client,
        sentinel=sentinel,
        tracer=tracer,
        verifier=verifier,
    )


def build_tracer(traces_dir: str) -> Tracer:
    os.makedirs(traces_dir, exist_ok=True)
    return Tracer(traces_dir, redact=_maybe_redactor(), fsync=False)
