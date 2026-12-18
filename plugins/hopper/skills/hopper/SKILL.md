---
name: hopper
description: Extract a PDF or a folder of PDFs offline on a local NVIDIA GPU into structured output (body text, tables, equations, figures, chart data) with the Hopper Line v2 (HL2) engine, using zero cloud API calls and per-region model routing. Use when a document must be OCR'd or parsed locally, for example because it is sensitive, bulk, or quota-blocked. This engine is separate from any cloud-agent reading pipeline and should be described as Hopper Line v2.
license: MIT
compatibility: Needs a local NVIDIA GPU (developed on a 32 GB RTX 5090), a CUDA build of PyTorch, llama.cpp with llama-server, and GGUF model files that the user downloads separately. Model weights are never shipped with this plugin.
metadata:
  framework_version: "HL2 1.0"
---

# /hopper: Hopper Line v2 (HL2) offline document extraction

Hopper Line v2 turns a PDF (or a folder of PDFs) into a four-artifact knowledge-base folder
(body text, tables, equations, figures) plus a `content_list.json` and chart data, entirely on
the local GPU. No page image or text leaves the machine.

The method, harness and measured results are published in the public repository
**https://github.com/andenick/hopper-line** (folders `method/`, `harness/` and `results/`).
Read the method there first. This skill only tells an agent how to drive the engine that ships
in this plugin under `engine/`.

> Naming rule: call this engine "Hopper" or "Hopper Line v2". It is a different engine from any
> cloud agent-reading pipeline. Do not label a local-model run with another pipeline's name.

## What HL2 does (per-region routing)

- Born-digital text: text-layer bypass, no GPU.
- Table, scanned Latin-script and equation regions: a dedicated OCR model (GLM-OCR).
- Cyrillic or other non-English prose: a faithful-orthography OCR model (dots.ocr).
- Charts: a chart-capable vision-language model, plus chart-to-data CSV flagged as estimated.
- Figure prose: a general vision-language model. Gate-failed pages: an escalation OCR model.
- Reading order: xy-cut. Mode C = cheap default plus confidence-gated escalation. Low-confidence
  pages land in `_REVIEW_QUEUE.csv`.

The model roster lives in `engine/engine/config.py`; the routing table in
`engine/hopperline/dispatch.py`. Numbers for each routing choice are in the `results/` folder of
the public repository. This plugin does not restate them.

## Setup (once)

1. Pick a working folder and set `HOPPER_HOME` to it. If unset, the engine uses `~/hopper`.
   - `$HOPPER_HOME/Models/` holds the GGUF files named in `engine/engine/config.py`.
   - `$HOPPER_HOME/llama.cpp/llama-server.exe` is your llama.cpp build.
   - `$HOPPER_HOME/Outputs/` and `$HOPPER_HOME/Processing/` are created by runs.
2. Create a Python environment from `engine/requirements.txt`, then install a CUDA build of
   PyTorch that matches your GPU. See `DEPENDENCIES.md` for licences, in particular PyMuPDF.
3. Download the models yourself and check each licence. Nothing in this plugin includes weights.

## Runbook

### 1. Preflight (every run)

- Confirm `torch.cuda.is_available()` is true in the engine environment.
- Confirm the GPU is idle (under about 3 GB used) and that no `llama-server` process is alive.
- Confirm no earlier `hopperline` process is still running. One resident model at a time.
- Never kill every `llama-server` on the machine; stop only the process IDs this run started.

### 2. Run

```
cd <plugin>/engine
set PYTHONUTF8=1
python -m hopperline run <pdf-or-folder> --profile <general|ussr|archival|math|charts>
```

Useful flags: `--cpu` (born-digital only), `--no-describe`, `--pipeline-mode C|A`. Profiles are
described in `docs/PROFILES.md`; `general` suits any PDF. Output goes to
`$HOPPER_HOME/Outputs/<doc_id>/` with `content_list.json` as the source of truth, `hdarp/`
holding the four-artifact view, `tables/`, `confidence.json` and `_REVIEW_QUEUE.csv`. (The
folder name `hdarp/` is the historical on-disk name of the four-artifact view and is kept for
compatibility with downstream tools.)

### 3. Validate

From the same `<plugin>/engine` folder as step 2:

```
python engine/validate.py $HOPPER_HOME/Outputs
```

The harness and regression gates are in the public repository's `harness/` folder.

### 4. Optional hand-off

`engine/hopper_to_anu.py` converts the outputs to a knowledge-base layout, and
`/hopper-integrate` lands and catalogs a finished extraction.

### 5. Report back

State: documents and pages processed, born-digital share, which models loaded, the confidence
histogram, the size of `_REVIEW_QUEUE.csv`, and counts of tables, equations and figures. Name any
quarantined or low-confidence documents.

## Rules

- Run in the foreground; one or two GPU models per invocation.
- Estimated chart data is flagged, never primary. Low-confidence pages are surfaced, not hidden.
- Re-run the public regression harness before trusting a change to a model choice.
- This path is fully local and bills nothing, which suits sensitive or bulk work.
