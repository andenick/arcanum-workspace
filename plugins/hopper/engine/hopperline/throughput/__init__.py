"""Hopper Line — PHASE 3 THROUGHPUT package (all features DEFAULT-OFF).

This package holds the Phase-3 throughput levers, each gated by a
:class:`hopperline.config.PipelineConfig` flag (default OFF -> current behaviour is
byte-identical). NONE of this code runs the GPU; the GPU smoke-tests the user must run
(single-launch discipline) are documented in the throughput module docs.

Modules
-------
- ``overlap``      — P3.1 producer-consumer CPU/GPU overlap buffer (``pipeline_overlap``).
- ``layout_daemon``— P3.2 persistent layout worker (``layout_daemon``).
- ``worker_guard`` — P3.3 <=4 worker-process cap + thread-pinning (``max_worker_procs`` /
                     ``thread_pin`` / ``cpu_threads``).
- ``ctx_guard``    — P3.4 N=4 batching ctx-size assertion (``parallel_n``).

Every module is importable WITHOUT torch/paddle/llama (pure stdlib at import time); the
heavy bits are lazy. This keeps the package CPU-unit-testable.
"""
from __future__ import annotations

from .ctx_guard import (
    assert_ctx_for_parallel,
    required_ctx,
    CtxGuardViolation,
)
from .worker_guard import (
    WorkerCapExceeded,
    check_worker_cap,
    thread_env,
    llama_threads,
    apply_thread_pin,
)

__all__ = [
    "assert_ctx_for_parallel",
    "required_ctx",
    "CtxGuardViolation",
    "WorkerCapExceeded",
    "check_worker_cap",
    "thread_env",
    "llama_threads",
    "apply_thread_pin",
]
