# Plain Language Control

An agent skill for making an agent's output plain and direct. It helps you remove jargon, invented
metaphors, synonym rotation, reflexive hedging and padding. It lays out a ladder of controls from the
softest (a built-in concise style) to the strictest (Simplified Technical English, ASD-STE100), with
ISO 24495 plain language, persona styles and documentation lint pipelines between them. It also says
how to test whether a change helped and which cases to leave alone (code, commands, logs, an
author's own voice).

The skill is two Markdown files. It needs no software to work as instructions. Some rungs refer to
optional tools you may supply yourself (see `DEPENDENCIES.md`).

## Install

The folder name must stay `plain-language-control`, because that is the skill's name.

| Client | Personal install | Project install |
|---|---|---|
| Claude Code | copy the folder to `~/.claude/skills/plain-language-control/` | copy it to `.claude/skills/plain-language-control/` in the repository |
| Codex CLI | copy the folder to `~/.codex/skills/plain-language-control/` | copy it to `.agents/skills/plain-language-control/` in the repository |

Then start a new session and ask, for example, "write an output style that makes your replies plain
English". The client should load the skill on its own. To check, ask "which skills do you have?" and
look for `plain-language-control`.

The Codex locations and both clients' discovery have not yet been confirmed in a clean installation.
Treat them as documented locations until that check is recorded.

## Uninstall

Delete the `plain-language-control` folder you copied and start a new session.

## What is in the folder

| File | Contents |
|---|---|
| `SKILL.md` | The instructions the agent loads |
| `references/SOURCE_RESEARCH.md` | The research report the skill was distilled from, with citations |
| `DEPENDENCIES.md` | Every tool, standard and file the skill mentions, and whether it is bundled |
| `RIGHTS.md` | Authorship and reuse status |

## Changes from the source

This package is generalized from a private working copy.

- The description was rewritten in general terms and now says when to use the skill.
- References to a private plan, a private navigation guide and sibling skills were removed.
- The routing of scholarly writing to a private author-voice skill and profile was removed. The old
  section on that profile was replaced by a short section, "Voice and register", that states the
  same precedence rule without naming anyone. Later sections keep their numbers.
- The harness table no longer names a private agent launcher.
- The credit line moved to `RIGHTS.md`. In `references/SOURCE_RESEARCH.md` only the header changed.
- The README, RIGHTS and DEPENDENCIES files are new.

The method (output styles, the verb map and grammar rules, ISO 24495, persona styles, the
documentation lint pipeline, the evaluation rubrics) is unchanged.
