"""Hopper Line — orchestrator (stage scheduler + per-page state machine).

Folder-directed driver for the full line:

    intake -> assess -> dispatch -> extract -> [describe figures] -> assemble

On a single 32 GB GPU we never co-resident two big VLMs, so when figure
description is enabled the line runs in THREE passes over the folder, swapping the
resident model between passes:

    PASS A  extract   (extractor VLM resident, e.g. dots.ocr)  -> per-doc blocks.json
    PASS B  describe  (describer VLM resident, e.g. Qwen3.6-VL-REAP) -> merge figure blocks
    PASS C  assemble  (CPU)  -> content_list / markdown / tables / HDARP view

Per-doc page blocks are persisted to Processing/<doc_id>/blocks.json between passes
(memory-safe + crash-safe); assessments are reloaded from Processing/<doc_id>/assess/.
Born-digital pages bypass the GPU entirely in PASS A.
"""
from __future__ import annotations

import json
from os import environ as _os_env
import signal
import time
from pathlib import Path
from typing import Optional

from .schema import DocManifest, PageAssessment, ContentBlock

# Graceful shutdown flag (set by signal handlers)
_shutdown_requested = False
_shutdown_reason = None


# --------------------------------------------------------------------------- #
# Signal handlers for graceful shutdown (L4 + crash resilience)
# --------------------------------------------------------------------------- #
def _handle_shutdown(signum, frame) -> None:
    """Signal handler that sets shutdown flag and logs reason."""
    global _shutdown_requested, _shutdown_reason
    if _shutdown_requested:
        return  # Already handled, don't log again
    _shutdown_requested = True
    _shutdown_reason = f"Signal {signal.Signals(signum).name}"
    print(f"\n[SHUTDOWN] {_shutdown_reason} received - finishing current doc then exiting...")
    _write_progress_shutdown()


def _setup_signal_handlers() -> None:
    """Install signal handlers for graceful shutdown."""
    signal.signal(signal.SIGINT, _handle_shutdown)   # Ctrl+C
    try:
        signal.signal(signal.SIGTERM, _handle_shutdown)  # kill/term
    except Exception:
        pass  # SIGTERM not available on Windows


# --------------------------------------------------------------------------- #
# Progress heartbeat (L5) - progress.json for monitoring
# --------------------------------------------------------------------------- #
_progress_path: Optional[Path] = None
_progress_doc_idx = 0
_progress_total_docs = 0
_progress_stage = "init"
_progress_last_write = 0.0
_progress_start_time = 0.0


_run_progress = None


def _init_progress(floor_root: str, total_docs: int) -> None:
    # Initialized by process_folder before any backend/model/floor work.
    if _run_progress is None:
        raise RuntimeError("run progress was not initialized")


def _write_progress(doc_idx=None, stage=None, doc_id=None) -> None:
    if _run_progress is None:
        return
    _run_progress.write(doc_idx=doc_idx, total_docs=_run_progress.data["input_count"],
                        stage=stage, phase=stage or _run_progress.data["phase"],
                        doc_id=doc_id, status="stopped" if _shutdown_requested else "running")


def _write_progress_shutdown() -> None:
    if _run_progress is not None:
        _run_progress.write(status="stopped", terminal_reason=_shutdown_reason or "shutdown_requested")


def _stage_complete(stage, doc_id):
    _run_progress.completed(stage, doc_id)


def _controlled_run(func):
    # Wrapper owns all terminal writes, including exceptions between passes.
    import functools
    import inspect

    @functools.wraps(func)
    def controlled(*args, **kwargs):
        global _run_progress, _shutdown_requested, _shutdown_reason
        from .run_control import Progress, bind_inputs, digest, validate_artifacts, claim_lease, release_lease
        import uuid
        bound = inspect.signature(func).bind(*args, **kwargs)
        bound.apply_defaults()
        values = bound.arguments
        folder, floor = Path(values["folder"]), Path(values["floor_root"])
        pdfs = [folder] if folder.is_file() and folder.suffix.lower() == ".pdf" else sorted(
            p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf")
        if values["limit_docs"]:
            pdfs = pdfs[:values["limit_docs"]]
        identity_fields = [values[k] for k in ("run_id", "progress_path", "input_manifest", "input_manifest_sha256", "lease_path")]
        if any(identity_fields) and not all(identity_fields):
            raise ValueError("supervised run requires run-id, progress-path, input-manifest, input-manifest-sha256 and lease-path")
        if all(identity_fields):
            if not Path(values["progress_path"]).is_absolute():
                raise ValueError("supervised progress-path must be absolute")
            if Path(values["progress_path"]).resolve() == (floor / "_runtime" / "progress.json").resolve():
                raise ValueError("supervised progress must be namespaced, not shared progress.json")
            if Path(values["progress_path"]).exists():
                prior = json.loads(Path(values["progress_path"]).read_text(encoding="utf-8"))
                if (prior.get("run_id") != values["run_id"]
                        or prior.get("input_manifest_sha256") != values["input_manifest_sha256"]):
                    raise ValueError("refusing to replace foreign progress")
                if prior.get("status") in {"initializing", "running"}:
                    raise ValueError("existing active progress requires owner reconciliation")
            keys = bind_inputs(pdfs, Path(values["input_manifest"]), values["input_manifest_sha256"])
        else:
            keys = [digest(pdf, "md5") for pdf in pdfs]
        if values["lease_path"]:
            if not Path(values["lease_path"]).is_absolute():
                raise ValueError("lease-path must be absolute")
            control_paths = [Path(values[k]).resolve() for k in ("lease_path", "progress_path", "input_manifest")]
            if len(set(control_paths)) != len(control_paths):
                raise ValueError("lease, progress and manifest paths must be distinct")
        _shutdown_requested, _shutdown_reason = False, None
        lease_identity = None
        # Claim before replacing progress, so a losing duplicate cannot overwrite it.
        if values["lease_path"]:
            import psutil, os
            from datetime import datetime, timezone
            lease_identity = dict(run_id=values["run_id"], input_manifest_sha256=values["input_manifest_sha256"],
                                  pid=os.getpid(), process_start_utc=datetime.fromtimestamp(
                                      psutil.Process().create_time(), timezone.utc).isoformat(), token=uuid.uuid4().hex)
            claim_lease(Path(values["lease_path"]), lease_identity)
        try:
            _run_progress = Progress(Path(values["progress_path"] or floor / "_runtime" / "progress.json"),
                                     values["run_id"] or "legacy-" + uuid.uuid4().hex,
                                     values["input_manifest_sha256"], len(pdfs))
        except BaseException:
            if lease_identity is not None:
                release_lease(Path(values["lease_path"]), lease_identity)
            raise
        _run_progress.data["input_keys"] = keys
        _run_progress.data["output_root"] = str((floor / "Outputs").resolve())
        try:
            result = func(*args, **kwargs)
            counts = _run_progress.data["pass_counts"]
            actual = [m.md5 for m in result]
            exceptions = [r["md5"] for r in _run_progress.data["terminal_exceptions"]]
            accounted = (len(actual) + len(exceptions) == len(keys)
                         and len(actual + exceptions) == len(set(actual + exceptions))
                         and set(actual + exceptions) == set(keys))
            import psutil, os
            workers = [p.pid for p in psutil.Process(os.getpid()).children(recursive=True) if p.is_running()]
            _run_progress.data["active_owned_workers"] = workers
            if _shutdown_requested:
                _run_progress.write(status="stopped", terminal_reason=_shutdown_reason)
            elif not accounted or workers:
                _run_progress.write(status="failed", terminal_reason="incomplete_input_accounting")
            else:
                _run_progress.write(status="processing_finished", phase="finished",
                                    terminal_reason="all_inputs_disposed_workers_closed")
                proof = validate_artifacts(floor, result, keys)
                _run_progress.write(artifact_validation=proof)
                if _shutdown_requested:
                    _run_progress.write(status="stopped", terminal_reason=_shutdown_reason)
                elif proof["passed"] and not counts["quarantined"]:
                    _run_progress.write(status="validated_complete", terminal_reason="counted_artifact_validation_passed")
                else:
                    _run_progress.write(terminal_reason="artifact_validation_failed_or_quarantines")
            return result
        except BaseException as exc:
            _run_progress.write(status="stopped" if _shutdown_requested else "failed",
                                terminal_reason=f"{type(exc).__name__}: {exc}",
                                error_count=_run_progress.data["error_count"] + 1)
            raise
        finally:
            if lease_identity is not None:
                release_lease(Path(values["lease_path"]), lease_identity)
    return controlled


from .intake import intake_pdf
from .assessor import assess_document
from . import dispatch as _dispatch
from . import extract as _extract
from . import describe as _describe
from . import assemble as _assemble
from . import state as _state
from . import catalog as _catalog
from . import pipelines as _pipelines
from .assess.layout import get_backend, LayoutBackend
from .timeout_wrapper import call_with_timeout_sync

_FIG_TYPES = ("figure", "chart", "image")

# Routes / model names that need NO GPU model (born-digital fast path).
_EMBEDDED_ROUTE = "embedded_text"
_NO_GPU_MODELS = frozenset({"", "pymupdf"})

# The figure-describer sentinel the champion map (pipelines/_common.py) uses for the
# "figure" content type. Defined here as a module-level literal (matching
# pipelines._common.DESCRIBER_SENTINEL) so _SwapProvider can resolve it WITHOUT importing
# the pipelines package at module load (which would create an import cycle:
# orchestrator -> pipelines -> ... -> orchestrator).
_DESCRIBER_SENTINEL = "__describer__"

# Runtime tags (mirror schema.WorkOrder.runtime). A native (transformers) model is hosted
# on engine.native_server.NativeModelServer; everything else on the GGUF engine.server.ModelServer.
_RUNTIME_LLAMACPP = "llama.cpp"
_RUNTIME_NATIVE = "native"


def _is_native_model(model: str) -> bool:
    """Return ``True`` iff ``model`` is a NATIVE (transformers) runner, not a GGUF roster model.

    The :data:`pipelines.ServerProvider` contract passes the provider only a model NAME
    (``server_provider(wo.model)``), not the work order, so the ``runtime`` field is not
    visible at the swap boundary. The model name is nevertheless an unambiguous runtime
    discriminator: a native-only champion (e.g. ``"Nemotron-Parse"``, a key of
    ``race_harness.native_client._RUNNERS``) is deliberately ABSENT from the GGUF roster
    ``engine.config.ROSTER``, because there is no non-degraded GGUF build of it. So a model
    that is NOT a GGUF roster name is hosted natively.

    This mirrors :data:`hopperline.dispatch`'s G2 route, which sets ``runtime="native"``
    only for ``model="Nemotron-Parse"`` (and never adds it to ``ROSTER``). The
    ``engine.config`` import is LAZY so a GGUF-only run never imports native plumbing here.

    Args:
        model: the resolved GPU model name the provider was asked for (already past the
            falsy / ``pymupdf`` / describer-sentinel guards in :meth:`_SwapProvider.__call__`).

    Returns:
        ``True`` if ``model`` must be served by ``NativeModelServer``; ``False`` for GGUF.
    """
    from engine.config import ROSTER  # lazy: GGUF-only runs still import this (tiny), native stays out

    return model not in ROSTER


# --------------------------------------------------------------------------- #
# _SwapProvider — the GPU-lifecycle owner (one resident model at a time)
# --------------------------------------------------------------------------- #
class _SwapProvider:
    """Route-sorted, load-once + swap :data:`pipelines.ServerProvider`.

    The pipelines (MODE A/B/C) are GPU-agnostic: they only *ask* for the model a
    page/region needs and get back a started, ``engine.server.ModelServer``-like
    object. WHO loads / swaps / stops that single resident server is THIS class —
    the orchestrator's job — so a 32 GB card never holds two big VLMs at once.

    Lifecycle contract (see ``pipelines/__init__.py`` design notes):

    * ``__call__(model_name)`` returns the started server for ``model_name``,
      starting it on first use and **stopping + restarting only when the requested
      model changes**. Callers are route-sorted (all pages of one model before the
      next), so each model loads once and serves all its pages before a single swap
      — minimal swaps, the GPU never idles holding the wrong model.
    * Falsy / ``"pymupdf"`` model names map to the embedded (born-digital) route and
      return ``None`` — those pages never touch the GPU.
    * ``restart_after_pages`` (when > 0) restarts the *same* model every N
      ``infer``-bearing requests to bound the llama-server VRAM leak over long runs
      (2026-05-21 finding); it is a transparent stop()+start() of the SAME model.
    * ``close()`` stops the resident server (call it in a ``finally``).

    One GPU server is ever resident. This never starts a second server without first
    stopping the current one.

    RUNTIME-AWARE (G2). The provider is dual-runtime: when the requested model is a NATIVE
    (transformers) runner — a model NOT in the GGUF roster ``engine.config.ROSTER``, e.g.
    ``"Nemotron-Parse"`` from the dispatcher's default-OFF complex-table route — it builds an
    ``engine.native_server.NativeModelServer`` instead of the GGUF ``engine.server.ModelServer``.
    Both classes expose the SAME ``start()/infer()/stop()`` shape, and the resident server is
    keyed by ``(model, runtime)`` so a GGUF and a native model of (hypothetically) the same name
    never collide in the cache. The native import is LAZY (inside :meth:`_start`), so a pure
    GGUF run never imports torch/transformers plumbing.

    CROSS-RUNTIME SINGLE-LAUNCH. ``NativeModelServer.start()`` refuses to load while a GGUF
    ``llama-server.exe`` is resident (its preflight IS the cross-runtime guard). The existing
    "stop the current server, then start the new one" sequence in :meth:`_start` already
    enforces this in BOTH directions: switching GGUF -> native first ``.stop()``\\s the GGUF
    ``ModelServer`` (reaping its ``llama-server.exe`` so the native preflight passes), and
    switching native -> GGUF first ``.stop()``\\s the ``NativeModelServer`` (PID-scoped reap of
    its ``.venv-native`` worker, freeing the VRAM). ONE resident model at a time, always, across
    both runtimes — no second server is ever started before the current one is stopped.
    """

    def __init__(self, logs_dir: str | Path, restart_after_pages: int = 0,
                 describer_model: Optional[str] = None, parallel: int = 1, ctx: int = 0,
                 *, table_ctx_size: int = 0, structural_model: Optional[str] = None) -> None:
        """Build a provider that writes per-model server logs under ``logs_dir``.

        Args:
            logs_dir: directory for ``server_<model>.log`` files (created if missing).
            restart_after_pages: if > 0, transparently restart the resident model
                after this many requests (VRAM-leak guard). 0 disables the guard.
            describer_model: the configured figure-describer VLM. When a pipeline asks
                for the :data:`_DESCRIBER_SENTINEL` (``"__describer__"``) the provider
                substitutes this model; if it is falsy the request resolves to ``None``
                (honest: figures stay undescribed in PASS A rather than crashing — PASS B
                still owns figure description with the describer as the sole resident model).
        """
        self._logs = Path(logs_dir)
        self._logs.mkdir(parents=True, exist_ok=True)
        self._restart_after_pages = int(restart_after_pages)
        self._describer_model = describer_model or None
        self._parallel = max(1, int(parallel))   # HL2 GPU throughput: decode slots
        self._ctx = max(0, int(ctx))              # HL2 GPU throughput: total server ctx
        # econ-table GLM big-ctx launch. When the model being launched is the
        # structural (table) model, launch it with table_ctx_size (-c, e.g. 32768) instead of the
        # roster default, so the big-context econ-table route has room for the prompt+image+24k-token
        # decode (paired with #2/#7's raised output cap). ctx is a per-server-LAUNCH knob, so the
        # right place to size it is here at server construction. 0 / no structural_model => unchanged.
        # ROLLBACK: cfg["table_ctx_size"]=0 (provider falls back to self._ctx for every model).
        self._table_ctx_size = max(0, int(table_ctx_size))
        self._structural_model = structural_model or None
        self._cur: Optional[str] = None
        # Runtime of the resident model — the second half of the (model, runtime) cache key
        # (G2). Derived from the model name (native models are absent from the GGUF roster), so
        # one model name maps to exactly one runtime; recorded explicitly for observability and
        # so the resident server is unambiguously keyed by BOTH dimensions.
        self._cur_runtime: Optional[str] = None
        self._srv = None
        self._since_restart = 0
        self.swap_count = 0  # number of model LOADS (observability for the battery)

    @property
    def resident_key(self) -> Optional[tuple[str, str]]:
        """The ``(model, runtime)`` key of the currently resident server, or ``None``."""
        if self._cur is None:
            return None
        return (self._cur, self._cur_runtime or _RUNTIME_LLAMACPP)

    def __call__(self, model: Optional[str]):
        """Return the started server for ``model`` (or ``None`` for the embedded route).

        Starts ``model`` on first use; stops the current server and starts the new one
        only when ``model`` differs from the resident one. Honours
        ``restart_after_pages`` by restarting the SAME model every N requests.

        The figure-describer sentinel (``"__describer__"``) is resolved to the configured
        :attr:`_describer_model`; with no describer configured it returns ``None`` (the
        figure path then degrades to a thin placeholder that PASS B fills, never a crash).
        Resolving the sentinel HERE (rather than letting ``ModelServer("__describer__")``
        raise ``KeyError`` mid-swap) is critical: the old behaviour stopped the resident
        extractor and then raised before loading anything, leaving the provider with a
        dead server but ``_cur`` still pointing at the extractor — so every subsequent
        same-model request returned that dead/``None`` server and the page filled with
        ``[PENDING_VLM_EXTRACTION]`` placeholders (the B5 MODE B regression).

        Args:
            model: roster model name, the describer sentinel, or a falsy / ``"pymupdf"``
                value for born-digital pages (which return ``None`` and never load a model).

        Returns:
            A started ``ModelServer`` for ``model``, or ``None`` for the embedded /
            unconfigured-describer route.
        """
        if model == _DESCRIBER_SENTINEL:
            # resolve the sentinel to the configured describer (or None if unconfigured).
            model = self._describer_model
        if model in _NO_GPU_MODELS or model is None:
            return None

        if model != self._cur:
            self._start(model)
        else:
            # same model: count the request; restart periodically to bound VRAM leak.
            self._since_restart += 1
            if self._restart_after_pages and self._since_restart >= self._restart_after_pages:
                self._start(model, is_restart=True)
        return self._srv

    def _start(self, model: str, *, is_restart: bool = False) -> None:
        """Stop any resident server, then start ``model`` (one server at a time, either runtime).

        RUNTIME-AWARE: a native model (``_is_native_model(model)`` — not a GGUF roster name,
        e.g. ``"Nemotron-Parse"``) is served by an ``engine.native_server.NativeModelServer``;
        every GGUF roster model by the usual ``engine.server.ModelServer``. Both expose the same
        ``ModelServer(model, log_path, parallel=, ctx=).start()`` call shape, so the construction
        differs only in the class chosen. The ``native_server`` import is LAZY (done only on the
        native branch) so a pure GGUF run never imports torch/transformers plumbing.

        CROSS-RUNTIME single-launch: the ``stop()`` below runs FIRST, regardless of which runtime
        the resident server was, so switching GGUF<->native always reaps the current model before
        the new one starts. This is what lets ``NativeModelServer.start()``'s "zero llama-server"
        preflight pass when swapping GGUF -> native (the GGUF ``llama-server.exe`` has already been
        ``.stop()``\\ed), and frees the native worker's VRAM when swapping native -> GGUF. One
        resident model at a time, across both runtimes.

        On a load failure (unknown roster name, server never becomes ready, native preflight
        refusing while a GGUF server is somehow still resident, etc.) the provider is reset to the
        no-resident state (``_srv=None``, ``_cur=None``) so a later request RE-attempts the load
        instead of treating the dead model as resident and handing back a stale/``None`` server.
        The exception still propagates to :func:`hopperline.pipelines._common.get_server`, which
        swallows it and falls back to the placeholder path — but only for THIS request.
        """
        if self._srv is not None:
            try:
                self._srv.stop()
            except Exception:
                pass
            self._srv = None
        # Once the resident server is stopped we no longer hold _cur's model; clear it so a
        # failed start below cannot leave _cur pointing at a now-dead model. (CROSS-RUNTIME:
        # the stop above already reaped the prior runtime's process, so the native preflight /
        # GGUF port is now clear for whichever runtime we start next.)
        self._cur = None
        self._cur_runtime = None
        log_path = self._logs / f"server_{model}.log"
        if _is_native_model(model):
            # G2 NATIVE runtime — lazy import keeps torch/transformers off the GGUF-only path.
            from engine.native_server import NativeModelServer
            self._srv = NativeModelServer(
                model, log_path, parallel=self._parallel, ctx=self._ctx
            ).start()
            self._cur_runtime = _RUNTIME_NATIVE
        else:
            from engine.server import ModelServer
            # the structural (table) model gets the bigger econ-table launch
            # ctx (-c) so the big-context table route fits prompt+image+long decode; every other
            # GGUF model keeps the normal self._ctx. table_ctx_size 0 / no structural_model -> self._ctx.
            launch_ctx = self._ctx
            if (self._table_ctx_size and self._structural_model
                    and model == self._structural_model):
                launch_ctx = max(self._ctx, self._table_ctx_size)
            self._srv = ModelServer(
                model, log_path, parallel=self._parallel, ctx=launch_ctx
            ).start()
            self._cur_runtime = _RUNTIME_LLAMACPP
        self._cur = model
        self._since_restart = 0
        if not is_restart:
            self.swap_count += 1

    def close(self) -> None:
        """Stop the resident server (idempotent; safe to call in a ``finally``).

        Runtime-agnostic: both ``ModelServer`` and ``NativeModelServer`` expose ``.stop()``
        with a PID-scoped reap, so this frees whichever runtime is resident.

        LEAK FIX (2026-06-04): the prior implementation swallowed any ``stop()`` exception
        silently and nulled ``_srv`` regardless — so a ``NativeModelServer`` whose ``.stop()``
        raised (e.g. the worker pipe deadlocked mid-load) left its ``.venv-native`` worker
        (and ~31 GB of VRAM) orphaned, with no second chance to reap it. We now PID-reap the
        underlying subprocess directly as a backstop if ``stop()`` did not exit it, so the
        resident server's process is gone before ``close()`` returns. Still PID-scoped — never
        a blanket python/llama-server kill — so a coexisting server is untouched.
        """
        srv = self._srv
        if srv is not None:
            try:
                srv.stop()
            except Exception:
                pass
            # Backstop: confirm the underlying process actually exited; PID-reap if not.
            # Both ModelServer and NativeModelServer expose `.proc` (the spawned subprocess).
            self._reap_proc(getattr(srv, "proc", None))
            self._srv = None
        self._cur = None
        self._cur_runtime = None

    @staticmethod
    def _reap_proc(proc) -> None:
        """PID-scoped backstop reap of a server's own subprocess if ``.stop()`` left it alive.

        Terminates ONLY ``proc`` and its child tree (``taskkill /T``) — never a blanket kill —
        so a leaked llama-server / native worker is guaranteed gone (VRAM freed) even when the
        owning server's ``.stop()`` raised before reaping it. ``None`` / already-dead is a no-op.
        """
        if proc is None:
            return
        try:
            if proc.poll() is not None:
                return
        except Exception:
            return
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            import subprocess as _sp
            try:
                _sp.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
            except Exception:
                pass


class _NullProvider:
    """A :data:`pipelines.ServerProvider` that NEVER supplies a GPU model.

    Always returns ``None`` (the extractor's placeholder path). Used to preserve the
    legacy CPU-safe ``hopperline run`` behaviour when no extractor is configured: born-
    digital pages still extract from the text layer, and scanned/VLM pages emit a
    ``[PENDING_VLM_EXTRACTION]`` placeholder rather than spinning up the GPU.
    """

    swap_count = 0

    def __call__(self, model: Optional[str]):
        """Return ``None`` for any model (no GPU server is ever started)."""
        return None

    def close(self) -> None:
        """No-op (nothing to stop)."""
        return None


# --------------------------------------------------------------------------- #
# per-doc block persistence (between passes)
# --------------------------------------------------------------------------- #
def _blocks_path(floor: str, doc_id: str) -> Path:
    return Path(floor) / "Processing" / doc_id / "blocks.json"


def _is_doc_complete(floor: str, doc_id: str) -> bool:
    """Check if a doc is already fully extracted (blocks.json exists).

    This enables doc-level resume: a doc with blocks.json has completed
    extraction and can be skipped entirely, avoiding expensive re-intake
    (page rasterization). Used by extract_document before calling intake_pdf.
    """
    return _blocks_path(floor, doc_id).exists()


def _load_manifest(floor: str, doc_id: str) -> Optional[DocManifest]:
    """Load a persisted manifest if it exists (for doc-level resume)."""
    p = Path(floor) / "Processing" / doc_id / "manifest.json"
    if not p.exists():
        return None
    return DocManifest(**json.loads(p.read_text(encoding="utf-8")))


def _load_assessments(floor: str, doc_id: str) -> list[PageAssessment]:
    """Load persisted per-page assessments if they exist (for doc-level resume).

    Returns an empty list if the assess dir doesn't exist (shouldn't happen if
    blocks.json exists, but we tolerate it).
    """
    from .schema import PageAssessment
    assess_dir = Path(floor) / "Processing" / doc_id / "assess"
    if not assess_dir.is_dir():
        return []
    assessments: list[PageAssessment] = []
    for f in sorted(assess_dir.glob("p*.json")):
        raw = json.loads(f.read_text(encoding="utf-8"))
        assessments.append(PageAssessment(**raw))
    return assessments


def _persist_blocks(floor: str, doc_id: str, blocks_by_page: dict[int, list[ContentBlock]]) -> None:
    serial = {str(k): [b.to_dict() for b in v] for k, v in blocks_by_page.items()}
    _blocks_path(floor, doc_id).write_text(
        json.dumps(serial, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _load_blocks(floor: str, doc_id: str) -> dict[int, list[ContentBlock]]:
    p = _blocks_path(floor, doc_id)
    if not p.exists():
        return {}
    raw = json.loads(p.read_text(encoding="utf-8"))
    return {int(k): [ContentBlock(**b) for b in v] for k, v in raw.items()}


# --------------------------------------------------------------------------- #
# per-PAGE block store (resume backbone — survives a kill mid-document)
# --------------------------------------------------------------------------- #
# `blocks.json` is written only once, after a whole doc finishes — useless if a
# large scanned book is killed mid-extraction (the 600s foreground window). The
# per-page store below persists each page the INSTANT it is finalized, so the next
# run loads the done pages and skips re-extracting them. Used by mode C (the frozen
# production pipeline); modes A/B re-run fully (acceptable — not the production path).
def _page_blocks_dir(floor: str, doc_id: str) -> Path:
    return Path(floor) / "Processing" / doc_id / "pages_blocks"


def _save_page_blocks(floor: str, doc_id: str, page_idx: int,
                      blocks: list[ContentBlock], conf: float) -> None:
    """Atomically persist ONE finalized page's blocks + confidence (tmp + os.replace)."""
    import os as _os
    d = _page_blocks_dir(floor, doc_id)
    d.mkdir(parents=True, exist_ok=True)
    payload = {"conf": float(conf), "blocks": [b.to_dict() for b in blocks]}
    tmp = d / f"p{page_idx:04d}.json.tmp"
    dst = d / f"p{page_idx:04d}.json"
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    _os.replace(tmp, dst)


# Flag-guarded (flag HOPPER_PASS1_PERSIST=1, default OFF): pass-1 PROVISIONAL page store. Pass 1 holds every
# page's cheap-read blocks in memory until pass 2 finalizes them, so a pass-2 failure or a kill loses the whole pass-1 run
# (measured: 5 h on a 787-page volume). With the flag, each pass-1 page is written the instant it is
# produced to Processing/<doc>/pages_blocks_p1/ and reloaded on resume so pass 1 skips it; pass 2 still runs over it.
def _page1_blocks_dir(floor: str, doc_id: str) -> Path:
    return Path(floor) / "Processing" / doc_id / "pages_blocks_p1"


def _save_page1_blocks(floor: str, doc_id: str, page_idx: int, blocks: list[ContentBlock]) -> None:
    """Atomically persist ONE provisional pass-1 page (tmp + os.replace)."""
    import os as _os
    d = _page1_blocks_dir(floor, doc_id)
    d.mkdir(parents=True, exist_ok=True)
    payload = {"blocks": [b.to_dict() for b in blocks]}
    tmp = d / f"p{page_idx:04d}.json.tmp"
    dst = d / f"p{page_idx:04d}.json"
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    _os.replace(tmp, dst)


def _load_page1_blocks(floor: str, doc_id: str) -> tuple[set[int], dict[int, list[ContentBlock]]]:
    """Load every provisional pass-1 page a prior run wrote. Corrupt rows are ignored (re-extracted)."""
    d = _page1_blocks_dir(floor, doc_id)
    done: set[int] = set()
    blocks: dict[int, list[ContentBlock]] = {}
    if not d.is_dir():
        return done, blocks
    for f in sorted(d.glob("p*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
            idx = int(f.stem[1:])
            blocks[idx] = [ContentBlock(**b) for b in raw.get("blocks", [])]
            done.add(idx)
        except Exception:
            continue
    return done, blocks


def _load_page_blocks(floor: str, doc_id: str
                      ) -> tuple[set[int], dict[int, list[ContentBlock]], dict[int, float]]:
    """Load every page a prior (possibly killed) run finalized.

    Returns ``(done_idxs, blocks_by_page, conf_by_page)``. A page present here is
    final and is skipped on resume. Corrupt/half-written rows are ignored (re-extracted).
    """
    d = _page_blocks_dir(floor, doc_id)
    done: set[int] = set()
    blocks: dict[int, list[ContentBlock]] = {}
    conf: dict[int, float] = {}
    if not d.is_dir():
        return done, blocks, conf
    for f in sorted(d.glob("p*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
            idx = int(f.stem[1:])
            blocks[idx] = [ContentBlock(**b) for b in raw.get("blocks", [])]
            conf[idx] = float(raw.get("conf", 0.95))
            done.add(idx)
        except Exception:
            continue
    return done, blocks, conf


def _load_assessments(floor: str, doc_id: str) -> list[PageAssessment]:
    d = Path(floor) / "Processing" / doc_id / "assess"
    out: list[PageAssessment] = []
    if d.is_dir():
        for f in sorted(d.glob("p*.json")):
            out.append(PageAssessment.from_dict(json.loads(f.read_text(encoding="utf-8"))))
    return out


def _backfill_doc_language(m: DocManifest, blocks_by_page: dict[int, list[ContentBlock]]) -> None:
    """Set ``m.languages`` from extracted text when assessment left it empty.

    SCANNED docs have no text layer at assess time, so the assessor's language
    station gets no input and ``m.languages == []`` (2026-05-23 finding: Cyrillic
    routing never fired on a Russian scan for exactly this reason). Once PASS A has
    produced text we DO have a sample, so backfill the doc-level language here —
    non-circular (uses text we already extracted) and CPU-cheap. No-op when the
    manifest already carries a language (born-digital / text-layer docs).

    Note: this corrects metadata/reporting and feeds LATER passes; it does not
    re-route the first extraction pass (the prompt-invariant ``dots.ocr`` default
    already handles every script, so a 2-pass re-route is not warranted now).
    """
    if m.languages:
        return
    texts: list[str] = []
    for blocks in blocks_by_page.values():
        page_text = " ".join((b.text or "") for b in blocks if getattr(b, "text", None))
        if page_text.strip():
            texts.append(page_text)
    if not texts:
        return
    try:
        from .assess.language import detect_doc_languages
        langs = detect_doc_languages(texts)
    except Exception:
        return
    if langs:
        m.languages = langs


# --------------------------------------------------------------------------- #
# stages
# --------------------------------------------------------------------------- #
def _append_review_row(floor, doc_id: str, page_idx: int, confidence: float, reason: str) -> None:
    """append one row to the floor-level page review queue
    (``<floor>/_REVIEW_QUEUE.csv``, header ``doc_id,page_idx,confidence,reason`` — the same file
    mode_c writes ``native_route_failed`` rows to). Fail-safe: never raises."""
    try:
        p = Path(floor) / "_REVIEW_QUEUE.csv"
        new = not p.exists()
        with p.open("a", encoding="utf-8", newline="") as fh:
            if new:
                fh.write("doc_id,page_idx,confidence,reason\n")
            fh.write(f"{doc_id},{page_idx},{confidence:.2f},{reason}\n")
    except Exception as exc:  # pragma: no cover - bookkeeping must never break extraction
        print(f"    [WARN] review-queue append failed for {doc_id}: {exc}")


def _route_sorted_models(
    assessments: list[PageAssessment], cfg: dict
) -> list[str]:
    """Collect the distinct VLM model names a doc's pages need, in swap-minimising order.

    Builds each page's :class:`~hopperline.schema.WorkOrder` and gathers the de-duplicated
    GPU model names (born-digital / ``embedded_text`` pages need NO model and are
    skipped). The order is first-seen across the pages, which the dispatcher already
    emits coherently (default-prose pages share ``dots.ocr``, table/equation/cyrillic
    specialists cluster), so the :class:`_SwapProvider` loads each model once and serves
    all its pages before a single swap.
    """
    wanted: list[str] = []
    for pa in assessments:
        wo = _dispatch.make_work_order(pa, cfg=cfg)
        if wo.route == _EMBEDDED_ROUTE or wo.model in _NO_GPU_MODELS:
            continue
        if wo.model not in wanted:
            wanted.append(wo.model)
    return wanted


def extract_document(
    pdf_path: str,
    floor: str,
    backend: LayoutBackend,
    db_path: str,
    dpi: int = 200,
    limit_pages: Optional[int] = None,
    server=None,
    *,
    provider: Optional["_SwapProvider"] = None,
    pipeline_mode: str = "A",
    cfg_extra: Optional[dict] = None,
    skip_extraction_complete_docs: bool = False,
) -> tuple[DocManifest, list[PageAssessment]]:
    """PASS A for one doc: intake + assess + dispatch + extract; persist blocks.json.

    Two extraction paths:

    * **provider path (per-page model routing).** When ``provider`` is given, PASS A
      collects the doc's distinct VLM models in route-sorted order, marks pages
      ``EXTRACTING``/``EXTRACTED`` for resumability, and delegates the per-page/region
      work to :func:`hopperline.pipelines.run_pipeline` (mode ``pipeline_mode``). The
      provider keeps ONE GPU server resident and swaps it only when the model changes,
      so each page is extracted by the model its work order routed it to.
    * **legacy server path (behaviour-preserving).** When ``provider`` is ``None`` the
      old single-fixed-``server`` loop runs (``extract.extract_page`` per page), so a
      caller that still passes one started ``server`` keeps today's behaviour exactly.

    Args:
        pdf_path: source PDF path.
        floor: factory-floor root.
        backend: layout backend for the assessor.
        db_path: per-page state DB path.
        dpi: render DPI.
        limit_pages: optional cap on pages assessed.
        server: legacy single started ``ModelServer`` (used only when ``provider`` is None).
        provider: a :class:`_SwapProvider` (route-sorted per-page model routing). When
            given, ``server`` is ignored and ``run_pipeline`` drives extraction.
        pipeline_mode: pipeline mode ``"A"`` | ``"B"`` | ``"C"`` (provider path only).
        cfg_extra: extra pipeline ``cfg`` keys merged on top of the doc-language hint
            (e.g. champion overrides / gate thresholds for modes B/C).
        skip_extraction_complete_docs: L2 resume efficiency. When ``True``, docs with
            ``blocks.json`` (fully extracted) skip all processing and return immediately.

    Returns:
        ``(manifest, assessments)``. Blocks are persisted to ``Processing/<doc_id>/blocks.json``.
    """
    # ---- Doc-level resume check: skip fully-extracted docs before intake ----
    # L2 (resume efficiency): When skip_extraction_complete_docs=True, check if
    # blocks.json exists (the final output of PASS A extraction). If yes, load the
    # manifest and assessments directly instead of re-running intake/assess/extract.
    # This avoids expensive re-intake (page rasterization) for docs already complete.
    # First, compute the doc_id by md5 (same logic as intake_pdf):
    from .intake import compute_md5
    from hopperline import catalog as _catalog
    pdf_path_obj = Path(pdf_path)
    md5 = compute_md5(pdf_path_obj)
    doc_id = _catalog.next_doc_id(floor, md5)

    # L2: Doc-level resume (conditional on flag)
    if skip_extraction_complete_docs and _is_doc_complete(floor, doc_id):
        m = _load_manifest(floor, doc_id)
        if m is None:
            # Shouldn't happen if blocks.json exists, but tolerate corruption
            print(f"    [WARN] {doc_id}: blocks.json exists but manifest load failed, re-processing")
        else:
            assessments = _load_assessments(floor, doc_id)
            if assessments:
                print(f"    [resume doc] {doc_id}: fully extracted, skipping intake/extract")
                return m, assessments
            # Fallback: blocks.json exists but no assessments (partial state), continue
            print(f"    [WARN] {doc_id}: blocks.json exists but no assessments, re-processing")

    # Check if intake/assess already done (pages/ and assess/ exist). This handles
    # the case where a previous run completed intake+assess but hung during extraction
    # (e.g., ZON-0005). This resume path is always active (not conditional on flag).
    doc_dir = Path(floor) / "Processing" / doc_id
    pages_dir = doc_dir / "pages"
    assess_dir = doc_dir / "assess"
    manifest_path = doc_dir / "manifest.json"
    intake_assess_resumed = False

    if pages_dir.exists() and assess_dir.exists() and manifest_path.exists():
        # Intake+assess complete, load manifest and assessments directly
        try:
            m = DocManifest(**json.loads(manifest_path.read_text(encoding="utf-8")))
            assessments = _load_assessments(floor, doc_id)
            if assessments:
                print(f"    [resume doc] {doc_id}: intake+assess complete, loading from disk")
                intake_assess_resumed = True
            else:
                # Fallback to full intake if assessments loading failed
                print(f"    [WARN] {doc_id}: pages/assess exist but no assessments loaded, re-intaking")
                m = intake_pdf(str(pdf_path), str(floor), dpi=dpi)
        except Exception as e:
            # Corrupted state, re-intake
            print(f"    [WARN] {doc_id}: failed to load manifest ({e}), re-intaking")
            m = intake_pdf(str(pdf_path), str(floor), dpi=dpi)
    else:
        # Full intake needed
        m = intake_pdf(str(pdf_path), str(floor), dpi=dpi)

    # If we didn't resume intake+assess, we need to run assess
    if not intake_assess_resumed:
        src = (m.stats or {}).get("source_path", str(pdf_path))
        m, assessments = assess_document(m, str(floor), backend=backend,
                                         limit_pages=limit_pages, state_db=db_path)
    else:
        # Resumed from disk: get source path from manifest stats
        src = (m.stats or {}).get("source_path", str(pdf_path))

    doc_lang = m.languages[0]["lang"] if m.languages else None
    cfg: dict = {"doc_language": doc_lang} if doc_lang else {}
    if cfg_extra:
        cfg.update(cfg_extra)

    if provider is None:
        # ---- legacy single-server path (behaviour-preserving) ---------------- #
        blocks_by_page: dict[int, list[ContentBlock]] = {}
        for pa in assessments:
            wo = _dispatch.make_work_order(pa, cfg=cfg)
            _state.upsert_page(db_path, m.doc_id, pa.page_idx, "EXTRACTING",
                               meta={"route": wo.route, "model": wo.model})
            blocks_by_page[pa.page_idx] = _extract.extract_page(wo, pa, pdf_path=src, server=server)
            _state.upsert_page(db_path, m.doc_id, pa.page_idx, "EXTRACTED")
        _backfill_doc_language(m, blocks_by_page)
        _persist_blocks(floor, m.doc_id, blocks_by_page)
        m.pipeline = m.pipeline or pipeline_mode
        return m, assessments

    # ---- provider path: per-page model routing via run_pipeline -------------- #
    # Plan the model set (route-sorted) and PRE-WARM the provider with the first model
    # so it loads once and serves all its pages before any swap (minimal swaps). The
    # provider holds ONE GPU server at a time; run_pipeline then asks for each page's
    # model, swapping only when the model changes.
    wanted = _route_sorted_models(assessments, cfg)
    if wanted and hasattr(provider, "__call__"):
        # Retry protocol for GPU warm-up (2026-06-15): DocLayout-YOLO NCCL timeout
        # on large pages can hang the provider warm-up indefinitely. Use multiprocessing
        # timeout wrapper to detect hangs and retry. Falls back to skipping doc if all
        # retries fail.
        # See: https://github.com/opendatalab/DocLayout-YOLO/issues/22
        try:
            print(f"    [warm-up] provider: loading {wanted[0]} (180s timeout, 2 retries)...")
            # Wrap provider call with timeout (3 min) and retries (2 attempts)
            server = call_with_timeout_sync(
                func=provider,
                args=(wanted[0],),
                timeout=180.0,  # 3 minutes for warm-up
                retries=3  # Total 3 attempts (1 initial + 2 retries)
            )
        except Exception as e:
            # Provider warm-up failed (timeout, CUDA error, NCCL hang, etc.)
            print(f"    [WARN] provider warm-up failed for {m.doc_id}: {e}")
            # a NATIVE-runtime warm-up failure (e.g. `.venv-native`
            # absent) must not skip the whole document. Re-route this doc with the documented
            # rollback (complex_table_route=False -> spanning tables fall back to the GGUF
            # structural model) and warm up once more; record the fallback in stats and the
            # page-level review queue. Only if that ALSO fails is the doc skipped — and then
            # with a queue row + stats marker, never silently. Rollback: delete this block.
            fell_back = False
            try:
                if _is_native_model(wanted[0]):
                    native_model = wanted[0]
                    cfg2 = dict(cfg)
                    cfg2["complex_table_route"] = False
                    wanted2 = _route_sorted_models(assessments, cfg2)
                    if wanted2 and not _is_native_model(wanted2[0]):
                        print(f"    [fallback] {m.doc_id}: native {native_model} unavailable -> "
                              f"re-routing with complex_table_route=False (first model {wanted2[0]})")
                        server = call_with_timeout_sync(func=provider, args=(wanted2[0],),
                                                        timeout=180.0, retries=2)
                        cfg = cfg2
                        wanted = wanted2
                        m.stats["native_fallback"] = f"{native_model}->{wanted2[0]}"
                        _append_review_row(floor, m.doc_id, -1, 0.0,
                                           f"native_warmup_failed:{native_model}->{wanted2[0]}")
                        fell_back = True
            except Exception as e2:
                print(f"    [WARN] fallback warm-up also failed for {m.doc_id}: {e2}")
            if not fell_back:
                print(f"    [WARN] skipping extraction for {m.doc_id} and continuing...")
                m.stats["extract_skipped"] = f"provider_warmup_failed:{e}"[:300]
                _append_review_row(floor, m.doc_id, -1, 0.0, "extract_skipped:provider_warmup_failed")
                return m, []  # Return early: no extraction for this doc

    # ---- page-level resume: load the pages a prior (possibly killed) run finalized ----
    # Only the remaining pages are marked EXTRACTING and re-extracted; the rest are loaded
    # from the per-page store and skipped. `_on_page_done` persists each page the instant
    # the pipeline finalizes it, so a kill mid-book never loses completed pages.
    done_pages, pre_blocks, pre_conf = _load_page_blocks(str(floor), m.doc_id)
    todo = [pa for pa in assessments if pa.page_idx not in done_pages]
    if done_pages:
        print(f"    [resume] {m.doc_id}: {len(done_pages)} page(s) done, {len(todo)} remaining")
    for pa in todo:
        wo = _dispatch.make_work_order(pa, cfg=cfg)
        _state.upsert_page(db_path, m.doc_id, pa.page_idx, "EXTRACTING",
                           meta={"route": wo.route, "model": wo.model})

    def _on_page_done(page_idx: int, blocks: list[ContentBlock], conf: float) -> None:
        _save_page_blocks(str(floor), m.doc_id, page_idx, blocks, conf)
        _state.upsert_page(db_path, m.doc_id, page_idx, "EXTRACTED")

    resume = {"done": done_pages, "blocks": pre_blocks, "conf": pre_conf,
              "on_page_done": _on_page_done}
    if _os_env.get("HOPPER_PASS1_PERSIST", "") == "1":  # provisional pass-1 store
        _p1_done, _p1_blocks = _load_page1_blocks(str(floor), m.doc_id)
        _p1_done -= set(done_pages)

        def _on_page1_done(page_idx: int, blocks: list[ContentBlock]) -> None:
            _save_page1_blocks(str(floor), m.doc_id, page_idx, blocks)

        resume.update({"p1_done": _p1_done, "p1_blocks": _p1_blocks, "on_page1_done": _on_page1_done})
    blocks_by_page = _pipelines.run_pipeline(
        pipeline_mode,
        assessments,
        server_provider=provider,
        floor=str(floor),
        doc_id=m.doc_id,
        src_pdf=src,
        cfg=cfg,
        resume=resume,
    )

    for pa in assessments:
        if pa.page_idx in blocks_by_page:
            _state.upsert_page(db_path, m.doc_id, pa.page_idx, "EXTRACTED")
    _backfill_doc_language(m, blocks_by_page)
    _persist_blocks(floor, m.doc_id, blocks_by_page)
    m.pipeline = pipeline_mode
    return m, assessments


def describe_document(manifest: DocManifest, floor: str, server, db_path: Optional[str] = None,
                      figdesc_v2: bool = False) -> int:
    """PASS B for one doc: crop + describe figure regions, replacing thin figure
    blocks with rich described ones. Returns the number of figure blocks written.

    when ``figdesc_v2`` is True the describer uses the FIGURE_DESC v2
    schema prompt and emits a structured JSON figure record into each figure block's ``data``
    (the prose ``description`` is kept populated for backward-compat). Default-OFF = legacy prose.
    """
    assessments = _load_assessments(floor, manifest.doc_id)
    blocks_by_page = _load_blocks(floor, manifest.doc_id)
    out_dir = Path(floor) / "Outputs" / manifest.doc_id / "figures"
    n = 0
    for pa in assessments:
        if not pa.has_figures:
            continue
        # chart_extractor=server: chart-class regions get a 2nd pass with the frozen A2
        # prompt on the ALREADY-LOADED describe server (no extra GPU load). For
        # champion-grade chart numbers, deploy with describe_model=Qwen3.6-VL-REAP (the
        # A2 chart champion, validated to reproduce nMAE ~0.0008 via the same wrapper).
        fig_blocks = _describe.describe_page(pa, server, str(out_dir), chart_extractor=server,
                                             figdesc_v2=figdesc_v2)
        if not fig_blocks:
            continue
        existing = blocks_by_page.get(pa.page_idx, [])
        kept = [b for b in existing if b.type not in _FIG_TYPES]
        blocks_by_page[pa.page_idx] = kept + fig_blocks
        n += len(fig_blocks)
    _persist_blocks(floor, manifest.doc_id, blocks_by_page)
    return n


def assemble_from_disk(manifest: DocManifest, floor: str,
                       crossfoot_queue: bool = False) -> DocManifest:
    """PASS C for one doc: load blocks.json -> content_list / markdown / tables / HDARP.

    ``crossfoot_queue`` (default-OFF) runs the C1 table cross-foot
    validators over the emitted CSVs and appends ranked flags to ``Outputs/_REVIEW_QUEUE.csv``
    (soft flags; never mutates output)."""
    blocks_by_page = _load_blocks(floor, manifest.doc_id)
    fm = _assemble.assemble_document(manifest, blocks_by_page, str(floor),
                                     crossfoot_queue=crossfoot_queue)
    try:
        _catalog.set_status(str(floor), fm.doc_id, fm.status)
    except Exception:
        pass
    return fm


def process_document(
    pdf_path: str,
    floor_root: str,
    backend: LayoutBackend,
    db_path: str,
    dpi: int = 200,
    limit_pages: Optional[int] = None,
    server=None,
) -> DocManifest:
    """Single-pass convenience (no figure description): extract + assemble one doc."""
    m, _ = extract_document(pdf_path, floor_root, backend, db_path,
                            dpi=dpi, limit_pages=limit_pages, server=server)
    return assemble_from_disk(m, floor_root)


# --------------------------------------------------------------------------- #
# P3.1 (PHASE 3, default-OFF) — producer/consumer CPU/GPU overlap helpers
# --------------------------------------------------------------------------- #
# The default per-doc loop runs intake+assess (CPU, layout backend) and extract (GPU) back to
# back, so while one doc's pages are extracted on the GPU the CPUs idle, and vice-versa. The
# overlap path below splits the CPU PREP (intake + assess) from the GPU EXTRACT so the prep of
# doc N+1 runs on a producer thread WHILE doc N extracts on the main thread. The layout backend
# is only ever called by the single producer thread (serial), and the GPU is only ever driven by
# the main thread (one resident model) — so the single-resident-model + thread-safety invariants
# hold. ROLLBACK: pipeline_overlap=False (these helpers are never called).
def _prep_document(pdf_path: str, floor: str, backend: LayoutBackend, db_path: str,
                   dpi: int, limit_pages: Optional[int], cfg_extra: dict) -> dict:
    """CPU producer stage for ONE doc: intake + assess (no GPU). Returns a prep bundle.

    Mirrors the head of :func:`extract_document` exactly (intake -> assess -> doc-language cfg)
    so the overlap path and the sequential path produce identical assessments.
    """
    m = intake_pdf(str(pdf_path), str(floor), dpi=dpi)
    src = (m.stats or {}).get("source_path", str(pdf_path))
    m, assessments = assess_document(m, str(floor), backend=backend,
                                     limit_pages=limit_pages, state_db=db_path)
    doc_lang = m.languages[0]["lang"] if m.languages else None
    cfg: dict = {"doc_language": doc_lang} if doc_lang else {}
    if cfg_extra:
        cfg.update(cfg_extra)
    return {"manifest": m, "assessments": assessments, "src": src, "cfg": cfg,
            "pdf_name": Path(pdf_path).name}


def _extract_from_prep(prep: dict, floor: str, db_path: str, provider,
                       pipeline_mode: str) -> tuple[DocManifest, list[PageAssessment]]:
    """GPU consumer stage for ONE doc: extract from an already-assessed prep bundle.

    Runs the SAME provider-path extraction as :func:`extract_document`'s provider branch
    (route-sorted warm + per-page resume + run_pipeline + persist), but on a prep produced
    earlier (possibly on the producer thread). The GPU work runs on the CALLER's thread.
    """
    m = prep["manifest"]
    assessments = prep["assessments"]
    src = prep["src"]
    cfg = prep["cfg"]

    wanted = _route_sorted_models(assessments, cfg)
    if wanted and hasattr(provider, "__call__"):
        provider(wanted[0])

    done_pages, pre_blocks, pre_conf = _load_page_blocks(str(floor), m.doc_id)
    todo = [pa for pa in assessments if pa.page_idx not in done_pages]
    if done_pages:
        print(f"    [resume] {m.doc_id}: {len(done_pages)} page(s) done, {len(todo)} remaining")
    for pa in todo:
        wo = _dispatch.make_work_order(pa, cfg=cfg)
        _state.upsert_page(db_path, m.doc_id, pa.page_idx, "EXTRACTING",
                           meta={"route": wo.route, "model": wo.model})

    def _on_page_done(page_idx: int, blocks: list[ContentBlock], conf: float) -> None:
        _save_page_blocks(str(floor), m.doc_id, page_idx, blocks, conf)
        _state.upsert_page(db_path, m.doc_id, page_idx, "EXTRACTED")

    resume = {"done": done_pages, "blocks": pre_blocks, "conf": pre_conf,
              "on_page_done": _on_page_done}
    if _os_env.get("HOPPER_PASS1_PERSIST", "") == "1":  # provisional pass-1 store
        _p1_done, _p1_blocks = _load_page1_blocks(str(floor), m.doc_id)
        _p1_done -= set(done_pages)

        def _on_page1_done(page_idx: int, blocks: list[ContentBlock]) -> None:
            _save_page1_blocks(str(floor), m.doc_id, page_idx, blocks)

        resume.update({"p1_done": _p1_done, "p1_blocks": _p1_blocks, "on_page1_done": _on_page1_done})
    blocks_by_page = _pipelines.run_pipeline(
        pipeline_mode, assessments, server_provider=provider, floor=str(floor),
        doc_id=m.doc_id, src_pdf=src, cfg=cfg, resume=resume,
    )
    for pa in assessments:
        if pa.page_idx in blocks_by_page:
            _state.upsert_page(db_path, m.doc_id, pa.page_idx, "EXTRACTED")
    _backfill_doc_language(m, blocks_by_page)
    _persist_blocks(floor, m.doc_id, blocks_by_page)
    m.pipeline = pipeline_mode
    return m, assessments


# --------------------------------------------------------------------------- #
# folder driver (the full line)
# --------------------------------------------------------------------------- #
@_controlled_run
def process_folder(
    folder: str,
    floor_root: str = (__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")),
    dpi: int = 200,
    layout_backend: str = "doclayout_yolo",
    backend: Optional[LayoutBackend] = None,
    limit_pages: Optional[int] = None,
    limit_docs: Optional[int] = None,
    extractor_model: Optional[str] = None,
    describe_model: Optional[str] = None,
    pipeline_mode: str = "A",
    cfg: Optional[dict] = None,
    restart_after_pages: int = 0,
    parallel: int = 1,
    ctx: int = 0,
    table_ctx_size: int = 0,
    figdesc_v2: bool = False,
    crossfoot_queue: bool = False,
    pipeline_overlap: bool = False,
    overlap_buffer_pages: int = 2,
    skip_extraction_complete_docs: bool = False,
    incremental_emit: bool = False,
    verbose: bool = True,
    run_id: Optional[str] = None,
    progress_path: Optional[str] = None,
    input_manifest: Optional[str] = None,
    input_manifest_sha256: Optional[str] = None,
    lease_path: Optional[str] = None,
) -> list[DocManifest]:
    """Run the full line over every PDF under ``folder``.

    PASS A extracts via a route-sorted, load-once + swap :class:`_SwapProvider` (ONE
    GPU server resident at a time) and the selected ``pipeline_mode`` (A/B/C), so each
    page is extracted by the model its work order routes it to. When ``describe_model``
    is set the line runs three passes (extract -> describe -> assemble), swapping the
    resident VLM between PASS A and PASS B.

    Args:
        folder: directory of source PDFs (searched recursively).
        floor_root: factory-floor root (intake/processing/outputs live under it).
        dpi: page render DPI.
        layout_backend: assessor layout backend id (used if ``backend`` is None).
        backend: a pre-built layout backend (overrides ``layout_backend``).
        limit_pages: optional per-doc page cap.
        limit_docs: optional doc cap.
        extractor_model: default extractor VLM. ``None`` keeps the legacy no-GPU path
            (born-digital only). When set, it seeds the dispatcher's routing so scanned
            pages with no specific specialist route to this model.
        describe_model: figure/chart describer VLM (PASS B), or ``None`` to skip describe.
        pipeline_mode: ``"A"`` | ``"B"`` | ``"C"`` — the per-page/region routing strategy.
        cfg: extra pipeline ``cfg`` (champion overrides, gate thresholds, language hint)
            merged on top of each doc's auto-detected language hint.
        restart_after_pages: VRAM-leak guard passed to the :class:`_SwapProvider`.
        skip_extraction_complete_docs: L2 resume efficiency. When ``True``, docs with
            ``blocks.json`` (fully extracted) skip extraction and proceed directly to assemble.
            This avoids expensive re-intake (page rasterization) for docs already complete.
            Default ``False`` for backward compatibility.
        incremental_emit: L3 incremental per-doc emit. When ``True`` and ``describe_model``
            is set, each doc is emitted (assemble) immediately after describe instead of
            batch-at-end. Provides crash resilience: a crash only loses the current doc,
            not all previously described docs. Default ``False`` for backward compatibility.
        verbose: print per-stage progress lines.

    Returns:
        The final per-doc :class:`DocManifest` list (status ASSEMBLED).
    """
    floor = Path(floor_root)
    _fp = Path(folder)
    if _fp.is_file() and _fp.suffix.lower() == ".pdf":      # accept a single PDF or a folder
        pdfs = [_fp]
    else:
        pdfs = sorted(p for p in _fp.rglob("*") if p.suffix.lower() == ".pdf")
    if limit_docs:
        pdfs = pdfs[:limit_docs]
    if backend is None:
        backend = get_backend(layout_backend)
    db_path = str(floor / "_state.db")
    _state.init(db_path)
    logs = floor / "_runtime" / "logs"
    logs.mkdir(parents=True, exist_ok=True)

    # ---- L4 + crash resilience: install signal handlers ----
    _setup_signal_handlers()

    # ---- L5: initialize progress heartbeat ----
    _init_progress(str(floor), len(pdfs))

    def _log(msg: str) -> None:
        if verbose:
            print(msg)

    manifests: list[DocManifest] = []

    # Seed the dispatcher's default-route model from `extractor_model` so scanned pages
    # with no specialist route use the requested extractor (route-aware, not a global swap).
    cfg_extra: dict = dict(cfg or {})
    # HL2: when per-region routing is active (cfg carries structural_model), dispatch governs the
    # model per route — do NOT auto-pin a global default_model (it would clobber structural routing).
    # Only seed default_model for legacy/battery runs that don't use HL2 per-region routing.
    if extractor_model and "structural_model" not in cfg_extra:
        cfg_extra.setdefault("default_model", extractor_model)

    # ---- PASS A: extract (route-sorted load-once + swap provider) ----
    # CPU-safe preservation: with NO extractor configured and a plain MODE A run, keep
    # the old `server=None` behaviour (scanned/VLM pages emit a [PENDING_VLM_EXTRACTION]
    # placeholder, no GPU is spun up). Any extractor / non-A mode / cfg uses the live
    # load-once + swap provider.
    want_gpu = bool(extractor_model) or pipeline_mode != "A" or bool(cfg)
    if want_gpu:
        # Pass the describer to the provider so a pipeline that asks for the figure-describer
        # sentinel ("__describer__") resolves to a real model instead of KeyError-ing mid-swap.
        # (MODE B defers actual figure description to PASS B to avoid extractor<->describer
        # thrashing within a page — see mode_b._describe_figures — so during PASS A the
        # sentinel typically resolves but is not requested; the resolution is the safety net.)
        # pass the structural (table) model + its big launch ctx so GLM-OCR
        # is launched at table_ctx_size (-c 32768) for the econ-table route; every other model
        # keeps the normal ctx. cfg_extra carries structural_model (threaded by cli.py / HL2).
        _structural = (cfg_extra.get("structural_model") if cfg_extra else None)
        provider: object = _SwapProvider(logs, restart_after_pages=restart_after_pages,
                                         describer_model=(describe_model or None),
                                         parallel=parallel, ctx=ctx,
                                         table_ctx_size=table_ctx_size,
                                         structural_model=_structural)
        _log(f"[PASS A] pipeline_mode={pipeline_mode} "
             f"extractor='{extractor_model or '(routed)'}' (load-once + swap) ...")
    else:
        provider = _NullProvider()  # CPU stub path (no GPU), preserves legacy run
    # `final` collects fully-assembled manifests. When NO describer is configured we assemble
    # each doc IMMEDIATELY after its extraction (interleaved) so every book is fully ASSEMBLED
    # before the next one starts: incremental progress, crash-resilient (a kill keeps finished
    # books' outputs + catalog ASSEMBLED status), and doc-level resume works. The batched
    # extract->describe->assemble path is kept ONLY when a describer is set, to avoid
    # extractor<->describer model thrashing across the run.
    final: list[DocManifest] = []
    interleave_assemble = not describe_model
    # P3.1 (default-OFF): doc-level CPU/GPU overlap is only safe+useful on the interleaved
    # (no-describer) production path — it overlaps the CPU prep (intake+assess) of the next doc
    # with the GPU extract of the current one. With a describer the run is already batched into
    # PASS A/B/C, so overlap stays OFF there. ROLLBACK: pipeline_overlap=False.
    use_overlap = bool(pipeline_overlap) and interleave_assemble and not isinstance(provider, _NullProvider)
    try:
        if use_overlap:
            from .throughput.overlap import run_overlapped
            _log(f"[PASS A] P3.1 pipeline_overlap ON (buffer={overlap_buffer_pages} doc(s)): "
                 f"CPU prep of doc N+1 overlaps GPU extract of doc N")

            def _produce(pdf):
                # CPU stage on the producer thread: intake + assess (layout backend, serial).
                tp = time.time()
                prep = _prep_document(str(pdf), str(floor), backend, db_path,
                                      dpi, limit_pages, cfg_extra)
                prep["_prep_secs"] = time.time() - tp
                return prep

            def _consume(prep):
                # GPU stage on the main thread: extract + (interleaved) assemble.
                if isinstance(prep, BaseException):
                    raise prep
                t = time.time()
                m, assessments = _extract_from_prep(prep, str(floor), db_path, provider,
                                                    pipeline_mode)
                manifests.append(m)
                _stage_complete("extract", m.doc_id)
                _log(f"  [extract] {m.doc_id} {prep['pdf_name']}: {len(assessments)} pages, "
                     f"prep={prep.get('_prep_secs', 0):.1f}s(overlapped) "
                     f"extract={time.time() - t:.1f}s, born_digital={m.born_digital_fraction}")
                fm = assemble_from_disk(m, str(floor), crossfoot_queue=crossfoot_queue)
                st = fm.stats or {}
                _log(f"  [assemble] {fm.doc_id}: blocks={st.get('n_blocks','?')} "
                     f"tables={st.get('n_tables','?')} eq={st.get('n_equations','?')} "
                     f"fig={st.get('n_figures','?')} -> Outputs\\{fm.doc_id}\\")
                _stage_complete("assemble", fm.doc_id)
                return fm

            # consume runs on THIS thread (one GPU caller); produce runs ahead on a worker thread.
            results = run_overlapped(pdfs, produce=_produce, consume=_consume,
                                     buffer_pages=overlap_buffer_pages, on_error="collect")
            for i, r in enumerate(results, start=1):
                # ---- L5: progress heartbeat + L4: shutdown check ----
                if isinstance(r, DocManifest):
                    _write_progress(doc_idx=i, stage="overlap", doc_id=r.doc_id)
                if _shutdown_requested:
                    _log(f"[SHUTDOWN] Requested at overlap result {i}/{len(results)}")
                    break

                if isinstance(r, DocManifest):
                    final.append(r)
                elif isinstance(r, BaseException):
                    _run_progress.data["terminal_exceptions"].append({"md5": _run_progress.data["input_keys"][i-1], "status": "quarantined"})
                    _run_progress.data["pass_counts"]["quarantined"] += 1
                    _run_progress.data["error_count"] += 1
                    _run_progress.write()
                    _log(f"  [overlap] doc failed: {type(r).__name__}: {r}")
        else:
            for i, pdf in enumerate(pdfs, start=1):
                # ---- L5: progress heartbeat + L4: shutdown check ----
                _write_progress(doc_idx=i, stage="extract", doc_id=pdf.stem)
                if _shutdown_requested:
                    _log(f"[SHUTDOWN] Requested at doc {i}/{len(pdfs)} ({pdf.name})")
                    break

                t = time.time()
                try:
                    m, assessments = extract_document(
                        str(pdf), str(floor), backend, db_path,
                        dpi=dpi, limit_pages=limit_pages,
                        provider=provider, pipeline_mode=pipeline_mode, cfg_extra=cfg_extra,
                        skip_extraction_complete_docs=skip_extraction_complete_docs,
                    )
                except Exception as e:
                    # Per-doc failure (e.g. corrupt/unreadable PDF page -> cv2 empty-buffer
                    # in assess). Quarantine THIS doc only and continue, so one bad PDF can't
                    # kill the whole box run. Mirrors the overlapped path's on_error="collect".
                    # (a first-new-doc cv2.error !buf.empty() crashed the run.)
                    _log(f"  [QUARANTINE] {pdf.stem} {pdf.name}: per-doc failure "
                         f"({type(e).__name__}: {e}); quarantining doc, continuing run.")
                    _run_progress.data["terminal_exceptions"].append({"md5": _run_progress.data["input_keys"][i-1], "status": "quarantined"})
                    _run_progress.data["pass_counts"]["quarantined"] += 1
                    _run_progress.data["error_count"] += 1
                    _run_progress.write()
                    continue
                manifests.append(m)
                _stage_complete("extract", m.doc_id)
                elapsed = time.time() - t
                _log(f"  [extract] {m.doc_id} {pdf.name}: {len(assessments)} pages, "
                     f"{elapsed:.1f}s, born_digital={m.born_digital_fraction}")
                # ---- SLOW-DOC guard: log a warning for docs that exceed the healthy-extract
                #     envelope (120s/page on large books, 600s floor). These are candidates for
                #     the born-digital table-heavy class that triggers GLM-OCR warm-ups (180s)
                #     even though the pages themselves are embedded_text. Does NOT skip — just
                #     records the evidence so post-hoc analysis can identify wedge-prone PDFs.
                if elapsed > 600 and len(assessments) > 0 and elapsed / len(assessments) > 30:
                    _log(f"    [SLOW] {m.doc_id}: {elapsed:.0f}s for {len(assessments)} pages "
                         f"({elapsed/len(assessments):.0f}s/page) — possible wedge candidate; "
                         f"born_digital={m.born_digital_fraction}, languages={m.languages[:3]}")
                if interleave_assemble:
                    _write_progress(doc_idx=i, stage="assemble", doc_id=m.doc_id)
                    fm = assemble_from_disk(m, str(floor), crossfoot_queue=crossfoot_queue)
                    final.append(fm)
                    _stage_complete("assemble", fm.doc_id)
                    st = fm.stats or {}
                    _log(f"  [assemble] {fm.doc_id}: blocks={st.get('n_blocks','?')} "
                         f"tables={st.get('n_tables','?')} eq={st.get('n_equations','?')} "
                         f"fig={st.get('n_figures','?')} -> Outputs\\{fm.doc_id}\\")
    finally:
        # Pass A cleanup is a phase boundary, never terminal success.
        provider.close()
        _log(f"  [PASS A] model loads (swaps): {getattr(provider, 'swap_count', 0)}")

    # ---- PASS B + PASS C: describe then assemble (ONLY when a describer is set) ----
    # Without a describer, every doc was already assembled inline above (interleaved), so
    # there is nothing left to do here. With a describer we run the batched describe pass
    # (one resident describer for the whole run) then assemble.
    #
    # L3 (incremental emit): When incremental_emit=True, interleave describe+assemble per-doc
    # instead of batching. This provides crash resilience: each doc emits immediately, so a
    # crash only loses the current doc, not all previously described docs.
    if describe_model and not _shutdown_requested:
        from engine.server import ModelServer
        _log(f"[PASS B] describer '{describe_model}' starting ...")
        ts = time.time()
        dserver = ModelServer(describe_model, logs / f"server_{describe_model}.log", canary=False).start()  # F0 (2026-08-11): describer non-deterministic -> exempt from diff_gate canary
        _log(f"          up in {time.time() - ts:.1f}s")
        try:
            if incremental_emit:
                # ---- L3: incremental per-doc emit (describe + assemble interleaved) ----
                # Process each doc completely (describe → assemble → emit) before moving to next.
                # Crash resilience: if run crashes, only current doc is lost, not all previous.
                for i, m in enumerate(manifests, start=1):
                    # ---- L5: progress heartbeat + L4: shutdown check ----
                    _write_progress(doc_idx=i, stage="describe", doc_id=m.doc_id)
                    if _shutdown_requested:
                        _log(f"[SHUTDOWN] Requested at describe doc {i}/{len(manifests)} ({m.doc_id})")
                        break

                    t = time.time()
                    nfig = describe_document(m, str(floor), dserver, db_path, figdesc_v2=figdesc_v2)
                    _stage_complete("describe", m.doc_id)
                    _log(f"  [describe] {m.doc_id}: {nfig} figure block(s), {time.time() - t:.1f}s"
                         f"{' [figv2]' if figdesc_v2 else ''}")

                    # L3: assemble immediately after describe (incremental emit)
                    _write_progress(doc_idx=i, stage="assemble", doc_id=m.doc_id)
                    if _shutdown_requested:
                        _log(f"[SHUTDOWN] Requested at assemble doc {i}/{len(manifests)} ({m.doc_id})")
                        break

                    fm = assemble_from_disk(m, str(floor), crossfoot_queue=crossfoot_queue)
                    final.append(fm)
                    _stage_complete("assemble", fm.doc_id)
                    st = fm.stats or {}
                    _log(f"  [assemble] {fm.doc_id}: blocks={st.get('n_blocks','?')} "
                         f"tables={st.get('n_tables','?')} eq={st.get('n_equations','?')} "
                         f"fig={st.get('n_figures','?')} -> Outputs\\{fm.doc_id}\\")
            else:
                # ---- Legacy batch mode: describe all docs, then assemble all docs ----
                for i, m in enumerate(manifests, start=1):
                    # ---- L5: progress heartbeat + L4: shutdown check ----
                    _write_progress(doc_idx=i, stage="describe", doc_id=m.doc_id)
                    if _shutdown_requested:
                        _log(f"[SHUTDOWN] Requested at describe doc {i}/{len(manifests)} ({m.doc_id})")
                        break

                    t = time.time()
                    nfig = describe_document(m, str(floor), dserver, db_path, figdesc_v2=figdesc_v2)
                    _stage_complete("describe", m.doc_id)
                    _log(f"  [describe] {m.doc_id}: {nfig} figure block(s), {time.time() - t:.1f}s"
                         f"{' [figv2]' if figdesc_v2 else ''}")
        finally:
            # LEAK FIX (2026-06-04): reap the describer server, with a PID-scoped backstop so a
            # raised .stop() cannot orphan its llama-server (and its VRAM) at PASS B end.
            try:
                dserver.stop()
            except Exception:
                pass
            _SwapProvider._reap_proc(getattr(dserver, "proc", None))

        if not incremental_emit:
            # ---- Legacy batch mode: PASS C assemble (after all describes done) ----
            _log("[PASS C] assemble ...")
            for i, m in enumerate(manifests, start=1):
                # ---- L5: progress heartbeat + L4: shutdown check ----
                _write_progress(doc_idx=i, stage="assemble_pass_c", doc_id=m.doc_id)
                if _shutdown_requested:
                    _log(f"[SHUTDOWN] Requested at assemble doc {i}/{len(manifests)} ({m.doc_id})")
                    break

                fm = assemble_from_disk(m, str(floor), crossfoot_queue=crossfoot_queue)
                final.append(fm)
                _stage_complete("assemble", fm.doc_id)
                st = fm.stats or {}
                _log(f"  [assemble] {fm.doc_id}: blocks={st.get('n_blocks','?')} "
                     f"tables={st.get('n_tables','?')} eq={st.get('n_equations','?')} "
                     f"fig={st.get('n_figures','?')} -> Outputs\\{fm.doc_id}\\")
    return final
