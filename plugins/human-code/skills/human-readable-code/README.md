# Human Code

An agent skill for writing, refactoring and reviewing code that a colleague has to follow, run and edit.
It keeps a simple rule beside the code that applies it, puts the reason next to any restriction a reader might
undo, shows how many rows a filter or fill affected, and keeps each shareable project self-contained. For R it
asks for dplyr with `%>%`.

The skill is three Markdown files. It needs no software to work as instructions. The example tests need
Python 3.9 or later and, for the R example, R with the dplyr package.

## Install

The folder name must stay `human-readable-code`, because that is the skill's name.

| Client | Personal install | Project install |
|---|---|---|
| Claude Code | copy the folder to `~/.claude/skills/human-readable-code/` | copy it to `.claude/skills/human-readable-code/` in the repository |
| Codex CLI | copy the folder to `~/.codex/skills/human-readable-code/` | copy it to `.agents/skills/human-readable-code/` in the repository |

Then start a new session and ask, for example, "refactor this R script so a colleague can follow it". The
client should load the skill on its own. To check, ask "which skills do you have?" and look for
`human-readable-code`.

The Codex locations and both clients' discovery have not yet been confirmed in a clean installation. Treat
them as documented locations until that check is recorded.

## Uninstall

Delete the `human-readable-code` folder you copied and start a new session.

## Check the examples

```
python tests/run_examples.py --out results.csv
python tests/run_examples.py --rscript /path/to/Rscript --reduced-env
```

The runner extracts the three Python examples and the R example from `references/`. It runs each of them
against zero, missing, high-precision, malformed and ordinary input (20 cases), and exits 1 if any case fails.
Without R it marks the four R cases `skipped`.

**Running R in a stripped-down environment.** If a sandbox, CI runner or test harness passes R only some
environment variables, include `PROCESSOR_ARCHITECTURE`. Without it, R on Windows prints the correct result and
then exits with an access violation (exit code `3221225477`) after loading dplyr. `--reduced-env` imitates such
an environment and keeps that variable.

## What is in the folder

| File | Contents |
|---|---|
| `SKILL.md` | The instructions the agent loads |
| `references/examples.md` | Two worked Python examples of where a function helps the reader |
| `references/repository-writing.md` | R, Python, R Markdown and Stata practice, project layout, README, review and commit wording |
| `tests/run_examples.py`, `tests/cases.csv` | The example checks |
| `RIGHTS.md` | Authorship and reuse status |

## Changes from the source

This package is generalized from a private working copy.

- The description no longer names the author. It now also says when to use the skill.
- A navigation link to a private guide was removed.
- In `repository-writing.md`, two references to a named person's commit voice now say "the author".
- The README, RIGHTS file and tests are new.

The rules, examples and their wording are otherwise unchanged.
