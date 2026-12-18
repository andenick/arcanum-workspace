"""Hopper NATIVE model server — load-once transformers runtime via an isolated-venv bridge.

ADDITIVE TIER (not yet wired into dispatch). This is the native (transformers) sibling of
``engine.server.ModelServer`` (llama.cpp/GGUF). It lets the gold-backed NATIVE winners run at
full strength on the RTX 5090 — Granite-Vision (chart->CSV), Nemotron-Parse (table->HTML), plus
MinerU2.5 / dots.mocr / Uni-MuMER / Infinity / ChartMoE — none of which have a non-degraded GGUF
build. It mirrors ``ModelServer``'s public interface so a LATER, regression-gated dispatch change
can swap runtimes by constructing one or the other with the same call shape.

------------------------------------------------------------------------------------------------
MIRRORED INTERFACE (kept call-compatible with engine.server.ModelServer)
------------------------------------------------------------------------------------------------
``ModelServer`` (the GGUF server) exposes exactly:

    ModelServer(model: str, log_path: Path, parallel: int = 1, ctx: int = 0)
    .start(timeout: int = 300) -> Self        # spawn + health-wait, returns self (chainable)
    .infer(image: Path, prompt: str, max_tokens: int = 4096,
           extra_samp: dict | None = None) -> tuple[str, float]   # (text, latency_s)
    .stop() -> None                            # terminate + reap

``NativeModelServer`` provides the SAME four methods with the SAME signatures and the SAME
``(text, latency_s)`` return from ``infer`` — so ``extract.extract_vlm``'s single
``server.infer(image_path, prompt)`` call site works against either runtime unchanged.

Differences are deliberately confined to the constructor and are additive (all optional, with
defaults), so a caller that constructs it exactly like ``ModelServer(model, log_path)`` works:
  * ``parallel``/``ctx`` are accepted for signature-compatibility but IGNORED — native runs are
    one-image-at-a-time through a single resident model (the harness one-resident convention).
  * extra optional knobs: ``native_python`` (.venv-native python), ``worker`` (native_worker.py),
    ``client_dir`` (race_harness dir), ``timeout`` (per-page seconds). All have validated defaults.

------------------------------------------------------------------------------------------------
BRIDGE DESIGN — OUT-OF-PROCESS, .venv-native (mirrors ppdoclayout_worker.py)
------------------------------------------------------------------------------------------------
The engine venv (``.venv-gpu``) is a llama.cpp/GGUF stack and must NEVER import torch/transformers.
So this server NEVER imports torch. It spawns a long-lived subprocess running
``native_worker.py`` under ``.venv-native`` (torch cu128 + transformers + timm/open_clip/
albumentations + a flash_attn stub). The worker wraps the VALIDATED race-lab runners in
``race_harness/native_client.py`` (reused, not copied — its ``_RUNNERS`` table + sm_120 attn
discipline). We talk to it with one JSON line per request over stdin/stdout (load-once: the worker
holds the model warm across pages, like ``ModelServer`` keeps llama-server warm). This is the same
isolated-venv subprocess pattern as ``assess/layout.py``'s ``PPDocLayout`` -> ``ppdoclayout_worker``,
extended from one-shot to persistent so weights load ONCE.

------------------------------------------------------------------------------------------------
SINGLE-LAUNCH (within-runtime) + CROSS-RUNTIME guard
------------------------------------------------------------------------------------------------
ONE resident model at a time, period — across BOTH runtimes. Before ``start()`` loads native
weights this server runs a PREFLIGHT (mirrors native_client._preflight): VRAM < 3 GB, ZERO
llama-server.exe, ZERO orphan GPU pythons. The llama-server==0 check IS the CROSS-RUNTIME guard:
a resident GGUF ``ModelServer`` keeps a ``llama-server.exe`` alive, so its presence fails the
preflight and refuses the native load. **The caller MUST reap the GGUF ``ModelServer`` (call its
``.stop()``) BEFORE starting a ``NativeModelServer``** — there is no shared lock between the two
classes; the preflight is the enforcement, and ``.stop()`` is PID-scoped (it kills only THIS
server's own worker subprocess tree, never a blanket ``taskkill`` of all pythons).

Import-safe on a CPU-only box: importing this module touches NO torch/transformers and NO GPU
(only stdlib). ``--check`` dry-verifies the worker + .venv-native python paths WITHOUT loading
weights or touching the GPU.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

try:  # reuse the GGUF server's HOST/PORT/log conventions when importable (engine pkg)
    from . import config as _engine_config  # type: ignore
except Exception:  # noqa: BLE001 — importable standalone (e.g. python native_server.py --check)
    _engine_config = None


# --------------------------------------------------------------------------- #
# Validated default paths (override via constructor / env)                     #
# --------------------------------------------------------------------------- #
#: .venv-native python (torch cu128 + transformers + flash_attn stub) — NEVER the engine venv.
DEFAULT_NATIVE_PYTHON = Path(__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")) / ".venv-native" / "Scripts" / "python.exe"
#: persistent native worker (runs under .venv-native), mirrors ppdoclayout_worker.py.
DEFAULT_WORKER = Path(__import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "_runtime", "native_worker.py"))
#: dir holding the validated race-lab native_client.py the worker reuses.
DEFAULT_CLIENT_DIR = Path(__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")) / "race_harness"
#: preflight VRAM-idle threshold (GB) — same as native_client._preflight.
DEFAULT_MAX_VRAM_GB = 3.0


def preflight(max_vram_gb: float = DEFAULT_MAX_VRAM_GB) -> tuple[bool, str]:
    """Single-launch + cross-runtime guard. Return ``(ok, message)``; never raises.

    Refuses a native load unless the GPU is idle for a fresh single-resident model:
      1. ZERO ``llama-server.exe`` processes — this IS the cross-runtime guard: a resident
         GGUF :class:`engine.server.ModelServer` keeps a llama-server alive, so its presence
         fails here (the caller must ``.stop()`` the GGUF server first).
      2. VRAM used < ``max_vram_gb`` — catches any other resident job (incl. a prior native
         worker that did not exit, or an orphan GPU python).
      3. ZERO orphan ``python.exe`` holding GPU memory (nvidia-smi compute-apps), so a leaked
         native worker is caught even if VRAM is momentarily low.

    Mirrors :func:`native_client._preflight` (windows/powershell + nvidia-smi). On any probe
    failure it returns ``(False, ...)`` (fail-closed) rather than risking a stomp.
    """
    import shutil

    # 1. No llama-server alive (cross-runtime guard) ------------------------- #
    if sys.platform == "win32" or shutil.which("powershell"):
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-Process llama-server -ErrorAction SilentlyContinue | Measure-Object).Count"],
                capture_output=True, text=True, timeout=30,
            )
            n = (out.stdout or "").strip() or "0"
            if n not in ("0", ""):
                return False, (
                    f"preflight FAIL: {n} llama-server process(es) alive — a GGUF ModelServer "
                    "is resident. Reap it (ModelServer.stop()) before loading native (one-resident)."
                )
        except Exception as e:  # noqa: BLE001
            return False, f"preflight FAIL: could not check llama-server ({type(e).__name__}: {e})."

    nvsmi = shutil.which("nvidia-smi")
    if not nvsmi:
        return False, "preflight FAIL: nvidia-smi not found — cannot confirm GPU is idle, abort."

    # 2. VRAM mostly free ---------------------------------------------------- #
    try:
        out = subprocess.run(
            [nvsmi, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=30,
        )
        used_gb = int((out.stdout or "0").strip().splitlines()[0]) / 1024.0
        if used_gb >= max_vram_gb:
            return False, (
                f"preflight FAIL: GPU VRAM in use {used_gb:.1f} GB >= {max_vram_gb:.1f} GB — "
                "another job is resident, abort."
            )
    except Exception as e:  # noqa: BLE001
        return False, f"preflight FAIL: could not read nvidia-smi memory ({type(e).__name__}: {e})."

    # 3. No orphan GPU python (compute-apps) --------------------------------- #
    try:
        out = subprocess.run(
            [nvsmi, "--query-compute-apps=pid,process_name", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=30,
        )
        rows = [r.strip() for r in (out.stdout or "").splitlines() if r.strip()]
        py = [r for r in rows if "python" in r.lower()]
        if py:
            return False, (
                f"preflight FAIL: {len(py)} python process(es) hold GPU memory "
                f"(orphan native worker?): {py[:3]} — reap before loading native."
            )
    except Exception:  # noqa: BLE001 — compute-apps query is best-effort (driver may not support)
        pass

    return True, (
        f"preflight OK: no llama-server, VRAM used {used_gb:.1f} GB < {max_vram_gb:.1f} GB, "
        "no orphan GPU python."
    )


class NativeModelServer:
    """Load-once native (transformers) model server over an isolated-venv subprocess bridge.

    Mirrors :class:`engine.server.ModelServer` (start/infer/stop) so dispatch can swap runtimes.
    Runs the model in a persistent ``native_worker.py`` subprocess under ``.venv-native``; this
    (engine) process never imports torch/transformers. One resident model per server instance;
    ``.stop()`` reaps ONLY this server's own worker (PID-scoped, not a blanket python kill).

    Args:
        model: native model name — any key of ``native_client._RUNNERS`` (e.g. "Granite-Vision",
            "Nemotron-Parse", "MinerU2.5", "dots.mocr", "Uni-MuMER", "Infinity-Parser2-Flash",
            "ChartMoE"). Validated against the worker at :meth:`start`.
        log_path: file to capture the worker's stderr (mirrors ModelServer's log_path).
        parallel: accepted for ModelServer signature-compatibility; IGNORED (one-image-at-a-time).
        ctx: accepted for signature-compatibility; IGNORED (native models size their own context).
        native_python: path to the .venv-native python (default :data:`DEFAULT_NATIVE_PYTHON`).
        worker: path to ``native_worker.py`` (default :data:`DEFAULT_WORKER`).
        client_dir: dir holding the race-lab ``native_client.py`` the worker reuses
            (default :data:`DEFAULT_CLIENT_DIR`); passed to the worker as HOPPER_NATIVE_CLIENT_DIR.
        timeout: per-page inference timeout in seconds (default 600).
        max_vram_gb: preflight VRAM-idle threshold (default :data:`DEFAULT_MAX_VRAM_GB`).
    """

    def __init__(
        self,
        model: str,
        log_path: Path,
        parallel: int = 1,
        ctx: int = 0,
        *,
        native_python: str | Path | None = None,
        worker: str | Path | None = None,
        client_dir: str | Path | None = None,
        timeout: float = 600.0,
        max_vram_gb: float = DEFAULT_MAX_VRAM_GB,
    ) -> None:
        self.model = str(model)
        self.log_path = Path(log_path)
        # parallel/ctx accepted to mirror ModelServer; native tier is single-resident.
        self.parallel = max(1, int(parallel))
        self.ctx = max(0, int(ctx))
        self.native_python = Path(native_python or DEFAULT_NATIVE_PYTHON)
        self.worker = Path(worker or DEFAULT_WORKER)
        self.client_dir = Path(client_dir or DEFAULT_CLIENT_DIR)
        self.timeout = float(timeout)
        self.max_vram_gb = float(max_vram_gb)
        self.proc: subprocess.Popen | None = None
        self._log = None

    # -- helpers ----------------------------------------------------------- #
    def _child_env(self) -> dict:
        """Env for the worker subprocess: point it at the race-lab client; force UTF-8 + GPU0.

        Defends against a parent shell exporting ``CUDA_VISIBLE_DEVICES=""``/``-1`` (the same
        GPU-hiding footgun ``engine.server._child_env`` guards), which would silently drop the
        native model to CPU.
        """
        env = dict(os.environ)
        env["HOPPER_NATIVE_CLIENT_DIR"] = str(self.client_dir)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if env.get("CUDA_VISIBLE_DEVICES") in (None, "", "-1"):
            env["CUDA_VISIBLE_DEVICES"] = "0"
        # Nemotron-Parse's config.json auto_map points at the Hub repo
        # ``nvidia/C-RADIOv2-H`` for the vision-encoder remote code, so every load makes unauthenticated Hub
        # requests even though the weights and the remote code are cached locally (HF_HOME hub cache). On a
        # remediation run the worker never finished loading (stall, HF warnings only). With
        # HOPPER_NATIVE_OFFLINE=1 the child resolves everything from the local cache and fails FAST if a
        # file is missing instead of hanging on the network. Flag-guarded, default OFF; rollback = unset.
        if os.environ.get("HOPPER_NATIVE_OFFLINE", "") == "1":
            env["HF_HUB_OFFLINE"] = "1"
            env["TRANSFORMERS_OFFLINE"] = "1"
            env["HF_HUB_DISABLE_TELEMETRY"] = "1"
        return env

    def _readline_json(self, timeout: float) -> dict:
        """Read one JSON line from the worker's stdout within ``timeout`` s, or raise."""
        assert self.proc is not None and self.proc.stdout is not None
        t0 = time.time()
        while True:
            if self.proc.poll() is not None:
                raise RuntimeError(
                    f"{self.model}: native worker exited (rc={self.proc.returncode}); "
                    f"see {self.log_path}"
                )
            line = self.proc.stdout.readline()
            if line:
                line = line.strip()
                if line:
                    return json.loads(line)
            if time.time() - t0 > timeout:
                raise TimeoutError(f"{self.model}: native worker silent > {timeout:.0f}s")

    # -- mirrored ModelServer interface ------------------------------------ #
    def start(self, timeout: int = 300) -> "NativeModelServer":
        """Preflight, spawn the native worker, wait for its readiness line. Returns self.

        Enforces the single-launch + cross-runtime guard via :func:`preflight` (no resident
        llama-server / native model). Then launches ``native_worker.py`` under ``.venv-native``
        and blocks until it emits its ``{"ready": true}`` line (NO weights loaded yet — weights
        load lazily on the first :meth:`infer`, just as the GGUF server is "ready" before its
        first decode). Mirrors :meth:`ModelServer.start` (kill-stale -> spawn -> wait -> self).

        Raises:
            FileNotFoundError: missing .venv-native python or worker script.
            RuntimeError: preflight failed (resident model) or worker never signalled ready.
        """
        if not self.native_python.exists():
            raise FileNotFoundError(
                f"NativeModelServer: .venv-native python not found at {self.native_python}. "
                "Create .venv-native (torch cu128 + transformers + flash_attn stub) — do NOT "
                "install torch into the engine venv (.venv-gpu)."
            )
        if not self.worker.exists():
            raise FileNotFoundError(f"NativeModelServer: worker not found at {self.worker}.")

        ok, msg = preflight(self.max_vram_gb)
        if not ok:
            raise RuntimeError(f"NativeModelServer.start refused: {msg}")

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(
            [str(self.native_python), str(self.worker), self.model],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._log,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=self._child_env(),
        )
        ready = self._readline_json(timeout=timeout)
        if not ready.get("ok"):
            raise RuntimeError(f"{self.model}: native worker error on start: {ready.get('error')}")
        if not ready.get("ready"):
            raise RuntimeError(f"{self.model}: unexpected worker handshake: {ready!r}")
        return self

    def infer(
        self,
        image: Path,
        prompt: str,
        max_tokens: int = 4096,
        extra_samp: dict | None = None,
    ) -> tuple[str, float]:
        """Extract one page image natively. Returns ``(text, latency_s)`` — ModelServer's shape.

        Sends one ``infer`` request to the resident worker and returns its decoded text/HTML plus
        the worker-measured latency. ``max_tokens``/``extra_samp`` are accepted to mirror
        :meth:`ModelServer.infer`; the native runners set their own generation length, so these are
        currently advisory only (forwarded as request hints, ignored by the validated runners).

        Raises:
            RuntimeError: server not started, worker died, or the worker reported an error.
            TimeoutError: no response within ``self.timeout`` seconds.
        """
        if self.proc is None or self.proc.stdin is None:
            raise RuntimeError(f"{self.model}: native server not started (call .start() first).")
        req = {"op": "infer", "image_path": str(Path(image)), "prompt": prompt or ""}
        if max_tokens:
            req["max_tokens"] = int(max_tokens)
        if extra_samp:
            req["extra_samp"] = extra_samp
        self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        resp = self._readline_json(timeout=self.timeout)
        if not resp.get("ok"):
            raise RuntimeError(f"{self.model}: native infer error: {resp.get('error')}")
        return resp.get("text", ""), float(resp.get("latency_s", 0.0))

    def stop(self) -> None:
        """Shut the worker down and reap it BY PID (never a blanket python/llama-server kill).

        Asks the worker to exit cleanly (``shutdown`` op), then terminates/kills ONLY this
        server's own subprocess tree if it lingers. This frees the resident model's VRAM
        deterministically (the process exit releases the GPU allocation) without touching any
        other GPU job — the PID-scoped reap the cross-runtime single-launch rule requires.
        """
        proc = self.proc
        if proc is not None:
            try:
                if proc.stdin and proc.poll() is None:
                    proc.stdin.write(json.dumps({"op": "shutdown"}) + "\n")
                    proc.stdin.flush()
                    proc.wait(timeout=15)
            except Exception:  # noqa: BLE001 — fall through to a hard, PID-scoped reap
                pass
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=10)
                except Exception:  # noqa: BLE001
                    try:
                        # PID-scoped: kill ONLY this worker's process tree, not all pythons.
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        )
                    except Exception:  # noqa: BLE001
                        pass
        self.proc = None
        try:
            if self._log:
                self._log.close()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# --check : dry path/handshake verification — NO weights, NO GPU               #
# --------------------------------------------------------------------------- #
def check(model: str = "Granite-Vision") -> int:
    """Dry-verify the bridge WITHOUT loading weights or touching the GPU. Returns 0 (ok) / 1.

    Confirms, on a CPU-only box:
      * the ``.venv-native`` python exists,
      * the ``native_worker.py`` script exists,
      * the race-lab ``native_client.py`` the worker reuses exists,
      * the mirrored interface methods are present on :class:`NativeModelServer`,
    and runs the live preflight (informational — its outcome does not fail the check, since a
    resident GGUF server is a legitimate runtime state, not a wiring error). Loads NO model.
    """
    rows: list[tuple[str, bool, str]] = []

    rows.append((".venv-native python", DEFAULT_NATIVE_PYTHON.exists(), str(DEFAULT_NATIVE_PYTHON)))
    rows.append(("native_worker.py", DEFAULT_WORKER.exists(), str(DEFAULT_WORKER)))
    rows.append((
        "race-lab native_client.py",
        (DEFAULT_CLIENT_DIR / "native_client.py").exists(),
        str(DEFAULT_CLIENT_DIR / "native_client.py"),
    ))
    iface = all(hasattr(NativeModelServer, m) for m in ("start", "infer", "stop"))
    rows.append(("mirrored ModelServer interface (start/infer/stop)", iface,
                 "present" if iface else "MISSING a method"))

    print(f"[native-server] --check (model={model!r}; NO weights loaded, NO GPU):")
    worst = 0
    for name, ok, detail in rows:
        tag = "OK  " if ok else "FAIL"
        if not ok:
            worst = 1
        print(f"  [{tag}] {name}: {detail}")

    ok_pf, msg = preflight()
    print(f"  [INFO] {msg}")
    if not ok_pf:
        print("         (a resident GGUF/native model is a runtime state, not a wiring error; "
              "reap it before an actual native start.)")
    print(f"[native-server] interface mirrors engine.server.ModelServer: "
          f"start(timeout)->self, infer(image,prompt,max_tokens,extra_samp)->(text,latency_s), stop().")
    return worst


def main(argv: list[str] | None = None) -> int:
    """CLI: ``--check`` dry-verifies paths + interface with NO GPU work. Default prints usage."""
    import argparse

    ap = argparse.ArgumentParser(
        description="Native (transformers) Hopper model server. Importing this module does NO "
                    "GPU work and NO torch import. --check dry-verifies the .venv-native python, "
                    "the native_worker.py bridge, the race-lab native_client.py, and the mirrored "
                    "ModelServer interface — WITHOUT loading weights or touching the GPU.")
    ap.add_argument("--check", action="store_true",
                    help="dry-verify worker + .venv-native python + interface (NO weights, NO GPU).")
    ap.add_argument("--model", default="Granite-Vision",
                    help="native model name for the --check report (default Granite-Vision).")
    args = ap.parse_args(argv)

    if args.check:
        return check(args.model)

    print("native_server imported OK. No GPU work, no torch import performed.")
    print("Dry-verify the bridge (no GPU):  python native_server.py --check")
    print("This is an ADDITIVE tier — NOT wired into dispatch. See module docstring for the "
          "one-line dispatch change a later step would make.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
