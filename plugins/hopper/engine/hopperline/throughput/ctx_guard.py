"""P3.4 — N=4 batching ctx-size guard.

Standardizing ``--parallel 4`` is a real throughput win on the 5090, but it has a
documented SILENT-EMPTY failure mode: with ``--parallel N`` each llama-server decode slot
gets ``ctx / N`` tokens, so ``--ctx 4096 --parallel 4`` leaves only 1024 tokens/slot — long
prompts (image + instruction + a big table completion) overflow and the server returns
**nothing, with no error** (a known llama-server batching failure mode; the
old "N=4 HTTP-400" note in ``engine/server.py``).

This module is the preflight that refuses to launch N=4 (or any N>1) unless

    ctx_size >= N * (max_prompt + max_completion)

i.e. ``ctx >= 16384`` for ``N=4`` at the documented 4096-token/slot floor. It logs CRITICAL
and raises :class:`CtxGuardViolation` (the caller turns that into a refuse-to-launch) instead
of letting the run produce a silent wall of empty pages.

GPU-FREE: this is pure arithmetic + logging. The actual server launch happens elsewhere; this
only decides whether that launch is SAFE.
"""
from __future__ import annotations

import logging

_LOG = logging.getLogger("hopperline.throughput.ctx_guard")

#: documented per-slot token floor (max_prompt + max_completion). 16384/4 = 4096.
DEFAULT_SLOT_TOKENS = 4096


class CtxGuardViolation(RuntimeError):
    """Raised when a requested ``--parallel N`` would under-budget per-slot ctx.

    Carrying the numbers lets the caller log/handle precisely and lets tests assert on them.
    """

    def __init__(self, n: int, ctx: int, required: int, slot_tokens: int) -> None:
        self.n = n
        self.ctx = ctx
        self.required = required
        self.slot_tokens = slot_tokens
        super().__init__(
            f"ctx guard: --parallel {n} needs ctx >= {required} "
            f"({n} slots * {slot_tokens} tok/slot) but ctx={ctx}; "
            f"per-slot would be {ctx // max(1, n)} tok -> SILENT-EMPTY risk. REFUSING launch. "
            f"Raise --ctx to >= {required} (or lower --parallel)."
        )


def required_ctx(n: int, slot_tokens: int = DEFAULT_SLOT_TOKENS) -> int:
    """Minimum server ctx (``-c``) needed for ``n`` decode slots at ``slot_tokens`` each.

    Args:
        n: number of ``--parallel`` decode slots (>=1).
        slot_tokens: per-slot token budget (max_prompt + max_completion). Defaults to the
            documented 4096 floor (so N=4 -> 16384).

    Returns:
        ``max(1, n) * slot_tokens``.
    """
    return max(1, int(n)) * max(1, int(slot_tokens))


def assert_ctx_for_parallel(
    n: int,
    ctx: int,
    slot_tokens: int = DEFAULT_SLOT_TOKENS,
    *,
    log: "logging.Logger | None" = None,
) -> int:
    """Assert that ``ctx`` is large enough for ``n`` decode slots, or refuse.

    A bare ``n <= 1`` is always fine (single-slot has the whole ctx) and returns the
    required ctx for observability without raising.

    Args:
        n: requested ``--parallel`` decode slots.
        ctx: the server context size (``-c``) that will be launched. ``0`` means "server
            default", which for the OCR roster (e.g. dots.ocr ``-c 16384``) already meets
            the N=4 floor — but because the guard cannot see the roster default here, a
            ``ctx==0`` with ``n>1`` is treated as UNVERIFIABLE and refused (the caller must
            pass an explicit ctx >= required when batching; this is exactly the safe-by-
            default posture the silent-empty bug demands).
        slot_tokens: per-slot token budget (default 4096).
        log: optional logger (defaults to this module's logger).

    Returns:
        The required ctx (``n * slot_tokens``) when the check passes.

    Raises:
        CtxGuardViolation: when ``n > 1`` and ``ctx < required`` (incl. the ``ctx==0``
            unverifiable case). The caller should treat this as REFUSE-TO-LAUNCH.
    """
    lg = log or _LOG
    req = required_ctx(n, slot_tokens)
    if int(n) <= 1:
        return req
    if int(ctx) < req:
        lg.critical(
            "ctx guard FAILED: --parallel %d requires ctx >= %d (%d slots * %d tok/slot) "
            "but ctx=%s. Per-slot would be %d tokens -> known SILENT-EMPTY-OUTPUT failure. "
            "REFUSING launch.",
            n, req, n, slot_tokens, ctx if ctx else "0(server-default; unverifiable)",
            (int(ctx) // max(1, int(n))),
        )
        raise CtxGuardViolation(int(n), int(ctx), req, int(slot_tokens))
    lg.info("ctx guard OK: --parallel %d with ctx=%d (>= required %d).", n, ctx, req)
    return req


# --------------------------------------------------------------------------- #
# CPU-only self-test (no GPU). Run: python -m hopperline.throughput.ctx_guard  #
# --------------------------------------------------------------------------- #
def _selftest() -> None:
    # required_ctx arithmetic
    assert required_ctx(4) == 16384, required_ctx(4)
    assert required_ctx(2) == 8192, required_ctx(2)
    assert required_ctx(4, 8192) == 32768
    # N<=1 never raises
    assert assert_ctx_for_parallel(1, 0) == 4096
    # N=4 with enough ctx passes
    assert assert_ctx_for_parallel(4, 16384) == 16384
    assert assert_ctx_for_parallel(4, 65536) == 16384
    # N=4 with too-small ctx refuses
    for bad in (0, 4096, 8192, 16383):
        try:
            assert_ctx_for_parallel(4, bad)
        except CtxGuardViolation as exc:
            assert exc.n == 4 and exc.required == 16384, (exc.n, exc.required)
        else:
            raise AssertionError(f"expected CtxGuardViolation for ctx={bad}")
    print("[ctx_guard selftest] OK")


if __name__ == "__main__":
    _selftest()
