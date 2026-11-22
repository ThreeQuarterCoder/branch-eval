"""Single-call baseline. Assumption: OpenRouterClient.chat accepts a messages list
plus `temperature` and `max_tokens` and returns an object exposing content,
tokens_in, tokens_out, cost_usd, and latency_ms."""
from __future__ import annotations
from swarm_forge import OpenRouterClient
from harness import sql_utils

BASELINE_PROMPT = """You are a SQLite expert. Write one SQL query that answers the question.

Schema:
{schema}
{hkb}
Question: {question}

Return only the SQL statement. No explanation, no markdown fences."""


def run_baseline_task(
    task: dict,
    *,
    client: OpenRouterClient,
    verifier,
    run_meta: dict,
) -> dict:
    """
    Single-call baseline: one model call per task, verified with the shared verifier.
    Returns a dict matching swarm_sentinel.normalize_baseline's expectations.
    """
    prompt = BASELINE_PROMPT.format(
        schema=task["schema"],
        hkb=sql_utils.format_hkb(task.get("hkb", "")),
        question=task["question"],
    )
    try:
        chat = client.chat(
            [{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=1024,
        )
    except Exception as e:
        return {
            "task_id": task["task_id"], "sql": "", "passed": False,
            "error": str(e), "error_kind": "runtime",
            "calls": 1, "tokens_in": 0, "tokens_out": 0,
            "cost_usd": 0.0, "latency_ms": 0.0, "wallclock_s": 0.0,
        }
    sql = sql_utils.clean_sql(chat.content)
    v = verifier.verify(task, sql)
    return {
        "task_id": task["task_id"],
        "sql": sql,
        "passed": v.passed,
        "error": v.error,
        "error_kind": v.error_kind,
        "calls": 1,
        "tokens_in": chat.tokens_in,
        "tokens_out": chat.tokens_out,
        "cost_usd": chat.cost_usd,
        "latency_ms": chat.latency_ms,
        "wallclock_s": chat.latency_ms / 1000.0,
    }
