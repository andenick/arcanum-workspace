# Hopper Line — extraction PROFILES (per-corpus protocols)

Different corpora need different extraction protocols. A **profile** bundles, under one
name, the model + routing + DPI + language choices that suit a corpus. Pick one with
`--profile`; `general` (the frozen battery champions) is the default and unchanged.

```
python -m hopperline run <folder> --profile ussr
python -m hopperline run <folder> --profile archival
python -m hopperline run --list-profiles          # show all protocols
```

## Built-in profiles

| Profile | Corpus | What it does |
|---------|--------|--------------|
| **general** | any-language, mixed born-digital/scanned | Auto-detect everything. Frozen champions: dots.ocr · mode C gate-escalate → olmOCR-2-7B · gemma-4-26B describe. DPI 200. *Byte-identical to a bare run.* |
| **ussr** | Russian/Cyrillic scanned statistical yearbooks | Forces **Cyrillic lang-preserve routing (p05)** even on text-less scans (per-page language-ID fails on a scan) via `doc_language=ru`; **DPI 300** for dense grid tables; olmOCR-2-7B escalation (verified clean, no CoT leak, on scanned RU). dots.ocr table fidelity. |
| **archival** | Swedish printed historical archival scans (image-only) | Forces **Swedish lang-preserve routing (p05)** so old orthography is kept verbatim (`doc_language=sv`); **`force_scanned`** pins the VLM-OCR path (never trust a stray text layer on an archival image); **DPI 300** for dense small print + leader-dotted financial tables. |
| **math** | equation-heavy academic papers | Born-digital bypass for body text; **equations → Chandra-OCR-2** (dedicated math OCR); figure description off by default. Example of "any other task". |

## How a profile maps to the engine

Each profile sets two things (both already honoured by the pipeline — profiles only bundle them):

- **`config`** — `PipelineConfig` fields: `extractor_model`, `escalate_model`, `describe_model`,
  `pipeline_mode`, `dpi`.
- **`cfg`** (runtime overlay, threaded to `dispatch.make_work_order` + the pipelines):
  - `doc_language` — forces the script/language route on text-less scans (`ru`→Cyrillic, `sv`→Latin-preserve).
  - `force_scanned` — skip the born-digital bypass (image-only corpora).
  - `champion_models {table|equation|prose_scan|cyrillic|figure → model}` — per-content-type model.
  - `default_model`, `cyrillic_table_model`, `escalate_model`, gate thresholds.

Routing (in `dispatch.py`) now distinguishes three script families for scanned prose:
`cyrillic` (ru/uk/bg/sr/mk/be → p05), `latin_preserve` (sv/de/da/no/fi/nl/fr/… → p05, keeps
non-English orthography), and `default` (English/unknown → p00). Tables in any family bump DPI to 300.

## Add a new protocol (one edit)

Add an entry to `PROFILES` in `hopperline/profiles.py`:

```python
"asp_handwriting": {
    "description": "handwriting scanned handwriting — route to the HTR model when built.",
    "config": {"dpi": 300, "pipeline_mode": "C"},
    "cfg": {"doc_language": "en", "force_scanned": True,
            "champion_models": {"prose_scan": "<htr-model>"}},
},
```

`--profile asp_handwriting` and `--list-profiles` pick it up automatically. To add a new
language family to the lang-preserve route, extend `LANG_PRESERVE_LANGS` / `CYRILLIC_LANGS`
in `dispatch.py`.

## Notes / open items
- **USSR pre-reform Cyrillic & archival old Swedish**: the lang-preserve prompt (p05) keeps
  original orthography, but a QLoRA post-correction model (ALGRP A5) is the eventual upgrade
  if base CER on those scripts proves insufficient (gold-gated).
- **archival leader-dotted tables**: routed `latin_preserve_table` @ DPI 300; if dots.ocr
  mis-handles the dot leaders, escalate (mode C) or add a `cyrillic_table_model`-style override.
- These profiles encode *routing*; the per-model champions still come from the Assembly-Line
  Battery. Re-race with new gold to update a champion, then the profile
  inherits it.
