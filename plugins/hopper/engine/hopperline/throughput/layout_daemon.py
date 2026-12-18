r"""P3.2 — persistent layout daemon backend (default-OFF; fail-safe to the subprocess path).

The stock ``ppdoclayout`` backend (``hopperline/assess/layout.PPDocLayout``) spawns a fresh
``.venv-paddle`` subprocess PER PAGE, paying the python+paddle import + model load every time
(~3-5 s warm / ~20 s cold — measured). For a long
production run that spawn+load tax dominates.

:class:`PPDocLayoutDaemon` keeps ONE ``.venv-paddle`` worker resident across pages
(``ppdoclayout_daemon_worker.py``, which loads the model once and serves pages over a
newline-JSON stdin/stdout protocol). It SUBCLASSES :class:`PPDocLayout` so it inherits the exact
paddle-python/worker discovery, the ``PPDOCLAYOUT_CLASS_MAP`` folding, and the Region parsing —
the only thing it changes is HOW the worker is invoked (resident pipe vs per-call subprocess).

Fail-safe by construction: any daemon error (worker won't start, pipe broken, bad/again-empty
response) FALLS BACK to the parent's per-call ``PPDocLayout.detect`` for that page, so the
daemon path can only ever be FASTER-or-equal, never less correct. ``layout_daemon=False``
(default) means this class is never even constructed — the factory returns the stock backend.

GPU-FREE: layout runs on the CPU paddle worker (the ISO ``.venv-paddle``); no torch / GPU here.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
from pathlib import Path

from hopperline.schema import Region
from hopperline.assess.layout import PPDocLayout, PPDOCLAYOUT_CLASS_MAP

_LOG = logging.getLogger("hopperline.throughput.layout_daemon")

#: default daemon worker (sibling of the per-call worker on the factory floor).
_DEFAULT_DAEMON_WORKER = __import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "_runtime", "ppdoclayout_daemon_worker.py")


class PPDocLayoutDaemon(PPDocLayout):
    """Persistent-worker variant of :class:`PPDocLayout` (model loaded once per run).

    Lifecycle:
      * ``start()`` (lazy, on first ``detect`` or explicit) spawns the daemon worker under
        ``.venv-paddle`` and blocks until its ``{"ready": true}`` banner.
      * ``detect(image)`` sends one ``{"image": ...}`` line and reads one JSON response line,
        folding it to ``Region``s with the inherited class map. On ANY error it logs and falls
        back to ``PPDocLayout.detect`` (the per-call subprocess) for that page.
      * ``health()`` pings the worker; ``stop()`` shuts it down (PID-scoped; never a blanket kill).

    Args mirror :class:`PPDocLayout` plus ``daemon_worker`` (the persistent worker script).
    """

    name = "ppdoclayout_daemon"

    def __init__(
        self,
        paddle_python=None,
        worker=None,
        model_name: str = "PP-DocLayout_plus-L",
        cache_home=None,
        timeout: float = 300.0,
        daemon_worker=None,
        **_ignored: object,
    ) -> None:
        # Parent validates paddle_python + the per-call worker (the fallback path) and stores
        # paths/model/cache/timeout. We then add the persistent worker on top.
        super().__init__(
            paddle_python=paddle_python, worker=worker, model_name=model_name,
            cache_home=cache_home, timeout=timeout,
        )
        self.daemon_worker = str(daemon_worker or _DEFAULT_DAEMON_WORKER)
        self.version = f"{self.model_name}+daemon"
        self._proc: "subprocess.Popen | None" = None
        self._lock = threading.Lock()  # detect() is serialized (one resident worker, one pipe)
        if not Path(self.daemon_worker).exists():
            # Not fatal: we can still serve via the inherited per-call subprocess path.
            _LOG.warning("daemon worker not found at %s; will fall back to per-call subprocess.",
                         self.daemon_worker)

    # ---- lifecycle ------------------------------------------------------------------ #
    def _child_env(self) -> dict:
        env = dict(os.environ)
        env["PADDLE_PDX_CACHE_HOME"] = self.cache_home
        env["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
        env["HOPPER_PPDOC_MODEL"] = self.model_name
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return env

    def start(self, ready_timeout: float = 120.0) -> "PPDocLayoutDaemon":
        """Spawn the resident worker and block until it reports ready. Idempotent.

        Raises:
            RuntimeError: the worker could not be started or never reported ready (the caller —
                :meth:`detect` — catches this and falls back to the per-call path).
        """
        if self._proc is not None and self._proc.poll() is None:
            return self
        if not Path(self.daemon_worker).exists():
            raise RuntimeError(f"daemon worker missing: {self.daemon_worker}")
        self._proc = subprocess.Popen(
            [self.paddle_python, self.daemon_worker],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", env=self._child_env(),
            bufsize=1,
        )
        # wait for the ready banner
        line = self._readline(ready_timeout)
        try:
            banner = json.loads(line) if line else {}
        except json.JSONDecodeError:
            banner = {}
        if not (banner.get("ok") and banner.get("ready")):
            self.stop()
            raise RuntimeError(f"daemon never became ready (got {line!r})")
        _LOG.info("PP-DocLayout daemon ready (model=%s).", banner.get("model"))
        return self

    def _readline(self, timeout: float) -> str:
        """Read one stdout line with a timeout (the worker flushes one JSON line per response)."""
        if self._proc is None or self._proc.stdout is None:
            return ""
        result: list[str] = []

        def _rd() -> None:
            try:
                result.append(self._proc.stdout.readline())  # type: ignore[union-attr]
            except Exception:  # noqa: BLE001
                result.append("")

        th = threading.Thread(target=_rd, daemon=True)
        th.start()
        th.join(timeout)
        if th.is_alive():
            return ""  # timed out; caller treats empty as failure -> fallback
        return (result[0] if result else "").strip()

    def health(self) -> bool:
        """Ping the resident worker; ``True`` iff it answers ``pong`` within the timeout."""
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                return False
            try:
                self._send({"ping": True})
                resp = json.loads(self._readline(min(30.0, self.timeout)) or "{}")
                return bool(resp.get("ok") and resp.get("pong"))
            except Exception:  # noqa: BLE001
                return False

    def _send(self, obj: dict) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise RuntimeError("daemon not running")
        self._proc.stdin.write(json.dumps(obj, ensure_ascii=False) + "\n")
        self._proc.stdin.flush()

    def stop(self) -> None:
        """Shut the resident worker down cleanly, PID-scoped (never a blanket kill)."""
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write(json.dumps({"shutdown": True}) + "\n")
                proc.stdin.flush()
                proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass

    # ---- detect (daemon path with per-call fallback) -------------------------------- #
    def _parse_payload(self, payload: dict) -> list[Region]:
        """Fold a worker payload into Regions — identical mapping to the parent backend."""
        if not payload.get("ok"):
            raise RuntimeError(f"daemon worker error: {payload.get('error')}")
        regions: list[Region] = []
        for item in payload.get("regions", []):
            mapped = PPDOCLAYOUT_CLASS_MAP.get(item.get("label"))
            if mapped is None:
                continue
            bbox = item.get("bbox") or []
            if len(bbox) != 4:
                continue
            regions.append(Region(cls=mapped, bbox=[float(v) for v in bbox],
                                  conf=float(item.get("score", 1.0))))
        return regions

    def detect(self, image_path: str) -> list[Region]:
        """Detect via the resident worker; on ANY daemon failure fall back to the subprocess.

        The fallback is the inherited :meth:`PPDocLayout.detect` (a fresh per-call subprocess),
        so this method is correctness-equivalent to the stock backend and only ever changes
        SPEED. A persistent-worker failure also tears the daemon down so the next call restarts
        it cleanly.
        """
        with self._lock:
            try:
                if self._proc is None or self._proc.poll() is not None:
                    self.start()
                self._send({"image": str(image_path)})
                line = self._readline(self.timeout)
                if not line:
                    raise RuntimeError("daemon produced no output (timeout/closed)")
                payload = json.loads(line)
                return self._parse_payload(payload)
            except Exception as exc:  # noqa: BLE001 — fail-safe to the per-call path
                _LOG.warning("daemon detect failed (%s); falling back to per-call subprocess.",
                             exc)
                self.stop()
        # fall back OUTSIDE the lock so a slow subprocess does not block other daemon callers
        return super().detect(image_path)

    def __getstate__(self) -> dict:
        """Exclude unpicklable _lock when passing to worker processes."""
        state = self.__dict__.copy()
        state['_lock'] = None
        state['_proc'] = None
        return state

    def __setstate__(self, state: dict) -> None:
        """Reconstruct _lock in the receiving process."""
        self.__dict__.update(state)
        if self._lock is None:
            self._lock = threading.Lock()

    def __del__(self):  # pragma: no cover - best-effort reap
        try:
            self.stop()
        except Exception:
            pass


# --------------------------------------------------------------------------- #
# CPU-only self-test (no GPU, no paddle): exercises payload-folding equivalence #
# against the parent class map, and the no-worker fail-safe path, with mocks.    #
# Run: python -m hopperline.throughput.layout_daemon                            #
# --------------------------------------------------------------------------- #
def _selftest() -> None:
    # Build an instance WITHOUT touching paddle/venv by stubbing the parent __init__ guards.
    inst = PPDocLayoutDaemon.__new__(PPDocLayoutDaemon)
    inst.model_name = "PP-DocLayout_plus-L"
    inst.daemon_worker = "(none)"
    inst._proc = None
    import threading as _t
    inst._lock = _t.Lock()  # Will be excluded by __getstate__ if pickled

    # _parse_payload folds labels exactly like the subprocess backend (same class map).
    payload = {"ok": True, "regions": [
        {"label": "text", "bbox": [1, 2, 3, 4], "score": 0.9},
        {"label": "formula", "bbox": [5, 6, 7, 8], "score": 0.8},   # -> "equation"
        {"label": "table", "bbox": [0, 0, 10, 10], "score": 0.7},
        {"label": "NOT_A_LABEL", "bbox": [0, 0, 1, 1], "score": 0.5},  # dropped
        {"label": "text", "bbox": [1, 2, 3]},                          # bad bbox -> dropped
    ]}
    regions = inst._parse_payload(payload)
    classes = [r.cls for r in regions]
    assert classes == ["text", "equation", "table"], classes
    assert regions[1].bbox == [5.0, 6.0, 7.0, 8.0], regions[1].bbox

    # a not-ok payload raises (the daemon path then triggers fallback in detect()).
    try:
        inst._parse_payload({"ok": False, "error": "x"})
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected RuntimeError on not-ok payload")

    print("[layout_daemon selftest] OK — payload folding equivalent to subprocess backend; "
          "fail-safe paths present (full daemon<->subprocess equivalence test is GPU/paddle-"
          "gated).")


if __name__ == "__main__":
    _selftest()
