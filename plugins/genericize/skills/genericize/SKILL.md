---
name: genericize
description: Turn installed skills, commands, agents, rules and engine scripts into clean, shareable plugin packages, assemble a lockstep umbrella repository plus family repositories from them, and check privacy, lockstep and currency before anything is published. Use when you need to publish private tooling as Claude Code plugins or Agent Skills, scrub private names and paths with a denylist, keep several generated repositories on one version, or prove that a published copy still matches its source.
license: MIT
metadata:
  framework_version: "1.0"
---

# genericize

Builds shareable plugin packages from private source trees, puts them into an umbrella
repository and family repositories that always carry the same version, and checks the
result. Everything is standard-library Python; the checks never print the private text
they find.

## Principles

- **Public repositories are generated outputs.** Never edit one by hand. Change the
  private source, regenerate, re-check. A hand edit is overwritten by the next release and
  is caught by the lockstep check.
- **Private inputs stay outside this skill.** The denylist, allowlist, manifests and
  release file hold private names and paths, so they live in a private folder and are
  passed to the scripts by path. This skill contains none of them.
- **Augment nothing silently.** Every file in a package is listed in `PROVENANCE.json`
  with the source it came from and both hashes; a failed check is reported, never skipped.

## The four scripts

All take forward-slash paths. Run them as `python -X utf8 <script>` with
`PYTHONIOENCODING=utf-8` set.

```
scripts/genericize.py <manifest.toml> --out <dir> [--list] [--source-root <path>] [--version V] [--private-out <file>]
scripts/gate.py <dir> --denylist <file> [--allowlist <file>] [--max-mb 30] [--no-gitleaks] [--json-out <file>]
scripts/assemble.py <release.toml> --packages <dir-with-built-plugins> --repos <dir> --private-record <file>
scripts/check_release.py --lockstep <repo_dir> [<repo_dir> ...]
scripts/check_release.py --currency <private_record.json> [--source-root <path>] [--source-map <json>]
```

Public artifacts carry hashes only. Source paths live in a **private record** that stays
outside every package and repository: `genericize.py` writes `<out>.private.json` beside
the output folder, `assemble.py` reads it and writes the release-wide `--private-record`,
and `check_release.py --currency` reads that. Never ship or commit those files.

| Script | What it does |
|---|---|
| `genericize.py` | Copies the files a manifest allow-lists (optionally replaced by hand-made overlay files), applies ordered regex rewrites, strips private blocks, normalizes every SKILL.md frontmatter, writes `.claude-plugin/plugin.json`, a hashes-only `PROVENANCE.json` and the private record. Deterministic: same input gives byte-identical output. `--list` shows the resolved files and writes nothing. |
| `gate.py` | Privacy and package gate: denylist and allowlist regexes, built-in patterns (drive paths, emails, private config folder names), gitleaks, SKILL.md rules, relative links, size, no denylist line verbatim, and no source-path keys in `PROVENANCE.json` or `RELEASE_MANIFEST.json`. Writes a deterministic `gate.json` outside the checked folder. Exit 1 on any FAIL. |
| `assemble.py` | Writes the umbrella repository and every family repository from the same built plugins, with one version, one `RELEASE_MANIFEST.json` (hashes only), a marketplace file and a generated README block per repository. Dependency closure is added to each family automatically. |
| `check_release.py` | `--lockstep` proves every repository carries one version and byte-identical plugin trees and manifests. `--currency` re-hashes the private source files named in the private record and reports STALE or MISSING ones. |

Manifest schema and a worked example: [references/PACKAGE_MANIFEST.md](references/PACKAGE_MANIFEST.md).
Lockstep, currency, `release.toml` and `RELEASE_MANIFEST.json`: [references/RELEASE.md](references/RELEASE.md).

## Workflow

1. **Manifest.** Write one TOML manifest per plugin in a private folder. Choose include
   globs, exclusions, rewrites (private names to neutral words, workspace paths to
   relative ones) and the edition label (`framework_version`).
2. **Genericize.** `genericize.py manifest.toml --out packages/<plugin> --source-root <root>`.
   Use `--list` first to see exactly which files will ship.
3. **Gate.** `gate.py packages/<plugin> --denylist <private denylist> --allowlist <private allowlist>`.
   Fix findings in the manifest (a rewrite, an exclusion, a `private:begin` block in the
   source) and rebuild; never patch the output.
4. **Assemble.** `assemble.py release.toml --packages packages --repos repos --private-record <file outside repos>`.
5. **Check release.** `check_release.py --lockstep repos/<each repo>` and
   `check_release.py --currency <that private record>`.
6. **Validate.** `claude plugin validate --strict repos/<repo>` for the umbrella and each
   family. Default mode accepts names that `--strict` rejects, so always use `--strict`.
7. **Gate the repositories** with `gate.py` once more, then stop. Pushing, publishing and
   sharing are separate steps that need the owner's explicit instruction.

## Source markup

In any text source file:

- A block opened by a line that is exactly `<!-- private:begin -->` and closed by a line that is exactly `<!-- private:end -->` (markers included) is
  removed. Unbalanced markers stop the build.
- Any line that ends with `# private-line` or `<!-- private-line -->` is removed. Markers mentioned inside a sentence are left alone.

Binary files are copied byte for byte. Text files get LF line endings.

## Frontmatter rules applied to every SKILL.md

Only `name`, `description`, `license`, `compatibility`, `metadata` and `allowed-tools`
survive, unless the manifest sets `claude_only_keys = true` (then other keys are kept and
`PROVENANCE.json` records it so the gate accepts them). A missing `name` is taken from the
folder. `metadata.framework_version` is set from the manifest. The name must equal the
folder name, match `^[a-z0-9]+(-[a-z0-9]+)*$`, be at most 64 characters and not contain
the reserved words the Agent Skills host rejects.

## Tests

```
python -X utf8 -m pytest tests -q
```

The tests use only synthetic fixtures. They skip the gitleaks cases when gitleaks is
absent and the `claude plugin validate` case when the `claude` command is absent, with a
stated reason in each case.

## Limits

- Denylist patterns are matched line by line; a pattern cannot span lines.
- The gate finds what the denylist and built-in patterns describe. A new private name
  needs a new denylist line before it can be caught.
- Generated READMEs and repository descriptions are only as good as the manifest text.
