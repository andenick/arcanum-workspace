---
name: anu-archive
description: "Audit-grade transparency package. Bundles the complete provenance trail of an Anu Framework project — code, data, per-series and per-figure provenance records, knowledge-base extractions, validation logs, decision log, ledger, review history, methodology, and glossary — into a single versioned archive with a machine-readable manifest and SHA-256 checksums, suitable for attaching to a GitHub Release or sharing via Google Drive for peer reviewers and journal data editors."
metadata:
  version: "2.1"
  when-to-use: "User wants to produce a comprehensive, audit-grade replication archive; give a peer reviewer or journal data editor everything needed to verify every value and every methodological decision; create a future-proof snapshot of a completed data project; or generate the audit zip that attaches to the GitHub Release. NOTE: per user policy this project does not deposit on Zenodo, Dataverse, OSF, figshare, or other DOI-minting repositories — distribution is GitHub Releases + Google Drive only."
  search-hints: "archive deposit audit transparency provenance manifest checksum comprehensive replication package reviewer github release"
  argument-hint: "[generate|validate] [project_path]"
  requires: anu-replicator, anu-publish, anu-drive
  part-of: Anu Framework v12.4
  framework_version: "12.4"
allowed-tools: Read, Write, Bash, Glob, Grep, Edit
---

### Execution and evidence requirements

Framework version is 12.4: 19 active skills and two retired redirects. Resolve current versions and implementation from `docs/SKILL_VERSION_MATRIX.md`, `docs/ANU_FRAMEWORK_OVERVIEW.md`, the registry schema and the canonical skill executables. Historical version entries describe their original releases.

Retain actual model identity, non-authorship, original-source reading, rendered-page review and exact-byte evidence. Missing independent evidence remains UNVERIFIED; repeated author checks do not establish independence. No score alone establishes certification. STEP_LOG changes use `anu-build/lib/cascade.py::append_step_log`, including the legacy wrapper; never append directly or bypass a held lock/pre-hash check.

Inputs are read-only originals. Missing values, unavailable sources and unsupported layouts stay explicit; never synthesize research observations or substitute proxies silently. Units, source/version hashes, transformations and per-subseries labels must trace through the registry to every output. Preserve failed attempts and prior artifacts. Changes to validated bytes invalidate affected validation and require renewed evidence.

Local preparation is not shipping. Quality readiness never authorizes email, upload, push, deploy or external deposit; explicit owner instruction is required for each outbound scope. Record prepared/ready separately from actual dispatch. Public exports use the rights-filtered publish profile, exclude unpublished series and arms, and separate code licensing from data/source rights. Internal audit provenance retains its declared unvarnished vocabulary; public scrub rules are channel-specific.

For a review archive, supply --publish-manifest-sha256 from the independently reviewed, rights-filtered anu-publish export. The generator verifies the project, version, pipeline profile and each listed file before copying only the inventory into code/. A mismatch stops the build. The digest confirms identity only. Review the rights to the archive's data and provenance separately.

Omitting the digest creates a private draft from Technical/reference-replicator/. The README and manifest identify it as internal. Never distribute that draft. Choose a new version when a directory or ZIP exists. Failed validation leaves an unzipped draft.

Generated artifacts remain prepared until an explicitly authorized dispatch. Preserve the certified artifact replay identity checks; absent certification differs from mismatched bytes.

# Anu Archive v2.1

**Stage 8c — DISTRIBUTION (Archive)**

Bundle the complete, audit-grade provenance trail of a project into one versioned, checksummed archive. The third external distribution channel of the Anu Framework, and the one that carries the framework's mandate of *foolproof replication with unbelievable context and detail*.

| Channel | Skill | Audience | Carries |
|---|---|---|---|
| Publish | `anu-publish` | Researchers who `git clone` and run the pipeline | Lean: code + data + minimal docs + CI |
| Drive | `anu-drive` | Scholars who open files, never run code | Friendly: master workbook + codebook + methodology PDF + per-series workbooks |
| **Archive (this skill)** | **`anu-archive`** | **Peer reviewers, journal data editors, replication auditors, future-proof archival** | **Everything: code + data + full provenance trail + validation + decisions + reviews + ledger + glossary** |

`anu-publish` keeps the public repo lean. `anu-drive` keeps the consumer package friendly. `anu-archive` is the deliberate home for the full trail: a single artifact from which an outside auditor can verify every claim and re-derive every value without ever reaching into the project's live internal workspace.

### Design Principles

1. **Self-contained**: The archive resolves every reference internally — no path leads back to the internal workspace
2. **Checksummed**: Every file has a SHA-256 entry in `CHECKSUMS.txt`; `MANIFEST.json` is the machine-readable inventory
3. **Categorized**: Every artifact is tagged by category (code, data, provenance, validation, decisions, reviews, methodology, reference) so an auditor can navigate by concern
4. **Reproducible**: The archive contains the `anu-publish` code subset and the `anu-drive` data subset, so the pipeline can be re-run from inside the archive
5. **Citable**: `README.md` and `MANIFEST.json` carry full citation metadata (authors, version, license, source repo URL) so the archive can be cited against its GitHub Release URL. No external DOI registration — distribution is GitHub Releases + Google Drive only per user policy
6. **Unvarnished**: Unlike public-facing channels, internal vocabulary is *preserved* inside provenance records. Scrubbing is limited to secrets and absolute machine paths only

## Stage Position

Stage 8c — DISTRIBUTION (Archive)

---

## Inputs

| Artifact | Path / Pattern | Required |
|----------|---------------|----------|
| anu-publish repo | `Outputs/{Project}_Publish_v{version}/` (reviewed inventory) | Yes |
| Latest Drive package | `Outputs/{Project}_Drive_v*/` | Yes |
| Methodology PDF | Latest Drive package or `Technical/` | Yes |
| Per-series DPRs | `Technical/docs/series/*_DPR.md` | Yes |
| Per-series EPRs | `Technical/docs/series/*_EPR.md` | Yes (for extended series) |
| Per-series decompositions | `Technical/docs/series/*_DECOMPOSITION.md` | Yes |
| Per-figure FPRs | `Technical/docs/figures/*_FPR.md` | No |
| Knowledge-base extractions | `Inputs/KB/*` (or project KB directory) | Yes |
| series_registry.json | `Technical/series_registry.json` | Yes |
| Validation logs | `Technical/ANU_REPLICATOR/data/final-data/logs/VALIDATION_LOG.json` | Yes |
| Decision log | `Technical/ANU_REPLICATOR/docs/DECISION_LOG.md` | Yes |
| Assumptions doc | `Technical/ANU_REPLICATOR/docs/ASSUMPTIONS.md` | Yes |
| Review history | `Technical/Reviews/**` | No |
| Anu Ledger | `Technical/ANU_LEDGER.json` | Yes |
| Glossary | `{Project}/GLOSSARY.md` | No |
| Pipeline state | `Technical/PIPELINE_STATE.json` | No |

## Outputs

| Artifact | Path / Pattern | Format |
|----------|---------------|--------|
| Archive folder | `Outputs/{ProjectName}_Archive_v{VERSION}/` | Directory |
| Archive zip | `Outputs/{ProjectName}_Archive_v{VERSION}.zip` | ZIP |
| README | `{archive}/README.md` | Markdown |
| Manifest | `{archive}/MANIFEST.json` | JSON |
| Checksums | `{archive}/CHECKSUMS.txt` | Text (sha256sum compatible) |
| Code mirror | `{archive}/code/` | Directory (anu-publish repo) |
| Data mirror | `{archive}/data/` | Directory (anu-drive package) |
| Provenance records | `{archive}/provenance/` | Directory (DPR, EPR, FPR, KB, registry) |
| Validation logs | `{archive}/validation/` | Directory |
| Decision artifacts | `{archive}/decisions/` | Directory |
| Review history | `{archive}/reviews/` | Directory |
| Reference files | `{archive}/reference/` | Directory (ledger, glossary, pipeline state) |

## Folder Structure

```
{ProjectName}_Archive_v{VERSION}/
│
├── README.md
├── MANIFEST.json
├── CHECKSUMS.txt
│
├── code/                          # Mirror of the anu-publish GitHub repo
│   └── ...
│
├── data/                          # Mirror of the anu-drive consumer package
│   ├── master/
│   ├── series/
│   └── methodology.pdf
│
├── provenance/
│   ├── series/                    # Per-series DPR + EPR + decomposition
│   ├── figures/                   # Per-figure FPR
│   ├── knowledge_base/            # KB extractions — the source-text trail
│   └── registry.json              # The canonical series registry
│
├── validation/                    # Full validation logs + per-run reports
│
├── decisions/                     # DECISION_LOG + ASSUMPTIONS
│
├── reviews/                       # anu-review audit history
│
└── reference/
    ├── ledger.json                # Anu Ledger snapshot
    ├── glossary.md                # Project + framework glossary
    └── pipeline_state.json        # Per-chapter pipeline stage status
```

## MANIFEST.json Schema

```json
{
  "project": "the reference project",
  "archive_version": "1.0",
  "generated": "2026-05-14T00:00:00Z",
  "framework_version": "Anu Framework v12.4",
  "citation": {
    "title": "...",
    "authors": [{"family-names": "...", "given-names": "..."}],
    "original_work": {"author": "...", "title": "...", "year": 2016, "publisher": "..."},
    "license": "MIT (Code) + CC-BY-4.0 (Data)",
    "repository_code": "https://github.com/..."
  },
  "category_counts": {
    "code": 0, "data": 0, "provenance": 0, "validation": 0,
    "decisions": 0, "reviews": 0, "reference": 0
  },
  "file_count": 0,
  "total_bytes": 0,
  "files": [
    {
      "path": "provenance/series/S001_DPR.md",
      "size": 0,
      "sha256": "...",
      "category": "provenance",
      "source": "Technical/docs/series/S001_DPR.md"
    }
  ]
}
```

Every file in the archive (except `MANIFEST.json` and `CHECKSUMS.txt` themselves) has exactly one `files[]` entry. The `category` field is one of: `code`, `data`, `provenance`, `validation`, `decisions`, `reviews`, `reference`.

### Replay receipt and `artifact_identity` (v12.4)

An audit-grade archive names the reproduction that certified it. When the generator is given
`--replay-receipt <REPLAY_RECEIPT.json>` (written by anu-replicator's `cleanroom_replay.py`,
§ "Clean-room and portable replay"), the receipt is copied to `validation/REPLAY_RECEIPT.json` and
the manifest gains two blocks:

```json
{
  "replay_receipt": {
    "path": "validation/REPLAY_RECEIPT.json", "sha256": "...", "status": "PASS_REPLAY",
    "attempt_id": "20260922_101500_ab12cd", "certifying": true, "problems": []
  },
  "artifact_identity": {
    "source": "validation/REPLAY_RECEIPT.json",
    "certified_count": 2,
    "identity_sha256": "... (sha256 of the canonical {artifact: sha256} map)",
    "artifacts": [
      {"artifact": "data/final/S101.csv", "sha256": "...", "archived": "matches",
       "archived_paths": ["code/data/final/S101.csv"]}
    ]
  }
}
```

`artifact_identity` is the sha256 of every **certified** artifact — the bytes the two offline replay
rounds produced — plus, per artifact, whether the archive holds exactly those bytes (`matches`),
a different file under the certified name (`differs`), or no copy (`absent`). It is the archive-side
half of the rule that a gate records *which* artifact it certified, not just that a gate passed: a
later rebuild that changes an output also changes its sha, so a stale certificate is visible. The
receipt itself never records an absolute interpreter or workspace path (the replay script writes
`python_version`, not `sys.executable`), so archiving it keeps A10 clean.

## Generator Script

This skill ships an executable generator at `generate_archive_package.py` (alongside this SKILL.md). It is the canonical implementation of `/anu-archive generate`.

```bash
python generate_archive_package.py <project_root> [--version X.Y] [--no-zip] \
    [--publish-manifest-sha256 <reviewed SHA-256>] [--replay-receipt <REPLAY_RECEIPT.json>]
```

It walks the project tree per the Inputs table, copies each artifact into the right archive location, computes SHA-256 for every file, writes `MANIFEST.json` and `CHECKSUMS.txt`, renders `README.md` from the registry's `drive_config`, runs the A01-A15 validation rules, and (unless `--no-zip`) packages the result as `{ProjectName}_Archive_v{VERSION}.zip`. Output goes to `{project}/Outputs/{ProjectName}_Archive_v{VERSION}/`. With `--replay-receipt` it also archives the receipt and writes the `replay_receipt` + `artifact_identity` manifest blocks (above); the receipt's certifying test is the one `cleanroom_replay.py` exports (`check_receipt`), so the replicator, publish and archive gates apply one rule.

## Commands

| Command | Purpose |
|---------|---------|
| `/anu-archive generate [project_path]` | Build a complete archive package from project artifacts |
| `/anu-archive validate [archive_path]` | Run the A01-A15 validation rules against an existing archive |

## Acceptance Gates

| Gate | Criteria | Effect |
|------|----------|--------|
| DEPOSIT-READY | All A01-A15 FAIL-severity rules pass, checksums verified, and the manifest carries a certifying replay receipt (A14 PASS, not the absent-receipt WARN) with `artifact_identity` showing every archived certified artifact as `matches` | Archive is ready to attach to a GitHub Release or share via Google Drive (no external DOI deposit per user policy) |
| PARTIAL | A01-A04 pass (structure + checksums), but some provenance records missing | Archive is structurally sound but incomplete; acceptable for internal snapshot |
| NOT READY | Any of A01-A04 fails (missing manifest, checksum mismatch) | Archive integrity compromised; must not be distributed |

## Validation Rules

| ID | Rule | Severity |
|---|---|---|
| A01 | `MANIFEST.json`, `CHECKSUMS.txt`, `README.md` present at root | FAIL |
| A02 | Every file on disk (except manifest/checksums) has a `MANIFEST.json` entry | FAIL |
| A03 | Every `MANIFEST.json` entry resolves to a file that exists on disk | FAIL |
| A04 | Every file's recomputed SHA-256 matches its `CHECKSUMS.txt` entry | FAIL |
| A05 | Every series in `provenance/registry.json` has a DPR in `provenance/series/` | FAIL |
| A06 | Every series with an `extension` block has an EPR in `provenance/series/` | FAIL |
| A07 | Every series in the registry has a decomposition in `provenance/series/` | WARN |
| A08 | Every figure referenced by any series has an FPR in `provenance/figures/` | WARN |
| A09 | No secrets — no API keys, tokens, or passwords in any text file | FAIL |
| A10 | No absolute machine paths (drive-letter paths, `/home/`, `\\`) in any text file | WARN |
| A11 | `code/` contains a runnable entry point (`replicate.py` or equivalent) | FAIL |
| A12 | `data/` contains the master workbook and at least one per-series workbook | FAIL |
| A13 | `reference/glossary.md` is present and non-empty | WARN |
| A14 | *(v12.4)* The manifest's `replay_receipt` resolves to `validation/REPLAY_RECEIPT.json`, its sha256 matches, and the receipt certifies (`PASS_REPLAY`, two rounds, six negative controls raised, closure audit PASS, `artifact_identity` present). No receipt at all → WARN (promoted to FAIL after one estate sweep) | FAIL / WARN |
| A15 | *(v12.4)* Every archived copy of a certified artifact (`artifact_identity.artifacts[].archived_paths`) carries the certified sha256 | FAIL |

A09 and A10 are the only scrubbing rules. Unlike `anu-publish`, internal vocabulary inside provenance records is **preserved** — an auditor needs the unvarnished trail.

## Documentation Cascade Writes

| Cascade File | Trigger | Content Written |
|-------------|---------|-----------------|
| `STEP_LOG.jsonl` | Every action (generate, validate) | `{action, project, version, timestamp, gate_result, validation_results, file_count, total_bytes}` |
| `NARRATIVE.md` | Every action | Human-readable summary of archive contents, missing provenance records, and validation status |
| `ANU_LEDGER.json` | Stage 8c completion | Patch: `archive_coverage` updated; archive marked as prepared with version and category counts |
| `PIPELINE_STATE.json` | Generate/validate completion | `stage_8c_archive` block updated with gate result, version, artifact path |

## Integration with Anu Framework

| Skill | Relationship | Artifact Flow |
|-------|-------------|---------------|
| **Anu Publish** (Stage 8a) | Upstream sibling — archive's `code/` directory is a mirror of the Publish GitHub repo | Publish export → `code/` |
| **Anu Drive** (Stage 8b) | Upstream sibling — archive's `data/` directory is a mirror of the Drive consumer package | Drive package → `data/` |
| **Anu Ingestion** (Stage 3) | Content source — DPRs and decompositions bundled under `provenance/series/` | `Technical/docs/series/` → `provenance/series/` |
| **Anu Extension** (Stage 4) | Content source — EPRs bundled under `provenance/series/` | `Technical/docs/series/` → `provenance/series/` |
| **Anu Review** | Content source — audit history bundled under `reviews/` | `Technical/Reviews/` → `reviews/` |
| **Anu Ledger** | Content source — ledger snapshot bundled under `reference/` | `ANU_LEDGER.json` → `reference/ledger.json` |
| **Anu Build** | Orchestrator — Archive is Stage 8c | Stage gate checked; `PIPELINE_STATE.json` updated |

### Pipeline Context

- **Pipeline Stage**: 8c (DISTRIBUTION — Archive)
- **Upstream**: Stage 8a Publish, Stage 8b Drive (plus all earlier stages that produce provenance)
- **Downstream**: None (terminal output — the archive is the final artifact)
- **Prerequisite**: anu-publish and anu-drive packages should exist before generating the archive

## Anti-Patterns

| # | DO NOT | Consequence |
|---|--------|-------------|
| 1 | Scrub internal vocabulary from provenance records | Auditors need the unvarnished trail; scrub only secrets and absolute paths |
| 2 | Omit the validation logs | The archive must prove the data was checked; always bundle `validation/` |
| 3 | Ship without `CHECKSUMS.txt` | Future-proof archival requires integrity verification; always compute and bundle checksums |
| 4 | Re-derive artifacts instead of copying | The archive must reflect the project as-built; copy from the canonical workspace verbatim |
| 5 | Include `.git/` or `__pycache__/` in `code/` | Bloat and irrelevant history; the generator excludes these automatically |
| 6 | Generate the archive before anu-publish and anu-drive exist | The archive mirrors both; generate it last among the three Stage 8 channels |
| 7 | Archive without the replay receipt, or re-label a FAIL receipt as a pass | The archive cannot say which artifact was certified; a failed replay attempt is retained as a failure, never relabelled — re-run the replay and archive the new receipt |

## Data Repository Integration

Audit-grade archive manifests record every `Inputs/data-repository/[SOURCE]/PROVENANCE.md` verbatim, with file SHA-256s. Archive consumers can re-verify hashes years later against the data repository canonical (if still present).

## Version History

- **v1.0** (May 2026) — Initial release. Defines the audit-grade transparency channel: bundles code, data, per-series and per-figure provenance records, knowledge-base extractions, validation logs, decision log, ledger, review history, methodology, and glossary into one versioned archive with a machine-readable `MANIFEST.json` and SHA-256 checksums. Ships `generate_archive_package.py`. Sibling to `anu-publish` (GitHub) and `anu-drive` (Drive).
- **v2.0** (May 2026) — Rewritten to Anu Framework v12.0 common template. Added Stage Position (Stage 8c — DISTRIBUTION Archive), machine-listed Inputs/Outputs tables, Acceptance Gates, Documentation Cascade Writes (STEP_LOG + NARRATIVE + LEDGER), Anti-Patterns table. All substantive content preserved including folder structure, MANIFEST.json schema, A01-A13 validation rules, generator script, design principles, and sibling channel documentation.
- **v2.1** (2026-09-23, Anu Framework v12.4) — Replay receipt + `artifact_identity` in the archive manifest. `generate_archive_package.py --replay-receipt` archives the anu-replicator clean-room replay receipt under `validation/REPLAY_RECEIPT.json` and records `replay_receipt` (sha256, status, certifying, problems) and `artifact_identity` (sha256 of every certified artifact; whether the archived copy `matches`/`differs`/is `absent`). New rules A14 (receipt present, hash-matched, certifying; absent → WARN) and A15 (archived certified artifact carries the certified bytes). The certifying test is shared with anu-publish P20 via `cleanroom_replay.check_receipt`. Upstreamed generically from a project's family-cycle reproduction receipts (lesson: a gate must record which artifact it certified). Framework release string in the manifest/README read from `tools/VERSION.txt` (`framework_version_label()`; was hard-coded v12.2).

---

## Canonical references

- [`ANU_FRAMEWORK_GLOSSARY.md`](../../docs/ANU_FRAMEWORK_GLOSSARY.md) — shared vocabulary for all framework terms.
- [`SERIES_REGISTRY_SCHEMA.md`](../../docs/SERIES_REGISTRY_SCHEMA.md) — the formal `series_registry.json` schema.
- [`DATA_PROVENANCE_STANDARDS.md`](../../docs/DATA_PROVENANCE_STANDARDS.md) — DPR / EPR / FPR / VPR record specs.

---

*Part of the Anu Framework v12.4 — Comprehensive Audit Archive*
