# Release: lockstep and currency

A release is one suite version carried by every generated repository: one **umbrella**
repository with every plugin, and several **family** repositories that each carry a
subset. All of them are written in one run from the same built plugins, so they cannot
drift unless someone edits a generated file; the check script proves they have not.

## release.toml

```toml
suite_version = "2026.12.0"       # must equal every plugin.json version
marketplace = "example-suite"     # marketplace name used by the umbrella
owner = "Example Author"          # owner.name in every marketplace.json

[umbrella]
repo = "example-suite"            # folder name under --repos
url = "https://github.com/OWNER/example-suite"
description = "..."

[[family]]                        # repeatable
repo = "example-framework"
url = "https://github.com/OWNER/example-framework"
plugins = ["example-framework"]   # the dependency closure is added automatically
description = "..."

[[plugin]]                        # repeatable; one per plugin in the suite
name = "example-framework"
framework_version = "12.4"        # the edition label shown in READMEs and the manifest
```

### Marketplace naming choice

The umbrella marketplace takes the `marketplace` value. Each family marketplace takes its
**own repository name**. Two repositories that both published a marketplace called
`example-suite` would collide when a user adds both, so a family's marketplace name is its
repository name; the install line in a family README is `/plugin install <p>@<family-repo>`.

### Dependencies

The assembler reads `dependencies` from each `plugin.json` (a name, or a `{name, version}`
table) and copies every dependency into the family as well, so a family repository is
installable on its own. A dependency that is missing from `--packages`, or whose version
differs from `suite_version`, stops the run. Constrained dependency versions use calendar
versions such as `>=2026.12.0`.

## What assemble.py writes

For each repository folder under `--repos`:

| Path | Content |
|---|---|
| `plugins/<p>/` | Byte copy of `--packages/<p>/` for the repository's plugins. |
| `.claude-plugin/marketplace.json` | `{name, owner{name}, description, plugins[{name, source "./plugins/<p>", description}]}`. |
| `VERSION` | `suite_version` and a newline. |
| `RELEASE_MANIFEST.json` | Identical in every repository (below). |
| `README.md` | Created if absent. Only the block between `<!-- suite:begin -->` and `<!-- suite:end -->` is replaced; text outside it is kept. |

### Private record

```
assemble.py release.toml --packages packages --repos repos --private-record <file outside repos>
```

Each plugin's private record is read from `<packages>/<p>.private.json` (written by
`genericize.py`); a missing one stops the run. `--private-record` is required, must lie
outside `--repos`, and receives `{suite_version, plugins: {p: {source_root, upstream}}}`
for the currency check. It holds private paths: keep it out of every repository.

Before writing, only `plugins/`, `.claude-plugin/`, `VERSION` and `RELEASE_MANIFEST.json`
are deleted from the repository folder. Every other file there, including `.git`, stays.
The run exits non-zero if a plugin folder is missing or a `plugin.json` version differs
from `suite_version`.

## RELEASE_MANIFEST.json

```json
{
  "suite_version": "2026.12.0",
  "marketplace": "example-suite",
  "plugins": {
    "example-framework": {
      "framework_version": "12.4",
      "tree_sha256": "<hex>",
      "files": 42,
      "source_digest": "<hex>",
      "repositories": ["example-framework", "example-suite"]
    }
  },
  "repositories": {
    "example-suite": { "url": "https://github.com/OWNER/example-suite", "plugins": ["example-framework"] }
  }
}
```

- `tree_sha256` is the sha256 over the sorted lines `relpath NUL file-sha256 LF` of every
  file under `plugins/<p>/` (cache folders excluded).
- `source_digest` is the opaque fingerprint copied from the plugin's public PROVENANCE. The
  manifest carries no source path, source root or per-file source hash; those live only in
  the private record. The gate fails any `PROVENANCE.json` or `RELEASE_MANIFEST.json` that
  contains a key named `source_relpath`, `source_root`, `upstream` or `source_hashes`.
- The file contains no absolute path and no timestamp, so two runs on the same inputs are
  byte-identical.

## Lockstep check

```
check_release.py --lockstep <umbrella_dir> <family_dir> [<family_dir> ...]
```

(`source_hashes` is no longer part of the manifest, so lockstep does not look for it.)
Exit 1 and one `OFFENDER:` line per problem when any of these fails:

1. Every repository has `VERSION` and `RELEASE_MANIFEST.json`.
2. All `VERSION` values are equal, and equal `suite_version` in the manifest.
3. Every `RELEASE_MANIFEST.json` is byte-identical across repositories.
4. Every `plugins/*/.claude-plugin/plugin.json` version equals `VERSION`.
5. Every `plugins/<p>/` tree hash equals the manifest value, in every repository carrying it.
6. Every plugin the manifest assigns to a repository is present there.

The repository folder name must equal its key in the manifest `repositories` map.

## Currency check

```
check_release.py --currency <private_record.json> [--source-root <path>] [--source-map <json>]
```

Takes the private record written by `assemble.py --private-record` and re-hashes every
`upstream` entry. The root per plugin is its `--source-map` entry (a JSON object
`{plugin: root}`), else `--source-root`, else the `source_root` recorded at build time.
`STALE` means the private source changed after the release was built; `MISSING` means the
file is gone. Overlay upstream files count too. Exit 1 on either.
A stale release is rebuilt with the same steps: genericize, gate, assemble, lockstep.

## Release procedure

1. Bump `suite_version` in `release.toml` and run `genericize.py --version <suite_version>`
   for every manifest, so the plugin versions and the suite version agree.
2. Gate every package, assemble (with `--private-record`), then run lockstep and currency.
3. `claude plugin validate --strict` on every assembled repository.
4. Gate every assembled repository with the private denylist.
5. Publishing is a separate step that needs the owner's explicit instruction: push the
   assembled folders as fresh exports, never the private history. Where a constrained
   dependency version is used, the host resolves it from tags named `<plugin>--v<version>`.
