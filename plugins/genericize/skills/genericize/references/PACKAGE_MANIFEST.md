# Package manifest (TOML)

One manifest builds one plugin. It lives in a private folder next to the source it
describes and is passed to `genericize.py` by path. Never put a manifest that names
private paths inside a shipped package.

## Schema

```toml
[plugin]
name = "example-tools"            # kebab-case, required
description = "..."               # goes to plugin.json and the generated README
version = "2026.12.0"             # calendar version; --version overrides it
license = "MIT"
homepage = "https://github.com/OWNER/REPO"
repository = "https://github.com/OWNER/REPO"
author = "..."                    # written as author.name
framework_version = "1.0"         # edition label: SKILL.md metadata.framework_version and PROVENANCE
keywords = ["a", "b"]             # optional
dependencies = ["other-plugin"]   # optional; names or {name, version} tables, copied to plugin.json
claude_only_keys = false          # false: SKILL.md keeps only the Agent Skills keys

[source]
root = "/absolute/private/root"   # optional; --source-root wins. Never written into output.

[[include]]                       # repeatable
src = "skills-src/**"             # glob relative to the source root (or absolute under it)
dest = "skills/"                  # destination prefix inside the plugin folder

[exclude]
globs = ["**/__pycache__/**", "**/*.bak*", "**/.pytest_cache/**"]

[[rewrite]]                       # ordered; applied to text files only
pattern = "..."                   # Python regular expression
replace = "..."                   # may use \1 style groups

[overlay]                         # optional: hand-genericized replacements kept in a private folder
root = "/absolute/private/overlay-folder"

[[overlay.map]]                   # repeatable
src = "example/**"                # glob under the overlay root
dest = "skills/example/"          # same rules as [[include]]
upstream = ["skills-src/example/**"]   # globs under the SOURCE root: the canonical files this overlay stands in for

[readme]
text = """..."""                  # optional README body
```

### Overlay rules

- An overlay file wins over an included file at the same destination (the included file is
  dropped, not merged). Overlay files go through the same text handling as included files.
- `upstream` is required for every `[[overlay.map]]` and every glob must match at least one
  file, otherwise the build stops with exit 2. The matched files are recorded, with their
  hashes, in the private record's `upstream` map, so a currency check notices when the
  canonical source changes underneath a hand-made overlay.
- Overlay files are recorded in the private record as `overlay:<path under the overlay root>`.

### Include rules

- `src` is a glob with `**`. The part before the first wildcard segment is the *static
  prefix*. A file's path below that prefix is its `relpath`.
- `dest` ending in `/` receives `dest + relpath`. A `dest` containing `{relpath}` has the
  token replaced. A `dest` naming one file requires `src` to match exactly one file.
- A pattern that matches no file is an error, not a silent no-op. Two sources mapping to
  one destination is an error. Destinations may not be absolute or contain `..`.
- `**/__pycache__/**`, `**/*.pyc` and `**/.pytest_cache/**` are always excluded.

### Text handling

Text extensions: `.md .py .toml .json .yaml .yml .txt .csv .sql .R .ps1 .sh .j2 .html`.
For these, in order: normalize to LF, strip private blocks and `# private-line` lines,
apply the rewrites in manifest order, then normalize SKILL.md frontmatter. Any other file,
and any file that is not valid UTF-8, is copied byte for byte.

`rules_applied` in PROVENANCE lists the zero-based indices of the rewrites that changed
that file.

### Generated files

| File | Content |
|---|---|
| `.claude-plugin/plugin.json` | `name, version, description, author{name}, license, homepage, repository`, plus `keywords` and `dependencies` when given. Sorted keys. |
| `PROVENANCE.json` (public, inside the package) | `plugin, version, framework_version, claude_only_keys`, `files` (sorted by `relpath`, each `{relpath, output_sha256, source_sha256, rules_applied}`: hashes only, no source path) and `source_digest`, an opaque sha256 over the sorted lines `relpath NUL sha256 LF` of the private `upstream` map. |
| `<out>.private.json` (private, beside the package) | `plugin, version, source_root` (as given), `files` (each `{relpath, source_relpath or "overlay:<rel>", source_sha256, output_sha256, rules_applied}`) and `upstream` (`{source relpath: sha256}`: every directly included source file plus every overlay upstream file). Written to `--private-out`, default `<out>.private.json` as a sibling of the output folder. A path inside `--out` is refused (exit 2). Never ship or commit it. |
| `README.md` | Written from `[readme].text` if present, else generated (more than 40 words with an install line). `[readme].marketplaces = [["<marketplace>", "<owner>/<repo>"], ...]` names the real marketplaces; without it the line reads `/plugin install <name>@<marketplace>`. Skipped when an included file is already `README.md`. |

The output folder must be empty, absent, or hold a `PROVENANCE.json` from an earlier run
(then it is cleared and rebuilt).

## Worked example

Source tree under the root passed with `--source-root`:

```
skills-src/example-skill/SKILL.md
skills-src/example-skill/references/guide.md
skills-src/example-skill/scripts/run.py
```

`example-tools.toml`:

```toml
[plugin]
name = "example-tools"
description = "Small example helpers packaged as one plugin."
version = "2026.12.0"
license = "MIT"
homepage = "https://github.com/OWNER/example-tools"
repository = "https://github.com/OWNER/example-tools"
author = "Example Author"
framework_version = "1.0"
dependencies = [{ name = "widget-core", version = ">=2026.12.0" }]

[[include]]
src = "skills-src/**"
dest = "skills/"

[exclude]
globs = ["**/__pycache__/**", "**/*.bak*", "**/.pytest_cache/**"]

[[rewrite]]
pattern = "WORKROOT/"          # a private path token in the source
replace = "./"

[[rewrite]]
pattern = "\\binternal-codename\\b"
replace = "example"
```

Commands:

```
python -X utf8 scripts/genericize.py example-tools.toml --out packages/example-tools --source-root /path/to/root --list
python -X utf8 scripts/genericize.py example-tools.toml --out packages/example-tools --source-root /path/to/root
```

Result: `packages/example-tools/skills/example-skill/SKILL.md` (frontmatter normalized,
`metadata.framework_version: "1.0"`), the two other files beside it, `README.md`,
`.claude-plugin/plugin.json` and the public `PROVENANCE.json`. Beside the package folder,
not inside it: `packages/example-tools.private.json`, which `assemble.py` reads later.

## Agent Skills limits applied by the gate

Source: https://agentskills.io/specification (retrieved 2026-12-18).

| Field | Rule |
|---|---|
| `name` | Required. 1 to 64 characters, lowercase letters, digits and hyphens, no leading, trailing or double hyphen, equal to the parent folder name. The gate also rejects names containing the reserved words used by the API upload check. |
| `description` | Required. 1 to 1024 characters; say what the skill does and when to use it. |
| `license` | Optional. |
| `compatibility` | Optional. At most 500 characters. |
| `metadata` | Optional. A map of string keys to string values. |
| `allowed-tools` | Optional, experimental. |
| Body | Recommended under 500 lines (the gate warns above that); move detail to `references/` one level deep. Recommended folders: `scripts/`, `references/`, `assets/`. |

Hosts outside Claude Code accept only the standard fields, so Claude Code only keys such as
`argument-hint` are dropped unless `claude_only_keys = true`.
