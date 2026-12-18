"""Hopper Line — dispatcher (Station 3).

Turns a :class:`~hopperline.schema.PageAssessment` (the assessor's per-page seed)
into a :class:`~hopperline.schema.WorkOrder` (HOW to extract this page). This is
the deterministic, per-page routing heart of the line.

Important framing: routing only decides *how* a page is extracted, not *what
content types* are extracted. Every page still gets FULL all-type extraction
downstream (body text + tables + equations + figures); the dispatcher merely
picks the model / prompt / engine / DPI / figure-describe flag that the extractor
and describer stations will honour.

Routing summary
---------------
1. **Born-digital bypass** — a page with a usable text layer (``has_text_layer``
   and not ``is_scanned`` and non-empty ``embedded_text``) is routed to
   ``embedded_text`` / ``pymupdf`` (no GPU model): the extractor pulls text per
   region directly from the PDF. Tables/equations on such a page may still need a
   later structure pass, so we leave a note; figures are flagged for the describer.
2. **Scanned / no text layer** — routed to a VLM model + prompt by content type
   and language, using the module-level :data:`ROUTING_TABLE` (the benchmark v3
   champions). Tables bump DPI for clarity; equations go to the equation model;
   Cyrillic prose uses the lang-preserve prompt.
3. ``region_idxs`` is always ``None`` for now (whole-page extraction). Option-B
   region-level routing is a later phase.

The :data:`ROUTING_TABLE` is a module-level dict on purpose: it is the single,
editable source of truth for model/prompt/engine choices and is expected to be
tuned as new benchmark champions land.
"""
from __future__ import annotations

import os

from typing import Optional

from .schema import PageAssessment, WorkOrder


# --------------------------------------------------------------------------- #
# Routing table — benchmark v3 champions. Module-level + documented so the    #
# model/prompt/engine choices are tunable without touching the routing logic.   #
#                                                                               #
# Each entry: model id (engine roster name), prompt id (Inference_Scripts/      #
# prompts), and the inference engine. `bump_dpi_to` (when present) is the floor  #
# DPI applied to that route for legibility (None = keep assessment DPI).         #
# `engine` is "llama.cpp" by default; set "vllm" only for vLLM-only models       #
# (none required for the current P-now roster — left as a hook).                 #
# `runtime` is "llama.cpp" by default (GGUF served via llama.cpp); set "native"   #
# only for a model HOSTED as a native transformers model rather than a GGUF       #
# server. Additive hook — every current route is "llama.cpp" so behaviour is      #
# byte-identical today (a later step may set "native" for chart/table-native      #
# routes once adopted).                                                           #
# --------------------------------------------------------------------------- #
ROUTING_TABLE: dict[str, dict] = {
    # default scanned prose (Latin / unknown-script scans)
    "default": {
        "model": "dots.ocr",
        "prompt_id": "p00",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": None,
    },
    # Cyrillic prose (ru / uk / bg top language) — language-preserving prompt
    "cyrillic": {
        "model": "dots.ocr",
        "prompt_id": "p05",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": None,
    },
    # Cyrillic + table — default champion is dots.ocr/p05 (lang-preserve) with a
    # DPI bump for grid clarity. Set cfg["cyrillic_table_model"]="Qianfan-OCR" to
    # opt into the table-heavy Cyrillic champion when grids are dense.
    "cyrillic_table": {
        "model": "dots.ocr",
        "prompt_id": "p05",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": 300,
    },
    # any page with tables — keep the default OCR model but bump DPI for grid clarity
    "table": {
        "model": "dots.ocr",
        "prompt_id": "p00",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": 300,
    },
    # non-English LATIN-script prose (sv/de/da/...) — use the lang-preserve prompt so the
    # model keeps the original orthography (e.g. historical Swedish in the `archival`
    # corpus) instead of normalising/translating. Same idea as the `cyrillic` route but
    # for Latin scripts that are not English.
    "latin_preserve": {
        "model": "dots.ocr",
        "prompt_id": "p05",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": None,
    },
    # non-English Latin prose + tables (e.g. an archival directory’s leader-dotted financial tables) —
    # lang-preserve prompt with a DPI bump for grid/leader-dot clarity.
    "latin_preserve_table": {
        "model": "dots.ocr",
        "prompt_id": "p05",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": 300,
    },
    # any page with PRINTED equations — Chandra-OCR-2 is the math champion
    "equation": {
        "model": "Chandra-OCR-2",
        "prompt_id": "p00",
        "engine": "llama.cpp",
        "runtime": "llama.cpp",
        "bump_dpi_to": None,
    },
    # HANDWRITTEN equations — Uni-MuMER (native transformers runner) is the HW-math
    # champion (eq_handwritten gold: CDM 0.835 clean / 0.821 noisy >> Chandra
    # 0.658 HW; Chandra still WINS printed, so the route SPLITS by handwritten-ness).
    # NATIVE runtime: hosted on engine.native_server.NativeModelServer (the same
    # dual-runtime tier as Nemotron-Parse / dots.mocr; "Uni-MuMER" is a registered
    # native_client._RUNNERS key). DEFAULT-OFF — only reached when the handwritten
    # gate trips (see `_is_handwritten_equation`); printed equations stay on Chandra.
    "equation_handwritten": {
        "model": "Uni-MuMER",
        "prompt_id": "p00",
        "engine": "llama.cpp",   # nominal; native runtime invokes the transformers worker
        "runtime": "native",
        "bump_dpi_to": None,
    },
    # born-digital bypass — no GPU model; extractor pulls embedded text per region
    "embedded_text": {
        "model": "pymupdf",
        "prompt_id": "",
        "engine": "llama.cpp",   # nominal; no engine is actually invoked
        "runtime": "llama.cpp",  # nominal; no runtime is actually invoked
        "bump_dpi_to": None,
    },
}

# Top languages (BCP-47 base codes) that are written in Cyrillic script and so
# need the lang-preserve prompt. Extend here as new Cyrillic-script docs appear.
CYRILLIC_LANGS: frozenset[str] = frozenset({"ru", "uk", "bg", "sr", "mk", "be"})

# Non-English LATIN-script languages that also benefit from the lang-preserve prompt
# (keep original orthography / diacritics; do not normalise or translate). Drives the
# ``latin_preserve`` route. English ("en") is deliberately excluded — it uses the plain
# default prompt. Extend as new non-English Latin corpora appear.
LANG_PRESERVE_LANGS: frozenset[str] = frozenset(
    {"sv", "de", "da", "no", "nb", "nn", "fi", "nl", "fr", "it", "es", "pt", "pl", "cs"}
)

# HL2 per-region routing (real-gold validated; see HOPPER_LINE_V2_PROTOCOL.md §3).
# STRUCTURAL routes (English/Latin/unknown scanned prose + tables) → cfg["structural_model"]
#   (GLM-OCR — real-gold Tables TEDS 0.946 / Scanned CER 0.291; on the v3 table slice
#   GLM-OCR TEDS 0.670 > dots.ocr 0.559, so GLM whole-page is the evidence-backed EN-table reader).
# FAITHFUL routes (Cyrillic + non-English-Latin) → cfg["extractor_model"] (dots.ocr): faithful
#   orthography (Cyrillic shootout: dots CER 0.051 @ 92% archaic-faithful; GLM modernises ~76% of
#   archaic letters → GLM is NEVER used for Cyrillic content).
# EQUATIONS are deliberately NOT structural (fixed 2026-06-03): they ALWAYS use the dedicated math
#   champion Chandra-OCR-2 (ROUTING_TABLE["equation"]) — gold-backed (CDM 0.4929 single
#   Chandra > 0.4688 vote; equation regions need a math OCR, not a
#   structural prose model). This also closes the Cyrillic-equation leak: an equation-bearing page is
#   chosen as route "equation" BEFORE the language test, so when it was structural a Cyrillic+equation
#   page silently went to the Cyrillic-toxic GLM-OCR. Now it goes to Chandra regardless of language.
_STRUCTURAL_ROUTES: frozenset[str] = frozenset({"default", "table"})
_FAITHFUL_ROUTES: frozenset[str] = frozenset(
    {"cyrillic", "cyrillic_table", "latin_preserve", "latin_preserve_table"}
)

# --------------------------------------------------------------------------- #
# G2 — DIFFICULTY-AWARE TABLE ROUTE (additive, default-OFF). See `_is_complex_table`.
# --------------------------------------------------------------------------- #
# Gold backing (v3 spanning-table slice): NVIDIA-Nemotron-Parse beats GLM-OCR on
# SPANNING/merged-cell tables (TEDS 0.637 > 0.607). It is a NATIVE (transformers) runner —
# `native_client._RUNNERS["Nemotron-Parse"]`, NOT in the GGUF `engine.config.ROSTER` — so a
# complex-table work order is emitted with `runtime="native"` and `model="Nemotron-Parse"`,
# and `extract.extract_vlm` hosts it on `engine.native_server.NativeModelServer` (the GGUF
# llama.cpp `ModelServer` cannot serve it). General (non-complex) English/Latin tables STAY on
# GLM-OCR (structural_model) and Cyrillic tables STAY on dots.ocr (_FAITHFUL_ROUTES) — unchanged.
#
# COMPLEXITY SIGNAL — HONEST STATUS: `PageAssessment` carries NO spanning/merged-cell signal
# (no rowspan/colspan, no cell count). The only latent table signals are the number of
# `table`-class regions and their pixel area. Neither reliably detects SPANNING tables (the gold
# property that makes Nemotron win), so this route is **cfg-flag-driven by default**:
#   * cfg["complex_table_route"] = True            -> opt the corpus in (default False = OFF)
#   * cfg["complex_table_model"] = "Nemotron-Parse" (the native champion; overridable)
# An OPTIONAL cheap region-heuristic (multi-table page OR a very large table region) can ALSO
# trip the route when explicitly enabled, as a bridge until a real spanning-detector exists:
#   * cfg["complex_table_by_region"] = True        -> use the cheap region signal too (default OFF)
#   * cfg["complex_table_min_regions"] = 2         -> >=N table-class regions => complex
#   * cfg["complex_table_min_area_frac"] = 0.5     -> a table region >= this frac of the page => complex
# FOLLOW-UP (documented, NOT done here): an automatic spanning/merged-cell detector at assess
# time (e.g. ruling-line / cell-grid analysis adding a `table_complexity` field to PageAssessment)
# is the principled trigger; the cfg flag is the opt-in until that lands.
_COMPLEX_TABLE_DEFAULT_MODEL = "Nemotron-Parse"
# Routing-decision counters (only touched when HOPPER_NATIVE_TABLE_PAGES_ONLY=1); read by the proof script.
NATIVE_ROUTING_STATS = {"sent_native": 0, "skipped_no_table_region": 0, "skipped_two_panel": 0}


def _top_language(assessment: PageAssessment, cfg: Optional[dict]) -> Optional[str]:
    """Return the best-guess base language code for the page, or ``None``.

    Robust to scanned pages that carry an empty ``languages`` list (the assessor
    cannot language-ID a scan without text). In that case fall back to a
    doc-level hint the orchestrator may pass via ``cfg`` (keys tried, in order:
    ``"doc_language"`` then ``"language"``). Returns ``None`` ("unknown scanned")
    when nothing is known, which routes to the default scanned-prose route.
    """
    langs = assessment.languages or []
    if langs:
        top = langs[0].get("lang")
        if top:
            return str(top).lower().split("-")[0]
    if cfg:
        hint = cfg.get("doc_language") or cfg.get("language")
        if hint:
            return str(hint).lower().split("-")[0]
    return None


def _has_embedded_text(assessment: PageAssessment) -> bool:
    """True if the page carries usable embedded PDF text (non-empty after strip)."""
    txt = assessment.embedded_text
    return bool(txt and txt.strip())


def _detect_spanning(assessment: PageAssessment, cfg: dict) -> bool:
    """G2 auto-detector path: True iff a ``table`` region looks like it has colspan/merged
    cells (per `assess.table_complexity.is_spanning`). Fail-safe: any missing image / missing
    cv2 / error -> False (route stays on the GGUF default; never raises into dispatch)."""
    if not assessment.image_path:
        return False
    table_regions = [r for r in (assessment.regions or [])
                     if (r.cls or "").lower() == "table"]
    if not table_regions:
        return False
    thr = float(cfg.get("complex_table_span_threshold", 0.44))
    try:
        from .assess.table_complexity import is_spanning
    except Exception:
        return False
    for r in table_regions:
        try:
            if is_spanning(assessment.image_path, r.bbox, threshold=thr):
                return True
        except Exception:
            continue
    return False


def _is_complex_table(assessment: PageAssessment, cfg: dict) -> bool:
    """G2: should this table page take the difficulty-aware NATIVE Nemotron-Parse route?

    Returns ``True`` only when the complex-table route is opted in via ``cfg`` AND the
    page qualifies as "complex". DEFAULT-OFF: with no ``cfg["complex_table_route"]`` this
    is always ``False`` so production routing is byte-identical.

    Qualification (any opted-in signal):
      * **flag-only (default opt-in)** — ``cfg["complex_table_route"]`` is truthy. With no
        region heuristic enabled, EVERY English/Latin table page on this corpus is treated as
        complex (the corpus is opted in wholesale). This is the honest default because
        :class:`~hopperline.schema.PageAssessment` carries no spanning/merged-cell signal.
      * **cheap region heuristic (optional)** — additionally, when
        ``cfg["complex_table_by_region"]`` is truthy, a page also qualifies if it has
        ``>= cfg["complex_table_min_regions"]`` (default 2) ``table``-class regions OR any
        single ``table`` region covering ``>= cfg["complex_table_min_area_frac"]`` (default
        0.5) of the page area. This is a bridge until an automatic spanning-detector exists.

    Note: the caller has already restricted this to the English/Latin ``table`` structural
    route (Cyrillic/non-English-Latin tables are NEVER sent here — they stay faithful).

    Args:
        assessment: the page's assessor seed (used for ``table``-region geometry).
        cfg: orchestrator config (the opt-in flags live here).

    Returns:
        ``True`` iff the page should route to the native complex-table champion.
    """
    if not cfg.get("complex_table_route"):
        return False  # DEFAULT-OFF: route disabled -> never complex.

    # Flag-guarded (env HOPPER_NATIVE_TABLE_PAGES_ONLY=1, default OFF): send a page to the native
    # tier ONLY when the layout stage found >= 1 table region AND the page is not a two-panel statement (measured on
    # the OCC 1860s-1880s volumes: Resources | Liabilities panels side by side are mis-keyed by Nemotron-Parse —
    # blank-row collapse — while wide single-header grids are recovered near-perfectly, 1930 volume 22/27 PASS).
    # Two-panel = two table regions side by side (x-ranges disjoint, vertical overlap >= 60 % of the shorter) OR a
    # single table region wider than 85 % of the page whose OCR text layer shows two label columns (not available
    # here) — only the geometric test is applied. Decisions are counted in NATIVE_ROUTING_STATS for the proof log.
    if os.environ.get("HOPPER_NATIVE_TABLE_PAGES_ONLY", "") == "1":
        regions = assessment.regions or []
        tabs = [r for r in regions if (r.cls or "").lower() == "table" and r.bbox]
        if not tabs:
            NATIVE_ROUTING_STATS["skipped_no_table_region"] += 1
            return False
        def _two_panel() -> bool:
            for i in range(len(tabs)):
                for j in range(i + 1, len(tabs)):
                    a, b = tabs[i].bbox, tabs[j].bbox
                    x_disjoint = a[2] <= b[0] or b[2] <= a[0]
                    ov = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
                    shorter = max(1.0, min(a[3] - a[1], b[3] - b[1]))
                    if x_disjoint and ov / shorter >= 0.6:
                        return True
            return False
        # Measured on 60 sample pages: the layout stage emits ONE table region for a whole
        # two-panel statement page, so the geometric test alone never fires. The statements always carry
        # both panel headings in the page's OCR text layer, so that text signal is the working exclusion.
        emb = (getattr(assessment, "embedded_text", "") or "").lower()
        text_two_panel = ("resources" in emb and "liabilities" in emb)
        if _two_panel() or text_two_panel:
            NATIVE_ROUTING_STATS["skipped_two_panel"] += 1
            return False
        NATIVE_ROUTING_STATS["sent_native"] += 1
        return True

    # AUTO SPANNING-DETECTOR (Step 6, preferred when enabled): a REAL structure signal —
    # is_spanning() inspects the table-region image for colspan/merged cells (where Nemotron
    # beats GLM), replacing the region-heuristic proxy that fired 0x on the real corpus.
    # Default-OFF (cfg["complex_table_detector"] unset -> fall through unchanged). Validated
    # F1 0.712 @thr 0.44; false positives are quality-harmless (Nemotron >= GLM on all tables),
    # so this only amortises the swap.
    if cfg.get("complex_table_detector"):
        return _detect_spanning(assessment, cfg)

    # flag-only opt-in: the corpus is opted in, so every EN/Latin table page is "complex"
    # UNLESS the caller asked to gate on the cheap region signal instead.
    if not cfg.get("complex_table_by_region"):
        return True

    # cheap region heuristic (optional bridge until a real spanning-detector lands).
    regions = assessment.regions or []
    table_regions = [r for r in regions if (r.cls or "").lower() == "table"]
    if not table_regions:
        return False

    min_regions = int(cfg.get("complex_table_min_regions", 2))
    if len(table_regions) >= min_regions:
        return True

    page_area = float(assessment.width or 0) * float(assessment.height or 0)
    if page_area <= 0:
        return False
    min_area_frac = float(cfg.get("complex_table_min_area_frac", 0.5))
    for r in table_regions:
        x0, y0, x1, y1 = r.bbox
        area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
        if area / page_area >= min_area_frac:
            return True
    return False


# --------------------------------------------------------------------------- #
# B5 — HANDWRITTEN-EQUATION ROUTE (additive, default-OFF). See `_is_handwritten_equation`.
# --------------------------------------------------------------------------- #
# Gold backing (eq_handwritten gold): Uni-MuMER beats Chandra-OCR-2 on
# HANDWRITTEN math (CDM 0.835 clean / 0.821 noisy vs Chandra ~0.658) but LOSES on
# PRINTED math (CDM 0.326 < Chandra 0.493). So an equation page must split by
# handwritten-ness: printed -> Chandra (unchanged), handwritten -> Uni-MuMER (native).
#
# SIGNAL — HONEST STATUS: `PageAssessment` carries NO handwriting signal (no ink
# class, no stroke analysis). There is therefore no reliable automatic trigger yet,
# so this route is **cfg-gated and DEFAULT-OFF**:
#   * cfg["equations_are_handwritten"] = True  -> the corpus is handwritten-math
#     (e.g. a CROHME / lecture-notes batch); every equation page takes Uni-MuMER.
#   * cfg["doc_hint"] == "handwritten_math"     -> same, via the generic doc hint.
# An OPTIONAL detector hook (cfg["handwritten_eq_detector"]) is reserved for a future
# assess-time ink/stroke detector; until one is built+validated on real HW-math gold
# it FAIL-SAFES to the printed route (returns False), exactly like the spanning path
# did before is_spanning() landed. With no cfg keys this is always False -> printed
# routing is byte-identical.
def _is_handwritten_equation(assessment: PageAssessment, cfg: dict) -> bool:
    """B5: should this equation page take the NATIVE Uni-MuMER handwritten-math route?

    DEFAULT-OFF: with no ``cfg`` opt-in this is always ``False`` so an equation page
    routes to Chandra-OCR-2 (printed champion) exactly as before. Fail-safe: any
    detector error -> ``False`` (printed route); never raises into dispatch.
    """
    # primary gate: explicit corpus/doc hint (zero-risk, no image needed).
    if cfg.get("equations_are_handwritten"):
        return True
    if str(cfg.get("doc_hint", "")).lower() == "handwritten_math":
        return True
    # optional future detector hook — reserved; no validated detector yet -> fail-safe.
    if cfg.get("handwritten_eq_detector"):
        try:
            from .assess.handwriting import is_handwritten_equation as _det
        except Exception:
            return False
        try:
            return bool(_det(assessment, cfg))
        except Exception:
            return False
    return False


def make_work_order(assessment: PageAssessment, cfg: Optional[dict] = None) -> WorkOrder:
    """Map a :class:`PageAssessment` to a :class:`WorkOrder` (deterministic).

    Parameters
    ----------
    assessment:
        The assessor's per-page seed (Station 2 output).
    cfg:
        Optional orchestrator config. Currently consulted only for a doc-level
        language hint (``"doc_language"`` / ``"language"``) used to route scanned
        pages whose per-page ``languages`` list is empty.

    Returns
    -------
    WorkOrder
        Whole-page work order (``region_idxs`` is ``None`` for now). Every page
        is still fully extracted downstream; this only chooses HOW.
    """
    cfg = cfg or {}
    describe_figures = bool(assessment.has_figures)

    # ---- 1. Born-digital bypass ------------------------------------------- #
    # ``cfg["force_scanned"]`` (set by image-only profiles like ``archival``) pins the
    # VLM-OCR path even if a stray text layer is present — never trust a thin OCR layer
    # on an archival image scan.
    if (assessment.has_text_layer and not assessment.is_scanned
            and _has_embedded_text(assessment) and not cfg.get("force_scanned")):
        spec = ROUTING_TABLE["embedded_text"]
        notes_parts: list[str] = []
        # Tables/equations on a digital page may still need a structure pass that
        # the base embedded-text route does not perform — flag for a later pass.
        if assessment.has_tables:
            notes_parts.append("has_tables: structure pass may be needed (embedded text route is body-only)")
        if assessment.has_equations:
            notes_parts.append("has_equations: structure pass may be needed (embedded text route is body-only)")
        return WorkOrder(
            page_idx=assessment.page_idx,
            route="embedded_text",
            model=spec["model"],
            prompt_id=spec["prompt_id"],
            dpi=assessment.dpi,
            engine=spec["engine"],
            runtime=spec.get("runtime", "llama.cpp"),
            region_idxs=None,
            describe_figures=describe_figures,
            notes="; ".join(notes_parts),
        )

    # ---- 2. Scanned / no text layer: route by content + language ---------- #
    top_lang = _top_language(assessment, cfg)
    is_cyrillic = top_lang in CYRILLIC_LANGS
    is_latin_preserve = top_lang in LANG_PRESERVE_LANGS

    # Priority: equations > tables (by script) > prose (by script).
    # (Equations are the most specialised model; tables drive a DPI bump; a Cyrillic /
    # non-English-Latin page gets its lang-preserve route so orthography is kept.)
    if assessment.has_equations:
        # B5: split printed vs handwritten math. DEFAULT-OFF -> "equation" (Chandra,
        # printed champion); only the cfg-gated handwritten path takes Uni-MuMER (native).
        route = "equation_handwritten" if _is_handwritten_equation(assessment, cfg) else "equation"
    elif assessment.has_tables and is_cyrillic:
        route = "cyrillic_table"
    elif assessment.has_tables and is_latin_preserve:
        route = "latin_preserve_table"
    elif assessment.has_tables:
        route = "table"
    elif is_cyrillic:
        route = "cyrillic"
    elif is_latin_preserve:
        route = "latin_preserve"
    else:
        route = "default"

    # ---- TOC-triage pre-pass (CPU, fail-safe) -------- #
    # A TOC / leader-dot page ("Item 5 .......... 38") is reasonably read as PROSE, not a grid;
    # GLM-OCR's fin-table "collapse cluster" is dominated by these. When the page routed to the
    # TABLE route AND the triage is enabled AND is_toc_layout fires (score >= threshold), reroute
    # to the body-text route so the page is read as prose (the table reader collapses on it).
    # CPU-only (cv2/numpy), fail-safe (never raises into dispatch), default-OFF unless cfg enables.
    # Only EN/Latin table routes are eligible (Cyrillic/Latin-preserve table grids are faithful
    # routes and untouched). ROLLBACK: set cfg["toc_triage_enabled"]=False.
    toc_rerouted = False
    if route == "table" and cfg.get("toc_triage_enabled") and assessment.image_path:
        thr = float(cfg.get("toc_triage_threshold", 0.5))
        try:
            from .assess.toc_triage import is_toc_layout
            is_toc, _score, _sig = is_toc_layout(assessment.image_path, threshold=thr)
        except Exception:
            is_toc, _score = False, 0.0
        if is_toc:
            route = "default"
            toc_rerouted = True

    spec = dict(ROUTING_TABLE[route])

    # ---- HL2 per-region model resolution (the real-gold routing) ---------- #
    # STRUCTURAL routes -> structural_model (GLM-OCR); FAITHFUL routes -> extractor_model
    # (dots.ocr). This routes table/scanned-English/equation to the doc-specialist while
    # keeping Cyrillic/non-English-Latin on the faithful default (no real gold to override).
    #
    # R1 Cyrillic-safety guard (2026-06-03): GLM-OCR is Cyrillic-TOXIC (modernises ~76% of
    # archaic letters). On a SCAN the page has no text layer to script-detect pre-OCR, so a
    # Cyrillic scan that failed language-ID arrives here as top_lang=None ("unknown"). If we
    # let unknown-language PROSE take the GLM structural route it would be silently corrupted.
    # dots.ocr ≈ GLM on English prose anyway and is faithful for Cyrillic, so we keep
    # unknown-language scanned PROSE (the "default" route) on the faithful dots.ocr path: we
    # only apply the GLM structural override when the language is known (English-confident
    # pages are unaffected; they have a real top_lang and still go to GLM). Set
    # cfg["assume_cyrillic_safe"]=True to opt back into GLM for unknown-language prose when the
    # corpus is known to be Latin-only (rare; e.g. a confirmed English-only batch with bad lang-ID).
    #
    # Residual risk: unknown-language TABLES still take the "table" structural route -> GLM,
    # because tables genuinely need GLM's structure (TEDS) and dots loses grids. A mis-IDed
    # Cyrillic-TABLE scan (no per-page lang, no doc_language hint) is therefore the rare
    # residual that GLM could modernise. Not over-engineered here: pass cfg["doc_language"] for
    # known-Cyrillic corpora (routes to cyrillic_table/dots), which removes the residual entirely.
    structural_safe = (
        route == "table"            # tables need GLM structure regardless (residual risk noted above)
        or top_lang is not None     # known language -> GLM is the evidence-backed reader
        or bool(cfg.get("assume_cyrillic_safe"))  # explicit opt-in for known Latin-only corpora
    )
    if route in _STRUCTURAL_ROUTES and cfg.get("structural_model") and structural_safe:
        spec["model"] = str(cfg["structural_model"])
    elif route in _FAITHFUL_ROUTES and cfg.get("extractor_model"):
        spec["model"] = str(cfg["extractor_model"])

    # Explicit OFAT/battery sweep: ``cfg["default_model"]`` pins one model across the
    # prose/table/equation routes (overrides HL2 per-region). Set only by callers doing a
    # deliberate sweep — the HL2 orchestrator does NOT auto-set it when structural_model is present.
    if cfg.get("default_model") and route in (_STRUCTURAL_ROUTES | _FAITHFUL_ROUTES):
        spec["model"] = str(cfg["default_model"])

    # Optional opt-in: dense Cyrillic table grids can be sent to Qianfan-OCR
    # (table-heavy Cyrillic champion) when the orchestrator requests it.
    if route == "cyrillic_table" and cfg.get("cyrillic_table_model"):
        spec["model"] = str(cfg["cyrillic_table_model"])

    # ---- G2 difficulty-aware table override (additive, DEFAULT-OFF) ------- #
    # Only the English/Latin structural ``table`` route is eligible: Cyrillic tables take
    # ``cyrillic_table`` (_FAITHFUL_ROUTES) and never reach here, so they STAY on dots.ocr.
    # When the corpus is opted in (cfg["complex_table_route"]) and the page qualifies as
    # complex (see `_is_complex_table`), send it to the NATIVE Nemotron-Parse champion
    # (runtime="native"). This is the LAST table decision so it wins over the GLM
    # structural_model assignment above for complex pages. Default-OFF -> byte-identical.
    complex_table = route == "table" and _is_complex_table(assessment, cfg)
    if complex_table:
        spec["model"] = str(cfg.get("complex_table_model") or _COMPLEX_TABLE_DEFAULT_MODEL)
        spec["runtime"] = "native"

    # ---- full-corpus extractor pin (LAST WORD) ----------- #
    # ``cfg["extractor_model_all"]`` (set only by the CLI --extractor-model seam, cli.py)
    # forces EVERY model-routed page/region to the pinned model. This closes a gap:
    # the ``equation`` route carries a
    # hardcoded ROUTING_TABLE model (Chandra-OCR-2) and is in NEITHER _STRUCTURAL_ROUTES
    # nor _FAITHFUL_ROUTES, so the structural/extractor key pin never reached it —
    # blocks went to Chandra on equation-classified pages; the stale comment
    # above ("equation -> structural_model") predates the route sets. Also covers:
    # ``equation_handwritten`` (its table names the native alias "Uni-MuMER", not the
    # ROSTER alias "Uni-MuMER-3B") and the structural_safe=False fallthrough that kept
    # unknown-language default/table pages on dots.ocr. ``pymupdf`` is the born-digital
    # text layer, not a model — exempt. Default (key absent): byte-identical routing.
    _pinned_all = cfg.get("extractor_model_all")
    if _pinned_all and route != "embedded_text" and spec.get("model") not in (None, "pymupdf"):
        spec["model"] = str(_pinned_all)
        spec.pop("runtime", None)  # native-runtime champion hint must not leak onto the pinned model

    # DPI: honour the route's bump floor (e.g. tables -> >=300) but never lower
    # the assessor's chosen DPI.
    dpi = assessment.dpi
    bump = spec.get("bump_dpi_to")
    if bump:
        dpi = max(assessment.dpi, int(bump))

    # ---- region-aware OUTPUT-token cap ------------- #
    # The production engine servers default infer(max_tokens=4096) and extract.py never overrode
    # it, so EVERY OCR/table read was silently truncated to 4096 output tokens (a 64k-char Census
    # table cannot be emitted under that regardless of -c). Set a per-page cap on the work order:
    #   * TABLE-bearing routes -> cfg["max_tokens_table"] (>=24576 per ship decision; a large
    #     table needs the headroom — this is the route that was actually being truncated),
    #   * everything else (clean/scanned prose, equations) -> cfg["max_tokens_text"] (4096, the
    #     prior default). The ship note is explicit that a blanket 24k everywhere would needlessly
    #     slow clean-text pages, so only the table routes take the big cap.
    # DEFAULT-SAFE: if neither cfg key is present, leave max_tokens=None -> extract.py calls
    # server.infer(image, prompt) with NO override -> byte-identical legacy 4096-server-default.
    # ROLLBACK: set cfg["max_tokens_table"]=4096 (or unset both keys).
    _TABLE_ROUTES = ("table", "cyrillic_table", "latin_preserve_table")
    max_tokens: Optional[int] = None
    if route in _TABLE_ROUTES and cfg.get("max_tokens_table"):
        max_tokens = int(cfg["max_tokens_table"])
    elif cfg.get("max_tokens_text"):
        max_tokens = int(cfg["max_tokens_text"])

    notes_parts = []
    if top_lang is None:
        if route == "default":
            notes_parts.append(
                "unknown scanned language: kept on faithful dots.ocr default "
                "(R1 Cyrillic-safety guard — GLM structural override skipped)"
            )
        elif route == "table":
            notes_parts.append(
                "unknown scanned language: table route -> GLM structural "
                "(residual Cyrillic-table risk; pass cfg doc_language for known-Cyrillic corpora)"
            )
        else:
            notes_parts.append("unknown scanned language: default scanned-prose route")
    if assessment.has_tables and assessment.has_equations:
        notes_parts.append("page also has tables (routed by equation model)")
    if complex_table:
        notes_parts.append(
            f"G2 complex-table route: native {spec['model']} (cfg complex_table_route ON)"
        )
    if toc_rerouted:
        notes_parts.append(
            "TOC-triage: page detected as TOC/leader-dot layout -> rerouted "
            "table -> body-text (default) route"
        )

    return WorkOrder(
        page_idx=assessment.page_idx,
        route=route,
        model=spec["model"],
        prompt_id=spec["prompt_id"],
        dpi=dpi,
        engine=spec["engine"],
        runtime=spec.get("runtime", "llama.cpp"),
        region_idxs=None,
        describe_figures=describe_figures,
        max_tokens=max_tokens,
        notes="; ".join(notes_parts),
    )


# --------------------------------------------------------------------------- #
# Smoke test                                                                    #
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import json
    from pathlib import Path

    from .schema import Region, dumps

    sample_dir = Path(__import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "Processing", "sample_doc"))

    print("=== Real sample assessments ===")
    for name in ("p0001.json", "p0002.json", "p0003.json"):
        path = sample_dir / name
        if not path.is_file():
            print(f"[skip] {path} not found")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        pa = PageAssessment.from_dict(data)
        wo = make_work_order(pa)
        print(f"\n--- {name} (scanned={pa.is_scanned}, text_layer={pa.has_text_layer}, "
              f"tables={pa.has_tables}, eq={pa.has_equations}, figs={pa.has_figures}, "
              f"langs={pa.languages}) ---")
        print(dumps(wo))

    print("\n=== Synthetic: born-digital page -> embedded_text ===")
    digital = PageAssessment(
        page_idx=0,
        width=1200,
        height=1600,
        dpi=200,
        is_scanned=False,
        has_text_layer=True,
        embedded_text="This page has a real PDF text layer.\nSecond line.",
        languages=[{"lang": "en", "conf": 0.99}],
        columns=1,
        reading_order=[0, 1],
        regions=[Region(cls="text", bbox=[10, 10, 100, 50], conf=0.9)],
        has_tables=True,        # exercise the table-note branch
        has_equations=False,
        has_figures=True,       # exercise describe_figures
        page_number_guess="12",
    )
    wo = make_work_order(digital)
    print(dumps(wo))
    assert wo.route == "embedded_text", wo.route
    assert wo.model == "pymupdf", wo.model
    assert wo.prompt_id == "", repr(wo.prompt_id)
    assert wo.dpi == 200, wo.dpi
    assert wo.describe_figures is True
    assert "has_tables" in wo.notes
    print("[OK] born-digital -> embedded_text / pymupdf, figures flagged, table note present")

    print("\n=== Synthetic: Cyrillic table page -> cyrillic_table dots.ocr/p05 + bumped DPI ===")
    cyr_table = PageAssessment(
        page_idx=5,
        width=1368,
        height=2190,
        dpi=200,
        is_scanned=True,
        has_text_layer=False,
        embedded_text=None,
        languages=[{"lang": "ru", "conf": 0.96}, {"lang": "uk", "conf": 0.31}],
        columns=2,
        reading_order=[0, 1],
        regions=[Region(cls="table", bbox=[10, 10, 900, 1200], conf=0.8)],
        has_tables=True,
        has_equations=False,
        has_figures=False,
        page_number_guess=None,
    )
    wo = make_work_order(cyr_table)
    print(dumps(wo))
    assert wo.route == "cyrillic_table", wo.route
    assert wo.model == "dots.ocr", wo.model
    assert wo.prompt_id == "p05", wo.prompt_id
    assert wo.dpi == 300, wo.dpi
    print("[OK] Cyrillic table -> dots.ocr / p05 / dpi bumped to 300")

    # And the opt-in Qianfan-OCR override for dense Cyrillic table grids:
    wo_q = make_work_order(cyr_table, cfg={"cyrillic_table_model": "Qianfan-OCR"})
    assert wo_q.model == "Qianfan-OCR", wo_q.model
    print("[OK] cfg cyrillic_table_model=Qianfan-OCR override honoured")

    # Bonus: prove the doc-level language hint reaches an empty-language scan,
    # and that a plain Cyrillic prose scan (no tables) routes to dots.ocr/p05.
    print("\n=== Synthetic: scanned prose, language via cfg hint -> cyrillic ===")
    cyr_prose = PageAssessment(
        page_idx=2,
        width=1368,
        height=2190,
        dpi=200,
        is_scanned=True,
        has_text_layer=False,
        embedded_text=None,
        languages=[],                       # scan: no per-page language
        columns=1,
        reading_order=[0],
        regions=[Region(cls="text", bbox=[10, 10, 900, 1200], conf=0.9)],
        has_tables=False,
        has_equations=False,
        has_figures=False,
        page_number_guess=None,
    )
    wo = make_work_order(cyr_prose, cfg={"doc_language": "uk"})
    print(dumps(wo))
    assert wo.route == "cyrillic" and wo.model == "dots.ocr" and wo.prompt_id == "p05", wo
    print("[OK] empty-language scan + cfg doc_language=uk -> cyrillic / dots.ocr / p05")

    # region-aware output cap on the work order ------------------------- #
    print("\n=== region-aware max_tokens on the work order ===")
    en_table = PageAssessment(
        page_idx=9, width=1368, height=2190, dpi=200, is_scanned=True,
        has_text_layer=False, embedded_text=None,
        languages=[{"lang": "en", "conf": 0.97}], columns=1, reading_order=[0],
        regions=[Region(cls="table", bbox=[10, 10, 1200, 1800], conf=0.8)],
        has_tables=True, has_equations=False, has_figures=False, page_number_guess=None,
        image_path=None,
    )
    caps = {"max_tokens_table": 24576, "max_tokens_text": 4096,
            "structural_model": "GLM-OCR", "doc_language": "en"}
    wo = make_work_order(en_table, cfg=caps)
    print(f"  EN table -> route={wo.route} model={wo.model} max_tokens={wo.max_tokens}")
    assert wo.route == "table" and wo.max_tokens == 24576, wo
    # clean EN prose gets the text cap
    en_prose = PageAssessment(
        page_idx=10, width=1368, height=2190, dpi=200, is_scanned=True,
        has_text_layer=False, embedded_text=None,
        languages=[{"lang": "en", "conf": 0.97}], columns=1, reading_order=[0],
        regions=[Region(cls="text", bbox=[10, 10, 1200, 1800], conf=0.9)],
        has_tables=False, has_equations=False, has_figures=False, page_number_guess=None,
        image_path=None,
    )
    wo = make_work_order(en_prose, cfg=caps)
    print(f"  EN prose -> route={wo.route} model={wo.model} max_tokens={wo.max_tokens}")
    assert wo.route == "default" and wo.max_tokens == 4096, wo
    # DEFAULT-SAFE: with no cap cfg keys, max_tokens stays None (legacy server-default applies).
    wo = make_work_order(en_table, cfg={"structural_model": "GLM-OCR", "doc_language": "en"})
    assert wo.max_tokens is None, f"expected None (legacy) when no cap cfg, got {wo.max_tokens}"
    print("  [OK] table->24576, text->4096, no-cfg->None (legacy 4096 server default)")

    # TOC-triage reroute (default-OFF unless enabled; image-gated) ---------- #
    print("\n=== TOC-triage table->body-text reroute (default-OFF / fail-safe) ===")
    # No cfg flag => no reroute, even with a TOC-ish page (byte-identical legacy table route).
    wo = make_work_order(en_table, cfg={"structural_model": "GLM-OCR", "doc_language": "en"})
    assert wo.route == "table", wo
    # Flag ON but image_path is None => fail-safe stays on the table route (never raises).
    wo = make_work_order(en_table, cfg={"toc_triage_enabled": True, "doc_language": "en",
                                        "structural_model": "GLM-OCR"})
    assert wo.route == "table", f"None image must NOT reroute (fail-safe), got {wo.route}"
    print("  [OK] no-flag -> table (unchanged); flag-ON+no-image -> table (fail-safe)")

    # B5 — handwritten-equation split (default-OFF; cfg-gated; native Uni-MuMER) ----------------- #
    print("\n=== B5: handwritten-equation route split (default-OFF / cfg-gated / fail-safe) ===")
    eq_page = PageAssessment(
        page_idx=11, width=1368, height=2190, dpi=200, is_scanned=True,
        has_text_layer=False, embedded_text=None,
        languages=[{"lang": "en", "conf": 0.97}], columns=1, reading_order=[0],
        regions=[Region(cls="equation", bbox=[10, 10, 1200, 600], conf=0.8)],
        has_tables=False, has_equations=True, has_figures=False, page_number_guess=None,
        image_path=None,
    )
    # default: printed -> Chandra (byte-identical legacy).
    wo = make_work_order(eq_page)
    assert wo.route == "equation" and wo.model == "Chandra-OCR-2" and wo.runtime == "llama.cpp", wo
    # cfg corpus hint: handwritten -> Uni-MuMER (native).
    wo = make_work_order(eq_page, cfg={"equations_are_handwritten": True})
    assert wo.route == "equation_handwritten" and wo.model == "Uni-MuMER" and wo.runtime == "native", wo
    # generic doc_hint path.
    wo = make_work_order(eq_page, cfg={"doc_hint": "handwritten_math"})
    assert wo.route == "equation_handwritten" and wo.model == "Uni-MuMER", wo
    # detector hook with no validated detector -> fail-safe to printed Chandra.
    wo = make_work_order(eq_page, cfg={"handwritten_eq_detector": True})
    assert wo.route == "equation" and wo.model == "Chandra-OCR-2", wo
    print("  [OK] default->Chandra(printed); equations_are_handwritten/doc_hint->Uni-MuMER(native); "
          "detector-no-impl->fail-safe Chandra")

    print("\nAll dispatch smoke-test assertions passed.")
