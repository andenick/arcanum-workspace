"""Hopper Line — named extraction PROTOCOLS (per-corpus profiles).

A *profile* bundles, under one name, everything that differs between corpora:
  * ``config`` — :class:`hopperline.config.PipelineConfig` field overrides
    (extractor/escalate/describe model, pipeline mode, DPI);
  * ``cfg``    — the runtime overlay merged into the dict the orchestrator threads to
    ``dispatch.make_work_order`` + the pipelines (language hint, champion overrides,
    ``force_scanned``, gate thresholds, …).

The frozen Assembly-Line Battery champions stay the **general** default — selecting
``general`` (or no profile) is byte-identical to today's bare ``run``. Other profiles
only *narrow* the routing for a known corpus.

Add a new protocol by adding one entry to :data:`PROFILES` — nothing else changes
(``--profile <name>`` and ``--list-profiles`` pick it up automatically).

Levers a profile can set (all already honoured by config/dispatch/_common):
  config:  extractor_model · escalate_model · describe_model · pipeline_mode · dpi · layout_backend
  cfg:     doc_language (force routing on text-less scans) · force_scanned (pin VLM-OCR,
           skip born-digital bypass) · default_model · cyrillic_table_model ·
           champion_models {table|equation|prose_scan|cyrillic|figure -> model} ·
           escalate_model · gate thresholds
"""
from __future__ import annotations

from dataclasses import replace
from typing import Optional

from .config import PipelineConfig


# --------------------------------------------------------------------------- #
# Profile registry — one entry per corpus/task protocol.                       #
# --------------------------------------------------------------------------- #
PROFILES: dict[str, dict] = {
    # The frozen-champion any-language default. Born-digital bypass + language
    # auto-detect; dots.ocr extractor, mode-C gate-escalate to olmOCR-2-7B, gemma
    # figure descriptions. Selecting this changes nothing vs a bare run.
    "general": {
        "description": "Any-language, mixed born-digital/scanned. Auto-detect everything; "
                       "frozen battery champions (dots.ocr · mode C · olmOCR escalate · gemma describe).",
        "config": {},
        "cfg": {},
    },

    # USSR / Russian statistical material: Cyrillic (often pre-reform orthography),
    # scanned, dense statistical-yearbook grid tables. Force Cyrillic lang-preserve
    # routing (p05) EVEN on text-less scans (per-page language-ID fails on a scan), bump
    # DPI for grid clarity, and escalate flagged pages to olmOCR-2-7B (verified clean,
    # no chain-of-thought leak, on scanned RU). dots.ocr keeps Cyrillic table fidelity.
    "ussr": {
        "description": "Russian/Cyrillic scanned statistical yearbooks (pre-reform orthography, dense "
                       "grid tables). Forces Cyrillic lang-preserve routing on text-less scans, DPI 300, "
                       "olmOCR-2-7B escalation.",
        "config": {"dpi": 300, "pipeline_mode": "C", "escalate_model": "olmOCR-2-7B"},
        "cfg": {"doc_language": "ru"},
    },

    # archival: Swedish printed historical archival scans (Stockholm City Archive, ~1926,
    # image-only JPGs). Old Swedish orthography, leader-dotted financial/tax tables,
    # two-column abbreviation lists. Force Swedish lang-preserve (p05) so the orthography
    # is kept verbatim; treat input as scanned (image-only — never trust a stray text
    # layer); DPI 300 for the dense small print + leader-dot/grid clarity.
    "archival": {
        "description": "Swedish printed historical archival scans (image-only, old orthography, "
                       "leader-dotted financial tables). Forces Swedish lang-preserve routing, "
                       "scanned-only (no born-digital bypass), DPI 300.",
        "config": {"dpi": 300, "pipeline_mode": "C", "escalate_model": "olmOCR-2-7B"},
        "cfg": {"doc_language": "sv", "force_scanned": True},
    },

    # Example of "any other task": equation-heavy academic papers. Usually born-digital
    # (the bypass handles body text); equations route to the dedicated math OCR
    # Chandra-OCR-2 (pinned defensively here). Skips figure description by default
    # (paper figures are lower-value for a math-extraction pass; drop describe_model).
    "math": {
        "description": "Equation-heavy academic papers. Born-digital bypass for body text; equations -> "
                       "Chandra-OCR-2 (dedicated math OCR). Figure description off by default.",
        "config": {"pipeline_mode": "C", "describe_model": None},
        "cfg": {"champion_models": {"equation": "Chandra-OCR-2"}},
    },

    # a handwriting archive: one scholar's mixed archive — born-digital papers +
    # scanned letters, his handwritten lecture notes/flash cards (English cursive),
    # I-O tables, graphs, equations, annotated marginalia. A 2026-06-30 gold-free
    # human-anchored study (3 probes / ~135 pages) found the frozen `general` champions
    # already read this corpus well (~93% human-faithful across content types, incl.
    # handwritten equations 7/7 and I-O tables 7/7) — so this profile is a THIN
    # optimization over general, NOT a fork: keep the born-digital bypass (handwriting has ~1,139
    # born-digital PDFs — never force_scanned globally), pin DPI 300 (dense small-print
    # tables / faint cursive on the scanned lane) and the English lang-route. Champions
    # unchanged. QA = human spot-check (the automated E2 judge was unreliable).
    "handwriting": {
        "description": "a handwriting archive — mixed born-digital + scanned archival (letters, "
                       "handwritten lecture notes/flash cards, I-O tables, graphs, equations, "
                       "marginalia). Thin optimization over general: born-digital bypass kept, "
                       "DPI 300 for dense scans, English lang-route; frozen champions. QA via human spot-check.",
        "config": {"dpi": 300, "pipeline_mode": "C"},
        "cfg": {"doc_language": "en"},
    },

    # MinerU2.5-Pro spine experiment (Phase 4.2 — English engine plan). The masterplan
    # recommends a layout-decoupled spine for English bulk text rather than dots.ocr
    # whole-page; this profile swaps the default extractor to MinerU2.5-Pro (native tier)
    # so the Phase-5 end-to-end bake-off can measure MinerU-spine vs dots.ocr on en_endtoend.
    # ADDITIVE + default-OFF: the `general` default (dots.ocr) is byte-identical; only an
    # explicit `--profile mineru` selects this. NOT a production default (gated, pending bake-off).
    "mineru": {
        "description": "MinerU2.5-Pro layout-decoupled spine experiment (vs dots.ocr default), "
                       "for the English-engine bake-off. Not a production default.",
        "config": {"extractor_model": "MinerU2.5-Pro", "pipeline_mode": "C"},
        "cfg": {},
    },
}

DEFAULT_PROFILE = "general"


def list_profiles() -> dict[str, str]:
    """Return ``{name: description}`` for every registered protocol."""
    return {name: spec["description"] for name, spec in PROFILES.items()}


def get(name: str) -> dict:
    """Return the raw profile spec for ``name`` (raises ``KeyError`` with the valid list)."""
    if name not in PROFILES:
        raise KeyError(f"unknown profile {name!r}; choose one of: {', '.join(sorted(PROFILES))}")
    return PROFILES[name]


def apply(name: str, base: Optional[PipelineConfig] = None) -> tuple[PipelineConfig, dict]:
    """Resolve a profile to ``(PipelineConfig, cfg_overlay)``.

    The profile's ``config`` overrides are applied on top of ``base`` (or fresh defaults);
    its ``cfg`` overlay is returned for the orchestrator to merge into the runtime cfg.
    The result's ``profile`` field records which protocol was applied.
    """
    spec = get(name)
    cfg_obj = base or PipelineConfig()
    overrides = dict(spec.get("config") or {})
    overrides["profile"] = name
    cfg_obj = replace(cfg_obj, **overrides)
    return cfg_obj, dict(spec.get("cfg") or {})
