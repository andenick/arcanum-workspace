"""Arm census for multi-arm series (anu-extension v4.4 "Multi-Arm Rebuilds and the Adoption Pattern").

Generic port of a project harness tool proven on a six-family rebuild programme (2026-09). For every
arm (subseries) of the requested series it recomputes the finite span from the SHIPPED chopped file —
first/last/n_finite/internal_gaps from finite cells only — and compares it with the registry `period`
(`period_mismatch`, both directions: SERIES_REGISTRY_SCHEMA 2.4.0 invariant 12). It also fails on a
duplicate (series, arm, year) in a chopped file (conflicting duplicates are never last-wins).

Reads both chopped shapes: wide (0..N banner rows, then `Year,<ARM>,…`) and long
(`year,value,subseries_id,…`). Series may be named `SID` or `MODULE:SID` (module = the registry's parent
directory name) when the same id exists in more than one registry.

Usage
    python census_arms.py --registries <mod>/series_registry.json [...] --series S501 S502 | @ids.txt --out ARM_CENSUS.csv
    python census_arms.py --registries <mod>/series_registry.json --all --out ARM_CENSUS.csv
    [--chopped-dir-name chopped]  [--chopped-override ID=PATH ...]  [--root PROJECT_DIR]
    --root writes `source_path` relative to PROJECT_DIR (portable across clones); without it the
    path is absolute, as before.
Exit codes
    0 census written · 2 usage/IO error · 4 duplicate (series, arm, year) in a chopped file
Read-only with respect to every input.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
from pathlib import Path

COLUMNS = ['module', 'series_id', 'arm_id', 'role', 'role_class', 'formula', 'unit', 'first_finite_year',
           'last_finite_year', 'n_finite', 'internal_gaps', 'metadata_period', 'source_path',
           'claim_class', 'metadata_row', 'registered', 'period_mismatch']
EXIT_USAGE = 2
EXIT_DUPLICATE = 4


class DuplicateArmYear(Exception):
    """Raised when a chopped file carries the same (series, arm, year) twice."""


def finite(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (ValueError, TypeError):
        return False


def cwrite(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction='raise')
    writer.writeheader()
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(buf.getvalue(), encoding='utf-8', newline='')
    os.replace(tmp, path)


def series_map(registry: dict) -> dict:
    s = registry.get('series', registry)
    if isinstance(s, list):  # dialect-B array registries
        return {(e.get('series_id') or e.get('id')): e for e in s if isinstance(e, dict)}
    return s


def _header_index(rows: list[list[str]], test) -> int | None:
    for i, row in enumerate(rows):
        if test([c.strip().lstrip('﻿') for c in row]):
            return i
    return None


def read_arms(path: Path, label: str) -> tuple[dict[str, list[tuple[int, float]]], dict[str, str]]:
    """{arm_id: [(year, value)] for finite cells}, {arm_id: banner cell}."""
    with path.open(encoding='utf-8-sig', newline='') as handle:
        rows = list(csv.reader(handle))
    if not rows:
        raise ValueError(f'Empty chopped file: {path}')
    wide_at = _header_index(rows, lambda r: bool(r) and r[0] in ('Year', 'year') and 'subseries_id' not in r)
    long_at = _header_index(rows, lambda r: 'subseries_id' in r and 'year' in r)
    result: dict[str, list[tuple[int, float]]] = {}
    seen: set[tuple[str, int]] = set()

    def add(arm: str, year: int, value: float) -> None:
        if (arm, year) in seen:
            raise DuplicateArmYear(f'Duplicate (series, arm, year): {label}:{arm}:{year} in {path}')
        seen.add((arm, year))
        result.setdefault(arm, []).append((year, value))

    if wide_at is not None and (long_at is None or wide_at < long_at):
        headers = rows[wide_at]
        banner = rows[wide_at - 1] if wide_at > 0 else []
        for a in headers[1:]:
            result.setdefault(a, [])
        for row in rows[wide_at + 1:]:
            if not row or not finite(row[0]):
                continue
            year = int(float(row[0]))
            for idx, arm in enumerate(headers[1:], 1):
                if idx < len(row) and finite(row[idx]):
                    add(arm, year, float(row[idx]))
        return result, (dict(zip(headers, banner)) if banner else {})
    if long_at is None:
        raise ValueError(f'Unrecognized chopped format (no `Year` and no `subseries_id`): {path}')
    header = [c.strip() for c in rows[long_at]]
    for row in rows[long_at + 1:]:
        rec = dict(zip(header, row))
        arm = rec.get('subseries_id', '')
        if not arm:
            continue
        result.setdefault(arm, [])
        if finite(rec.get('year')) and finite(rec.get('value')):
            add(arm, int(float(rec['year'])), float(rec['value']))
    return result, {}


def display_path(path: Path, root: Path | None) -> str:
    """`source_path` as written: relative to *root* when given and the file lies under it
    (portable, clone-stable census — change request change request 4.6), else absolute POSIX."""
    if root is not None:
        try:
            return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            pass
    return Path(path).as_posix()


def census(registries: dict[str, Path], targets: list[tuple[str, str]],
           overrides: dict[tuple[str, str], Path], chopped_dir: str,
           root: Path | None = None) -> list[dict]:
    loaded = {m: series_map(json.loads(p.read_text(encoding='utf-8-sig'))) for m, p in registries.items()}
    records: list[dict] = []
    for module, sid in targets:
        entry = loaded[module][sid]
        chopped = overrides.get((module, sid)) or (registries[module].parent / chopped_dir / f'{sid}.csv')
        if not chopped.is_file():
            raise FileNotFoundError(f'No chopped file for {module}:{sid} at {chopped}')
        data, metadata = read_arms(chopped, f'{module}:{sid}')
        known = entry.get('subseries', {}) or {}
        for arm in sorted(set(known) | set(data)):
            values = data.get(arm, [])
            years = [y for y, _ in values]
            decl = known.get(arm, {}) or {}
            gaps = sorted(set(range(min(years), max(years) + 1)) - set(years)) if years else []
            period = decl.get('period', []) or []
            observed = [min(years), max(years)] if years else []
            try:
                declared = [int(period[0]), int(period[1])] if len(period) == 2 else list(period)
            except (TypeError, ValueError):
                declared = list(period)
            records.append({
                'module': module, 'series_id': sid, 'arm_id': arm,
                'role': decl.get('role', decl.get('label', decl.get('name', 'unregistered'))),
                'role_class': decl.get('role_class', ''),
                'formula': json.dumps(entry.get('construction', entry.get('formula', '')), ensure_ascii=False),
                'unit': decl.get('units', entry.get('units', '')),
                'first_finite_year': observed[0] if years else '', 'last_finite_year': observed[1] if years else '',
                'n_finite': len(values), 'internal_gaps': json.dumps(gaps), 'metadata_period': json.dumps(period),
                'source_path': display_path(chopped, root), 'claim_class': entry.get('status', ''),
                'metadata_row': metadata.get(arm, ''), 'registered': arm in known,
                'period_mismatch': declared != observed,
            })
    return records


def parse_series(values: list[str]) -> list[str]:
    out: list[str] = []
    for token in values:
        if token.startswith('@'):
            for line in Path(token[1:]).read_text(encoding='utf-8-sig').splitlines():
                line = line.split('#', 1)[0].strip()
                if line:
                    out.append(line)
        else:
            out.append(token.strip())
    return out


def resolve_targets(tokens: list[str], registries: dict[str, Path]) -> list[tuple[str, str]]:
    loaded = {m: series_map(json.loads(p.read_text(encoding='utf-8-sig'))) for m, p in registries.items()}
    targets: list[tuple[str, str]] = []
    for token in tokens:
        if ':' in token:
            module, sid = token.split(':', 1)
            if module not in loaded:
                raise KeyError(f'No registry supplied for module {module!r} (token {token!r})')
            targets.append((module, sid))
            continue
        owners = [m for m, series in loaded.items() if token in series]
        if not owners:
            raise KeyError(f'Series {token!r} is in none of the supplied registries')
        if len(owners) > 1:
            raise KeyError(f'Series {token!r} exists in {owners}; qualify it as MODULE:{token}')
        targets.append((owners[0], token))
    return targets


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='census_arms.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--registries', nargs='+', required=True)
    ap.add_argument('--series', nargs='+', default=[])
    ap.add_argument('--all', action='store_true', help='census every series in every registry')
    ap.add_argument('--out', required=True)
    ap.add_argument('--chopped-dir-name', default='chopped')
    ap.add_argument('--chopped-override', nargs='*', default=[], metavar='ID=PATH')
    ap.add_argument('--root', default=None, metavar='DIR',
                    help='write source_path relative to DIR (e.g. the project root) so the census '
                         'is portable across clones; files outside DIR stay absolute')
    a = ap.parse_args(argv)
    registries: dict[str, Path] = {}
    for raw in a.registries:
        p = Path(raw).resolve()
        registries[p.parent.name] = p
    try:
        if a.all:
            targets = [(m, sid) for m, p in registries.items()
                       for sid in series_map(json.loads(p.read_text(encoding='utf-8-sig')))]
        else:
            if not a.series:
                ap.error('--series or --all is required')
            targets = resolve_targets(parse_series(a.series), registries)
        overrides = {}
        for item in a.chopped_override or []:
            ident, raw = item.split('=', 1)
            overrides[resolve_targets([ident.strip()], registries)[0]] = Path(raw)
        rows = census(registries, targets, overrides, a.chopped_dir_name,
                      Path(a.root) if a.root else None)
    except DuplicateArmYear as exc:
        print(f'FAIL duplicate-arm-guard: {exc}', file=sys.stderr)
        return EXIT_DUPLICATE
    except (KeyError, ValueError, FileNotFoundError, OSError) as exc:
        print(f'FAIL census_arms: {exc}', file=sys.stderr)
        return EXIT_USAGE
    cwrite(Path(a.out), rows, COLUMNS)
    print(json.dumps({'rows': len(rows), 'series': len(targets), 'out': str(a.out),
                      'period_mismatch_rows': sum(1 for r in rows if r['period_mismatch'])}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
