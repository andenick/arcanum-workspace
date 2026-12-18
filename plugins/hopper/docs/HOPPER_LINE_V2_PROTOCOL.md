# Hopper Line v2 — Definitive Protocol (HL2) — redesign plan (2026-05-25; +Renamer-V2 extension 2026-05-26)

> **STATUS: BUILT.** Per-region routing, the config rewrite, the `/hopper` skill and the Cyrillic no-regression check are done; later tier-ups are gated and optional. GLM-OCR (MIT) ships as the structural champion; the A.6 guard passes at 0.998 and the real-gold regression suite passes all four bars. A multi-model consensus renamer pipeline is built on top of this engine.

> **Port discipline (CRITICAL)**: this engine's `ModelServer` (in `engine/server.py`) binds one llama-server port and replaces the resident model on every load. Do not run it at the same time as any other llama-server-based tool on the same GPU; let the first process fully exit before launching the next.


> **What this is.** A ground-up redesign of the maintainers’ offline, zero-API PDF→structured-data engine into ONE
> definitive, real-gold-validated protocol — every stage, every model, every config, the output contract,
> the quality gates, and a **codified `/hopper` skill** — consolidating the ~18 scattered Hopper docs into a
> single source of truth. Supersedes: earlier planning docs, the engine-era `hopper.py`,
> and the divergent frozen configs.
>
> **Naming.** You called it **Hopper / the Hopper Line** (package `hopperline`). No skill was ever codified.
> This redesign is **Hopper Line v2 — "HL2"**, codified as skill **`/hopper`**. (Keeps the established
> brand; bumps the version to mark the real-gold-validated rebuild. The codename is a label — find-replace
> if you want another. **Hard rule, unchanged: never call any local-model build "HDARP" / "Sraffa N".**)

---

## 0. Why redesign (what changed since the frozen config)

The live `hopperline/config.py` froze champions from the **synthetic** Assembly-Line Battery (2026-05-23):
`extractor=dots.ocr, describe=gemma-4-26B-A4B, escalate=olmOCR-2-7B`. The 2026-05-25 **Web-Research program**
then validated everything on **real public benchmarks** (OmniDocBench, ICDAR-2019 post-OCR, ChartQA) and found
the synthetic picture was **uncalibrated** (5× confirmed, both directions). Net result that forces a redesign:

- **GLM-OCR is the real-gold champion on every structural task**: Tables TEDS **0.946**, Scanned/degraded CER
  **0.291**, Equations edit-dist **0.266** — and it's already on disk. The frozen `dots.ocr` default was chosen
  on synthetic gold that under-rated GLM-OCR.
- **Qwen3.6-VL-REAP holds charts** (ChartQA relaxed-acc **0.850**, A2 nMAE).
- **`xy_cut` reading order is fine** (real τ **0.973**); the "XY-Cut++" idea overfit and was rejected.
- **The R9 routing rule**: *specialists/doc-models for STRUCTURAL extraction (tables/scanned-OCR/equations/
  layout); strong general VLMs for REASONING (charts).* This is the spine of HL2.
- The synthetic `degrade.py` proxy does **not** transfer to real scans → demoted to robustness stress-testing.

HL2 bakes the real-gold matrix and the R9 rule into the frozen defaults, and adds the missing skill + a single
spec.

---

## 1. Governing principles (carried from the program; non-negotiable)

1. **Research → Reproduce → Race → Gate → Freeze.** No model/threshold ships without a local CI-gated win on
   **real** gold. Synthetic evals are stress-tests only.
2. **Born-digital bypass first.** Never OCR a page that has a usable text layer.
3. **Per-region routing (R9).** Route each *region* (not just each page) to the content-type champion.
4. **Cheap-default + confidence-gated escalation** (mode C). Escalate only flagged regions.
5. **Everything is flagged + provenanced.** Estimated data (charts) is never primary; low-confidence pages go
   to a review queue; every artifact carries model + method + score.
6. **A.6 CI guard** (born-digital content-recall ≥ 0.90) gates every pipeline change, or REVERT.
7. **Swappable stations.** Every stage is an interface with ≥2 implementations; champions are config, not code.
8. **Isolated `.venv-*` per stack; `.venv-gpu` torch byte-verified after every install; OCR `runs` table
   never touched; license-clean models only (logged).**

---

## 2. The redesigned pipeline — stages in order (every detail)

Nine stations. Each: **input → work → output**, the **model/algorithm**, **config knobs**, the **gate**, and
**failure handling**. The line is page-parallel (no chunking needed; scales by page).

### S1 — INTAKE  (`hopperline/intake.py`)
- **In:** a PDF (or folder). **Work:** MD5 + dedup check; page count; render every page to PNG at `dpi`
  (default **200**; profile-overridable); build `DocManifest` (doc_id, source, md5, pages, dates, profile).
- **Out:** `Processing/<doc_id>/pages/p####.png` + `manifest.json` (status=INTAKEN).
- **Knobs:** `dpi`, `floor_root` ($HOPPER_HOME), `profile`.
- **Gate:** file opens + ≥1 page rendered, else QUARANTINE (corrupt). **Fail:** log, skip doc, continue batch.

### S2 — ASSESS  (`hopperline/assessor.py` + `assess/readingorder.py`)
Per page, four sub-assessments (the routing inputs):
- **(a) Born-digital probe** — extract the embedded text layer (PyMuPDF); compute `born_digital_fraction`
  (chars vs page area heuristic). If ≥ `bd_threshold` (default **0.80** of expected text), mark the page
  `born_digital` → its text regions BYPASS OCR.
- **(b) Layout** — region detection → boxes with `cls ∈ {text,title,table,figure,chart,image,equation,
  caption,header,footer,list}` + bbox + conf. **Champion: DocLayout-YOLO** (coverage 0.937, default);
  **PP-DocLayout** alt (precision 0.819, Mode-B/`--layout-backend ppdoclayout`).
- **(c) Language/script ID** — per region (sets script-specific routing + the describe/OCR prompt language).
- **(d) Reading order** — **`xy_cut`** (real τ 0.973), column count estimate.
- **Out:** `assess/p####.json` (`PageAssessment`: image_path, w/h/dpi, regions[], reading_order[], languages[],
  born_digital_fraction, has_figures).
- **Knobs:** `layout_backend`, `bd_threshold`, `dpi`. **Gate:** ≥1 region or fall back to full-page OCR.

### S3 — DISPATCH  (`hopperline/dispatch.py` + `profiles.py`)
- **Work:** for each region, choose a **work order** = (extractor model, prompt, mode) from the **routing
  matrix** (§4) × the active **profile** (§6). Born-digital text regions → `text_layer` (no model). Scanned
  text → OCR champion. Table/equation/chart/figure → their champions. Script overrides (e.g. Cyrillic →
  `latin_preserve`/`force_scanned` knobs).
- **Out:** per-page list of work orders. **Knobs:** profile, `force_scanned`, `LANG_PRESERVE_LANGS`.

### S4 — EXTRACT  (`hopperline/pipelines/mode_c.py`)
- **Work (mode C = cheap-default + gate-escalate):** Pass-1 run the cheap default extractor per region. Compute
  **F1 confidence** per page = cross-model/cross-pass agreement (`freegold.pairwise_agreement`, rapidfuzz
  Levenshtein). If a region/page **fails the gate** (confidence < `review_threshold` **0.60**, or correct-mode
  gate fails — e.g. empty/garbled/out-of-band), Pass-2 **escalate** that region to the escalate model.
- **Out:** extracted `ContentBlock`s (text/table HTML/equation LaTeX) + `confidence.json` + `_REVIEW_QUEUE.csv`
  (pages < threshold). **Knobs:** `extractor_model`, `escalate_model`, `pipeline_mode` (A|C), `review_threshold`.
- **Gate:** correct-mode per type (valid `<table>`, parseable LaTeX, non-empty text). **Fail ladder:** retry →
  escalate → flag low-confidence (never silently drop). **A.6** guards born-digital recall ≥ 0.90.

### S5 — DESCRIBE  (`hopperline/describe.py`, Station 4½)
- **Work:** crop each `figure/chart/image` region; **describe** with the describer VLM (HDARP-style prose +
  embedded-text transcription). **Chart regions additionally** run the **A2 chart→points extractor**
  (`extract_chart_points`, frozen A2 prompt + parser) → `data.points`.
- **Out:** `ContentBlock(type=chart|figure, description, image_path, data, estimated=True)`.
- **Knobs:** `describe_model`, `chart_extractor` (default = the loaded chart champion).

### S6 — POST-CORRECT  (optional, OFF by default)  *(new station, gated)*
- **Work:** for pages flagged low-confidence AND raw-CER-uncertain, optionally run the OCR post-corrector.
- **Decision (R6 real-gold):** **OFF by default** — on real OCR errors a zero-shot LLM corrector gave only
  +0.009 CER (CI crossed 0) and *modernizes* archaic text. Enable only via `--postcorrect` for a specific
  corpus, gate to very-high-CER pages, preserve provenance. Never on archaic/historical text without real gold.

### S7 — ASSEMBLE  (`hopperline/assemble.py`, Station 5)
- **Work:** flatten blocks into reading order → emit the **output contract** (§8): `content_list.json` (truth),
  `<doc>.md`, the **HDARP 4-artifact view** (FULL_TEXT / CSV_Tables / equations / figures), **chart_data/**
  CSVs + sidecars, the per-doc tables CSV/Parquet + corpus `_tables.db`, and the updated `manifest.json`.
- **Knobs:** none (deterministic). **Gate:** 4-type completeness (each type present or an explicit "none" marker).

### S8 — VALIDATE  (`engine/validate.py` + A.6 `race_e2e.py`)
- **Work:** offline self-validation — chunk markers present, 4 artifacts present, born-digital content-recall
  ≥ 0.90 (A.6), confidence distribution sane, review-queue surfaced. **Out:** `VALIDATION.json` (PASS/FAIL).
- **Fail:** mark doc NEEDS_REVIEW; never auto-promote a failing doc.

### S9 — ANU HANDOFF  (`hopper_to_anu.py`)
- **Work:** adapt `Outputs/<doc>/hdarp/` into the Anu KB structure: ID-prefixed doc folders + `_catalogs/`
  (DOCUMENT_AUDIT, TABLE/EQUATION/FIGURE/**CHART_DATA**/ENTITY/CLASSIFICATION, CROSS_REFERENCE) + MANIFEST.
  `chart_data` ingested as content-type **`chart_extracted`** (flagged estimated, never primary).

---

## 3. The definitive model roster + frozen configuration (every model)

**Routing matrix (the heart — real-gold validated):**

| Region / content type | HL2 champion | role | metric (real gold) | license | served |
|----------------------|-------------|------|--------------------|---------|--------|
| born-digital text | **text-layer** (PyMuPDF) | bypass | exact | — | CPU |
| scanned/degraded text | **GLM-OCR** | extract | CER 0.291 | (log) | llama.cpp |
| tables → HTML | **GLM-OCR** | extract | TEDS 0.946 | (log) | llama.cpp |
| equations → LaTeX | **GLM-OCR** | extract | edit-dist 0.266 | (log) | llama.cpp |
| clean printed text | **dots.ocr** (≈ olmOCR ≈ GLM) | default | CER ~0.08 median | (log) | llama.cpp |
| escalation (gate-fail) | **olmOCR-2-7B** | recover | prompt-invariant, reliable | (log) | llama.cpp |
| charts → data + read | **Qwen3.6-VL-REAP** | extract+describe | ChartQA 0.85 / nMAE | (log) | llama.cpp |
| figure prose | **gemma-4-26B-A4B** | describe | thinking-off, rich | (log) | llama.cpp |
| layout detection | **DocLayout-YOLO** (cov) / **PP-DocLayout** (prec) | assess | cov 0.937 / F1 0.819 | (log) | onnx/paddle |
| reading order | **xy_cut** (heuristic) | assess | τ 0.973 | — | CPU |
| confidence flag | **cross-model consensus** | gate | Spearman −0.98 vs CER | — | CPU |

**Bench/standby roster (available, not default):** Qwen3-32B & gemma-4-31B (text/A4), Qwen3-Coder-30B (code),
PaddleOCR-VL-1.5 & MinerU2.5-Pro (vLLM-tier doc-parse — *MinerU needs `mineru-vl-utils`, blocked on bare
transformers*), Chandra-OCR-2 / Qianfan-OCR (alt OCR), embedders e5-base/bge-m3 + bge-reranker-v2-m3 (RAG).

**The new frozen `PipelineConfig` (replaces the divergent configs):**
```python
@dataclass
class PipelineConfig:
    floor_root: str = (__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper"))
    dpi: int = 200
    profile: str = "general"
    layout_backend: str = "doclayout_yolo"
    pipeline_mode: str = "C"               # cheap-default + gate-escalate
    review_threshold: float = 0.60         # F1 confidence -> review queue
    bd_threshold: float = 0.80             # born-digital bypass cutoff
    # --- HL2 real-gold champions (per-region; see routing matrix) ---
    text_model:     str = "dots.ocr"       # clean printed text (tie; fastest reliable)
    structural_model: str = "GLM-OCR"      # tables + scanned + equations (R9 specialist) ⭐NEW DEFAULT
    escalate_model: str = "olmOCR-2-7B"    # gate-fail recovery (prompt-invariant)
    chart_model:    str = "Qwen3.6-VL-REAP"# chart->data + chart reasoning
    describe_model: str = "gemma-4-26B-A4B"# figure prose
    postcorrect: bool = False              # R6: OFF (real-gold no-ship)
```
The key change vs today: **a `structural_model` (GLM-OCR) routed to table/scanned/equation regions**, instead
of one flat `extractor_model=dots.ocr` for everything. Per-region dispatch (§3) reads this matrix.

> **Throughput and figure-description additions.** Six
> additions to `PipelineConfig` (defaults below; each has a one-line rollback in
> `config.py`). The frozen defaults above remain the *rollback* state; the new defaults are:
> - **region-aware output caps** — `max_tokens_table=24576`, `max_tokens_text=4096` (fixes the latent
>   hidden-4096 truncation: extract.py now passes a per-region cap; was silently capped at 4096). Rollback:
>   `max_tokens_table=4096`.
> - **econ-table GLM big-ctx** — `table_ctx_size=32768` (GLM-OCR launched at `-c 32768` on the table route).
>   Rollback: `table_ctx_size=0`.
> - **figure describer** — `figdesc_v2=True` → describer becomes **Qwen3-VL-8B-Instruct** with the FIGURE_DESC
>   v2 schema prompt (structured JSON; old prose field kept populated). Rollback: `figdesc_v2=False`
>   (restores gemma-4-26B-A4B + free-prose).
> - **throughput recipe** — `restart_every_pages=100`, `diff_gate_canary=True`/`diff_gate_every=50`,
>   `ocr_greedy_seed=True`/`ocr_seed=42` (`--parallel`/`--ctx` already existed). Rollback: `restart_every_pages=0`
>   / `diff_gate_canary=False` / `ocr_greedy_seed=False`.
> - **TOC-triage pre-pass** — `toc_triage_enabled=True`, `toc_triage_threshold=0.5` (a TOC/leader-dot page on
>   the table route reroutes to body-text). Rollback: `toc_triage_enabled=False`.
> - **degraded-EN coverage escalation** — `escalation_model_en="dots.mocr"` (native dual-runtime tier; only
>   for English-prose abstention/empty). Rollback: `escalation_model_en="olmOCR-2-7B"`.
> - **C1 cross-foot review queue** — `crossfoot_queue=True` → post-assembly `Outputs/_REVIEW_QUEUE.csv`
>   (ranked SOFT flags; NEVER mutates output). Rollback: `crossfoot_queue=False`.

---

## 4. Serving + runtime (definitive)

- **Primary:** **llama.cpp** (b9247) GGUF via `engine/server.ModelServer`, load-once + swap, `-ngl 99 -fa on`,
  **temp 0** deterministic. Default for all champions (they're GGUF on disk).
- **Batching:** **N=2 parallel** (`--parallel 2`, B.1 = 1.35× throughput, quality-neutral, same VRAM). N≥4
  needs a `-c` ctx bump (deferred).
- **vLLM tier (optional, WSL2):** for PaddleOCR-VL-1.5 / future Blackwell-FP8. R11 finding: vLLM runs on sm_120
  (Qwen3-Coder-30B AWQ ≈ 4,570 tok/s) but **native FP8 needs Linux** (WSL2 emulates). Keep as an opt-in tier,
  **quality-neutrality-gated** (CER/TEDS unchanged within CI) before any adoption. Not the default.
- **Model swap policy:** one resident model at a time on the 32 GB 5090; the orchestrator groups work by model
  to minimize swaps (all-tables pass, then all-charts pass, …).

---

## 5. Profiles (`hopperline/profiles.py`) — per-corpus configs

`apply(name, base) -> (PipelineConfig, overlay)`. Each profile overrides DPI / models / routing / language:

| profile | for | key overrides |
|---------|-----|---------------|
| **general** | any PDF | the frozen defaults above |
| **ussr** | Cyrillic scans | `force_scanned`, Cyrillic prompt, escalate-eager, dpi 220, `latin_preserve` off |
| **archival** | dense tax-directory tables | structural_model first, table-heavy, dpi 300, page-aware batching |
| **math** | equation-dense papers | route aggressively to equation champion, larger max_tokens |
| **charts** | chart/figure-heavy reports | chart_model on, F2 chart_data always emitted |

---

## 6. Output contract (definitive schema)

`Outputs/<doc_id>/`:
- `content_list.json` — **the truth**: flat reading-ordered `ContentBlock[]` (type, page_idx, bbox 0–1000,
  text/cells/latex/description/data, model, score, estimated, method).
- `<doc_id>.md` — human/agent markdown.
- `hdarp/` — 4-artifact view (FULL_TEXT_chunks_*.md with chunk markers · CSV_Tables/ · equations/*.tex ·
  figures/*.md) **+ chart_data/figure_*.csv + sidecar** (`method:chart_estimated`).
- `tables/` — per-table CSV (+Parquet) + corpus `Outputs/_tables.db`.
- `confidence.json` + `_REVIEW_QUEUE.csv` (F1).
- `manifest.json` — status, models_used, stats, A.6 result.
- `VALIDATION.json` — S8 verdict.

---

## 7. Quality gates + CI

- **Per-stage gates** (§2): intake-renders, layout-coverage, correct-mode-per-type, 4-type completeness.
- **A.6 e2e CI guard** (`race_e2e.py`): born-digital content-recall ≥ 0.90 — run after EVERY pipeline change
  or REVERT. Wire into a pre-commit/CI check.
- **Real-gold regression suite** (NEW): a frozen mini-corpus from OmniDocBench (tables/eq/text) + ICDAR + ChartQA;
  `make hl2-regress` re-races the champions and fails if any drops below its frozen real-gold bar (TEDS 0.90,
  CER 0.32, eq 0.30, ChartQA 0.80). This is the durable defense the synthetic battery lacked.
- **Drift monitor:** confidence-distribution + review-queue-rate per batch; alert on regime shift.

---

## 8. The codified SKILL — `/hopper` (NEW; the thing that never existed)

`skills/hopper/SKILL.md` (+ deploy to `commands/hopper.md`). Frontmatter: `name:
hopper`, `when-to-use: extract a PDF/folder offline on the 5090 into structured 4-artifact + Anu-ready output`,
`argument-hint: <pdf|folder> [--profile general|ussr|archival|math|charts] [--out DIR] [--escalate] [--postcorrect]`.
Body = the HL2 runbook: preflight (`.venv-gpu` torch byte-verify; GPU free; floor_root) → `python -m hopperline
run <path> --profile … --config HL2_frozen.json` → S8 validate → optional `hopper_to_anu` → report (pages,
confidence histogram, review-queue count, A.6 result). Honors the foreground-only + never-HDARP/Sraffa rules.

---

## 9. Build/migration plan (waves; `/loop`-able)

- **W-A Consolidate & freeze:** write this as `HOPPER_LINE_V2_PROTOCOL.md` (done) → update `hopperline/config.py`
  to the §3 dataclass (add `structural_model`, per-region routing) → archive the ~16 superseded HOPPER_*
  planning docs, leaving an index and this spec.
- **W-B Wire per-region routing:** `dispatch.py` reads the routing matrix → table/scanned/equation regions →
  `structural_model` (GLM-OCR); charts → `chart_model`; rest → `text_model`. **Re-run A.6** (recall ≥ 0.90 or
  revert). Add `make hl2-regress` real-gold suite.
- **W-C Codify `/hopper` skill** (+ deploy copy) and smoke-test on 1 born-digital + 1 scanned PDF.
- **W-D Validate at scale:** re-run representative Cyrillic scan batches under HL2 + the `ussr`
  profile; compare confidence/review-rate to the old config; freeze.
- **W-E Optional tier-ups (each gated):** GLM-OCR for clean text if it wins a real-gold re-race; MinerU2.5-Pro
  via `mineru-vl-utils`; UniMERNet (matched checkpoint) equation specialist; vLLM-FP8 throughput (Linux).


---

## 10. Risks · decisions · gated

- **Decision to confirm:** the name **HL2 / `/hopper`** (else find-replace). **GLM-OCR-everywhere vs per-region:**
  HL2 chooses per-region (GLM structural, dots clean-text) — re-race clean-text if you want GLM there too.
- **Risk — RESOLVED (2026-05-25):** GLM-OCR licence confirmed **MIT** (zai-org/GLM-OCR, Z.ai; code Apache-2.0)
  → license-clean, ships as the structural default (no olmOCR fallback needed). **W-A + W-B DONE**: config
  rewritten, docs consolidated, per-region routing wired (structural→GLM-OCR, faithful Cyrillic/non-Eng-Latin→
  dots.ocr), A.6 PASS 0.998, E2E smoke loaded GLM-OCR (blocks tagged model=GLM-OCR), `hl2_regress.py` real-gold
  gate PASS (all 4 bars).
- **Gated/blocked (from the program):** MinerU `mineru-vl-utils`, UniMERNet matched checkpoint, Qwen3-Reranker
  GPU+real-BEIR, vLLM-FP8 (Linux), Devstral agentic; **user-gold**: an example corpus ASR, archive HTR, relevance labels.
- **A.6 is the backstop:** any per-region rewiring that drops born-digital recall < 0.90 auto-reverts.

*Definitive spec — supersedes the scattered Hopper planning docs. Maintainer: the maintainers.*
