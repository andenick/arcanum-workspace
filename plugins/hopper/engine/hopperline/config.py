"""Hopper Line v2 (HL2) — pipeline configuration.

Definitive per-region config. A bare ``python -m hopperline run <folder>`` runs the HL2
champions; every field is overridable by a JSON config or a CLI flag. Full rationale +
real-gold evidence: ``Hopper/HOPPER_LINE_V2_PROTOCOL.md``.

HL2 routing (the R9 rule — specialists for STRUCTURE, general VLMs for REASONING):
  • born-digital text  -> text-layer bypass (no model)
  • clean printed text -> ``extractor_model``   (dots.ocr; real-gold clean-text tie ~0.08 CER)
  • table / scanned / equation regions -> ``structural_model`` (GLM-OCR; real-gold Tables TEDS
    0.946 / Scanned CER 0.291 / Eq edit-dist 0.266)        ⭐ HL2 per-region default
  • charts -> ``chart_model`` (Qwen3.6-VL-REAP; ChartQA 0.85)
  • gate-fail recovery -> ``escalate_model`` (olmOCR-2-7B; prompt-invariant)
  • figure prose -> ``describe_model`` (gemma-4-26B-A4B; thinking-off)

Backward-compat: every field used by the pre-HL2 code (extractor_model/escalate_model/
describe_model/pipeline_mode/layout_backend/profile/floor_root/dpi) is retained; ``dispatch.py``
(W-B) reads the new per-region fields. Old JSON configs still load (load() filters to fields).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional


@dataclass
class PipelineConfig:
    # --- floor / rendering / profile --------------------------------------------- #
    floor_root: str = (__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper"))
    dpi: int = 200
    layout_backend: str = "doclayout_yolo"   # swappable: doclayout_yolo | ppdoclayout
    profile: str = "general"                  # see hopperline/profiles.py
    pipeline_mode: str = "C"                  # C = cheap-default + gate-escalate (== A + safety net)
    #: reading-order backend — "xy_cut" (FROZEN default, classic recursive XY-Cut) or
    #: "xycut_pp" (ADDITIVE borrow: spanner pre-mask + density axis + footnote anchoring).
    #: Default "xy_cut" reproduces frozen behaviour exactly.
    reading_order: str = "xy_cut"

    # --- HL2 per-region champions (real-gold validated; see HOPPER_LINE_V2_PROTOCOL.md §3) --- #
    #: clean printed text + the default extractor (real-gold clean-text 3-way tie ~0.08 median CER).
    extractor_model: str = "dots.ocr"
    #: ⭐NEW — table / scanned-degraded / equation regions. GLM-OCR is the real-gold structural
    #: champion (Tables TEDS 0.946, Scanned CER 0.291, Equations edit-dist 0.266). dispatch.py (W-B)
    #: routes structural regions here. W-B verifies GLM-OCR is license-clean before it ships as the
    #: default; if not, fall back to olmOCR-2-7B (close on real text) and log it.
    structural_model: str = "GLM-OCR"
    #: charts -> data + reasoning (ChartQA relaxed-acc 0.850; A2 nMAE).
    chart_model: str = "Qwen3.6-VL-REAP"
    #: gate-fail recovery (prompt-invariant dedicated OCR; clean verbatim Cyrillic).
    escalate_model: str = "olmOCR-2-7B"
    #: figure/chart describer (PASS B) — thinking-off, rich HDARP-style prose.
    describe_model: str = "gemma-4-26B-A4B"

    # --- gates / knobs ----------------------------------------------------------- #
    review_threshold: float = 0.60   # F1 consensus-confidence below this -> _REVIEW_QUEUE.csv
    bd_threshold: float = 0.80       # born-digital bypass cutoff (text-layer fraction)
    postcorrect: bool = False        # R6 real-gold NO-SHIP -> OFF by default (opt-in per corpus)
    # --- GPU throughput (HL2 high-but-safe utilization) ---
    parallel: int = 1                # llama-server decode slots (B.1: N=2 = 1.35x, quality-neutral)
    ctx: int = 0                     # total server ctx (-c); raise to let parallel>2 take big images (0=server default)

    # --- region-aware OUTPUT-token caps (the latent 4096-cap fix) --- #
    #: The production engine servers (engine/server.py:170, engine/native_server.py:301) default
    #: ``infer(max_tokens=4096)`` and extract.py NEVER overrode it, so EVERY production OCR/table
    #: read was silently truncated to 4096 output tokens — a 64k-char Census table cannot be
    #: emitted under that cap regardless of ``-c`` (confirmed bug).
    #: extract.py now passes a REGION-AWARE cap: tables/structural regions get ``max_tokens_table``
    #: (>=24576 per ship decision), clean text gets ``max_tokens_text`` (4096, the prior default).
    #: ROLLBACK (one line): set ``max_tokens_table = 4096`` (restores the legacy global 4096 cap).
    max_tokens_table: int = 24576    # table/structural regions output cap (was hidden 4096)
    max_tokens_text: int = 4096      # clean-text region output cap (the prior hardcoded default)

    # --- econ-table GLM big-ctx server launch ----------------------------- #
    #: GLM-OCR server-launch context (``-c``) for the large/dense historical-econ table route.
    #: The engine roster (engine/config.py) launches GLM-OCR at ``-c 8192`` by default; a 64k-char
    #: Census table needs both a bigger OUTPUT cap (#2/#7) AND a bigger server context to hold the
    #: prompt+image+decode. When the table route is active the orchestrator launches GLM-OCR with
    #: this ctx (32768 per ship decision) instead of the roster default. Default 0 = use the roster's
    #: per-server ``-c`` (NO behaviour change). ROLLBACK (one line): set ``table_ctx_size = 0``.
    table_ctx_size: int = 32768      # GLM-OCR server -c for the table route (0 = roster default)

    # --- throughput recipe (np4 + restart + diff-gate canary) ------------- #
    #: VRAM-leak guard: restart the resident OCR server every N pages (server aging is real —
    #: fresh 15.3 → after-50-reqs 10.1 p/min; the compose tier's restart-every-200 is the in-codebase
    #: precedent). Default 100 per ship decision. 0 = never restart (legacy). ROLLBACK: set 0.
    restart_every_pages: int = 100
    #: Same-page-twice diff-gate canary: every Nth (``diff_gate_every``) OCR page is sent twice and
    #: the two reads compared; a mismatch logs CRITICAL + sets a batch flag, but does NOT halt the
    #: batch (catches the feared llama.cpp vision-KV corruption tail under -np>1). Default ON.
    #: ROLLBACK (one line): set ``diff_gate_canary = False``.
    diff_gate_canary: bool = True
    diff_gate_every: int = 50        # send every Nth OCR page twice for the canary (ship recipe: 50)
    #: Greedy+seed decode pinned on OCR requests (the correct OCR decode AND the diff-gate
    #: prerequisite — default temp false-fired the gate even at np1). ROLLBACK: set False.
    ocr_greedy_seed: bool = True
    ocr_seed: int = 42

    # --- degraded/historical-EN coverage escalation ---------------------- #
    #: Escalation model for English-text abstention/empty (degraded-EN coverage-failure mode).
    #: Benchmark result: the GGUF build of dots.mocr holds champion fidelity
    #: (trusted CER 0.0124 ~ native 0.0118) at 2-4x the speed on the llama.cpp path -> it
    #: replaces the native default. ROLLBACKS (one line each): ``escalation_model_en = "dots.mocr"``
    #: (native, slow) or ``"olmOCR-2-7B"`` (the pre-ship frozen escalation model).
    escalation_model_en: str = "dots.mocr-gguf"

    # --- FIGDESC v2 figure schema ---------------------------------------- #
    #: FIGURE_DESC v2 schema prompt on Qwen3-VL-8B (user-picked champion; grammar-OFF). When ON the
    #: describer emits a structured JSON figure object (axes/units/ranges/series/landmarks/trend) so
    #: a scholar never needs the image; the old free-prose field is kept populated (from
    #: trend_narrative + axes) for backward compatibility of the 4-artifact shape. Default ON per
    #: ship decision. ROLLBACK (one line): set ``figdesc_v2 = False`` (restores the gemma free-prose
    #: describe prompt + describe_model).
    figdesc_v2: bool = True

    # --- TOC-triage pre-pass --------------------------------------------- #
    #: On the table route, run the CPU TOC/leader-dot triage (assess/toc_triage.is_toc_layout); when
    #: it fires (score >= ``toc_triage_threshold``) reroute the page to the body-text route (a TOC
    #: leader-dot page reads as prose, not a grid). CPU-only, fail-safe, never raises into dispatch.
    #: Default ON per ship decision. ROLLBACK (one line): set ``toc_triage_enabled = False``.
    toc_triage_enabled: bool = True
    toc_triage_threshold: float = 0.5

    # --- C1 cross-foot review queue -------------------------------------- #
    #: After assembly, run the C1 table cross-foot/Benford validators over the emitted tables and
    #: write a ranked ``_REVIEW_QUEUE.csv`` per run (ranked by |delta|/|stated_total|). A SOFT flag
    #: only — it NEVER mutates extraction output and is NOT a hard gate (13.7% gold-FP floor).
    #: Default ON per ship decision. ROLLBACK (one line): set ``crossfoot_queue = False``.
    crossfoot_queue: bool = True

    # ====================================================================================== #
    # PHASE 3 THROUGHPUT (2026-06-13) — all DEFAULT-OFF; preserve current behaviour exactly.   #
    # Each flag below is gated, reversible (one-line rollback), and GPU-free in code; the GPU   #
    # smoke-tests the USER must run (single-launch discipline) are described in the throughput package docstring.
    # ====================================================================================== #

    # --- P3.1 producer-consumer CPU/GPU overlap (the documented #1 throughput lever) -------- #
    #: Overlap the CPU stages (raster/assess/assemble) of page N+1 with the GPU extraction of
    #: page N via a bounded producer-consumer buffer, so the GPU never idles waiting on CPU
    #: work (this is what breaks the ``--parallel>4`` plateau: the plateau is CPU-starvation,
    #: not GPU saturation). Default False = the current strictly-sequential per-doc loop, byte-
    #: identical. When True the orchestrator MAY run a CPU prefetch thread ahead of the GPU
    #: consumer (see hopperline/throughput/overlap.py). ROLLBACK (one line): ``pipeline_overlap=False``.
    pipeline_overlap: bool = False
    #: Max pages the CPU producer may run ahead of the GPU consumer (bounds memory). Only
    #: consulted when ``pipeline_overlap`` is True.
    overlap_buffer_pages: int = 2

    # --- P3.2 persistent layout daemon (kills the subprocess-per-page spawn tax) ------------ #
    #: Reuse ONE long-lived layout worker process across pages instead of spawning a fresh
    #: subprocess per page (the PP-DocLayout path pays ~3-5 s warm / ~20 s cold per call —
    #: measured). Default False = the current
    #: subprocess-per-page ``PPDocLayout`` backend, unchanged. When True, the layout backend
    #: factory returns a daemon-backed backend that keeps the paddle worker resident; on ANY
    #: daemon error it falls back to the per-call subprocess path (fail-safe). DocLayout-YOLO
    #: (the default backend) is already in-process and unaffected. CPU-only (layout runs on the
    #: ISO paddle worker). ROLLBACK (one line): ``layout_daemon=False``.
    layout_daemon: bool = False

    # --- P3.3 worker-cap + thread-pin enforcement (stop the 16-thread / L3-cache thrash) ---- #
    #: Hard cap on concurrent worker PROCESSES the orchestrator/driver may launch at once. The
    #: A single-GPU box hosts ONE resident VLM at a time; >4 stacked python workers thrash (the
    #: 12-zombie incident). 4 is the documented safe ceiling. ROLLBACK: raise/disable by setting
    #: a larger number; the guard only ASSERTS/clamps, it never changes the single-resident-model
    #: invariant. Read by the orchestrator/driver via ``throughput.worker_guard``.
    max_worker_procs: int = 4
    #: Pin per-process CPU threads to avoid oversubscription on the (cores-1) budget. When True,
    #: the guard sets OMP/MKL/etc. thread env to ``cpu_threads`` and reports the llama
    #: ``--threads`` value (cores-1) for the orchestrator to pass to the server launch. Default
    #: False = inherit the ambient environment (current behaviour). ROLLBACK: ``thread_pin=False``.
    thread_pin: bool = False
    #: Threads per worker when ``thread_pin`` is True. 0 = auto (os.cpu_count()-1, the llama
    #: ``--threads 7`` recipe on the 8-core box). Negative/None treated as auto.
    cpu_threads: int = 0

    # --- P3.4 standardized N=4 batching WITH the ctx guard ---------------------------------- #
    #: Standard batch decode-slot count to request when ``parallel_n`` overlap is adopted. The
    #: production frozen default stays ``parallel`` (currently effectively N=2 in the ship recipe);
    #: this is the *opt-in* N=4 standard. The guard (throughput.ctx_guard.assert_ctx_for_parallel)
    #: REFUSES launch (logs CRITICAL) unless ``ctx >= N * (max_prompt + max_completion)`` — i.e.
    #: ``>= 16384`` for N=4 — which prevents the known per-slot ctx-overflow SILENT-EMPTY failure
    #: (a known llama-server batching failure mode). Default 0 = "do not change the parallel count"
    #: (use ``parallel`` as-is, no N=4 guard fired). Set 4 to adopt the standard. ROLLBACK: ``parallel_n=0``.
    parallel_n: int = 0
    #: Per-slot token budget the ctx guard requires (max_prompt + max_completion). 16384/4 = 4096
    #: per slot is the documented floor; raise if prompts+images are larger. Only used to size the
    #: ctx-guard assertion when ``parallel_n > 0``.
    parallel_slot_tokens: int = 4096

    def to_dict(self) -> dict:
        return asdict(self)


def load(path: Optional[str] = None) -> PipelineConfig:
    """Load config from a JSON file, or return HL2 defaults if path is None/missing.

    Filters to known dataclass fields, so pre-HL2 JSON configs (without the new per-region
    fields) load cleanly and pick up HL2 defaults for the new fields."""
    if path and Path(path).is_file():
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        fields = PipelineConfig.__dataclass_fields__
        return PipelineConfig(**{k: v for k, v in data.items() if k in fields})
    return PipelineConfig()


def load_overlay(path: Optional[str] = None) -> dict:
    """Load the runtime-overlay keys from a user ``--config`` JSON.

    ``load()`` deliberately filters a user JSON to the :class:`PipelineConfig` dataclass
    fields, which silently DROPS runtime-only routing keys (``complex_table_route``,
    ``force_scanned``, ``doc_language``, ``cyrillic_table_model``, ``default_model``,
    ``complex_table_model``, …). Those keys belong in the ``cfg`` dict threaded to
    :func:`hopperline.dispatch.make_work_order`, not on the frozen ``PipelineConfig``.

    This returns exactly the JSON keys that are NOT dataclass fields, so the CLI can merge
    them onto the runtime ``cfg`` overlay. Additive + default-safe:

    * ``path`` ``None`` / missing / not a file -> ``{}`` (cfg handed to dispatch is unchanged).
    * a JSON that contains ONLY dataclass fields -> ``{}`` (unchanged).
    * only the non-dataclass (overlay) keys are surfaced; dataclass fields stay the job of
      :func:`load`, so nothing is double-applied.

    Args:
        path: optional path to the user ``--config`` JSON (same path passed to :func:`load`).

    Returns:
        The user JSON's runtime-overlay keys (``{}`` when there are none).
    """
    if not (path and Path(path).is_file()):
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    fields = PipelineConfig.__dataclass_fields__
    return {k: v for k, v in data.items() if k not in fields}
