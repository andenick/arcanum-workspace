"""Scaffold a family root (C1 of the family cycle).

Creates `<family root>/{evidence,research,spec,sources,code,data,verification,staging}`, copies
FAMILY.json into `spec/`, initializes `spec/CYCLE_STATE.json` through cycle_state.py --init, and
writes a README.md naming the plan, the item row, the cohort and the standing constraints.

The family root is `<root>/<campaign_root>` from FAMILY.json; `--parent <dir>` instead places it at
`<dir>/<family_id>`.

Idempotent: re-running never destroys an existing CYCLE_STATE.json and reports what already
existed. A FAMILY.json whose content differs from the copy in spec/ is refused unless
--update-family is given (the spec copy is the family's own source of truth once the cycle runs).

Usage
    scaffold_family.py --root <project> --family-json <path to FAMILY.json> [--parent <dir>]
Exit codes
    0 ok · 2 usage/IO error · 3 spec/FAMILY.json differs (pass --update-family)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cycle_state  # noqa: E402
from fc_common import jwrite_bytes, project_root, rel, resolve, textwrite  # noqa: E402

HERE = Path(__file__).resolve().parent
SUBDIRS = ['evidence', 'research', 'spec', 'sources', 'code', 'data', 'verification', 'staging']
EXIT_USAGE = 2
EXIT_CONFLICT = 3


def readme(family: dict, family_root: Path, root: Path) -> str:
    fid = family.get('family_id', '<family_id>')
    cohort = family.get('series_cohort', {}) or {}
    tool = HERE.as_posix()
    lines = [
        f'# {fid} — {family.get("display_name", fid)}',
        '',
        f'**Plan**: `{family.get("plan", "") or "(not declared)"}`  ',
        f'**Item row**: `{family.get("item_row", "")}`  ',
        f'**Family root**: `{rel(family_root, root)}`  ',
        f'**Cycle state**: `{rel(family_root / "spec/CYCLE_STATE.json", root)}` — 21 stages C1..C21 '
        f'(ANU_FAMILY_CYCLE_STANDARD.md); the item row flips `done` only when every stage is terminal.  ',
        f'**Scaffolded (UTC)**: {datetime.now(timezone.utc).isoformat()}',
        '',
        '## Directories',
        '',
        '| Directory | Holds |',
        '|---|---|',
        '| `evidence/` | BASELINE.json, FILE_MANIFEST.csv, ARM_CENSUS.csv, DEPENDENCY_EDGES.csv, CLOSEOUT.md |',
        '| `research/` | source-of-record recipe, anchors, author extent, probes, build/extension reports, memos |',
        '| `spec/` | FAMILY.json, CYCLE_STATE.json, BUILD_SPEC.md, BUILD_CONFIG.json, VALIDATION_CONTRACT.json, ACCEPTED_ARMS.json |',
        '| `sources/` | SOURCE_MANIFEST.json, pinned caches under `probes/` |',
        '| `code/` | family loaders and builders (engine scripts stay in anu-build/family_cycle/) |',
        '| `data/` | components, candidates, series, comparisons, figure facts |',
        '| `verification/` | V1/, V2/, loaders/, integration/, staging/, report/, final/ |',
        '| `staging/` | registry changeset, adoption map, internal study |',
        '',
        '## Cohort',
        '',
        '| Series | Arms |',
        '|---|---|',
    ]
    for sid in sorted(cohort):
        arms = cohort[sid]
        lines.append(f'| `{sid}` | {", ".join(f"`{a}`" for a in arms) if arms else "(all)"} |')
    lines += [
        '',
        '## Standing constraints',
        '',
        f'- Modules targeted: {", ".join(family.get("module_targets", []) or []) or "(none declared)"}; '
        'each module runs in its own interpreter process.',
        '- Protected preserved consumers (byte-preserved): '
        + (', '.join(f'`{p.get("id", p) if isinstance(p, dict) else p}`'
                     for p in (family.get('protected_consumers', []) or [])) or '(none declared)')
        + '. The C1 list is a hypothesis: re-derive it from DEPENDENCY_EDGES before C6.',
        '- Value changes ship only by the adoption pattern (new primary + prior arm preserved as '
        '`-RECON-*`); overwrite is forbidden.',
        '- Every producer runs under the arm-inventory guard (`wire_component_arms.py`). '
        'Exit code 0 is never a gate.',
        '',
        '## Engine entry points',
        '',
        '```',
        f'python {tool}/cycle_state.py --root <project> --family spec/FAMILY.json --show',
        f'python {tool}/trace_dependencies.py --root <project> --registries … --series … --code-roots … --out evidence/DEPENDENCY_EDGES.csv',
        f'python {tool}/wire_component_arms.py --root <project> --registry … --series … --check …',
        f'python {tool}/freeze_build_spec.py --root <project> --family spec/FAMILY.json --freeze',
        '```',
        '',
    ]
    return '\n'.join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='scaffold_family.py', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=None, help='project root (default: cwd)')
    parser.add_argument('--family-json', required=True, help='path to the authored FAMILY.json')
    parser.add_argument('--parent', default=None,
                        help='place the family root at <parent>/<family_id> instead of <root>/<campaign_root>')
    parser.add_argument('--update-family', action='store_true',
                        help='overwrite spec/FAMILY.json when it differs from the source')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = project_root(args.root)
    src = resolve(root, args.family_json)
    if not src.is_file():
        print(f'FAIL scaffold_family: no FAMILY.json at {rel(src, root)}', file=sys.stderr)
        return EXIT_USAGE
    try:
        family = json.loads(src.read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as exc:
        print(f'FAIL scaffold_family: {rel(src, root)} is not JSON: {exc}', file=sys.stderr)
        return EXIT_USAGE
    fid = family.get('family_id')
    if not fid:
        print(f'FAIL scaffold_family: {rel(src, root)} has no family_id', file=sys.stderr)
        return EXIT_USAGE
    if args.parent:
        family_root = resolve(root, args.parent) / fid
    elif family.get('campaign_root'):
        family_root = resolve(root, family['campaign_root'])
    else:
        print('FAIL scaffold_family: FAMILY.json has no campaign_root and no --parent was given',
              file=sys.stderr)
        return EXIT_USAGE

    created, existing = [], []
    for name in SUBDIRS:
        target = family_root / name
        (existing if target.is_dir() else created).append(rel(target, root))
        target.mkdir(parents=True, exist_ok=True)

    spec_copy = family_root / 'spec/FAMILY.json'
    payload = (json.dumps(family, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if spec_copy.is_file() and spec_copy.read_bytes() != payload and not args.update_family:
        print(f'FAIL scaffold_family: {rel(spec_copy, root)} differs from {rel(src, root)}; '
              f'pass --update-family to replace it', file=sys.stderr)
        return EXIT_CONFLICT
    family_written = not spec_copy.is_file() or spec_copy.read_bytes() != payload
    if family_written:
        jwrite_bytes(spec_copy, payload)

    rc = cycle_state.main(['--root', str(root), '--family', str(spec_copy), '--init'])
    if rc != 0:
        return rc

    readme_path = family_root / 'README.md'
    textwrite(readme_path, readme(family, family_root, root))
    print(json.dumps({'family_id': fid, 'family_root': rel(family_root, root),
                      'dirs_created': created, 'dirs_existing': existing,
                      'family_json': rel(spec_copy, root), 'family_json_written': family_written,
                      'readme': rel(readme_path, root),
                      'cycle_state': rel(family_root / 'spec/CYCLE_STATE.json', root)},
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
