"""olmOCR retry-jitter + WorkQueue port — GPU-agnostic (B-T2 borrow).

Lifts the *correctness* machinery from olmOCR (Apache-2.0) — the parts that are
concurrency-independent and therefore portable to our single-resident-model
pipeline verbatim:

1. :class:`WorkQueue` + :class:`LocalBackend` — a resumable work queue backed by
   the filesystem. Each work item is keyed ``{doc}:{page}:{stage}``. A *lock file*
   marks an item as in-progress; a *done marker* marks it complete. Resume is just
   re-enumerating the configured items and skipping any with a done marker (and
   reclaiming stale locks). No database, no network.

2. :func:`retry_loop` — the temperature-escalation retry ladder. On each attempt
   it picks the temperature from ``TEMPERATURE_BY_ATTEMPT`` and calls an INJECTED
   ``call_fn(temperature=...) -> dict``, so this module never touches a GPU and is
   trivially testable with a mock. It retries while the configurable predicate says
   the result is bad (default: ``finish_reason != 'stop'`` OR token-overflow OR
   schema-fail OR n-gram repetition), up to ``max_page_retries=8``.

3. :func:`detect_repetition` — standalone repetition detector (n-gram repeat ratio
   + length anomaly), the QA signal olmOCR uses to catch a model that has fallen
   into a degenerate repeat loop without emitting EOS.

None of this launches or assumes any model. ``call_fn`` is the only coupling point.
"""
from __future__ import annotations

import json
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

# ---------------------------------------------------------------------------
# olmOCR retry constants (lifted verbatim).
# ---------------------------------------------------------------------------
#: Sampling temperature by attempt number (index 0 = first attempt). olmOCR's
#: ladder: cool/deterministic first, escalating toward diverse sampling to break
#: out of a stuck decode. Length == max attempts.
TEMPERATURE_BY_ATTEMPT: tuple[float, ...] = (0.1, 0.1, 0.2, 0.3, 0.5, 0.8, 0.9, 1.0)
#: Default maximum page retries.
MAX_PAGE_RETRIES = 8

#: n-gram size for the repetition scan.
NGRAM_N = 13
#: repeat-ratio above which text is flagged as degenerate-repetitive.
REPEAT_RATIO_THRESHOLD = 0.30
#: a single n-gram repeated more than this many times is itself a flag.
MAX_SINGLE_NGRAM_REPEATS = 12
#: length-anomaly: output longer than this multiple of the expected length is
#: treated as a runaway (used only when an expected length is supplied).
LENGTH_ANOMALY_FACTOR = 3.0


# ===========================================================================
# (3) Repetition / runaway detector.
# ===========================================================================
def detect_repetition(
    text: str,
    n: int = NGRAM_N,
    repeat_ratio_threshold: float = REPEAT_RATIO_THRESHOLD,
    max_single_repeats: int = MAX_SINGLE_NGRAM_REPEATS,
    expected_length: Optional[int] = None,
    length_anomaly_factor: float = LENGTH_ANOMALY_FACTOR,
) -> dict:
    """Detect degenerate repetition / runaway length in model output.

    Two signals, mirroring olmOCR's repetition QA:

    * **n-gram repeat ratio** — fraction of token n-grams that are duplicates.
      ``ratio = 1 - unique_ngrams/total_ngrams``. A model stuck in a loop drives
      this toward 1.0. Also flags any single n-gram repeated > ``max_single_repeats``.
    * **length anomaly** — if ``expected_length`` is given and the output exceeds
      ``length_anomaly_factor`` times it, flag as runaway.

    Args:
        text: the model output to inspect.
        n: n-gram size (token granularity).
        repeat_ratio_threshold: ratio above which the text is flagged.
        max_single_repeats: max allowed repeats of any single n-gram.
        expected_length: optional reference token count for the length check.
        length_anomaly_factor: runaway multiple.

    Returns:
        ``{"is_repetitive": bool, "repeat_ratio": float, "max_ngram_repeats": int,
           "length_anomaly": bool, "n_tokens": int}``.
    """
    tokens = text.split()
    n_tokens = len(tokens)
    result = {
        "is_repetitive": False,
        "repeat_ratio": 0.0,
        "max_ngram_repeats": 0,
        "length_anomaly": False,
        "n_tokens": n_tokens,
    }

    if n_tokens >= n:
        ngrams = [tuple(tokens[i:i + n]) for i in range(n_tokens - n + 1)]
        total = len(ngrams)
        counts = Counter(ngrams)
        unique = len(counts)
        repeat_ratio = 1.0 - (unique / total) if total else 0.0
        max_repeats = max(counts.values()) if counts else 0
        result["repeat_ratio"] = repeat_ratio
        result["max_ngram_repeats"] = max_repeats
        if repeat_ratio >= repeat_ratio_threshold or max_repeats > max_single_repeats:
            result["is_repetitive"] = True
    else:
        # Short outputs: fall back to a char-level loop check (e.g. "....." runs).
        if n_tokens >= 4:
            counts = Counter(tokens)
            max_repeats = max(counts.values())
            result["max_ngram_repeats"] = max_repeats
            if max_repeats > max_single_repeats:
                result["is_repetitive"] = True

    if expected_length is not None and expected_length > 0:
        if n_tokens > length_anomaly_factor * expected_length:
            result["length_anomaly"] = True

    return result


# ===========================================================================
# (2) Retry ladder.
# ===========================================================================
def default_retry_predicate(result: dict) -> bool:
    """Return True if ``result`` warrants a retry (olmOCR trigger set).

    Retry when ANY of:
      * ``finish_reason`` is present and != ``"stop"`` (truncation / length /
        content-filter / null),
      * ``token_overflow`` is truthy (the prompt+completion exceeded the window),
      * ``schema_ok`` is present and falsy (structured-output parse failed),
      * ``text`` trips :func:`detect_repetition`.

    The result dict is whatever ``call_fn`` returns; missing keys are treated as
    "not a problem" so a minimal mock only needs to set what it wants to test.
    """
    finish = result.get("finish_reason")
    if finish is not None and finish != "stop":
        return True
    if result.get("token_overflow"):
        return True
    if "schema_ok" in result and not result["schema_ok"]:
        return True
    text = result.get("text")
    if isinstance(text, str) and text:
        rep = detect_repetition(text, expected_length=result.get("expected_length"))
        if rep["is_repetitive"] or rep["length_anomaly"]:
            return True
    return False


@dataclass
class RetryOutcome:
    """Result of a :func:`retry_loop`."""

    ok: bool
    attempts: int
    result: Optional[dict]
    temperatures: list[float] = field(default_factory=list)
    error: Optional[str] = None


def retry_loop(
    call_fn: Callable[..., dict],
    max_page_retries: int = MAX_PAGE_RETRIES,
    temperatures: Iterable[float] = TEMPERATURE_BY_ATTEMPT,
    retry_predicate: Callable[[dict], bool] = default_retry_predicate,
    on_attempt: Optional[Callable[[int, float, Optional[dict], Optional[Exception]], None]] = None,
) -> RetryOutcome:
    """Run ``call_fn`` with escalating temperature until it succeeds or runs out.

    Args:
        call_fn: injected callable invoked as ``call_fn(temperature=t,
            attempt=i)`` returning a result dict. May raise; an exception counts
            as a failed attempt and triggers the next try (transient API errors).
        max_page_retries: maximum number of attempts.
        temperatures: per-attempt temperature schedule; if shorter than
            ``max_page_retries`` the last value is held.
        retry_predicate: ``result -> bool`` deciding whether to retry on a
            *returned* (non-exception) result.
        on_attempt: optional hook ``(attempt, temperature, result, exc)`` for
            logging/telemetry.

    Returns:
        A :class:`RetryOutcome`. ``ok`` is True when an attempt returned a result
        the predicate accepted.
    """
    temps = list(temperatures)
    used: list[float] = []
    last_result: Optional[dict] = None
    last_error: Optional[str] = None

    for attempt in range(max_page_retries):
        t = temps[attempt] if attempt < len(temps) else temps[-1]
        used.append(t)
        try:
            result = call_fn(temperature=t, attempt=attempt)
        except Exception as exc:  # transient failure -> next attempt
            last_error = f"{type(exc).__name__}: {exc}"
            if on_attempt:
                on_attempt(attempt, t, None, exc)
            continue

        last_result = result
        if on_attempt:
            on_attempt(attempt, t, result, None)

        if not retry_predicate(result):
            return RetryOutcome(
                ok=True, attempts=attempt + 1, result=result, temperatures=used
            )

    return RetryOutcome(
        ok=False,
        attempts=len(used),
        result=last_result,
        temperatures=used,
        error=last_error or "exhausted retries (predicate never accepted)",
    )


# ===========================================================================
# (1) WorkQueue + LocalBackend.
# ===========================================================================
def make_key(doc: str, page: int | str, stage: str) -> str:
    """Canonical work-item key ``{doc}:{page}:{stage}``."""
    return f"{doc}:{page}:{stage}"


def _safe_name(key: str) -> str:
    """Filesystem-safe encoding of a key (``:`` and path seps -> ``_``)."""
    return key.replace(":", "__").replace("/", "_").replace("\\", "_")


class LocalBackend:
    """Filesystem state for a :class:`WorkQueue` (lock files + done markers).

    Layout under ``root``::

        root/
          locks/<key>.lock     # present while an item is being worked
          done/<key>.done      # present once an item is complete (holds result JSON)

    Resume is stateless: enumerate the queue's configured items, skip any with a
    ``.done`` marker, and reclaim ``.lock`` files older than ``lock_timeout``.
    """

    def __init__(self, root: str | Path, lock_timeout: float = 3600.0) -> None:
        self.root = Path(root)
        self.locks_dir = self.root / "locks"
        self.done_dir = self.root / "done"
        self.lock_timeout = float(lock_timeout)
        self.locks_dir.mkdir(parents=True, exist_ok=True)
        self.done_dir.mkdir(parents=True, exist_ok=True)

    # --- done markers ---
    def _done_path(self, key: str) -> Path:
        return self.done_dir / f"{_safe_name(key)}.done"

    def is_done(self, key: str) -> bool:
        return self._done_path(key).exists()

    def mark_done(self, key: str, result: Any = None) -> None:
        """Write the done marker (atomically) and clear any lock."""
        path = self._done_path(key)
        tmp = path.with_suffix(".done.tmp")
        payload = {"key": key, "ts": time.time(), "result": result}
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
        self.release_lock(key)

    def read_done(self, key: str) -> Optional[dict]:
        path = self._done_path(key)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None

    # --- locks ---
    def _lock_path(self, key: str) -> Path:
        return self.locks_dir / f"{_safe_name(key)}.lock"

    def acquire_lock(self, key: str) -> bool:
        """Try to acquire the lock for ``key``. Reclaims stale locks.

        Returns True if the lock was acquired, False if another worker holds a
        fresh lock. Uses ``O_CREAT|O_EXCL`` for atomicity.
        """
        path = self._lock_path(key)
        if path.exists():
            age = time.time() - path.stat().st_mtime
            if age < self.lock_timeout:
                return False
            # stale -> reclaim
            try:
                path.unlink()
            except OSError:
                return False
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"key": key, "ts": time.time(), "pid": os.getpid()}))
        return True

    def release_lock(self, key: str) -> None:
        path = self._lock_path(key)
        try:
            path.unlink()
        except OSError:
            pass


class WorkQueue:
    """Resumable work queue over a :class:`LocalBackend`.

    Construct with the full set of work-item keys (or doc/page/stage tuples).
    :meth:`pending` returns the not-yet-done items; :meth:`claim` acquires a lock;
    :meth:`complete` writes the done marker. Re-running with the same keys after a
    crash resumes exactly where it left off.
    """

    def __init__(self, backend: LocalBackend, keys: Optional[Iterable[str]] = None) -> None:
        self.backend = backend
        self._keys: list[str] = list(keys) if keys is not None else []

    @classmethod
    def from_tuples(
        cls, backend: LocalBackend, items: Iterable[tuple[str, Any, str]]
    ) -> "WorkQueue":
        """Build from ``(doc, page, stage)`` tuples."""
        keys = [make_key(doc, page, stage) for doc, page, stage in items]
        return cls(backend, keys)

    def add(self, key: str) -> None:
        if key not in self._keys:
            self._keys.append(key)

    def all_keys(self) -> list[str]:
        return list(self._keys)

    def pending(self) -> list[str]:
        """Keys with no done marker (resume = re-enumerate + skip done)."""
        return [k for k in self._keys if not self.backend.is_done(k)]

    def done_keys(self) -> list[str]:
        return [k for k in self._keys if self.backend.is_done(k)]

    def claim(self, key: str) -> bool:
        """Acquire the lock for an item (skip if already done)."""
        if self.backend.is_done(key):
            return False
        return self.backend.acquire_lock(key)

    def complete(self, key: str, result: Any = None) -> None:
        """Mark an item done (and release its lock)."""
        self.backend.mark_done(key, result)

    def abandon(self, key: str) -> None:
        """Release a claimed-but-unfinished item so another pass can retry it."""
        self.backend.release_lock(key)

    def progress(self) -> dict:
        total = len(self._keys)
        done = len(self.done_keys())
        return {"total": total, "done": done, "pending": total - done}


if __name__ == "__main__":
    import tempfile

    print("retry_loop demo (mock call_fn fails twice then succeeds):")
    calls = {"n": 0}

    def mock(temperature: float, attempt: int) -> dict:
        calls["n"] += 1
        if attempt < 2:
            return {"finish_reason": "length", "text": "truncated"}
        return {"finish_reason": "stop", "text": "clean output here"}

    out = retry_loop(mock)
    print(f"  ok={out.ok} attempts={out.attempts} temps={out.temperatures}")

    print("\nWorkQueue resume demo:")
    with tempfile.TemporaryDirectory() as d:
        be = LocalBackend(d)
        wq = WorkQueue.from_tuples(be, [("docA", 1, "ocr"), ("docA", 2, "ocr")])
        print("  pending:", wq.pending())
        wq.complete(make_key("docA", 1, "ocr"), {"text": "page1"})
        print("  after completing page1, pending:", wq.pending())
        wq2 = WorkQueue.from_tuples(be, [("docA", 1, "ocr"), ("docA", 2, "ocr")])
        print("  fresh queue (resume) pending:", wq2.pending())
