"""Run every planted fault named for one stage against a callable guard, in memory (C7-C13).

    run_fault_catalogue.py --contract <VALIDATION_CONTRACT.json> --stage <stage> \
                           --runner <module:function> [--out FAULT_TESTS.json]
    run_fault_catalogue.py --self-test --out <FAULT_TESTS.json>

The contract's `planted_faults[<stage>]` list is the catalogue. For each name the runner callable is
invoked as `runner(fault_name)` and MUST raise: a fault that does not fire is the defect the
catalogue exists to find. Writes {stage, faults:[{name, expected:'fail', actual}], all_fired}.

A producer's own fault run may exit 0 by design; its firing is read from the verdict it reports
(`all_fired` here), never from an exit code.

--runner accepts either `path/to/module.py:function` or `package.module:function`.
Nothing is written outside --out; the guard runs in this process, never as a subprocess.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path


class CatalogueError(ValueError):
    """The contract, the stage or the runner reference is unusable."""


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def resolve_runner(reference: str):
    """Import `module.py:function` or `dotted.module:function` and return the callable."""
    if ':' not in reference:
        raise CatalogueError('--runner must be module:function')
    module_ref, _, attribute = reference.rpartition(':')
    if module_ref.endswith('.py') or '/' in module_ref or '\\' in module_ref:
        path = Path(module_ref).resolve()
        if not path.is_file():
            raise CatalogueError(f'Runner module not found: {path}')
        spec = importlib.util.spec_from_file_location(f'_fault_runner_{path.stem}', path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    else:
        module = importlib.import_module(module_ref)
    if not hasattr(module, attribute):
        raise CatalogueError(f'{module_ref} has no attribute {attribute}')
    runner = getattr(module, attribute)
    if not callable(runner):
        raise CatalogueError(f'{reference} is not callable')
    return runner


def catalogue(contract_path: Path, stage: str) -> list[str]:
    contract = json.loads(contract_path.read_text(encoding='utf-8-sig'))
    faults = contract.get('planted_faults')
    if not isinstance(faults, dict):
        raise CatalogueError(f'{contract_path} declares no planted_faults object')
    if stage not in faults:
        raise CatalogueError(f'Stage {stage!r} is not in the contract; declared stages: {sorted(faults)}')
    names = list(faults[stage])
    if not names:
        raise CatalogueError(f'Stage {stage!r} declares an empty fault list')
    return names


def execute(names: list[str], runner, stage: str) -> dict:
    """Invoke the guard once per fault; a fault that does not raise is a failure."""
    results = []
    for name in names:
        row = {'name': name, 'expected': 'fail'}
        try:
            returned = runner(name)
        except Exception as error:  # every raise is the fault firing
            row.update(actual='fail', error_type=type(error).__name__, error=str(error)[:500])
        else:
            row.update(actual='pass', error_type='', error='',
                       returned=repr(returned)[:200],
                       note='guard accepted the planted fault; this is the defect')
        results.append(row)
    return {'stage': stage, 'faults': results,
            'all_fired': all(row['actual'] == 'fail' for row in results),
            'fault_count': len(results),
            'fired': sum(row['actual'] == 'fail' for row in results),
            'timestamp_utc': datetime.now(timezone.utc).isoformat()}


SELF_TEST_CONTRACT = {
    'schema_version': 1,
    'planted_faults': {'selftest': ['missing_required_year', 'wrong_unit', 'changed_source_id']},
}


def selftest_guard(fault: str):
    """A tiny guard that rejects each planted fault of the self-test stage."""
    rows = [{'source_id': 'SELFTEST', 'year': 2001, 'unit': 'index 2017=100', 'value': 10.5},
            {'source_id': 'SELFTEST', 'year': 2002, 'unit': 'index 2017=100', 'value': 11.5}]
    required_years = {2001, 2002}
    expected_unit = 'index 2017=100'
    expected_source = 'SELFTEST'
    if fault == 'missing_required_year':
        required_years = required_years | {2003}
    if fault == 'wrong_unit':
        expected_unit = 'millions of dollars'
    if fault == 'changed_source_id':
        expected_source = 'SELFTEST_RENAMED'
    seen = {row['year'] for row in rows}
    if seen != required_years:
        raise ValueError(f'Year coverage mismatch: missing={sorted(required_years - seen)}')
    for row in rows:
        if row['unit'] != expected_unit:
            raise ValueError(f'Unit mismatch: {row["unit"]!r} != {expected_unit!r}')
        if row['source_id'] != expected_source:
            raise ValueError(f'Source identity mismatch: {row["source_id"]!r} != {expected_source!r}')
    return {'rows': len(rows)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='run_fault_catalogue.py', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--contract', type=Path, help='VALIDATION_CONTRACT.json holding planted_faults')
    parser.add_argument('--stage', help='Stage key inside planted_faults')
    parser.add_argument('--runner', help='module:function guard invoked once per fault')
    parser.add_argument('--out', type=Path, help='Where FAULT_TESTS.json is written')
    parser.add_argument('--self-test', action='store_true',
                        help='Run the in-file guard against a synthetic three-fault contract')
    args = parser.parse_args(argv)

    if args.self_test:
        if not args.out:
            parser.error('--self-test needs --out (never a default location)')
        stage = 'selftest'
        names = list(SELF_TEST_CONTRACT['planted_faults'][stage])
        report = execute(names, selftest_guard, stage)
        report.update(mode='self_test', contract='<in-file SELF_TEST_CONTRACT>',
                      runner=f'{Path(__file__).name}:selftest_guard')
        out = args.out
    else:
        if not (args.contract and args.stage and args.runner):
            parser.error('--contract, --stage and --runner are required outside --self-test')
        try:
            names = catalogue(args.contract, args.stage)
            runner = resolve_runner(args.runner)
        except CatalogueError as error:
            print(json.dumps({'status': 'FAIL', 'error': str(error)}, indent=2))
            return 2
        report = execute(names, runner, args.stage)
        report.update(mode='contract', contract=str(args.contract.resolve()), runner=args.runner)
        out = args.out or (args.contract.resolve().parents[1] / 'verification' / 'FAULT_TESTS.json')

    try:
        dump(out, report)
        report['out'] = str(out)
    except OSError as error:
        report['out_error'] = f'{type(error).__name__}: {error}'
        traceback.print_exc()
    print(json.dumps({k: v for k, v in report.items() if k != 'faults'}, indent=2))
    return 0 if report['all_fired'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
