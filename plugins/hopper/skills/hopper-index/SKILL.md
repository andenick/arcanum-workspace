---
name: hopper-index
description: Orientation for the Hopper Line v2 (HL2) plugin. Use at the start of any Hopper task with no prior context to learn what the engine is, which skill to use for which job, where the method is published, and the operating rules for a single local GPU.
license: MIT
metadata:
  framework_version: "HL2 1.0"
allowed-tools: Read, Glob, Grep
---

# /hopper-index: Hopper in five minutes

Hopper Line v2 (HL2) is an offline, zero-API engine that extracts PDFs into body text, tables,
equations, figures and chart data on a local NVIDIA GPU.

## Where things are

| Need | Go to |
|---|---|
| The published method, harness and measured results | https://github.com/andenick/hopper-line (`method/`, `harness/`, `results/`) |
| Run an extraction | the `hopper` skill |
| Land, tag and catalog a finished extraction | the `hopper-integrate` skill |
| Engine specification (stations, routing, frozen configuration) | `docs/HOPPER_LINE_V2_PROTOCOL.md` |
| Per-corpus profiles | `docs/PROFILES.md` |
| Runtime layout and environment variables | `docs/HOPPER_RUNTIME.md` |
| Engine code | `engine/hopperline/`, `engine/engine/` |
| Dependencies and licences | `skills/hopper/DEPENDENCIES.md` |

## Decision tree

- "Extract this PDF locally" -> `hopper`.
- "I already have a Hopper extraction and need it in my knowledge base" -> `hopper-integrate`.
- "How does it route a page?" -> read `docs/HOPPER_LINE_V2_PROTOCOL.md`, then the routing table in
  `engine/hopperline/dispatch.py`.
- "What did it score?" -> the `results/` folder of the public repository.

## Operating rules

- One resident model at a time on the GPU. Check that the GPU is idle before every launch.
- Stop only the processes you started; never kill all `llama-server` processes.
- Model weights are not part of this plugin. Download them and check their licences.
- Hopper is its own engine. Do not describe a Hopper run with another pipeline's name.
- Set `HOPPER_HOME` (default `~/hopper`) to the working folder that holds models, outputs and the
  llama.cpp build.

This skill only reads. It never starts a model.
