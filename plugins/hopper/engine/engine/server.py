"""Hopper model server — load-once llama-server wrapper with explicit start/stop.

start()/stop() let the batch orchestrator restart the server every ~N pages (llama-server
leaks VRAM over long variable-image runs — 2026-05-21 finding). Images are payload-capped
(downscaled + JPEG) when oversized, to avoid HTTP 413 on large high-DPI scans.

P1 COEXISTENCE FIX (2026-06-04): each ``ModelServer`` instance now binds its OWN port (probed
from the 8090-8099 pool in :meth:`__init__`) and reaps ONLY its own ``self.proc`` PID-scoped on
``stop()`` — never a blanket ``taskkill /IM llama-server.exe``. Two ModelServers (e.g. two
the workspace agents, or a GGUF + native swap) can now coexist without killing each other's server.
A legacy blanket kill stays available behind ``HOPPER_LEGACY_KILL=1`` for one release cycle.
**Frozen shipping engine — merge needs USER sign-off + a green A.6 regression.**
"""
from __future__ import annotations
import base64
import io
import json
import mimetypes
import os
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

from PIL import Image

from . import config

MAX_EDGE = 2048          # longest-edge cap for oversized pages (good for OCR; avoids 413)
MAX_BYTES = 900_000      # send original bytes if already under this
PORT_POOL = range(8090, 8100)   # per-instance port pool (8090-8099) — coexistence


def _alloc_port(pool=PORT_POOL) -> int:
    """Return the first free TCP port in ``pool`` on 127.0.0.1 (probe-and-claim).

    Probes each candidate with ``connect_ex`` (a refused connection == nobody listening ==
    free). The chosen port is recorded per :class:`ModelServer` instance so two servers never
    bind the same port — the other half (with PID-scoped :func:`_kill_proc`) of the P1
    coexistence fix. TOCTOU-narrow: llama-server binds within a couple of seconds of start(),
    and the 10-port pool tolerates the small race window for the at-most-handful of concurrent
    servers this host runs.

    Args:
        pool: iterable of candidate ports (default :data:`PORT_POOL`, 8090-8099).

    Returns:
        The first port in ``pool`` with no current listener.

    Raises:
        RuntimeError: every port in ``pool`` is already in use.
    """
    for p in pool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            if s.connect_ex((config.HOST, p)) != 0:   # non-zero == refused == free
                return p
    raise RuntimeError(f"_alloc_port: no free port in {pool.start}-{pool.stop - 1}")


def _kill_proc(proc: "subprocess.Popen | None") -> None:
    """Reap ONE llama-server process tree BY PID — never a blanket ``/IM`` kill.

    Terminates only ``proc`` (this ModelServer's own spawned llama-server) and its children
    (``/T``), so a second concurrent ModelServer's server is untouched. ``None`` / already-dead
    is a no-op. This is the PID-scoped replacement for the old blanket
    ``taskkill /F /IM llama-server.exe`` (the #21402 coexistence bug).
    """
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=15)
    except Exception:  # noqa: BLE001 — escalate to a hard, PID-scoped tree-kill
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass


def _kill():
    """LEGACY blanket kill of EVERY llama-server (opt-in via ``HOPPER_LEGACY_KILL=1`` only).

    Retained for one release cycle as an escape hatch. The default path is now the PID-scoped
    :func:`_kill_proc`; this blanket kill stomps any coexisting server and must stay opt-in.
    """
    subprocess.run(["taskkill", "/F", "/IM", "llama-server.exe"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _child_env() -> dict:
    """Env for the llama-server subprocess, defended against GPU-hiding shells.

    A parent shell (notably the Bash profile on this box) can export
    ``CUDA_VISIBLE_DEVICES=""`` (or ``"-1"``), which the child would inherit and
    silently drop to CPU — ~30x slower (2026-05-23 finding: 320s/page vs ~4s).
    On this single-GPU host, an empty/absent/``-1`` value means "use GPU 0";
    a real device index set deliberately upstream is left untouched.
    """
    env = dict(os.environ)
    if env.get("CUDA_VISIBLE_DEVICES") in (None, "", "-1"):
        env["CUDA_VISIBLE_DEVICES"] = "0"
    return env


def _b64(p: Path) -> str:
    data = Path(p).read_bytes()
    if len(data) <= MAX_BYTES:
        mt = mimetypes.guess_type(p.name)[0] or "image/png"
        return f"data:{mt};base64," + base64.b64encode(data).decode()
    # oversized -> downscale longest edge + JPEG-encode to bound the request payload
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    if max(w, h) > MAX_EDGE:
        s = MAX_EDGE / max(w, h)
        im = im.resize((int(w * s), int(h * s)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


# --------------------------------------------------------------------------- #
# throughput recipe: greedy+seed decode + diff-gate canary  #
# Both are OPT-IN via env (the engine's   #
# established HOPPER_* toggle pattern) so a bare run is byte-identical.           #
#   * HOPPER_OCR_GREEDY_SEED=1  -> pin temperature 0 + a fixed seed on every       #
#     infer body (the correct OCR decode AND the diff-gate prerequisite; default   #
#     temp false-fired the gate even at np1). Seed via HOPPER_OCR_SEED (default 42).#
#   * HOPPER_DIFF_GATE=1        -> same-page-twice canary: every Nth page          #
#     (HOPPER_DIFF_GATE_EVERY, default 50) is inferred TWICE and the two reads      #
#     compared. A mismatch logs CRITICAL + sets self.diff_gate_violation=True (a    #
#     batch flag the orchestrator can read) but does NOT halt — the first read is   #
#     returned either way. Catches the feared llama.cpp vision-KV corruption tail.  #
# ROLLBACK: unset the env vars (or set =0) -> the legacy single-shot infer path.    #
# These are env-driven (not constructor args) so the existing ModelServer(...)      #
# call shape and every caller are untouched; cli.py sets the env from PipelineConfig.#
# --------------------------------------------------------------------------- #
def _env_on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


class ModelServer:
    def __init__(self, model: str, log_path: Path, parallel: int = 1, ctx: int = 0, canary: bool | None = None):
        cfg = config.ROSTER[model]
        self.model = model
        self.samp = dict(cfg["samp"])
        # throughput-recipe toggles (env-driven, default-OFF -> byte-identical).
        self._greedy_seed = _env_on("HOPPER_OCR_GREEDY_SEED")
        try:
            self._ocr_seed = int(os.environ.get("HOPPER_OCR_SEED", "42"))
        except ValueError:
            self._ocr_seed = 42
        self._diff_gate = _env_on("HOPPER_DIFF_GATE")
        if canary is not None:  # F0 (2026-08-11): per-instance override; exempt the non-deterministic VLM describer (canary premise invalid for VLMs)
            self._diff_gate = canary
        try:
            self._diff_gate_every = max(1, int(os.environ.get("HOPPER_DIFF_GATE_EVERY", "50")))
        except ValueError:
            self._diff_gate_every = 50
        self._infer_count = 0          # OCR requests served (for the diff-gate cadence)
        self.diff_gate_violation = False   # batch flag: a same-page-twice mismatch was seen
        self.diff_gate_checks = 0          # how many canary double-reads ran (observability)
        # Per-instance port (P1 coexistence): probe the 8090-8099 pool so two ModelServers never
        # collide on the single shared config.PORT. Stored on the instance and used in self.cmd and
        # every start()/infer() URL below. config.PORT stays a default for any direct caller.
        self.port = _alloc_port()
        self.cmd = [str(config.SERVER), "-m", str(config.MODELS / cfg["text"]),
                    "--mmproj", str(config.MODELS / cfg["mmproj"]), "-ngl", "99", "-fa", "on",
                    "--cache-type-k", "q8_0", "--cache-type-v", "q8_0",
                    "--host", config.HOST, "--port", str(self.port), *cfg["srv"]]
        # HL2 GPU-throughput knobs: N decode slots (intra-model batch) + total ctx (shared across
        # slots; per-slot = ctx/parallel). Raising ctx is what lets parallel>2 handle large page
        # images (the old N=4 HTTP-400 fix). Defaults (1, 0) = legacy single-slot behaviour.
        self.parallel = max(1, int(parallel))
        self.ctx = max(0, int(ctx))
        if self.parallel > 1:
            self.cmd += ["--parallel", str(self.parallel)]
        if self.ctx > 0:
            self.cmd += ["-c", str(self.ctx)]
        self.log_path = Path(log_path)
        self.proc = None

    def start(self, timeout: int = 300):
        # Opt-in legacy blanket kill (HOPPER_LEGACY_KILL=1) only; default reaps NOTHING here so a
        # coexisting server survives. We bound the new server to self.port (probed in __init__).
        if os.environ.get("HOPPER_LEGACY_KILL") == "1":
            _kill()
        self.log = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(self.cmd, stdout=self.log, stderr=subprocess.STDOUT,
                                     env=_child_env())
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                with urllib.request.urlopen(f"http://{config.HOST}:{self.port}/health", timeout=5) as r:
                    if r.status == 200:
                        return self
            except Exception:
                time.sleep(2)
        raise RuntimeError(f"{self.model}: server not ready on :{self.port} (see {self.log_path})")

    def _infer_once(self, image: Path, prompt: str, max_tokens: int,
                    extra_samp: dict | None) -> tuple[str, float]:
        """One raw inference call (the legacy body). Greedy/seed pinning + the diff-gate
        canary live in :meth:`infer`; this is the single network round-trip they wrap."""
        samp = {**self.samp, **(extra_samp or {})}
        # pin greedy (temp 0) + a fixed seed on OCR requests (the correct OCR decode
        # AND the diff-gate prerequisite). Explicit extra_samp still wins (caller override).
        if self._greedy_seed:
            samp.setdefault("temperature", 0.0)
            samp.setdefault("seed", self._ocr_seed)
            if extra_samp:
                samp.update(extra_samp)  # caller intent is still the final word
        body = {"messages": [{"role": "user", "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": _b64(Path(image))}}]}],
                "max_tokens": max_tokens, "stream": False, "reasoning_format": "none", **samp}
        req = urllib.request.Request(f"http://{config.HOST}:{self.port}/v1/chat/completions",
                                     data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        t0 = time.time()
        with urllib.request.urlopen(req, timeout=600) as r:
            data = json.loads(r.read())
        return data["choices"][0]["message"]["content"].strip(), round(time.time() - t0, 1)

    def infer(self, image: Path, prompt: str, max_tokens: int = 4096, extra_samp: dict | None = None) -> tuple[str, float]:
        self._infer_count += 1
        text, secs = self._infer_once(image, prompt, max_tokens, extra_samp)
        # same-page-twice diff-gate canary (every Nth page). A mismatch is logged
        # CRITICAL and flips the batch flag, but the FIRST read is still returned (never halts).
        if self._diff_gate and (self._infer_count % self._diff_gate_every == 0):
            try:
                text2, _secs2 = self._infer_once(image, prompt, max_tokens, extra_samp)
                self.diff_gate_checks += 1
                if text2 != text:
                    self.diff_gate_violation = True
                    print(f"[ModelServer.diff_gate] CRITICAL: same-page-twice MISMATCH on "
                          f"page#{self._infer_count} (model={self.model}, image={Path(image).name}): "
                          f"len {len(text)} vs {len(text2)} — possible vision-KV corruption. "
                          f"Batch flagged (diff_gate_violation=True); NOT halting.")
            except Exception as exc:  # canary must never break extraction
                print(f"[ModelServer.diff_gate] WARN: canary re-read failed "
                      f"({type(exc).__name__}: {exc}); ignoring.")
        return text, secs

    def stop(self):
        """Reap THIS server's own llama-server PID-scoped and confirm its port freed.

        Kills only ``self.proc`` (and its child tree) via :func:`_kill_proc` — never a blanket
        ``/IM`` kill — so a coexisting ModelServer is untouched (P1 coexistence fix). After the
        reap, polls ``self.port`` until no listener answers (best-effort confirmation that the
        VRAM-holding server actually released the socket); a lingering listener is logged, not
        fatal. The legacy blanket kill runs ONLY under ``HOPPER_LEGACY_KILL=1``.
        """
        _kill_proc(self.proc)
        self.proc = None
        try:
            self.log.close()
        except Exception:
            pass
        if os.environ.get("HOPPER_LEGACY_KILL") == "1":
            _kill()
        # Confirm the port freed (the server released its socket -> VRAM teardown underway).
        for _ in range(15):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                if s.connect_ex((config.HOST, self.port)) != 0:
                    return
            time.sleep(1)
        # Non-fatal: surface a lingering listener for diagnosis (does NOT blanket-kill).
        print(f"[ModelServer.stop] WARN: port {self.port} still has a listener after reap "
              f"(model={self.model}); PID-scoped kill complete, not escalating to blanket kill.")
