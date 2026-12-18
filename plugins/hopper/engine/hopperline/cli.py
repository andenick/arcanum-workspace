"""Hopper Line — command-line entry point.

    python -m hopperline run <folder> [--floor $HOPPER_HOME]
        [--extractor-model dots.ocr] [--describe-model Qwen3.6-VL-REAP]
        [--limit-pages N] [--limit-docs N] [--assess-only] [--config c.json]
        [--skip-complete] [--incremental-emit]

`run` processes every PDF in <folder> through the full line
(intake -> assess -> dispatch -> extract -> [describe] -> assemble), writing
per-doc structured output under <floor>\\Outputs plus a catalog. Born-digital
pages bypass the GPU; scanned pages use --extractor-model; figures get rich
descriptions when --describe-model is set (a separate pass / resident model).

Resilience flags (2025-01-17):
    --skip-complete: L2 resume efficiency - skip docs with blocks.json
    --incremental-emit: L3 incremental emit - emit each doc after describe

Run from the engine folder so both `hopperline` and `engine` import.
"""
from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

from . import config as _config
from . import profiles as _profiles
from . import state as _state
from . import orchestrator as _orch
from .intake import intake_pdf
from .assessor import assess_document
from .assess.layout import get_backend


def cmd_run(args: argparse.Namespace) -> int:
    if getattr(args, "list_profiles", False):
        print("[hopperline] extraction profiles (protocols):")
        for name, desc in _profiles.list_profiles().items():
            print(f"  {name:12s} {desc}")
        return 0

    cfg = _config.load(args.config)
    # ---- select the extraction PROTOCOL (profile) -------------------------- #
    # --profile wins over a profile named in the JSON config; defaults to "general"
    # (== the frozen battery champions, no behaviour change).
    profile_name = args.profile or cfg.profile
    try:
        cfg, profile_overlay = _profiles.apply(profile_name, cfg)
    except KeyError as e:
        print(f"[hopperline] {e}")
        return 2
    # explicit --dpi wins over BOTH the
    # profile overlay and the config file (precedence CLI > config > profile). This deletes
    # the old remediation recipe ("reproduce handwriting via --profile general + a config file") —
    # `run <pdf> --profile handwriting --dpi 400` now does what it says.
    if getattr(args, "dpi", None):
        cfg.dpi = int(args.dpi)

    # an explicit --extractor-model now overrides
    # the per-content-type champion cells too (previously region routing swallowed the flag on
    # structural pages — measured: 0 olmOCR blocks despite the flag). The B2
    # champion-override config proved the capability; this makes the CLI flag equally real.
    # Precedence: CLI --extractor-model > cfg champion_models > profile champions.
    # ALSO pin the dispatch-layer keys
    # (structural_model/chart_model/extractor_model) — dispatch routes pass-1 via those,
    # not champion_models; missing them was the second half of the swallowed flag.
    if getattr(args, "extractor_model", None):
        try:
            from hopperline.pipelines._common import CHAMPION_MODELS as _CHAMP
        except ImportError:
            _CHAMP = {k: None for k in ("default", "text", "table", "structural", "equation", "chart", "prose_scan", "cyrillic")}
        _ov = dict(getattr(cfg, "champion_models", None) or {})
        for _k in list(_CHAMP.keys()) + ["default", "text", "table", "structural", "equation", "chart"]:
            if _k != "figure":  # the figure cell is the describer, not the extractor
                _ov[_k] = args.extractor_model
        cfg.champion_models = _ov
        cfg.structural_model = args.extractor_model
        cfg.chart_model = args.extractor_model
        cfg.extractor_model = args.extractor_model
        # also pin the escalation model so rung-3 style recovery uses the same override
        cfg.escalate_model = args.extractor_model

    if not args.folder:
        print("[hopperline] run needs a <folder> (or use --list-profiles)")
        return 2
    floor = Path(args.floor or cfg.floor_root)
    folder = Path(args.folder)
    if not folder.exists():
        print(f"[hopperline] path not found: {folder}")
        return 2

    # Accept a single .pdf FILE or a folder of PDFs (matches the /hopper skill's <pdf|folder>).
    if folder.is_file() and folder.suffix.lower() == ".pdf":
        pdfs = [folder]
    else:
        pdfs = sorted(p for p in folder.rglob("*") if p.suffix.lower() == ".pdf")
    if args.limit_docs:
        pdfs = pdfs[: args.limit_docs]
    if not pdfs:
        print(f"[hopperline] no PDFs under {folder}")
        return 1

    identity = [args.run_id, args.progress_path, args.input_manifest, args.input_manifest_sha256, args.lease_path]
    if any(identity):
        from .run_control import bind_inputs
        if not all(identity) or args.assess_only:
            raise ValueError("supervised identity requires all five flags and a full run")
        if not Path(args.progress_path).is_absolute() or Path(args.progress_path).resolve() == (floor / "_runtime" / "progress.json").resolve():
            raise ValueError("supervised progress-path must be absolute and namespaced")
        bind_inputs(pdfs, Path(args.input_manifest), args.input_manifest_sha256)

    # ---- resolve the run config: frozen champions by default, CLI overrides win ---- #
    # A bare `run <folder>` uses the battery champions (config.py); flags override.
    # --cpu forces the GPU-free path (born-digital only); --no-describe skips PASS B.
    if args.cpu:
        extractor, describe, pmode = None, None, "A"
    else:
        extractor = cfg.extractor_model if args.extractor_model is None else (args.extractor_model or None)
        describe = cfg.describe_model if args.describe_model is None else (args.describe_model or None)
        # FIGDESC v2: the champion describer is Qwen3-VL-8B-Instruct (figv2),
        # NOT the legacy gemma-4-26B-A4B prose describer. When figdesc_v2 is ON and the user did NOT
        # explicitly pin --describe-model, switch the describe model to the figv2 champion. ROLLBACK:
        # cfg.figdesc_v2=False (restores gemma-4-26B-A4B + the free-prose p06 prompt).
        if cfg.figdesc_v2 and args.describe_model is None and describe:
            describe = "Qwen3-VL-8B-Instruct"
        if args.no_describe:
            describe = None
        pmode = args.pipeline_mode or cfg.pipeline_mode
    escalate = cfg.escalate_model

    mode = "assess-only" if args.assess_only else f"FULL LINE (pipeline {pmode})"
    print(f"[hopperline] {len(pdfs)} PDF(s) under {folder}")
    print(f"[hopperline] profile={profile_name}"
          f"{f'  ({profile_overlay})' if profile_overlay else ''}")
    print(f"[hopperline] floor={floor}  mode={mode}  dpi={cfg.dpi}  "
          f"extractor={extractor or '(none/CPU)'}  describer={describe or '(none)'}"
          f"{f'  escalate={escalate}' if pmode == 'C' and extractor else ''}")
    # P3.2 (PHASE 3, default-OFF) — persistent layout daemon. When cfg.layout_daemon is True
    # AND the active backend is the paddle subprocess backend, swap to the daemon-backed key
    # (one resident worker, fail-safe to the per-call subprocess). DocLayout-YOLO is already
    # in-process so the flag is a no-op there. ROLLBACK: cfg.layout_daemon=False.
    layout_backend_key = cfg.layout_backend
    if getattr(cfg, "layout_daemon", False) and cfg.layout_backend in ("ppdoclayout", "pp_doclayout"):
        layout_backend_key = "ppdoclayout_daemon"
        print("[hopperline] P3.2 layout_daemon ON -> backend 'ppdoclayout_daemon' "
              "(persistent worker; fail-safe to per-call subprocess)")
    print(f"[hopperline] loading layout backend '{layout_backend_key}' (one-time) ...")
    t0 = time.time()
    # TEMPORARY: Force CPU for layout backend to avoid NCCL hang on the host
    backend = get_backend(layout_backend_key, device="cpu")
    print(f"  loaded in {time.time() - t0:.1f}s: {backend.name} {getattr(backend, 'version', '')}")

    if args.assess_only:
        db_path = str(floor / "_state.db")
        _state.init(db_path)
        for pdf in pdfs:
            t = time.time()
            m = intake_pdf(str(pdf), str(floor), dpi=cfg.dpi)
            m, pas = assess_document(m, str(floor), backend=backend,
                                     limit_pages=args.limit_pages, state_db=db_path)
            langs = ",".join(f"{l['lang']}({l['conf']:.2f})" for l in (m.languages or [])) or "—"
            print(f"  [assess] {m.doc_id} {pdf.name}: {len(pas)} pages, {time.time()-t:.1f}s, langs={langs}")
        print(f"\n[hopperline] DONE (assess-only) — {len(pdfs)} doc(s). catalog: {floor / '_CATALOG.csv'}")
        return 0

    # runtime cfg = the user --config overlay (routing keys like complex_table_route /
    # force_scanned that are NOT PipelineConfig fields and are dropped by config.load)
    # + the profile's overlay (doc_language/force_scanned/champion_models/…) + the mode-C
    # escalation model. None when nothing to pass (keeps the CPU/A path lean).
    #
    # Precedence: the user --config overlay is the most explicit intent, so it seeds the dict
    # and the profile/frozen-champion keys below fill in only what the user did not set
    # (setdefault). When the user JSON has no overlay keys, user_overlay == {} and the cfg
    # handed to dispatch is byte-identical to before this merge (default-unchanged).
    user_overlay: dict = _config.load_overlay(args.config)
    run_cfg: dict = dict(user_overlay)
    for _k, _v in profile_overlay.items():
        run_cfg.setdefault(_k, _v)
    if pmode == "C" and escalate:
        run_cfg.setdefault("escalate_model", escalate)
    # HL2 per-region routing: thread the per-region champions so dispatch routes table/scanned/
    # equation -> structural_model (GLM-OCR) and Cyrillic/non-Eng-Latin -> extractor_model (dots.ocr).
    # (Skipped on --cpu: born-digital bypass needs no model.) setdefault respects profile overrides.
    if not args.cpu:
        run_cfg.setdefault("structural_model", cfg.structural_model)
        run_cfg.setdefault("extractor_model", extractor or cfg.extractor_model)
        run_cfg.setdefault("chart_model", cfg.chart_model)
        # G2 enabled (REGION-HEURISTIC scope): complex/large EN tables
        # route to the native Nemotron-Parse champion (gold-backed: spanning TEDS 0.637 > GLM 0.607,
        # proven E2E). complex_table_by_region NARROWS to only multi-region OR large (>=50% page)
        # tables — general EN tables stay GLM-OCR, Cyrillic tables stay dots.ocr — to limit the
        # GGUF<->native cross-runtime swap cost on mixed docs. All five are setdefault (overridable);
        # ROLLBACK = run with --config {"complex_table_route": false} (or revert this block).
        run_cfg.setdefault("complex_table_route", True)
        run_cfg.setdefault("complex_table_by_region", True)
        run_cfg.setdefault("complex_table_min_regions", 2)
        run_cfg.setdefault("complex_table_min_area_frac", 0.5)
        run_cfg.setdefault("complex_table_model", "Nemotron-Parse")
        # let the figv2 chart verdict trigger the A2 chart->points
        # pass (DocLayout-YOLO never emits class "chart"). Exported as an env toggle read by
        # describe.py. ROLLBACK = --config {"chart_points_from_figv2": false}.
        run_cfg.setdefault("chart_points_from_figv2", True)
        os.environ["HOPPER_CHART_POINTS_FROM_FIGV2"] = "1" if run_cfg.get("chart_points_from_figv2", True) else "0"
        # All setdefault (a --config
        # JSON or profile override wins); each one-line rollback is in PipelineConfig's docstring.
        #   #2/#7 region-aware output caps (fix the hidden 4096 truncation):
        run_cfg.setdefault("max_tokens_table", cfg.max_tokens_table)
        run_cfg.setdefault("max_tokens_text", cfg.max_tokens_text)
        #   #5 TOC-triage pre-pass (table -> body-text on TOC/leader-dot layouts):
        run_cfg.setdefault("toc_triage_enabled", cfg.toc_triage_enabled)
        run_cfg.setdefault("toc_triage_threshold", cfg.toc_triage_threshold)
        #   #1 degraded/historical-EN coverage escalation model (native dots.mocr):
        run_cfg.setdefault("escalation_model_en", cfg.escalation_model_en)
        # The CLI pin must also own the run_cfg layer: champion_models, escalation_model_en and
        # complex_table_model would otherwise leak through the default routing.
        # Force-assign (setdefault CANNOT work here — profile/frozen keys seed first);
        # precedence stays CLI > config champions > profile. The figure cell (describer)
        # stays exempt — it is PASS B, not extraction.
        if getattr(args, "extractor_model", None):
            try:
                from hopperline.pipelines._common import CHAMPION_MODELS as _CHAMP_KEYS
                _cells = list(_CHAMP_KEYS.keys())
            except ImportError:
                _cells = ["table", "equation", "prose_scan", "cyrillic"]
            _cells += ["default", "text", "table", "structural", "equation", "chart"]
            run_cfg["champion_models"] = {k: args.extractor_model for k in _cells if k != "figure"}
            run_cfg["structural_model"] = args.extractor_model
            run_cfg["chart_model"] = args.extractor_model
            run_cfg["extractor_model"] = args.extractor_model
            run_cfg["escalate_model"] = args.extractor_model
            run_cfg["escalation_model_en"] = args.extractor_model
            run_cfg["complex_table_model"] = args.extractor_model
            # dispatch's last-word pin (see dispatch.py) — wins over
            # EVERY model-routed spec incl. the hardcoded equation champion cell.
            run_cfg["extractor_model_all"] = args.extractor_model
    parallel = args.parallel if args.parallel is not None else cfg.parallel
    ctx = args.ctx if args.ctx is not None else cfg.ctx

    # P3.4 (PHASE 3, default-OFF) — standardize --parallel 4 WITH the ctx guard. When
    # cfg.parallel_n > 0 it sets the standard decode-slot count (unless the user pinned
    # --parallel explicitly); then a hard ctx assertion REFUSES launch if
    # ctx < N*(slot_tokens) (>=16384 for N=4) — preventing the known silent-empty per-slot
    # overflow. Default cfg.parallel_n=0 = leave --parallel as-is, guard not fired.
    # ROLLBACK: cfg.parallel_n=0.
    if getattr(cfg, "parallel_n", 0) and int(cfg.parallel_n) > 0 and not args.cpu:
        from .throughput.ctx_guard import assert_ctx_for_parallel, CtxGuardViolation
        if args.parallel is None:           # a user --parallel wins; else adopt the standard N
            parallel = int(cfg.parallel_n)
        try:
            assert_ctx_for_parallel(parallel, ctx, int(getattr(cfg, "parallel_slot_tokens", 4096)))
            print(f"[hopperline] P3.4 ctx guard OK: --parallel {parallel} ctx={ctx}")
        except CtxGuardViolation as exc:
            print(f"[hopperline] P3.4 ctx guard REFUSED launch: {exc}")
            return 3

    # P3.3 (PHASE 3, default-OFF) — thread pinning. When cfg.thread_pin is True, pin this
    # process's BLAS/OpenMP threads to cores-1 (the --threads 7 recipe) so a worker cannot
    # oversubscribe the 8-core box. The worker-process CAP (cfg.max_worker_procs) is enforced
    # by the multi-doc DRIVER (a multi-doc runner script), which calls throughput.check_worker_cap
    # in its single-launch preflight — a single `hopperline run` is one process. ROLLBACK:
    # cfg.thread_pin=False.
    if getattr(cfg, "thread_pin", False) and not args.cpu:
        from .throughput.worker_guard import apply_thread_pin, llama_threads
        apply_thread_pin(int(getattr(cfg, "cpu_threads", 0)))
        print(f"[hopperline] P3.3 thread_pin ON: threads={llama_threads(int(getattr(cfg, 'cpu_threads', 0)))} "
              f"(cap max_worker_procs={getattr(cfg, 'max_worker_procs', 4)} enforced by the driver)")
    # throughput recipe: restart-every-N (config default 100; CLI flag wins
    # when >0) bounds server aging; #3 table_ctx_size (config default 32768) sizes the GLM-OCR
    # table-route launch ctx. ROLLBACK: cfg.restart_every_pages=0 / cfg.table_ctx_size=0.
    restart_after = args.restart_after_pages if args.restart_after_pages else cfg.restart_every_pages
    table_ctx = cfg.table_ctx_size if not args.cpu else 0
    # greedy/seed decode + diff-gate canary are env-driven on engine.server
    # ModelServer (default-OFF -> byte-identical bare run); set the env from PipelineConfig so the
    # frozen-champion defaults turn them ON. ROLLBACK: cfg.ocr_greedy_seed=False / diff_gate_canary=False.
    import os as _os
    if not args.cpu:
        if cfg.ocr_greedy_seed:
            _os.environ.setdefault("HOPPER_OCR_GREEDY_SEED", "1")
            _os.environ.setdefault("HOPPER_OCR_SEED", str(cfg.ocr_seed))
        if cfg.diff_gate_canary:
            _os.environ.setdefault("HOPPER_DIFF_GATE", "1")
            _os.environ.setdefault("HOPPER_DIFF_GATE_EVERY", str(cfg.diff_gate_every))
    if parallel and parallel > 1:
        print(f"[hopperline] GPU batching: --parallel {parallel}  ctx={ctx or 'server-default'}")
    if restart_after:
        print(f"[hopperline] server restart-every-{restart_after} pages (VRAM-aging guard)")
    if table_ctx:
        print(f"[hopperline] econ-table route: GLM-OCR launch ctx -c {table_ctx}")
    # ---- L2/L3 resilience flags logging (2025-01-17) ----
    if args.skip_complete:
        print(f"[hopperline] L2 resume efficiency: --skip-complete (skip docs with blocks.json)")
    if args.incremental_emit:
        print(f"[hopperline] L3 incremental emit: --incremental-emit (emit each doc after describe)")
    final = _orch.process_folder(
        str(folder), floor_root=str(floor), dpi=cfg.dpi, backend=backend,
        limit_pages=args.limit_pages, limit_docs=args.limit_docs,
        extractor_model=extractor, describe_model=describe,
        pipeline_mode=pmode,
        cfg=run_cfg or None,
        restart_after_pages=restart_after,
        parallel=parallel, ctx=ctx, table_ctx_size=table_ctx,
        figdesc_v2=(cfg.figdesc_v2 and not args.cpu),
        crossfoot_queue=cfg.crossfoot_queue,
        # P3.1 (PHASE 3, default-OFF) — doc-level CPU/GPU overlap. ROLLBACK: cfg.pipeline_overlap=False.
        pipeline_overlap=(getattr(cfg, "pipeline_overlap", False) and not args.cpu),
        overlap_buffer_pages=int(getattr(cfg, "overlap_buffer_pages", 2)),
        # ---- L2/L3 resilience flags (2025-01-17) ----
        skip_extraction_complete_docs=args.skip_complete,
        incremental_emit=args.incremental_emit,
        run_id=args.run_id, progress_path=args.progress_path, lease_path=args.lease_path,
        input_manifest=args.input_manifest, input_manifest_sha256=args.input_manifest_sha256,
    )
    n_blocks = sum(int((m.stats or {}).get("n_blocks", 0) or 0) for m in final)
    receipt = _orch._run_progress.data
    print(f"\n[hopperline] {receipt['status']} — {len(final)} doc(s), {n_blocks} block(s).")
    print(f"  catalog: {floor / '_CATALOG.csv'}")
    print(f"  outputs: {floor / 'Outputs'}   tables index: {floor / 'Outputs' / '_tables.db'}")
    return 0 if receipt["status"] == "validated_complete" else 4


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="hopperline",
        description="The Hopper Line — folder-directed local document extraction.",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="process every PDF in a folder through the full line")
    r.add_argument("folder", nargs="?", help="folder of PDFs to process (recursive)")
    r.add_argument("--profile", default=None,
                   help="extraction protocol: general | ussr | archival | math (see --list-profiles)")
    r.add_argument("--dpi", type=int, default=None,
                   help="render DPI override: CLI > config > profile. Without it,"
                        " a profile like 'handwriting' still clobbers any dpi set in --config (the old gotcha).")
    r.add_argument("--list-profiles", action="store_true",
                   help="list available extraction profiles (protocols) and exit")
    r.add_argument("--floor", default=None, help=r"factory-floor root (default $HOPPER_HOME)")
    r.add_argument("--config", default=None, help="optional JSON config")
    r.add_argument("--extractor-model", default=None,
                   help="scanned-page OCR VLM (default: frozen champion dots.ocr)")
    r.add_argument("--describe-model", default=None,
                   help="figure-description VLM (default: frozen champion gemma-4-26B-A4B)")
    r.add_argument("--pipeline-mode", default=None, choices=["A", "B", "C"],
                   help="routing strategy (default: frozen champion C = cheap-default + gate-escalate)")
    r.add_argument("--cpu", action="store_true",
                   help="GPU-free mode: born-digital pages only (extractor/describer off, mode A)")
    r.add_argument("--no-describe", action="store_true", help="skip the figure-description pass")
    r.add_argument("--limit-pages", type=int, default=None, help="cap pages/doc (smoke test)")
    r.add_argument("--limit-docs", type=int, default=None, help="cap number of docs (smoke test)")
    r.add_argument("--parallel", type=int, default=None, help="llama-server decode slots (HL2 GPU batching; default cfg.parallel)")
    r.add_argument("--ctx", type=int, default=None, help="total server ctx -c (raise for parallel>2 + big images; default cfg.ctx)")
    r.add_argument("--restart-after-pages", type=int, default=0, help="restart resident model every N pages (VRAM-creep guard)")
    r.add_argument("--assess-only", action="store_true", help="stop after assess (P1 behavior)")
    # ---- L2/L3 resilience flags (2025-01-17) ----
    r.add_argument("--skip-complete", action="store_true",
                   help="L2 resume efficiency: skip docs with blocks.json (already extracted)")
    r.add_argument("--incremental-emit", action="store_true",
                   help="L3 incremental emit: emit each doc after describe (crash resilience)")
    r.add_argument("--lease-path", help="absolute exclusive engine lease; never auto-reclaims stale leases")
    r.add_argument("--run-id", help="exact supervised run identity (requires all identity flags)")
    r.add_argument("--progress-path", help="absolute namespaced atomic supervisory receipt")
    r.add_argument("--input-manifest", help="CSV binding exact input paths and md5 keys (does not select inputs)")
    r.add_argument("--input-manifest-sha256", help="required SHA-256 of input manifest bytes")
    r.set_defaults(func=cmd_run)
    args = ap.parse_args(argv)
    return args.func(args)
