# Minimal Data Apps

An agent skill for building small data apps, dashboards and report sites without the usual single-page-app
bloat. It steers a coding agent to semantic HTML with Pico CSS v2 and Tufte-style typography, HTMX or FastHTML
for interactivity, Observable Framework data loaders that run at build time, and Observable Plot for charts.
It also shows how to write the project constraint file (CLAUDE.md or AGENTS.md) so the rules fit the agent's
instruction budget, and how to enforce the hard bans with hooks.

The skill is two Markdown files. It needs no software to work as instructions. The apps it describes need
the tools named in `DEPENDENCIES.md` (for example Node.js for Observable Framework, or Python for FastHTML);
you supply those in your own project.

## Install

The folder name must stay `minimal-data-apps`, because that is the skill's name.

| Client | Personal install | Project install |
|---|---|---|
| Claude Code | copy the folder to `~/.claude/skills/minimal-data-apps/` | copy it to `.claude/skills/minimal-data-apps/` in the repository |
| Codex CLI | copy the folder to `~/.codex/skills/minimal-data-apps/` | copy it to `.agents/skills/minimal-data-apps/` in the repository |

Then start a new session and ask, for example, "build a simple dashboard for this CSV, no React". The client
should load the skill on its own. To check, ask "which skills do you have?" and look for `minimal-data-apps`.

The Codex locations and both clients' discovery have not yet been confirmed in a clean installation. Treat
them as documented locations until that check is recorded.

## Uninstall

Delete the `minimal-data-apps` folder you copied and start a new session.

## What is in the folder

| File | Contents |
|---|---|
| `SKILL.md` | The instructions the agent loads |
| `references/SOURCE_RESEARCH.md` | The research report the skill was distilled from, with a note on claims left out |
| `DEPENDENCIES.md` | Every tool, library and file the skill mentions, and whether it is bundled, supplied by you or removed |
| `RIGHTS.md` | Authorship and reuse status |

## Changes from the source

This package is generalized from a private working copy.

- The description was rewritten in general terms and now says what the skill does and when to use it.
- Removed: the credit line, the family and sibling line, the navigation link to a private guide, a citation of
  a private plan, and the reference to private sibling skills.
- The "When NOT to Use" list no longer routes any site type to private skills. It now says to follow an
  existing house style or a fixed visualization stack.
- The section on relationships to other skills was removed.
- One pitfall that named a specific model and harness now reads generally ("harnesses that cannot view images").
- In the research report, the provenance banner was rewritten in neutral terms and a local file path was removed.
- The README, RIGHTS and DEPENDENCIES files are new.

The method (instruction budget, WHAT/WHY/HOW file, progressive disclosure, hooks, the three recipes, the
template and the checklist) is unchanged.
