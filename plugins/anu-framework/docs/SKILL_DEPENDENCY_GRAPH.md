# Anu Framework Skill Dependency Graph

**Framework:** v12.4
**Reconciled:** 2026-12-12

Generated from all 21 canonical Anu SKILL.md frontmatter records using anu-doctor parsing: **19 active skills and 2 deprecated redirect stubs**. Skill versions remain independent of the framework version. This is a prerequisite graph, not proof of runtime eligibility, independent review, or release approval.

Arrows run from prerequisite to dependent. The 18 incoming edges to anu-build express its orchestration requirements, not an instruction to run every stage without its gates.

```mermaid
graph TD
    anu_adequacy["anu-adequacy 2.1"]
    anu_architecture["anu-architecture 3.0"]
    anu_archive["anu-archive 2.1"]
    anu_build["anu-build 1.4"]
    anu_chopped["anu-chopped 3.1"]
    anu_docs["anu-docs 3.1"]
    anu_doctor["anu-doctor 2.13"]
    anu_drive["anu-drive 2.1"]
    anu_extenbook["anu-extenbook 4.0"]
    anu_extension["anu-extension 4.4"]
    anu_ingestion["anu-ingestion 5.6"]
    anu_ledger["anu-ledger 3.0"]
    anu_publish["anu-publish 2.4"]
    anu_replicator["anu-replicator 4.3"]
    anu_research["anu-research 3.1"]
    anu_review["anu-review 5.4"]
    anu_scaffold["anu-scaffold 2.2"]
    anu_variant["anu-variant 2.0"]
    anu_visualize["anu-visualize 6.1"]
    anu_research --> anu_adequacy
    anu_ingestion --> anu_architecture
    anu_replicator --> anu_architecture
    anu_replicator --> anu_archive
    anu_publish --> anu_archive
    anu_drive --> anu_archive
    anu_research --> anu_build
    anu_adequacy --> anu_build
    anu_ingestion --> anu_build
    anu_extension --> anu_build
    anu_replicator --> anu_build
    anu_chopped --> anu_build
    anu_extenbook --> anu_build
    anu_visualize --> anu_build
    anu_review --> anu_build
    anu_docs --> anu_build
    anu_variant --> anu_build
    anu_ledger --> anu_build
    anu_architecture --> anu_build
    anu_publish --> anu_build
    anu_drive --> anu_build
    anu_archive --> anu_build
    anu_doctor --> anu_build
    anu_scaffold --> anu_build
    anu_replicator --> anu_chopped
    anu_research --> anu_docs
    anu_ingestion --> anu_docs
    anu_replicator --> anu_drive
    anu_chopped --> anu_drive
    anu_extenbook --> anu_drive
    anu_ingestion --> anu_extenbook
    anu_research --> anu_extenbook
    anu_ingestion --> anu_extension
    anu_research --> anu_extension
    anu_research --> anu_ingestion
    anu_ingestion --> anu_ledger
    anu_replicator --> anu_publish
    anu_chopped --> anu_publish
    anu_ingestion --> anu_replicator
    anu_research --> anu_replicator
    anu_extension --> anu_replicator
    anu_ingestion --> anu_scaffold
    anu_chopped --> anu_visualize
    anu_replicator --> anu_visualize
```

## Exact frontmatter requirements

| Skill | Version | Requires |
|---|---|---|
| anu-adequacy | 2.1 | anu-research |
| anu-architecture | 3.0 | anu-ingestion, anu-replicator |
| anu-archive | 2.1 | anu-replicator, anu-publish, anu-drive |
| anu-build | 1.4 | anu-research, anu-adequacy, anu-ingestion, anu-extension, anu-replicator, anu-chopped, anu-extenbook, anu-visualize, anu-review, anu-docs, anu-variant, anu-ledger, anu-architecture, anu-publish, anu-drive, anu-archive, anu-doctor, anu-scaffold |
| anu-chopped | 3.1 | anu-replicator |
| anu-docs | 3.1 | anu-research, anu-ingestion |
| anu-doctor | 2.13 | none |
| anu-drive | 2.1 | anu-replicator, anu-chopped, anu-extenbook |
| anu-extenbook | 4.0 | anu-ingestion, anu-research |
| anu-extension | 4.4 | anu-ingestion, anu-research |
| anu-ingestion | 5.6 | anu-research |
| anu-ledger | 3.0 | anu-ingestion |
| anu-publish | 2.4 | anu-replicator, anu-chopped |
| anu-replicator | 4.3 | anu-ingestion, anu-research, anu-extension |
| anu-research | 3.1 | none |
| anu-review | 5.4 | none |
| anu-scaffold | 2.2 | anu-ingestion |
| anu-variant | 2.0 | none |
| anu-visualize | 6.1 | anu-chopped, anu-replicator |

## Topological layers

| Layer | Skills |
|---|---|
| 0 | anu-doctor, anu-research, anu-review, anu-variant |
| 1 | anu-adequacy, anu-ingestion |
| 2 | anu-docs, anu-extenbook, anu-extension, anu-ledger, anu-scaffold |
| 3 | anu-replicator |
| 4 | anu-architecture, anu-chopped |
| 5 | anu-drive, anu-publish, anu-visualize |
| 6 | anu-archive |
| 7 | anu-build |

## Compatibility routes

- anu-pipeline redirects to anu-build.
- anu-rebuild redirects to anu-build with rebuild mode. Neither stub is an active pipeline stage.

## Runtime and evidence gates

Read the canonical skill before execution and resolve installed Codex adapters to that source. The Agent Role Policy permits a fresh non-author Sol reader for Anu independent-review duties; actual original-source reading, rendered pages, exact hashes, planted-discrepancy and reread gates still apply. No producer can certify its own report. Preparation of publication, Drive and archive packages confers no outbound authorization.

The framework checker also audits distribution packages (D20). A correct skill graph cannot establish package conformance or scientific acceptance. Keep project/package findings separate.

Authorities: [version matrix](SKILL_VERSION_MATRIX.md), [framework overview](ANU_FRAMEWORK_OVERVIEW.md).
