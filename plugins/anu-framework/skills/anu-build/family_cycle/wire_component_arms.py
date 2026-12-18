"""Arm-inventory guard (C8-C14 of the family cycle): wrap every producer.

The expected arm set and the expected finite-year span per arm are asserted against the chopped
file the producer wrote. A reduced, extra, empty or re-spanned arm set fails the stage, and so does
a duplicate (series, arm, year). **Exit code 0 of the producer is never a gate; this is.**

Defects this guard exists to catch:
  * a base builder that overwrites (drops) variant arms appended by a later step;
  * a builder that swallows an exception and writes a REDUCED arm set;
  * a chopped generator that keeps the last duplicate or lets planned end-years exceed the data;
  * a validator that passes with a whole arm missing.
Run it before AND after each writer: a builder must fail before replacing, never after.

Usage
    wire_component_arms.py --root <project> --registry <mod>/series_registry.json --series S502 \
        --expected-arms S502-A S502-COMBINED S502-EXT \
        --expected-years S502-A=1948-1989 S502-COMBINED=1948-2024 \
        --check <mod>/chopped/S502.csv [--report verdict.json]
    # with no --expected-arms, the registry's own subseries keys and periods are the expectation
Exit codes
    0 inventory matches · 2 usage/IO error · 4 duplicate (series, arm, year) · 6 inventory violation
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fc_common import census_module, jwrite_bytes, project_root, rel, resolve  # noqa: E402

CENSUS = census_module()
EXIT_USAGE = 2
EXIT_DUPLICATE = 4
EXIT_VIOLATION = 6


def parse_years(values: list[str]) -> dict[str, tuple[int, int]]:
    spans: dict[str, tuple[int, int]] = {}
    for item in values or []:
        if '=' not in item:
            raise ValueError(f'--expected-years expects <arm>=<first>-<last>, got {item!r}')
        arm, span = item.split('=', 1)
        parts = span.strip().split('-')
        if len(parts) != 2 or not all(p.strip().isdigit() for p in parts):
            raise ValueError(f'--expected-years span must be <first>-<last>, got {span!r}')
        spans[arm.strip()] = (int(parts[0]), int(parts[1]))
    return spans


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='wire_component_arms.py', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=None, help='project root (default: cwd)')
    parser.add_argument('--registry', required=True, help='module series_registry.json')
    parser.add_argument('--series', required=True, help='series id owning the chopped file')
    parser.add_argument('--expected-arms', nargs='*', default=None,
                        help='the arm set the producer must have written (default: registry subseries)')
    parser.add_argument('--expected-years', nargs='*', default=None, metavar='ARM=FIRST-LAST',
                        help='expected finite span per arm (default: registry period)')
    parser.add_argument('--check', required=True, help='the chopped csv the producer wrote')
    parser.add_argument('--allow-unregistered', action='store_true',
                        help='do not fail on arms present in chopped but absent from --expected-arms')
    parser.add_argument('--report', default=None, help='optional JSON path for the verdict')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = project_root(args.root)
    registry_path = resolve(root, args.registry)
    chopped = resolve(root, args.check)
    try:
        registry = json.loads(registry_path.read_text(encoding='utf-8-sig'))
        entry = CENSUS.series_map(registry)[args.series]
        known = entry.get('subseries', {}) or {}
        expected_arms = set(args.expected_arms) if args.expected_arms else set(known)
        expected_years = parse_years(args.expected_years)
        if not args.expected_years:
            for arm, decl in known.items():
                period = decl.get('period') or []
                if len(period) == 2:
                    expected_years[arm] = (int(period[0]), int(period[1]))
        data, _ = CENSUS.read_arms(chopped, f'{args.series}')
    except CENSUS.DuplicateArmYear as exc:
        print(f'FAIL arm-inventory duplicate: {exc}', file=sys.stderr)
        return EXIT_DUPLICATE
    except (KeyError, ValueError, OSError) as exc:
        print(f'FAIL wire_component_arms: {exc}', file=sys.stderr)
        return EXIT_USAGE

    observed = {arm: sorted(y for y, _ in vals) for arm, vals in data.items()}
    present = {arm for arm, years in observed.items() if years}
    missing = sorted(expected_arms - set(observed))
    empty = sorted((expected_arms & set(observed)) - present)
    unexpected = sorted(set(observed) - expected_arms)
    span_violations = []
    for arm, (first, last) in sorted(expected_years.items()):
        if arm not in expected_arms:
            continue
        years = observed.get(arm) or []
        got = [years[0], years[-1]] if years else []
        if got != [first, last]:
            span_violations.append({'arm': arm, 'expected': [first, last],
                                    'observed': got or 'NO_FINITE_CELLS',
                                    'n_finite': len(years)})

    failures: list[str] = []
    for arm in missing:
        failures.append(f'MISSING_ARM {arm} (expected, absent from {rel(chopped, root)})')
    for arm in empty:
        failures.append(f'EMPTY_ARM {arm} (column present, zero finite cells)')
    if unexpected and not args.allow_unregistered:
        for arm in unexpected:
            failures.append(f'UNEXPECTED_ARM {arm} (in {rel(chopped, root)}, not in the expected set)')
    for violation in span_violations:
        failures.append(f'SPAN_MISMATCH {violation["arm"]} expected '
                        f'{violation["expected"][0]}-{violation["expected"][1]} observed '
                        f'{violation["observed"]}')

    verdict = {'series_id': args.series, 'chopped': rel(chopped, root),
               'registry': rel(registry_path, root),
               'expected_arms': sorted(expected_arms), 'observed_arms': sorted(observed),
               'missing_arms': missing, 'empty_arms': empty, 'unexpected_arms': unexpected,
               'span_violations': span_violations,
               'verdict': 'FAIL' if failures else 'PASS', 'failures': failures}
    if args.report:
        text = json.dumps(verdict, ensure_ascii=False, indent=2) + '\n'
        json.loads(text)
        jwrite_bytes(resolve(root, args.report), text.encode('utf-8'))
    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    if failures:
        print(f'FAIL arm-inventory {args.series}: {len(failures)} violation(s)', file=sys.stderr)
        return EXIT_VIOLATION
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
