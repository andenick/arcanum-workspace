"""Hopper configuration — model roster, per-model server flags, prompts, routing.

Roster configs and per-model quirks are the validated ones from the 2026-05-21 benchmark:
Gemma needs thinking disabled; only the Qwen-VL family
takes --image-min-tokens; F16 mmproj everywhere; temp 0.0; no repetition penalty.
"""
from pathlib import Path

HOPPER_ROOT = Path(__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper"))
MODELS = HOPPER_ROOT / "Models"
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
SERVER = HOPPER_ROOT / "llama.cpp" / "llama-server.exe"
HOST, PORT = "127.0.0.1", 8090

_IMT = ["--image-min-tokens", "1024"]                              # Qwen-VL family only
_NO_THINK = ["--chat-template-kwargs", '{"enable_thinking":false}']  # disable hybrid-thinking
_GEMMA = _NO_THINK                                                 # gemma alias (back-compat)

# name -> text gguf, vision mmproj, server flags, default sampling
ROSTER = {
    "dots.ocr":         dict(text="dots.ocr/dots.ocr-Q8_0.gguf",
                             mmproj="dots.ocr/mmproj-dots.ocr-f16.gguf",
                             srv=["-c", "16384", "-b", "4096", *_IMT], samp={"temperature": 0.0}),
    "Qwen3.6-VL-REAP":  dict(text="Qwen3.6-VL-REAP-26B-A3B-GGUF/Qwen3.6-VL-REAP-26B-A3B-text-Q4_K_M.gguf",
                             mmproj="Qwen3.6-VL-REAP-26B-A3B-GGUF/mmproj-REAP-26B-F16.gguf",
                             # _NO_THINK: Qwen3 honors enable_thinking:false under this llama.cpp
                             # build -> empty <think></think> + clean OCR (probed 2026-05-23).
                             # Without it Qwen leaks chain-of-thought prose into extraction output.
                             srv=["-c", "8192", *_IMT, *_NO_THINK], samp={"temperature": 0.0}),
    "Qianfan-OCR":      dict(text="Qianfan-OCR/Qianfan-OCR-q8_0.gguf",
                             mmproj="Qianfan-OCR/Qianfan-OCR-mmproj-f16.gguf",
                             # _NO_THINK: skip Qianfan's "Layout-as-Thought" dump (boxes/briefs
                             # inside <think>) -> OCR-only mode. Probed 2026-05-24.
                             srv=["-c", "8192", *_NO_THINK], samp={"temperature": 0.0}),
    "olmOCR-2-7B":      dict(text="olmOCR-2-7B/olmOCR-2-7B-1025-Q8_0.gguf",
                             mmproj="olmOCR-2-7B/mmproj-olmOCR-2-7B-1025-vision.gguf",
                             srv=["-c", "8192", *_IMT], samp={"temperature": 0.0}),
    # Bench candidates: Uni-MuMER (NeurIPS'25 handwritten-math, Qwen2.5-VL-3B
    # fine-tune; GGUF by mradermacher) and PaddleOCR-VL-1.6 (official GGUF, llama.cpp-supported
    # per ggml-org OCR blog). Bench-only — not engine defaults until promoted.
    "Uni-MuMER-3B":     dict(text="Uni-MuMER-3B-GGUF/Uni-MuMER-Qwen2.5-VL-3B.Q8_0.gguf",
                             mmproj="Uni-MuMER-3B-GGUF/Uni-MuMER-Qwen2.5-VL-3B.mmproj-f16.gguf",
                             srv=["-c", "8192", *_IMT], samp={"temperature": 0.0}),
    "PaddleOCR-VL-1.6": dict(text="PaddleOCR-VL-1.6-GGUF/PaddleOCR-VL-1.6-GGUF.gguf",
                             mmproj="PaddleOCR-VL-1.6-GGUF/PaddleOCR-VL-1.6-GGUF-mmproj.gguf",
                             srv=["-c", "8192", *_IMT], samp={"temperature": 0.0}),
    "GLM-OCR":          dict(text="GLM-OCR/GLM-OCR-Q8_0.gguf",
                             mmproj="GLM-OCR/mmproj-GLM-OCR-Q8_0.gguf",
                             srv=["-c", "8192", *_IMT], samp={"temperature": 0.2, "repeat_penalty": 1.1}),
    "gemma-4-26B-A4B":  dict(text="gemma-4-26B-A4B/gemma-4-26B-A4B-it-UD-Q4_K_XL.gguf",
                             mmproj="gemma-4-26B-A4B/mmproj-F16.gguf",
                             srv=["-c", "8192", *_GEMMA], samp={"temperature": 0.0}),
    # --- benchmark-only models (available for benchmark; not engine defaults) ---
    "gemma-4-E4B":      dict(text="gemma-4-E4B/gemma-4-E4B-it-Q8_0.gguf",
                             mmproj="gemma-4-E4B/mmproj-F16.gguf",
                             srv=["-c", "8192", *_GEMMA], samp={"temperature": 0.0}),
    "gemma-4-31B":      dict(text="gemma-4-31B/gemma-4-31B-it-Q4_K_M.gguf",
                             mmproj="gemma-4-31B/mmproj-F16.gguf",
                             srv=["-c", "8192", *_GEMMA], samp={"temperature": 0.0}),
    "GLM-4.6V-Flash":   dict(text="GLM-4.6V-Flash/GLM-4.6V-Flash-Q8_0.gguf",
                             mmproj="GLM-4.6V-Flash/mmproj-F16.gguf",
                             # _NO_THINK: GLM-4.6V leaks <think> in both runtimes (R3-HF) -> disable.
                             srv=["-c", "8192", *_NO_THINK], samp={"temperature": 0.0}),
    "Chandra-OCR-2":    dict(text="Chandra-OCR-2/chandra-ocr-2.Q8_0.gguf",
                             mmproj="Chandra-OCR-2/chandra-ocr-2.mmproj-f16.gguf",
                             # _NO_THINK: without it Chandra opens <think>, writes one
                             # sentence, then the whole transcription, and never closes the tag; _strip_think
                             # drops everything after an unclosed <think>, so the page is stored empty
                             # (probes: glib5_campaign/_chandra_probe2/3_20261127.py). Rollback: remove *_NO_THINK.
                             srv=["-c", "8192", *_IMT, *_NO_THINK], samp={"temperature": 0.0}),
    # FIGDESC v2 figure-describer champion.
    # Qwen3-VL-8B-Instruct GGUF (Q8_0 text + Q8_0 mmproj) — the figv2 schema describer (99/100
    # schema-valid, completeness 0.892, n=100). Launch args mirror the figdesc_v2 race registry row
    # (MODEL_REGISTRY.csv: -c 8192 --image-min-tokens 1024) and the Qwen-VL family discipline:
    # _IMT (Qwen-VL only) + _NO_THINK (Qwen3 hybrid-thinking honours enable_thinking:false under this
    # build -> clean output, no <think> leak; same as Qwen3.6-VL-REAP). The engine ModelServer adds
    # -ngl 99 -fa on + q8_0 KV from its own cmd template, matching the registry launch_args.
    "Qwen3-VL-8B-Instruct": dict(text="Qwen3-VL-8B-Instruct/Qwen3VL-8B-Instruct-Q8_0.gguf",
                             mmproj="Qwen3-VL-8B-Instruct/mmproj-Qwen3VL-8B-Instruct-Q8_0.gguf",
                             srv=["-c", "8192", *_IMT, *_NO_THINK], samp={"temperature": 0.0}),
    # Benchmark result: GGUF build of the degraded-EN escalation champion dots.mocr:
    # trusted CER 0.0124 ~ native 0.0118 (within noise) at ~3.6 s/page (2-4x faster than native,
    # no Paddle-style GGUF break). Serves escalation_model_en on the fast llama.cpp path instead
    # of NativeModelServer. Source: lodrick-the-lafted/dots.mocr-gguf (MIT); needs b8731+ (ours b9247).
    # NB the community GGUF is a 1.8B build (dotsmocr-1.8b) — smaller than the 3B native; the T1
    # fidelity race was run on THIS exact file (trusted CER 0.0124), so the adoption evidence applies
    # to this artifact as-is.
    "dots.mocr-gguf":   dict(text="dots.mocr-gguf/dotsmocr-1.8b-q8_0.gguf",
                             mmproj="dots.mocr-gguf/mmproj-dotsmocr-q8_0.gguf",
                             srv=["-c", "16384", "-b", "4096", *_IMT], samp={"temperature": 0.0}),
}

# Reliable 6/6 producers on the gold set (never went empty on a whole page type).
RELIABLE = ["dots.ocr", "Qianfan-OCR", "olmOCR-2-7B", "GLM-OCR", "gemma-4-26B-A4B"]

# default: dots.ocr is reliable, fast, prompt-invariant, best English tables/forms (TEDS 1.00),
# cleanest output (rep 0.021), and produces on every language. Escalate hard/low-quality pages
# to a RELIABLE dedicated-OCR recovery model.
# VALIDATED by benchmark v3 (2026-05-22, 11 models incl. SOTA PaddleOCR-VL-1.5): Qwen-REAP is
# #1 on gold (CER 0.055); dots.ocr best tables. The native llama.cpp roster beats/ties the SOTA
# vLLM tier on our corpus -> stay native.
#
# ESCALATION MODEL CHANGE (2026-05-23): Qwen3.6-VL-REAP was the escalation model but is a GENERAL
# VLM and is NOT reliable for verbatim extraction. enable_thinking:false (now in its ROSTER entry)
# stops its <think> chain-of-thought leak, but on a scanned RU title page (sample_1882 p0002) it
# still produced an ENGLISH analytical SUMMARY ("This document is a report on the management...")
# instead of OCR. A recovery model that summarizes instead of transcribing is unsafe to freeze.
# olmOCR-2-7B (dedicated OCR, RELIABLE 6/6, prompt-invariant) produced clean verbatim Cyrillic on
# BOTH test pages -> it is the frozen escalation model. Qwen stays in the roster (thinking tamed)
# for benchmark/optional use.
DEFAULT_MODEL = "dots.ocr"
DEFAULT_PROMPT = "p00_base"
ESCALATE_MODEL = "olmOCR-2-7B"   # reliable dedicated-OCR recovery model; clean verbatim OCR,
                                 # no thinking/summary leak (was Qwen3.6-VL-REAP — see note above)

# Dedicated OCR models ignore the prompt (G1 finding) -> always fixed prompt.
DEDICATED_OCR = {"dots.ocr", "Qianfan-OCR", "olmOCR-2-7B", "GLM-OCR", "Chandra-OCR-2", "PaddleOCR-VL-1.5"}

# Per-(model, content-type) best prompt, from the G1+B2 sweeps (2026-05-21). Routing is
# MODEL-AWARE because the best prompt is model-specific: p03_classification helps Qwen/GLM-4.6V
# tables but is CATASTROPHIC for Gemma (form CER 0.46->11.7, table uPR 0.67->0.17); GLM-4.6V
# loops on equations under p00 but is clean under p01. Non-Latin -> p05 for all (B1).
ROUTING = {
    "Qwen3.6-VL-REAP": {"_default": "p00_base", "form": "p01_html_strict",
                        "table": "p03_classification_guided",
                        "cyrillic": "p05_lang_preserve", "swedish": "p05_lang_preserve"},
    "GLM-4.6V-Flash":  {"_default": "p01_html_strict", "table": "p03_classification_guided",
                        "cyrillic": "p05_lang_preserve", "swedish": "p05_lang_preserve"},
    "gemma-4-26B-A4B": {"_default": "p00_base",
                        "cyrillic": "p05_lang_preserve", "swedish": "p05_lang_preserve"},
    "gemma-4-E4B":     {"_default": "p00_base",
                        "cyrillic": "p05_lang_preserve", "swedish": "p05_lang_preserve"},
    "gemma-4-31B":     {"_default": "p00_base",
                        "cyrillic": "p05_lang_preserve", "swedish": "p05_lang_preserve"},
}


def prompt_text(pid: str) -> str:
    return (PROMPTS_DIR / f"{pid}.txt").read_text(encoding="utf-8").strip()


def route_prompt(model: str, page_type: str | None) -> str:
    """Per-(model, content-type) best prompt for a general VLM; falls back to model/global default."""
    table = ROUTING.get(model, {})
    if page_type and page_type in table:
        return table[page_type]
    return table.get("_default", DEFAULT_PROMPT)


def pick_prompt(model: str, page_type: str | None, override: str | None) -> str:
    """Dedicated OCR -> fixed default (prompt-invariant); general VLM -> model-aware routed prompt."""
    if override:
        return override
    if model in DEDICATED_OCR:
        return DEFAULT_PROMPT
    return route_prompt(model, page_type)
