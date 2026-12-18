"""P3.3 — <=4 worker-process cap + per-process thread pinning.

Two related guards against CPU over-subscription on the single-GPU box:

1. **Worker-process cap.** The host serves ONE resident VLM at a time; stacking >4 python
   worker processes (each driving the same GPU / the same factory floor) thrashes and was
   a known cause of runaway zombie worker processes. :func:`check_worker_cap` is a config-driven guard a driver calls
   before spawning another worker; it raises :class:`WorkerCapExceeded` past the cap.

2. **Thread pinning.** A llama-server (or any BLAS-heavy worker) left to grab all 16 logical
   cores oversubscribes the 8 physical cores and thrashes L3. The recipe is one worker, threads
   pinned to ``cores-1`` (``--threads 7`` on the 8-core box) with OMP/MKL env pinned to match.
   :func:`apply_thread_pin` sets the env; :func:`llama_threads` returns the ``--threads`` value
   the orchestrator passes to the server launch.

GPU-FREE: pure stdlib (os / logging). No model, no server, no GPU is touched here.
"""
from __future__ import annotations

import logging
import os

_LOG = logging.getLogger("hopperline.throughput.worker_guard")

#: env vars that control per-process BLAS / OpenMP thread counts. Pinning all of them avoids
#: a runtime quietly spawning cores-many threads behind our back.
_THREAD_ENV_VARS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
)


class WorkerCapExceeded(RuntimeError):
    """Raised when launching another worker would exceed the configured process cap."""

    def __init__(self, current: int, cap: int) -> None:
        self.current = current
        self.cap = cap
        super().__init__(
            f"worker cap: {current} worker process(es) already alive, cap is {cap}; "
            f"REFUSING to launch another (single-launch discipline)."
        )


def check_worker_cap(current_workers: int, cap: int = 4) -> None:
    """Refuse to add another worker once ``current_workers`` has reached ``cap``.

    Args:
        current_workers: number of worker processes currently alive (the caller counts these,
            e.g. via a CIM/Get-Process preflight, and passes the
            count in — this guard does NOT itself enumerate processes, so it stays GPU-free
            and OS-agnostic / unit-testable).
        cap: the maximum concurrent workers (default 4; ``PipelineConfig.max_worker_procs``).

    Raises:
        WorkerCapExceeded: when ``current_workers >= cap``.
    """
    if int(current_workers) >= int(cap):
        _LOG.critical(
            "worker cap reached: %d alive >= cap %d. REFUSING another launch.",
            current_workers, cap,
        )
        raise WorkerCapExceeded(int(current_workers), int(cap))


def _auto_threads() -> int:
    """cores-1 (the ``--threads 7`` recipe on the 8-core box); floor 1."""
    n = os.cpu_count() or 2
    return max(1, n - 1)


def llama_threads(cpu_threads: int = 0) -> int:
    """Resolve the llama ``--threads`` value to pin a worker to.

    Args:
        cpu_threads: explicit thread count; ``<=0`` (or None) -> auto = ``os.cpu_count()-1``.

    Returns:
        A positive thread count (cores-1 by default).
    """
    if not cpu_threads or int(cpu_threads) <= 0:
        return _auto_threads()
    return int(cpu_threads)


def thread_env(cpu_threads: int = 0) -> dict[str, str]:
    """Return the env-var mapping that pins per-process BLAS/OpenMP threads.

    Args:
        cpu_threads: explicit thread count; ``<=0`` -> auto (cores-1).

    Returns:
        ``{VAR: "<n>"}`` for each thread-controlling env var. Caller merges into the child env.
    """
    n = str(llama_threads(cpu_threads))
    return {var: n for var in _THREAD_ENV_VARS}


def apply_thread_pin(cpu_threads: int = 0, env: "dict[str, str] | None" = None) -> dict[str, str]:
    """Pin thread env vars IN PLACE on ``env`` (defaults to ``os.environ``) and return it.

    Idempotent and additive: existing values are OVERWRITTEN to the pinned count (the whole
    point is to stop a runtime grabbing all cores). Returns the mutated mapping so a caller can
    pass it to ``subprocess.Popen(env=...)`` or inspect it in a test.

    Args:
        cpu_threads: explicit thread count; ``<=0`` -> auto (cores-1).
        env: mapping to mutate (default ``os.environ``).

    Returns:
        The mutated env mapping.
    """
    target = env if env is not None else os.environ
    for var, val in thread_env(cpu_threads).items():
        target[var] = val
    _LOG.info("thread pin applied: %s", thread_env(cpu_threads))
    return target  # type: ignore[return-value]


# --------------------------------------------------------------------------- #
# CPU-only self-test (no GPU). Run: python -m hopperline.throughput.worker_guard
# --------------------------------------------------------------------------- #
def _selftest() -> None:
    # cap: at/over the cap refuses; under it passes.
    check_worker_cap(0, 4)
    check_worker_cap(3, 4)
    for bad in (4, 5, 99):
        try:
            check_worker_cap(bad, 4)
        except WorkerCapExceeded as exc:
            assert exc.cap == 4 and exc.current == bad
        else:
            raise AssertionError(f"expected WorkerCapExceeded at {bad}")
    # threads: auto = cores-1 >= 1; explicit honoured.
    assert llama_threads(0) == max(1, (os.cpu_count() or 2) - 1)
    assert llama_threads(7) == 7
    assert llama_threads(-3) == max(1, (os.cpu_count() or 2) - 1)
    # thread_env covers all the BLAS vars with the same value.
    te = thread_env(5)
    assert set(te) == set(_THREAD_ENV_VARS)
    assert all(v == "5" for v in te.values()), te
    # apply_thread_pin mutates a provided dict (never the real os.environ in the test).
    sandbox: dict[str, str] = {"OMP_NUM_THREADS": "16", "UNRELATED": "x"}
    out = apply_thread_pin(6, env=sandbox)
    assert out is sandbox
    assert sandbox["OMP_NUM_THREADS"] == "6"          # overwritten
    assert sandbox["MKL_NUM_THREADS"] == "6"          # added
    assert sandbox["UNRELATED"] == "x"                # untouched
    print("[worker_guard selftest] OK")


if __name__ == "__main__":
    _selftest()
