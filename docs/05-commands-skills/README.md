# Commands & Skills — Operational Templates

The documents in this folder are **operational runbook templates** exported from the owner's private
research workspace. They document *how each command and skill is invoked and gated* — they are not
runnable out of this repository.

## Where to start

| If you want to understand how to… | Start here | Follow the result |
|---|---|---|
| Read a document offline | [Hopper](skills/hopper/SKILL.md) | [Hopper integration](skills/hopper-integrate/SKILL.md) explains how to keep the extraction method attached to each document. |
| Review a cloud extraction | [HDARP stages](skills/hdarp-pipeline.md) | [Manifest validation](skills/hdarp-manifest-validator.md) shows what to check before accepting a batch. |
| Organize a collection of readings | [Knowledge base integration](skills/kb-integrate-pipeline.md) | [Robert](skills/robert-db/SKILL.md) traces each database entry back to the reading it came from. |
| Reconstruct an economic series | [Anu overview](../frameworks/anu.md) | The [public Anu package](https://github.com/andenick/anu-framework) lists the components in its own release. |

For example, suppose you have two readings of the same report. Check which pages
each reading covers and how each was produced before combining them. The
integration record should let the next reader trace a number back to the page
and the reading that supplied it.

## Invocation and evidence boundaries

The examples below describe the original Claude workflow. If you use another
client, check which tools it actually provides. Importing a Markdown file
doesn't install the software that runs the workflow.

Keep the original inputs read-only. Record the model and method you actually
used, and retain failed attempts alongside the corrected results. Ask a
second reader to check the source and identify the exact files they reviewed
by hash. Repeat the affected checks when those files change.

Before you publish a package or send it to anyone, get the owner's permission
for that destination. You can run the local checks without sending anything.

## What the templates include

- **Engine scripts are not shipped.** The runbooks reference engine implementations
  (`preparehdarp_v6_engine.py`, `sraffa40_processor.py`, the `hopperline` package, `rdb_*.py`,
  `scripts/render.py`, and similar) that live in the private workspace. They are named so the method
  is reproducible in principle, not downloadable here.
- **Internal standards are not shipped.** Files cited as "canonical standard" or "definitive spec"
  (for example `HOPPER_LINE_V2_PROTOCOL.md`, `KB_INTEGRATION_PIPELINE_BUILD_PLAN.md`,
  `A4_TRIAGE_HANDOFF.md`, `GPU_NAMING_PIPELINE_PLAN.md`) are workspace-internal. Where a readable
  equivalent exists in this export, the runbook says so and links it.
- **Readable overviews live one level up.** [`docs/frameworks/`](../frameworks/) carries the
  framework-level documentation (HDARP, Hopper Line v2, KBIP, Robert DB, Anu, AUKA) written for
  readers outside the workspace.
- **Runnable public code lives in the project repositories.** The curated entries under
  [`projects/`](../../projects/) link the public repos and sites where the methods are applied and
  can actually be cloned and run.

Version note: these templates were exported at HDARP v6.4 / Anu v12.4 (2026-10-02, with 2026-10-04
audit annotations).

This guide was updated in December 2026. Each runbook identifies the version it describes.
