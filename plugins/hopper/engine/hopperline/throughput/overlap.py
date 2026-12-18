"""P3.1 — producer-consumer CPU/GPU overlap buffer (the documented #1 throughput lever).

The Hopper line processes each page strictly sequentially: raster -> assess (CPU) -> extract
(GPU) -> assemble (CPU). While the CPU stages of page N+1 run, the GPU sits IDLE; while the GPU
extracts page N, the CPUs sit idle. That serial dependency is why ``--parallel>4`` plateaus —
the bottleneck is CPU-starvation of the GPU, not GPU saturation.

This module overlaps them: a CPU **producer** thread runs raster/assess for page N+1 (and an
optional CPU **finisher**, e.g. assemble, for already-extracted pages) WHILE the GPU
**consumer** extracts page N. A bounded queue (``buffer_pages``) caps how far the producer may
run ahead, so memory stays bounded. The GPU consumer stays on the MAIN thread — exactly one
resident model, no second GPU caller is ever created (the single-resident-model invariant is
preserved; this overlaps CPU with GPU, never GPU with GPU).

Ordering guarantee: results are returned in the SAME order as the input items, regardless of
producer/consumer timing — proven by the CPU-only simulation test (no GPU needed).

GPU-FREE: this module never imports torch/llama. It is a pure scheduling primitive; the caller
supplies the ``produce`` (CPU) and ``consume`` (GPU) callables. A bare-import + the simulation
self-test run on CPU only.
"""
from __future__ import annotations

import logging
import queue
import threading
from dataclasses import dataclass
from typing import Callable, Iterable, Optional, TypeVar

_LOG = logging.getLogger("hopperline.throughput.overlap")

TItem = TypeVar("TItem")      # input unit (e.g. a page assessment seed)
TPrepared = TypeVar("TPrepared")   # producer output (e.g. rastered+assessed page)
TResult = TypeVar("TResult")  # consumer output (e.g. extracted blocks)


@dataclass
class _Slot:
    """One pipeline slot: keeps the input index so results stay ordered."""
    idx: int
    item: object = None
    prepared: object = None
    error: "BaseException | None" = None


# Sentinel pushed onto the prepared-queue to tell the consumer the producer is done.
_DONE = object()


def run_overlapped(
    items: Iterable[TItem],
    produce: Callable[[TItem], TPrepared],
    consume: Callable[[TPrepared], TResult],
    *,
    buffer_pages: int = 2,
    on_error: str = "collect",
) -> list[TResult]:
    """Run ``produce`` (CPU) ahead of ``consume`` (GPU), overlapping the two, ordered output.

    A single background producer thread runs ``produce(item)`` for upcoming items and feeds a
    bounded queue (size ``buffer_pages``); the caller's thread drains the queue and runs
    ``consume(prepared)`` for each — so the CPU prep of item N+1 overlaps the GPU consume of
    item N. ``consume`` is ALWAYS called on the caller's (main) thread, so the GPU is driven by
    exactly one thread (single-resident-model invariant preserved).

    Args:
        items: the input sequence (materialized to a list internally for ordering/len).
        produce: CPU stage — ``item -> prepared``. Runs on the producer thread.
        consume: GPU stage — ``prepared -> result``. Runs on the caller's thread, in order.
        buffer_pages: max prepared items held ahead of the consumer (>=1; bounds memory).
            ``buffer_pages=1`` still overlaps exactly one page ahead.
        on_error: ``"collect"`` (default) appends the exception object in the result slot and
            continues (the line's "never raise on one bad page" contract); ``"raise"``
            re-raises the first error (useful in tests).

    Returns:
        ``[consume(produce(item)) for item in items]`` in input order. With ``on_error="collect"``
        a slot whose produce/consume raised holds the exception instance instead of a result.
    """
    seq = list(items)
    n = len(seq)
    if n == 0:
        return []
    bufsize = max(1, int(buffer_pages))

    prepared_q: "queue.Queue[_Slot | object]" = queue.Queue(maxsize=bufsize)
    producer_exc: list[BaseException] = []

    def _producer() -> None:
        try:
            for idx, item in enumerate(seq):
                slot = _Slot(idx=idx, item=item)
                try:
                    slot.prepared = produce(item)
                except BaseException as exc:  # noqa: BLE001 — carried to the consumer slot
                    slot.error = exc
                prepared_q.put(slot)  # blocks when the buffer is full (back-pressure)
        finally:
            prepared_q.put(_DONE)

    t = threading.Thread(target=_producer, name="hopper-overlap-producer", daemon=True)
    t.start()

    results: list[Optional[TResult]] = [None] * n
    seen = 0
    while True:
        slot = prepared_q.get()
        if slot is _DONE:
            break
        assert isinstance(slot, _Slot)
        seen += 1
        if slot.error is not None:
            if on_error == "raise":
                raise slot.error
            results[slot.idx] = slot.error  # type: ignore[assignment]
            _LOG.warning("overlap: produce() failed on item %d: %s", slot.idx, slot.error)
            continue
        try:
            results[slot.idx] = consume(slot.prepared)  # GPU stage, main thread, in order
        except BaseException as exc:  # noqa: BLE001
            if on_error == "raise":
                raise
            results[slot.idx] = exc  # type: ignore[assignment]
            _LOG.warning("overlap: consume() failed on item %d: %s", slot.idx, exc)

    t.join(timeout=5)
    if producer_exc and on_error == "raise":
        raise producer_exc[0]
    if seen != n:
        _LOG.warning("overlap: consumed %d of %d items (producer ended early?).", seen, n)
    return results  # type: ignore[return-value]


# --------------------------------------------------------------------------- #
# CPU-only self-test (no GPU). Run: python -m hopperline.throughput.overlap     #
# Simulates stage TIMINGS with sleeps to prove (a) ordering and (b) that the     #
# producer genuinely overlaps the consumer (wall < fully-serial lower bound).    #
# --------------------------------------------------------------------------- #
def _selftest() -> None:
    import time

    # --- correctness: ordered output, identity transforms ---
    out = run_overlapped(range(10), produce=lambda x: x * 2, consume=lambda y: y + 1,
                         buffer_pages=2)
    assert out == [x * 2 + 1 for x in range(10)], out

    # --- error policy: a produce() error is collected, not fatal; others still run ---
    def _bad_produce(x):
        if x == 3:
            raise ValueError("boom")
        return x
    res = run_overlapped(range(6), produce=_bad_produce, consume=lambda y: y,
                         buffer_pages=2, on_error="collect")
    assert isinstance(res[3], ValueError), res
    assert [res[i] for i in (0, 1, 2, 4, 5)] == [0, 1, 2, 4, 5], res

    # --- timing: prove overlap. produce=consume=0.05s each, 6 items.
    #     Fully serial lower bound = 6*(0.05+0.05)=0.60s. Overlapped, the producer runs
    #     the next CPU stage while the consumer runs the GPU stage, so wall is closer to
    #     0.05 (first prep) + 6*0.05 (consumes) = ~0.35s. Assert a clear margin under serial.
    P = C = 0.05
    N = 6
    def _p(x):
        time.sleep(P)
        return x
    def _c(y):
        time.sleep(C)
        return y
    t0 = time.perf_counter()
    out2 = run_overlapped(range(N), produce=_p, consume=_c, buffer_pages=2)
    wall = time.perf_counter() - t0
    serial = N * (P + C)
    assert out2 == list(range(N)), out2
    # Overlap must beat serial by a real margin (allow generous slack for scheduler jitter).
    assert wall < serial - (N - 1) * min(P, C) * 0.5, (
        f"overlap wall {wall:.3f}s not meaningfully under serial {serial:.3f}s "
        f"(no overlap?)"
    )
    print(f"[overlap selftest] OK — wall={wall:.3f}s vs serial-bound {serial:.3f}s "
          f"(ordering + error-policy + overlap all verified)")


if __name__ == "__main__":
    _selftest()
