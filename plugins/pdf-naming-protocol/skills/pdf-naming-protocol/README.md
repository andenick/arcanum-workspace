# PDF Naming Protocol

An agent skill that renames a folder of PDFs with unreadable names (`652.pdf`, hash-only names, `nd__anon__stem__hash.pdf`) to
`[YYYY] Author - Title.<ext>`. The agent reads each file's title page, proposes a name with a confidence level, writes a dry-run
plan, renames only after approval, keeps an audit CSV that can reverse every rename, and checks afterwards that no file was lost.

The skill is one Markdown file. It needs no software beyond the agent's own file tools and a shell that can compute MD5 hashes and
move files. It bundles no rename program: the agent carries out the apply and verify steps by hand from the written procedure.

## Install

The folder name must stay `pdf-naming-protocol`, because that is the skill's name.

| Client | Personal install | Project install |
|---|---|---|
| Claude Code | copy the folder to `~/.claude/skills/pdf-naming-protocol/` | copy it to `.claude/skills/pdf-naming-protocol/` in the repository |
| Codex CLI | copy the folder to `~/.codex/skills/pdf-naming-protocol/` | copy it to `.agents/skills/pdf-naming-protocol/` in the repository |

Then start a new session and ask, for example, "normalize the filenames in this PDF folder, dry run first". To check, ask
"which skills do you have?" and look for `pdf-naming-protocol`.

The Codex locations and both clients' discovery have not yet been confirmed in a clean installation. Treat them as documented
locations until that check is recorded. The procedure itself has not been run end to end in a clean installation.

## Uninstall

Delete the `pdf-naming-protocol` folder you copied and start a new session. Renames already applied stay in place; the audit CSV
the agent wrote in your library folder is what reverses them.

## What is in the folder

| File | Contents |
|---|---|
| `SKILL.md` | The instructions the agent loads: filename grammar, scope rules, how to choose between readings, confidence handling, apply/reverse/verify procedure, audit CSV shape |
| `DEPENDENCIES.md` | Every tool, model, file and path the original skill mentioned, and whether it is bundled, user-supplied or removed |
| `RIGHTS.md` | Authorship and reuse status |

## Changes from the source

This package is generalized from a private working copy.

- The private multi-model GPU pipeline (text probe, title-page reader, three composer models, consensus script) was removed. The
  agent reads the first pages itself. The consensus voting rule and the confidence formula were kept as a rule for combining several
  readings.
- Private paths, the private rename ledger, the file registry and its content-type symlinks were removed. They are replaced by an
  audit CSV written next to the files.
- The two scripts that applied renames and checked the result were already retired in the source and are not bundled. Their
  discipline (dry run, atomic move, hash-anchored log, independent tie-out) is written as steps the agent follows.
- Benchmark figures from the private engine were removed, because they do not describe this agent-only procedure.
- A navigation link to a private guide, the plan and progress document references and the work-queue reference were removed.
- The description was rewritten in general terms and the `requires` and `search-hints` lines were dropped.
- The README, RIGHTS and DEPENDENCIES files are new.

The filename grammar, scope table, author and title rules and acceptance criteria are otherwise unchanged.
