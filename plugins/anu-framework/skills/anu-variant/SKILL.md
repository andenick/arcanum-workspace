---
name: anu-variant
description: Track methodology variants across data series, documenting alternative construction approaches and their implications. Each variant receives a unique ID and a complete Variant Provenance Record (VPR).
metadata:
  version: "2.0"
  when-to-use: User needs to track different methodology choices, compare variant approaches, or document alternative data construction methods
  search-hints: "variant methodology alternative approach construction comparison track VPR vintage"
  argument-hint: "[action] [series_id]"
  requires: none
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

Registry/provenance/calculator/output prerequisites are required for run/validate even where registration itself needs fewer inputs. A V-prefixed ID produces one V prefix in its VPR path. Typed fields retain int/bool types. A computed CSV or benchmark table alone does not earn validation: record the independent benchmark, declared tolerance, actual comparison and verdict; missing benchmark remains an explicit assurance limit. Do not invent tolerances. Preserve one baseline per metric.

# Anu Variant v2.0

Protocol for tracking multiple methodological variants of the same economic aggregate. Each variant receives a unique, machine-parseable ID and a complete Variant Provenance Record (VPR) documenting its methodology, parameters, data sources, and benchmarks.

---

## Stage Position

**Floating** — operates on completed series post-pipeline; can be invoked at any stage when variant tracking is needed.

---

## Inputs

| Input | Source | Required |
|-------|--------|----------|
| `series_registry.json` | anu-ingestion output | Yes |
| `S###_DPR.md` or `S###_EPR.md` | anu-ingestion / anu-extension | Yes |
| Calculator scripts (project-provided) | Project code | Yes |
| HDARP extractions (methodology sources) | Inputs/KB/ | Recommended |
| Computed variant CSVs | Calculator output | Yes (at least one) |

---

## Outputs

| Output | Location | Description |
|--------|----------|-------------|
| `VARIANT_REGISTRY.json` | `Technical/VARIANT_REGISTRY.json` | Master variant catalog |
| VPR documents | `Technical/docs/variants/V-{ID}_VPR.md` | Per-variant provenance records |
| Comparison CSVs | `Technical/ANU_REPLICATOR/data/final-data/` | Cross-variant comparison data |
| `VINTAGE_DOWNLOAD_LOG.json` | `Technical/data/vintages/` | Vintage download catalog |

---

## Commands

| Command | Description |
|---------|-------------|
| `/anu-variant init` | Initialize variant registry for a project |
| `/anu-variant register` | Register a new variant with ID and config |
| `/anu-variant create-vpr` | Create VPR from template for a variant |
| `/anu-variant compute` | Compute a single variant |
| `/anu-variant compute-all` | Compute all variants for a metric |
| `/anu-variant compare` | Generate cross-variant comparison |
| `/anu-variant validate` | Validate variant against benchmarks |
| `/anu-variant download-vintage` | Download and catalog vintage data |
| `/anu-variant list` | List all registered variants |
| `/anu-variant status` | Show status of all variants (computed, validated, etc.) |
| `/anu-variant audit` | Full compliance audit of variant documentation |

---

## When to Use

Use the Anu Variant Standard when:

- Calculating the same aggregate using different methodological choices (e.g., NSW with/without indirect taxes)
- Tracking sensitivity to vintage data (same method, different data releases)
- Validating against published benchmarks from different authors
- Comparing results across multiple profit rate, exploitation, or wage formulations
- Documenting why a particular variant was chosen as baseline

---

## Key Differentiators

| Aspect | Before Anu Variant | After Anu Variant |
|--------|---------------------|-------------------|
| Variant Identity | Ad-hoc names ("tonak version", "moos approach") | **Canonical IDs**: `V-EX01-AS2`, `V-EX01-TON`, `V-EX01-MOO` |
| Parameter Tracking | Embedded in code comments | **Structured VPR** with parameter tables and justifications |
| Cross-Variant Comparison | Manual, inconsistent | **Standardized comparison protocol** with correlation matrices |
| Data Vintage Awareness | Implicit | **Explicit vintage tagging** and download logs |
| Registry | None | **Central JSON catalog** per project, indexed across workspace |
| Validation | Scattered print statements | **Benchmark tables** with pass/fail status per variant |

---

## Prerequisites

Before creating a variant:

1. **Anu Standard DPR/EPR Exists**: Underlying series documented via Anu Standard or Anu Extension
2. **Calculator Script**: Python script with a `VariantConfig` pattern (or equivalent parameterization)
3. **HDARP Extractions**: Methodology sources extracted for each variant author
4. **Output Data**: At least one computed CSV for the variant

---

## Workflow

> The `python …` invocations in the steps below (`validate_variant.py`,
> `generate_comparison.py`, `vintage_downloader.py`) are the **contract**
> this skill defines. The scripts themselves are project-provided — like
> the L##/P## scripts an `anu-replicator` package supplies. This skill
> specifies what they must do; it does not ship generator binaries.

### Step 1: Initialize Variant Tracking

```bash
python variant_registry.py init --project "[project_name]" \
    --registry-path Technical/VARIANT_REGISTRY.json
```

### Step 2: Define Variant ID

Follow the Variant ID Convention (see below). Assign a unique ID:

```
V-{DOMAIN}{METRIC_NUM}-{METHOD_CODE}
```

Example: `V-EX01-AS2` for Net Social Wage, AS2 baseline method.

### Step 3: Register Variant

```bash
python variant_registry.py register \
    --id V-EX01-AS2 \
    --name "Net Social Wage - AS2 Baseline" \
    --domain SW --metric SW01 --method AS2 \
    --baseline true \
    --config '{"include_indirect_taxes": true, "defense_share": 0.40}'
```

### Step 4: Create VPR

Create a Variant Provenance Record from template:

```
Technical/docs/variants/V-SW01-AS2_VPR.md
```

Fill all sections: methodology, parameters, formulas, data sources, benchmarks.

### Step 5: Compute Variant

Run the calculator for this variant and record output paths:

```bash
python calculate_nsw.py --variant as2
```

### Step 6: Validate Against Benchmarks

```bash
python validate_variant.py --id V-EX01-AS2 --registry Technical/VARIANT_REGISTRY.json
```

### Step 7: Cross-Variant Comparison

```bash
python generate_comparison.py --registry Technical/VARIANT_REGISTRY.json \
    --metric SW01 --output Technical/ANU_REPLICATOR/data/final-data/variant_comparison.csv
```

### Step 8: Download Vintage Data (Optional)

```bash
python vintage_downloader.py --series GDP CPIAUCSL --vintage 2024Q4 \
    --output Technical/data/vintages/
```

---

## Variant ID Specification

### Format: `V-{DOMAIN}{METRIC_NUM}-{METHOD_CODE}`

```
V          = Variant prefix (distinct from S###, T###, Fig#.#)
DOMAIN     = 2-letter domain code
METRIC_NUM = 2-digit metric number within domain
METHOD     = 2-3 character method abbreviation (uppercase letters and digits)
```

### Parsing Rule

```python
import re
VARIANT_ID_PATTERN = re.compile(r'^V-([A-Z]{2})(\d{2})-([A-Z0-9]{2,3})$')
# Group 1: domain, Group 2: metric number, Group 3: method code
```

### Domain Codes (Extensible)

| Code | Domain |
|------|--------|
| `SW` | Social Wage |
| `PR` | Profit Rate |
| `EX` | Exploitation |
| `WG` | Wages |
| `CA` | Capital |
| `MP` | Market Prices |
| `IO` | Input-Output |

### Examples

| Variant ID | Domain | Metric | Method | Description |
|-----------|--------|--------|--------|-------------|
| `V-EX01-AS2` | Social Wage | NSW | AS2 baseline | Current project baseline |
| `V-EX01-TON` | Social Wage | NSW | Tonak | Excludes indirect taxes |
| `V-EX01-MOO` | Social Wage | NSW | Moos | Military exclusions, NIPA tables |
| `V-PR01-SHT` | Profit Rate | General | Author-Tonak | VA / KNC |
| `V-PR01-MOH` | Profit Rate | General | Mohun | Alternative method |
| `V-PR01-TSP` | Profit Rate | General | Tsoulfidis-Paitaridis | Alternative method |
| `V-EX01-BAS` | Exploitation | Rate of exploitation | Baseline | Book-compatible |
| `V-EX01-MOH` | Exploitation | Rate of exploitation | Mohun | Mohun variant |

### Vintage Suffix (Metadata Qualifier)

Not part of the canonical ID. Used in filenames and metadata:

```
V-EX01-AS2@2024Q4    — produced with 2024 Q4 vintage data
V-EX01-AS2@2011V     — produced with 2011 vintage NIPA data
```

---

## VARIANT_REGISTRY.json Schema

```json
{
  "anu_variant_version": "1.0",
  "project": "<project_name>",
  "generated": "<ISO 8601>",
  "total_variants": "<int>",
  "domain_registry": {
    "<DOMAIN_CODE>": {
      "name": "<domain_name>",
      "metrics": {
        "<METRIC_CODE>": {
          "name": "<metric_name>",
          "formula": "<summary formula>"
        }
      }
    }
  },
  "variants": {
    "<VARIANT_ID>": {
      "variant_id": "<str>",
      "domain": "<str>",
      "metric": "<str>",
      "method_code": "<str>",
      "name": "<str>",
      "method_name": "<str>",
      "description": "<str>",
      "is_baseline": "<bool>",
      "config_parameters": { },
      "source_series": { },
      "nipa_tables_used": [ ],
      "output_files": { },
      "coverage": { "start_year": 0, "end_year": 0 },
      "benchmark_values": { },
      "linked_series": [ ],
      "calculator_script": "<path>",
      "calculator_class": "<str>",
      "calculator_instance": "<str>",
      "vpr_file": "<path>",
      "created": "<ISO date>",
      "last_computed": "<ISO date>",
      "data_vintage": "<str>"
    }
  },
  "cross_variant_comparisons": [ ],
  "vintage_tracking": { }
}
```

---

## Variant Provenance Record (VPR)

Each variant gets a VPR document (`V-{ID}_VPR.md`) with:

1. **Quick Reference** — ID, metric, method, domain, baseline status, coverage, vintage, validation
2. **Methodological Description** — What this variant computes, original author, key quotes
3. **Parameter Specification** — VariantConfig fields with values and justifications
4. **Data Sources** — NIPA series, tables, linked Anu Standard series
5. **Computation Formula** — Core formula, component decomposition, implementation reference
6. **Validation Against Published Benchmarks** — Sources, comparison table, correlation
7. **Cross-Variant Comparison** — Comparison with other variants of same metric
8. **Vintage Information** — Data vintage, historical vintages computed
9. **Known Issues and Limitations**
10. **Changelog**

Template: `templates/VPR_TEMPLATE.md`

---

## Cross-Variant Comparison Protocol

### Standard CSV Format

```
year, V-SW01-AS2_nsw, V-SW01-AS2_nsw_gdp, V-SW01-TON_nsw, V-SW01-TON_nsw_gdp, ...
```

### Required Analyses

1. **Correlation Matrix** — Pairwise correlations across all variants for the same metric
2. **Sign-Change Analysis** — Years where variants disagree on sign of the aggregate
3. **Summary Statistics** — Mean, std, min, max per variant
4. **Level Divergence** — Max absolute and percentage difference between variants per year
5. **Trend Comparison** — Do all variants agree on direction of change year-over-year?

### Comparison Report

Template: `templates/VARIANT_COMPARISON_TEMPLATE.md`

---

## Vintage Integration

### Download Workflow

1. Identify target series and vintage date
2. Download from ALFRED / BEA NIPA Archives / Philadelphia Fed RTDSM
3. Catalog in `VINTAGE_DOWNLOAD_LOG.json`
4. Tag variant computation with vintage identifier

### Tagging Convention

```
data_vintage: "2024Q4"       — BEA 2024 Q4 release
data_vintage: "2011V"        — 2011 comprehensive revision vintage
data_vintage: "ALFRED:2023-01-15"  — ALFRED snapshot date
```

### Vintage Report

Template: `templates/VINTAGE_REPORT_TEMPLATE.md`

---

## Output Structure

```
Project/Technical/
├── VARIANT_REGISTRY.json             # Master variant registry
├── docs/
│   └── variants/
│       ├── V-{DOMAIN}{NUM}-{METHOD}_VPR.md  # Per-variant provenance records
│       └── ...
├── data/
│   └── vintages/
│       └── VINTAGE_DOWNLOAD_LOG.json # Vintage download catalog
└── ANU_REPLICATOR/data/final-data/
    ├── {metric}_variant_comparison.csv  # Cross-variant comparison
    └── ...
```

---

## Validation Checklist

For each registered variant:

- [ ] Variant ID follows `V-{DOMAIN}{METRIC}-{METHOD}` pattern
- [ ] Registry entry exists in `VARIANT_REGISTRY.json`
- [ ] VPR file exists and all sections are complete
- [ ] Config parameters match calculator script
- [ ] Output CSV files exist at registered paths
- [ ] Benchmark values documented with sources
- [ ] Cross-variant comparison includes this variant
- [ ] Calculator script and class linkage is valid
- [ ] Data vintage is recorded
- [ ] Exactly one variant per metric marked as baseline

---

## Acceptance Gates

| Gate | Condition |
|------|-----------|
| Registration | Variant ID follows format, registry entry created, VPR template generated |
| Computation | Output CSV exists at registered path, calculator script runs without error |
| Validation | Benchmark values documented, comparison table populated |
| Comparison | Cross-variant comparison includes all variants for the metric |

---

## Documentation Cascade Writes

| File | When written |
|------|-------------|
| `VARIANT_REGISTRY.json` | After every register, compute, or validate action |
| `V-{ID}_VPR.md` | After registration (template) and after validation (populated) |
| Comparison CSVs | After cross-variant comparison |
| `VINTAGE_DOWNLOAD_LOG.json` | After vintage data download |

---

## Integration with Anu Framework

| Upstream Skill | Input Artifact | This Skill Uses It For |
|----------------|----------------|------------------------|
| **Anu Ingestion** | `series_registry.json`, DPRs | Variant registry links to series catalog |
| **Anu Extension** | EPRs | VPR references extension provenance; vintage tracking extends coverage |
| **Anu Extenbook** | Extenbooks | Can be generated per-variant showing different methodological choices |
| **Anu Review** | Review protocol | Validates variant completeness; audit command checks all VPRs |
| **Anu Ledger** | Artifact tracking | Ledger can track variant artifacts |

---

## Anti-Patterns

- **DO NOT** use ad-hoc names ("tonak version") instead of canonical variant IDs
- **DO NOT** embed parameter choices in code comments — use structured VPR parameter tables
- **DO NOT** compare variants without a standardized comparison protocol (correlation matrices, sign-change analysis)
- **DO NOT** ignore data vintage — same method with different data releases can produce different results
- **DO NOT** register multiple baselines per metric — exactly one variant must be marked `is_baseline: true`
- **DO NOT** skip benchmark validation — every variant must be validated against published values where available

---

## Data Repository Integration

If a variant uses a different the data repository source (e.g., FRED vs ALFRED for the same nominal series), record both `repository_source_id` values in the Variant Provenance Record and document the rationale.

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0 | 2026-02-26 | Initial release |
| 1.1 | 2026-03-08 | Fixed legacy paths (Technical/catalogs/ -> Technical/, Technical/ShinyApp/data/ -> ANU_REPLICATOR/data/final-data/) |
| 1.2 | 2026-03-15 | Generalized: replaced hardcoded project name with placeholder; labeled variant ID examples as project-specific; genericized file tree |
| 1.3 | — | (version number not released — skipped) |
| 1.4 | 2026-04-07 | Version bump for Anu Framework v6.0 compatibility (format unchanged) |
| 2.0 | 2026-05-16 | Rewritten to v12.0 common template. Added stage position, cascade writes, acceptance gates, anti-patterns sections. Updated `part-of` to Anu Framework v12.0. |

---

## Canonical References

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.

---

*Part of the Anu Framework v12.4 — Multi-Methodology Tracking Framework*
