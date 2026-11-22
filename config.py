"""Environment-driven configuration. No side effects at import."""
import os


def get_model() -> str:
    return os.environ.get("SWARM_MODEL", "qwen/qwen3-flash")


def get_task_limit() -> int | None:
    raw = os.environ.get("SWARM_TASK_LIMIT", "")
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def get_max_usd_per_run() -> float:
    return float(os.environ.get("SWARM_MAX_USD_PER_RUN", "20"))


def get_max_usd_per_task() -> float:
    return float(os.environ.get("SWARM_MAX_USD_PER_TASK", "1.0"))


def get_max_calls_per_task() -> int:
    return int(os.environ.get("SWARM_MAX_CALLS_PER_TASK", "12"))


def get_max_rounds() -> int:
    return int(os.environ.get("SWARM_MAX_ROUNDS", "2"))


def get_dataset_path() -> str:
    return os.environ.get("SWARM_DATASET_PATH", "data/livesqlbench")


def get_results_dir() -> str:
    return os.environ.get("SWARM_RESULTS_DIR", "results")


def get_traces_dir() -> str:
    return os.environ.get("SWARM_TRACES_DIR", "results/traces")


def get_redact_traces() -> bool:
    return os.environ.get("SWARM_REDACT_TRACES", "1") != "0"
