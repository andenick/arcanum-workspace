# Commands and skills

This page is generated from the release manifest. The commands and skills now ship as Claude Code
plugins in [`plugins/`](../../plugins/), released together as suite 2026.12.0.

Add the marketplace with `/plugin marketplace add andenick/arcanum-workspace`, then install a
plugin with `/plugin install <plugin>@arcanum`.

| Plugin | Edition | Skills | Commands | Agents |
|---|---|---|---|---|
| [anu-framework](../../plugins/anu-framework/) | 12.4 | [_shared](../../plugins/anu-framework/skills/_shared), [anu-adequacy](../../plugins/anu-framework/skills/anu-adequacy), [anu-architecture](../../plugins/anu-framework/skills/anu-architecture), [anu-archive](../../plugins/anu-framework/skills/anu-archive), [anu-build](../../plugins/anu-framework/skills/anu-build), [anu-chopped](../../plugins/anu-framework/skills/anu-chopped), [anu-docs](../../plugins/anu-framework/skills/anu-docs), [anu-doctor](../../plugins/anu-framework/skills/anu-doctor), [anu-drive](../../plugins/anu-framework/skills/anu-drive), [anu-extenbook](../../plugins/anu-framework/skills/anu-extenbook), [anu-extension](../../plugins/anu-framework/skills/anu-extension), [anu-ingestion](../../plugins/anu-framework/skills/anu-ingestion), [anu-ledger](../../plugins/anu-framework/skills/anu-ledger), [anu-publish](../../plugins/anu-framework/skills/anu-publish), [anu-replicator](../../plugins/anu-framework/skills/anu-replicator), [anu-research](../../plugins/anu-framework/skills/anu-research), [anu-review](../../plugins/anu-framework/skills/anu-review), [anu-scaffold](../../plugins/anu-framework/skills/anu-scaffold), [anu-variant](../../plugins/anu-framework/skills/anu-variant), [anu-visualize](../../plugins/anu-framework/skills/anu-visualize) | — | — |
| [genericize](../../plugins/genericize/) | 1.0 | [genericize](../../plugins/genericize/skills/genericize) | — | — |
| [hdarp](../../plugins/hdarp/) | 6.4 | [hdarp-cleanup-execute](../../plugins/hdarp/skills/hdarp-cleanup-execute) | [enrichhdarp](../../plugins/hdarp/commands/enrichhdarp.md), [hdarp-cleanup](../../plugins/hdarp/commands/hdarp-cleanup.md), [hdarp-wrapup](../../plugins/hdarp/commands/hdarp-wrapup.md), [pdarp](../../plugins/hdarp/commands/pdarp.md), [phdarp](../../plugins/hdarp/commands/phdarp.md), [preparehdarp](../../plugins/hdarp/commands/preparehdarp.md), [spdarp](../../plugins/hdarp/commands/spdarp.md), [sphdarp](../../plugins/hdarp/commands/sphdarp.md), [sraffa-ocr](../../plugins/hdarp/commands/sraffa-ocr.md) | [sphdarp-extract](../../plugins/hdarp/agents/sphdarp-extract.md) |
| [hopper](../../plugins/hopper/) | HL2 1.0 | [hopper](../../plugins/hopper/skills/hopper), [hopper-index](../../plugins/hopper/skills/hopper-index), [hopper-integrate](../../plugins/hopper/skills/hopper-integrate) | — | — |
| [human-code](../../plugins/human-code/) | 1.0 | [human-readable-code](../../plugins/human-code/skills/human-readable-code) | — | — |
| [kbip](../../plugins/kbip/) | 1.0 | [kb-integrate-pipeline](../../plugins/kbip/skills/kb-integrate-pipeline) | — | — |
| [minimal-data-apps](../../plugins/minimal-data-apps/) | 1.0 | [minimal-data-apps](../../plugins/minimal-data-apps/skills/minimal-data-apps) | — | — |
| [pdf-naming-protocol](../../plugins/pdf-naming-protocol/) | 1.0 | [pdf-naming-protocol](../../plugins/pdf-naming-protocol/skills/pdf-naming-protocol) | — | — |
| [plain-language-control](../../plugins/plain-language-control/) | 1.0 | [plain-language-control](../../plugins/plain-language-control/skills/plain-language-control) | — | — |
| [robert-db](../../plugins/robert-db/) | 1.0 | [robert-db](../../plugins/robert-db/skills/robert-db), [robert-db-audit](../../plugins/robert-db/skills/robert-db-audit), [robert-db-build](../../plugins/robert-db/skills/robert-db-build), [robert-db-enrich](../../plugins/robert-db/skills/robert-db-enrich), [robert-db-harvest](../../plugins/robert-db/skills/robert-db-harvest), [robert-db-init](../../plugins/robert-db/skills/robert-db-init), [robert-db-organize](../../plugins/robert-db/skills/robert-db-organize), [robert-db-publish](../../plugins/robert-db/skills/robert-db-publish) | — | — |

## Moved or retired pages

Earlier versions of this folder held copies of these pages. Each line says where the content is now.

| Earlier page | Now |
|---|---|
| `commands/enrichhdarp.md` | [plugins/hdarp/commands/enrichhdarp.md](../../plugins/hdarp/commands/enrichhdarp.md) |
| `commands/fullread.md` | retired: not part of this release |
| `commands/hdarp-cleanup.md` | [plugins/hdarp/commands/hdarp-cleanup.md](../../plugins/hdarp/commands/hdarp-cleanup.md) |
| `commands/hdarp-wrapup.md` | [plugins/hdarp/commands/hdarp-wrapup.md](../../plugins/hdarp/commands/hdarp-wrapup.md) |
| `commands/manim.md` | retired: not part of this release |
| `commands/pdarp.md` | [plugins/hdarp/commands/pdarp.md](../../plugins/hdarp/commands/pdarp.md) |
| `commands/phdarp.md` | [plugins/hdarp/commands/phdarp.md](../../plugins/hdarp/commands/phdarp.md) |
| `commands/preparehdarp.md` | [plugins/hdarp/commands/preparehdarp.md](../../plugins/hdarp/commands/preparehdarp.md) |
| `commands/spdarp.md` | [plugins/hdarp/commands/spdarp.md](../../plugins/hdarp/commands/spdarp.md) |
| `commands/sphdarp-asp.md` | retired: not part of this release (collection-specific variant) |
| `commands/sphdarp.md` | [plugins/hdarp/commands/sphdarp.md](../../plugins/hdarp/commands/sphdarp.md) |
| `commands/sraffa-ocr.md` | [plugins/hdarp/commands/sraffa-ocr.md](../../plugins/hdarp/commands/sraffa-ocr.md) |
| `skills/hdarp-auto.md` | retired: retired before this release; HDARP commands replace it |
| `skills/hdarp-campaign.md` | retired: retired before this release; HDARP commands replace it |
| `skills/hdarp-chunker.md` | retired: retired; chunking is in the hdarp plugin's preparehdarp command and splitter script |
| `skills/hdarp-extract.md` | retired: retired; extraction is the hdarp plugin's sphdarp command and sphdarp-extract agent |
| `skills/hdarp-integrate.md` | retired: retired; integration is the kbip plugin |
| `skills/hdarp-manifest-validator.md` | retired: retired; validation is in the hdarp plugin's hdarp-wrapup command |
| `skills/hdarp-pipeline.md` | retired: retired; the stages are the hdarp plugin's commands |
| `skills/hdarp-sraffa-ocr.md` | retired: retired; OCR is the hdarp plugin's sraffa-ocr command |
| `skills/hopper-index.md` | [plugins/hopper/skills/hopper-index](../../plugins/hopper/skills/hopper-index) |
| `skills/hopper-integrate/SKILL.md` | [plugins/hopper/skills/hopper-integrate/SKILL.md](../../plugins/hopper/skills/hopper-integrate/SKILL.md) |
| `skills/hopper/SKILL.md` | [plugins/hopper/skills/hopper/SKILL.md](../../plugins/hopper/skills/hopper/SKILL.md) |
| `skills/kb-integrate-pipeline.md` | [plugins/kbip/skills/kb-integrate-pipeline](../../plugins/kbip/skills/kb-integrate-pipeline) |
| `skills/manim-animate/KNOWLEDGE/manim_ce_0190_api.md` | retired: not part of this release |
| `skills/manim-animate/LOOP.md` | retired: not part of this release |
| `skills/manim-animate/SKILL.md` | retired: not part of this release |
| `skills/pdf-naming-protocol.md` | [plugins/pdf-naming-protocol/skills/pdf-naming-protocol](../../plugins/pdf-naming-protocol/skills/pdf-naming-protocol) |
| `skills/robert-db-audit/SKILL.md` | [plugins/robert-db/skills/robert-db-audit/SKILL.md](../../plugins/robert-db/skills/robert-db-audit/SKILL.md) |
| `skills/robert-db-build/SKILL.md` | [plugins/robert-db/skills/robert-db-build/SKILL.md](../../plugins/robert-db/skills/robert-db-build/SKILL.md) |
| `skills/robert-db-enrich/SKILL.md` | [plugins/robert-db/skills/robert-db-enrich/SKILL.md](../../plugins/robert-db/skills/robert-db-enrich/SKILL.md) |
| `skills/robert-db-harvest/SKILL.md` | [plugins/robert-db/skills/robert-db-harvest/SKILL.md](../../plugins/robert-db/skills/robert-db-harvest/SKILL.md) |
| `skills/robert-db-init/SKILL.md` | [plugins/robert-db/skills/robert-db-init/SKILL.md](../../plugins/robert-db/skills/robert-db-init/SKILL.md) |
| `skills/robert-db-organize/SKILL.md` | [plugins/robert-db/skills/robert-db-organize/SKILL.md](../../plugins/robert-db/skills/robert-db-organize/SKILL.md) |
| `skills/robert-db-publish/SKILL.md` | [plugins/robert-db/skills/robert-db-publish/SKILL.md](../../plugins/robert-db/skills/robert-db-publish/SKILL.md) |
| `skills/robert-db/SKILL.md` | [plugins/robert-db/skills/robert-db/SKILL.md](../../plugins/robert-db/skills/robert-db/SKILL.md) |
| `skills/robert-db/docs/CONFIG_SPEC.md` | [plugins/robert-db/skills/robert-db/docs/CONFIG_SPEC.md](../../plugins/robert-db/skills/robert-db/docs/CONFIG_SPEC.md) |
| `skills/robert-db/docs/ENRICH_AGENT_BRIEF.md` | [plugins/robert-db/skills/robert-db/docs/ENRICH_AGENT_BRIEF.md](../../plugins/robert-db/skills/robert-db/docs/ENRICH_AGENT_BRIEF.md) |
| `skills/robert-db/docs/NATIVE_ENRICHMENT_CONTRACT.md` | [plugins/robert-db/skills/robert-db/docs/NATIVE_ENRICHMENT_CONTRACT.md](../../plugins/robert-db/skills/robert-db/docs/NATIVE_ENRICHMENT_CONTRACT.md) |
| `skills/robert-db/docs/PATCH_CONTRACT.md` | [plugins/robert-db/skills/robert-db/docs/PATCH_CONTRACT.md](../../plugins/robert-db/skills/robert-db/docs/PATCH_CONTRACT.md) |
