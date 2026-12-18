"""Freeze a family's estimands, candidate matrix and validation contract (C6 of the family cycle).

The candidate classes, the definition-dimension list, the diagnostic/era/seam years, the registry
id pattern and the planted-fault catalogue are read from FAMILY.json; nothing is a module constant.

    freeze_build_spec.py --root <project> --family <FAMILY.json> --freeze [--out <spec dir>]
    freeze_build_spec.py --root <project> --family <FAMILY.json> --self-test
    freeze_build_spec.py --root <project> --family <FAMILY.json> --fault <name>
    freeze_build_spec.py --check-stage-commands <BUILD_CONFIG.json>

Emits: BUILD_SPEC.md, BUILD_CONFIG.json, ARM_MATRIX.csv, DECISION_LOG.csv,
VALIDATION_CONTRACT.json, the freeze row of ITERATION_LOG.jsonl (earlier rows are kept) and
verification/SPEC_CHECKS.json. Never overwrites an existing freeze.

Guards carried from a closed rebuild programme:
  * a stage's `spec_flag` ('auto' default = pass `--spec BUILD_CONFIG.json` only when the producer's
    argparse declares it; a string = that flag; null = none) — a frozen command never passes a flag
    its producer rejects; the freeze runs --check-stage-commands (every producer with --help) and
    refuses on FAIL (`script_absent` is INCOMPLETE: re-run once the producers exist, C7/C8);
  * ARM_MATRIX spine fields (role, era, unit, source_ids, rights, admissibility, reason) are carried
    from each candidate's definition, so `matrix_rules` on spine fields can fire;
  * a manifest cannot be a declared source of the spec that declares it (a SOURCE_REQUESTS proposal
    naming the family's SOURCE_MANIFEST / NORMALIZED_INPUTS is refused).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / 'FAMILY_SCHEMA.json'

# Generic ARM_MATRIX spine. Family-specific dimensions ride in definition_json.
SPINE = ['candidate_id', 'role', 'era', 'unit', 'planned_year_set', 'source_ids',
         'rights', 'admissibility', 'reason']
MATRIX_FIELDS = SPINE + ['definition_json']

DEFAULT_PLANTED_FAULTS = {
    'loaders': ['missing_required_year', 'wrong_unit', 'changed_source_id'],
    'V1': ['wrong_formula', 'missing_anchor', 'missing_candidate_year'],
    'V2': ['percent_scale', 'stock_year_shift'],
    'report': ['numerical_fact_mutation', 'definition_label_mutation'],
}

ADOPTION_PATTERN = ('adoption pattern: new primary arm, prior arm preserved byte-for-byte as -RECON-*; '
                    'overwrite forbidden')


class SpecError(ValueError):
    """The family declaration or a frozen source contradicts the contract."""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path: Path, value: object) -> None:
    """Deterministic UTF-8 JSON (never a bare json.dump)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def csvwrite(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


# ---------------------------------------------------------------- family loading

def required_keys() -> list[str]:
    return list(json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))['required'])


def validate_family(family: dict) -> dict:
    """Validate FAMILY.json against FAMILY_SCHEMA.json (jsonschema when importable, else a
    required-key and type fallback that records the full schema was not applied)."""
    report = {'schema': SCHEMA_PATH.name, 'validator': 'required_keys_fallback', 'valid': False, 'errors': []}
    missing = [key for key in required_keys() if key not in family]
    if missing:
        report['errors'].append(f'missing required keys: {missing}')
    for key, kind in [('family_id', str), ('campaign_root', str), ('module_targets', list),
                      ('series_cohort', dict), ('candidate_classes', list),
                      ('definition_dimensions', list), ('cancellable', bool),
                      ('output_study_root', str), ('report_doc_names', list)]:
        if key in family and not isinstance(family[key], kind):
            report['errors'].append(f'{key} must be {kind.__name__}')
    if 'registry_id_pattern' in family:
        try:
            re.compile(family['registry_id_pattern'])
        except re.error as error:
            report['errors'].append(f'registry_id_pattern is not a regex: {error}')
    try:
        import jsonschema  # noqa: PLC0415  (optional dependency, probed at runtime)
    except ImportError:
        report['jsonschema_available'] = False
    else:
        from importlib.metadata import PackageNotFoundError, version
        try:
            installed = version('jsonschema')
        except PackageNotFoundError:
            installed = '?'
        report['jsonschema_available'] = True
        report['validator'] = f'jsonschema {installed}'
        schema = json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))
        validator = jsonschema.Draft202012Validator(schema)
        for error in sorted(validator.iter_errors(family), key=lambda e: list(e.path)):
            report['errors'].append(f'{"/".join(str(p) for p in error.path) or "<root>"}: {error.message}')
    report['valid'] = not report['errors']
    return report


def load_family(path: Path) -> tuple[dict, dict]:
    family = json.loads(path.read_text(encoding='utf-8-sig'))
    report = validate_family(family)
    if not report['valid']:
        raise SpecError(f'FAMILY.json invalid: {report["errors"]}')
    return family, report


def workspace_root(family: dict, family_path: Path, root: Path | None = None) -> Path:
    """--root, else harness.workspace_root, else the nearest parent holding Technical/ + CLAUDE.md."""
    if root is not None:
        return root.resolve()
    harness = family.get('harness', {})
    if harness.get('workspace_root'):
        return Path(harness['workspace_root']).resolve()
    for parent in family_path.resolve().parents:
        if (parent / 'Technical').is_dir() and (parent / 'CLAUDE.md').is_file():
            return parent
    raise SpecError('project root not given (--root), not declared (harness.workspace_root) '
                    'and not inferable from the family path')


# ------------------------------------------------------------------- the matrix

def expand_years(entry: dict, fallback: dict) -> list[int]:
    years = entry.get('year_set', fallback.get('year_set'))
    is_range = entry.get('year_set_is_range', fallback.get('year_set_is_range', False))
    if years is None:
        return []
    if is_range:
        if len(years) != 2:
            raise SpecError('year_set_is_range requires exactly [start,end]')
        return list(range(int(years[0]), int(years[1]) + 1))
    return [int(y) for y in years]


def matrix(family: dict) -> list[dict]:
    """Expand the family's candidate classes into ARM_MATRIX records (spine fields carried)."""
    dimensions = list(family['definition_dimensions'])
    operands = list(family.get('harness', {}).get('operand_fields', []))
    rows = []
    for klass in family['candidate_classes']:
        base = dict(klass.get('definition', {}))
        for candidate in klass['candidates']:
            definition = dict(base)
            definition.update(candidate.get('definition', {}))
            years = expand_years(candidate, klass)
            record = {'candidate_id': candidate['candidate_id'], 'definition_class': klass['class_id']}
            for name in SPINE:
                if name not in ('candidate_id', 'planned_year_set') and name in definition:
                    record[name] = definition.get(name, '')
            for name in dimensions + operands:
                record[name] = definition.get(name, '')
            record['planned_year_set'] = json.dumps(years, separators=(',', ':'))
            rows.append(record)
    return rows


def to_matrix_rows(family: dict, records: list[dict]) -> list[dict]:
    dimensions = list(family['definition_dimensions'])
    operands = list(family.get('harness', {}).get('operand_fields', []))
    out = []
    for record in records:
        definition = {name: record.get(name, '') for name in dimensions + operands}
        definition['definition_class'] = record.get('definition_class', '')
        row = {key: record.get(key, '') for key in SPINE}
        row['definition_json'] = json.dumps(definition, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        out.append(row)
    return out


def validate(family: dict, records: list[dict]) -> dict:
    """Reject incomplete definition records and accidental candidate expansion."""
    dimensions = list(family['definition_dimensions'])
    operands = list(family.get('harness', {}).get('operand_fields', []))
    ids = [row['candidate_id'] for row in records]
    if len(set(ids)) != len(ids):
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        raise SpecError(f'Duplicate candidate ID: {duplicates}')
    for row in records:
        for key in dimensions + operands + ['candidate_id']:
            if key not in row or str(row[key]).strip() == '':
                raise SpecError(f'Incomplete definition: {row.get("candidate_id")} missing {key}')
        for key in SPINE:
            if key == 'candidate_id':
                continue
            if key in dimensions and str(row.get(key, '')).strip() == '':
                raise SpecError(f'Incomplete spine field {key}: {row["candidate_id"]}')
        years = json.loads(row['planned_year_set'])
        if years != sorted(set(years)):
            raise SpecError(f'Invalid candidate year set: {row["candidate_id"]}')
        if not years and row.get('admissibility') != 'unavailable_with_evidence':
            raise SpecError(f'Empty year set without unavailable_with_evidence: {row["candidate_id"]}')
    for rule in family.get('matrix_rules', []):
        prefix = rule.get('candidate_id_prefix', '')
        for row in records:
            if prefix and not row['candidate_id'].startswith(prefix):
                continue
            if rule['forbid_substring'] in str(row.get(rule['field'], '')):
                raise SpecError(f'{rule["rule_id"]} violated by {row["candidate_id"]}: '
                                f'{rule["field"]} contains {rule["forbid_substring"]}')
    pattern = re.compile(family['registry_id_pattern'])
    return {'candidate_count': len(records),
            'definition_dimensions': len(dimensions),
            'registry_id_pattern_compiles': bool(pattern),
            'classes': sorted({row.get('definition_class', '') for row in records})}


def plant(family: dict, records: list[dict], fault: str) -> list[dict]:
    """Mutate the candidate records so validate() must raise (expected-red)."""
    records = [dict(row) for row in records]
    if fault == 'duplicate-id':
        records.append(dict(records[0]))
    elif fault == 'missing-dimension':
        records[0][family['definition_dimensions'][0]] = ''
    elif fault == 'unsorted-years':
        years = json.loads(records[0]['planned_year_set'])
        records[0]['planned_year_set'] = json.dumps(list(reversed(years)), separators=(',', ':'))
    elif fault == 'matrix-rule':
        rules = family.get('matrix_rules', [])
        if not rules:
            raise SpecError('Family declares no matrix_rules; this fault cannot be planted')
        rule = rules[0]
        prefix = rule.get('candidate_id_prefix', '')
        target = next(r for r in records if r['candidate_id'].startswith(prefix))
        target[rule['field']] = str(target.get(rule['field'], '')) + rule['forbid_substring']
    else:
        raise SpecError(f'Unknown planted fault {fault}')
    return records


# ----------------------------------------------------------------- stage commands

_FLAG_DECL = r"add_argument\(\s*['\"]{flag}['\"]"


def accepts_flag(script: Path, flag: str) -> bool:
    """Static check: does the producer's argparse declare `flag`? (False when the script is absent.)"""
    if not script.is_file():
        return False
    text = script.read_text(encoding='utf-8', errors='replace')
    return re.search(_FLAG_DECL.format(flag=re.escape(flag)), text) is not None


def check_stage_commands(config: dict) -> dict:
    """Run every frozen stage command's producer with --help and assert each --flag it is given
    appears in the help text. Scripts absent at check time are `script_absent` (not PASS)."""
    results, failed, absent = [], 0, 0
    for name, cmd in config.get('stage_commands', {}).items():
        argv = cmd['argv']
        script_idx = next((i for i, a in enumerate(argv) if a.endswith('.py')), None)
        if script_idx is None:
            results.append({'stage': name, 'status': 'no_script_in_argv'})
            failed += 1
            continue
        script = Path(argv[script_idx])
        flags = [a for a in argv[script_idx + 1:] if a.startswith('--')]
        if not script.is_file():
            results.append({'stage': name, 'status': 'script_absent', 'script': str(script)})
            absent += 1
            continue
        proc = subprocess.run(argv[:script_idx + 1] + ['--help'], cwd=cmd.get('cwd'),
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        text = (proc.stdout or '') + (proc.stderr or '')
        missing = [f for f in flags if f not in text]
        ok = proc.returncode == 0 and not missing
        failed += not ok
        results.append({'stage': name, 'status': 'PASS' if ok else 'FAIL', 'help_exit': proc.returncode,
                        'flags': flags, 'unaccepted_flags': missing})
    return {'stages': len(results), 'failed': failed, 'script_absent': absent,
            'verdict': 'FAIL' if failed else ('INCOMPLETE' if absent else 'PASS'), 'results': results}


# ----------------------------------------------------------------- the artifacts

def build_config(family: dict, root: Path, campaign: Path, spec: Path, source_hashes: dict) -> dict:
    """The generic BUILD_CONFIG block every downstream stage reads."""
    harness = family.get('harness', {})
    python = harness.get('python', Path(sys.executable).as_posix())
    code = campaign / harness.get('code_dir', 'code')
    commands = {}
    order = []
    for stage in harness.get('stages', []):
        script = code / stage['script']
        flag = stage.get('spec_flag', 'auto')
        if flag == 'auto':
            flag = '--spec' if accepts_flag(script, '--spec') else None
        argv = [python, '-B', '-X', 'utf8', str(script)]
        if flag:
            argv.extend([flag, str(spec / 'BUILD_CONFIG.json')])
        if stage.get('output'):
            argv.extend(['--output', str(campaign / stage['output'])])
        argv.extend(stage.get('extra_args', []))
        commands[stage['stage']] = {'cwd': str(root), 'argv': argv}
        order.append(stage['stage'])
    config = {
        'schema_version': 1,
        'spec_revision': harness.get('spec_revision', f'{family["family_id"]}-SPEC-1'),
        'family_id': family['family_id'],
        'family_json': 'spec/FAMILY.json',
        'campaign_root': str(campaign),
        'campaign_dir': str(campaign),
        'source_manifest': harness.get('source_manifest', 'sources/SOURCE_MANIFEST.json'),
        'source_requests': harness.get('source_requests', 'spec/SOURCE_REQUESTS.json'),
        'normalized_inputs': harness.get('normalized_inputs', 'sources/NORMALIZED_INPUTS.csv'),
        'arm_matrix': 'spec/ARM_MATRIX.csv',
        'validation_contract': 'spec/VALIDATION_CONTRACT.json',
        'sector_map': harness.get('sector_map', ''),
        'stage_order': order,
        'stage_commands': commands,
        'output_paths': {'components': 'data', 'verification': harness.get('verification_dir', 'verification'),
                         'staging': 'staging'},
        'vintage_policy': harness.get('vintage_policy',
                                      'pinned sources identified by vintage; no silent revision'),
        'allowed_write_roots': [str(campaign)],
        'registry_id_pattern': family['registry_id_pattern'],
        'candidate_classes': [k['class_id'] for k in family['candidate_classes']],
        'definition_dimensions': family['definition_dimensions'],
        'diagnostic_years': family['diagnostic_years'],
        'era_boundaries': family['era_boundaries'],
        'seam_years': family['seam_years'],
        'extension_ceiling_policy': family['extension_ceiling_policy'],
        'protected_consumers': family['protected_consumers'],
        'source_hashes': source_hashes,
    }
    if harness.get('closure_allow'):
        config['closure_allow'] = list(harness['closure_allow'])
    return config


def validation_contract(family: dict, records: list[dict]) -> dict:
    """The machine-readable C6 contract, including planted faults per stage."""
    faults = family.get('planted_faults') or DEFAULT_PLANTED_FAULTS
    eras = {e['era']: [e['first_year'], e['last_year']] for e in family['era_boundaries']}
    contract = {
        'schema_version': 1,
        'family_id': family['family_id'],
        'code_arithmetic_relative_tolerance': 1e-10,
        'code_arithmetic_scale_floor': 1,
        'diagnostic_years': family['diagnostic_years'],
        'era_boundaries': eras,
        'seam_years': family['seam_years'],
        'candidate_ids': [row['candidate_id'] for row in records],
        'registry_id_pattern': family['registry_id_pattern'],
        'no_inner_join_coverage_mask': True,
        'zero_fill_missing': False,
        'conflicting_duplicates': 'fail',
        'planted_faults': faults,
        'preservation_manifest': 'evidence/FILE_MANIFEST.csv',
        'protected_consumers': [p['id'] for p in family['protected_consumers']],
        'canonical_adoption_prerequisites': ['V1', 'V2', 'ACCEPTED_ARMS', 'baseline_conflict_check'],
        'extension_ceiling_policy': family['extension_ceiling_policy'],
        'adoption_pattern': ADOPTION_PATTERN,
    }
    contract.update(family.get('contract_constants', {}))
    return contract


def build_spec_markdown(family: dict, records: list[dict], contract: dict, config: dict) -> str:
    lines = [f'# {family["display_name"]} — frozen build spec',
             '',
             f'**Family**: `{family["family_id"]}` · **State row**: `{family["item_row"]}` · '
             f'**Spec revision**: `{config["spec_revision"]}`',
             f'**Campaign root**: `{family["campaign_root"]}` · **Modules**: '
             f'{", ".join(family["module_targets"])}',
             f'**Frozen**: {datetime.now(timezone.utc).isoformat()}',
             '',
             '## Estimands',
             '',
             f'{len(records)} candidate arms in {len(family["candidate_classes"])} classes '
             f'({", ".join(k["class_id"] for k in family["candidate_classes"])}). Every arm specifies all '
             f'{len(family["definition_dimensions"])} definition dimensions; a blank dimension is a freeze failure. '
             'No variant is selected by fit.',
             '',
             '| candidate_id | class | role | era | years | admissibility |',
             '|---|---|---|---|---|---|']
    for row in records:
        years = json.loads(row['planned_year_set'])
        span = f'{years[0]}–{years[-1]} ({len(years)})' if years else 'none (unavailable)'
        lines.append(f'| `{row["candidate_id"]}` | {row.get("definition_class","")} | {row.get("role","")} '
                     f'| {row.get("era","")} | {span} | {row.get("admissibility","")} |')
    lines += ['',
              '## Definition dimensions',
              '',
              ', '.join(f'`{d}`' for d in family['definition_dimensions']),
              '',
              '## Contract',
              '',
              f'- Diagnostic years: {family["diagnostic_years"]}',
              f'- Seam years (diagnosed, never smoothed): {family["seam_years"]}',
              f'- Extension ceiling: {family["extension_ceiling_policy"]}',
              f'- Registry id pattern: `{family["registry_id_pattern"]}`',
              f'- Protected consumers (byte-preserved): {len(family["protected_consumers"])}',
              '',
              '## Planted faults per stage',
              '']
    for stage, names in contract['planted_faults'].items():
        lines.append(f'- **{stage}**: {", ".join(f"`{n}`" for n in names)}')
    lines += ['',
              '## Stage order',
              '',
              ' → '.join(f'`{s}`' for s in config['stage_order']) or '_none declared_',
              '',
              '## Adoption rule',
              '',
              contract['adoption_pattern'],
              '']
    return '\n'.join(lines)


def freeze(family: dict, family_path: Path, out: Path | None, root: Path | None = None) -> dict:
    """Write the C6 artifact set; refuse to overwrite an existing freeze."""
    harness = family.get('harness', {})
    root = workspace_root(family, family_path, root)
    campaign = (root / family['campaign_root']).resolve()
    spec = out.resolve() if out else (campaign / harness.get('spec_dir', 'spec'))
    verification = (spec.parent / harness.get('verification_dir', 'verification')) if out is None \
        else (spec / 'verification')
    if (spec / 'BUILD_CONFIG.json').exists():
        raise SpecError('Existing freeze requires explicit versioned iteration, not overwrite')
    spec.mkdir(parents=True, exist_ok=True)

    records = matrix(family)
    checks = validate(family, records)

    source_hashes = {}
    source_note = 'no SOURCE_REQUESTS declared at freeze time'
    proposed = harness.get('source_requests_proposed')
    if proposed:
        proposal = campaign / proposed
        if proposal.is_file():
            requests = json.loads(proposal.read_text(encoding='utf-8-sig'))
            base = Path(requests.get('base_dir', campaign))
            forbidden = {(campaign / harness.get('source_manifest', 'sources/SOURCE_MANIFEST.json')).resolve(),
                         (campaign / harness.get('normalized_inputs', 'sources/NORMALIZED_INPUTS.csv')).resolve()}
            for source in requests['sources']:
                path = Path(source['path'])
                path = path if path.is_absolute() else base / path
                if path.resolve() in forbidden:
                    raise SpecError(f'{source["source_id"]}: a manifest cannot be a declared source of '
                                    f'the spec that declares it ({path.name})')
                if digest(path) != source['sha256']:
                    raise SpecError(f'Source changed before freeze: {source["source_id"]}')
            requests['status'] = f'FROZEN_FOR_CANDIDATE_BUILD_NOT_CANONICAL_ADOPTION ({family["family_id"]})'
            dump(spec / 'SOURCE_REQUESTS.json', requests)
            source_hashes = {s['source_id']: s['sha256'] for s in requests['sources']}
            source_note = f'{len(source_hashes)} sources verified against the proposal'
        else:
            source_note = f'declared proposal absent: {proposed}'
    if not source_hashes:
        source_hashes = {e['source_id']: '' for e in family['source_endpoints']}
        source_note += f'; {len(source_hashes)} endpoints carried from FAMILY.source_endpoints without byte pins'

    config = build_config(family, root, campaign, spec, source_hashes)
    contract = validation_contract(family, records)
    rows = to_matrix_rows(family, records)
    csvwrite(spec / 'ARM_MATRIX.csv', rows, MATRIX_FIELDS)
    dump(spec / 'VALIDATION_CONTRACT.json', contract)
    dump(spec / 'BUILD_CONFIG.json', config)
    (spec / 'BUILD_SPEC.md').write_text(build_spec_markdown(family, records, contract, config), encoding='utf-8')

    now = datetime.now(timezone.utc).isoformat()
    decisions = family.get('decisions', [])
    csvwrite(spec / 'DECISION_LOG.csv',
             [dict(decision_id=d['decision_id'], dimension=d['dimension'], decision=d['decision'],
                   evidence=d['evidence'], timestamp_utc=now, spec_revision=config['spec_revision'],
                   status='frozen_for_candidate_build') for d in decisions],
             ['decision_id', 'dimension', 'decision', 'evidence', 'timestamp_utc', 'spec_revision', 'status'])

    iteration = {'iteration_id': 'ITER-001', 'item_id': family['item_row'],
                 'family_id': family['family_id'],
                 'hypothesis': 'Named source-defined alternatives can be compared without mislabeling any of '
                               'them as an exact author continuation',
                 'evidence_refs': ['spec/BUILD_SPEC.md', 'spec/ARM_MATRIX.csv', 'spec/VALIDATION_CONTRACT.json'],
                 'spec_revision': config['spec_revision'], 'changed_components': ['definition_contract'],
                 'code_hash': digest(Path(__file__)), 'family_hash': digest(family_path),
                 'input_manifest_hash': source_note,
                 'test_report': 'verification/SPEC_CHECKS.json',
                 'decision': 'freeze_before_candidate_values',
                 'reason': 'Source-supported scope frozen before any candidate value is computed',
                 'timestamp_utc': now}
    # Never discard rows logged before the freeze: keep them and give the freeze row the next id.
    log_path = spec / 'ITERATION_LOG.jsonl'
    earlier = [ln for ln in log_path.read_text(encoding='utf-8').splitlines() if ln.strip()] \
        if log_path.is_file() else []
    if earlier:
        iteration['iteration_id'] = f'ITER-{len(earlier) + 1:03d}'
    log_path.write_text(''.join(ln + '\n' for ln in earlier) + json.dumps(iteration, ensure_ascii=False) + '\n',
                        encoding='utf-8')

    frozen = ['BUILD_CONFIG.json', 'ARM_MATRIX.csv', 'VALIDATION_CONTRACT.json', 'BUILD_SPEC.md',
              'DECISION_LOG.csv', 'ITERATION_LOG.jsonl']
    stage_check = check_stage_commands(config)
    if stage_check['failed']:
        raise SpecError(f'Frozen stage commands pass flags their producers do not accept: '
                        f'{[r for r in stage_check["results"] if r["status"] != "PASS"]}')
    report = {'status': 'PASS', 'family_id': family['family_id'], 'spec_dir': str(spec),
              'stage_command_check': stage_check,
              'candidate_count': checks['candidate_count'],
              'buildable_candidates': sum(r.get('admissibility') != 'unavailable_with_evidence' for r in records),
              'definition_dimensions': checks['definition_dimensions'],
              'candidate_classes': checks['classes'],
              'planted_fault_stages': sorted(contract['planted_faults']),
              'decision_rows': len(decisions),
              'source_note': source_note,
              'frozen_artifacts': {name: digest(spec / name) for name in frozen if (spec / name).exists()}}
    dump(verification / 'SPEC_CHECKS.json', report)
    report['spec_checks'] = str(verification / 'SPEC_CHECKS.json')
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='freeze_build_spec.py', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', type=Path, default=None,
                        help='project root (default: harness.workspace_root, else inferred)')
    parser.add_argument('--family', type=Path, help='Path to the family FAMILY.json')
    parser.add_argument('--freeze', action='store_true', help='Write the C6 artifact set')
    parser.add_argument('--out', type=Path, help='Override the spec output directory (fixtures, dry runs)')
    parser.add_argument('--self-test', action='store_true',
                        help='Expand and validate the matrix without writing anything')
    parser.add_argument('--fault', choices=['duplicate-id', 'missing-dimension', 'unsorted-years', 'matrix-rule'],
                        help='Plant a fault; validation must reject it (expected-red)')
    parser.add_argument('--check-stage-commands', type=Path, metavar='BUILD_CONFIG.json',
                        help='Run every frozen stage producer with --help; FAIL if any passed flag is not accepted')
    args = parser.parse_args(argv)

    if args.check_stage_commands:
        config = json.loads(args.check_stage_commands.read_text(encoding='utf-8-sig'))
        result = check_stage_commands(config)
        print(json.dumps(result, indent=2))
        return 1 if result['verdict'] == 'FAIL' else 0
    if not args.family:
        parser.print_help()
        return 0
    family_path = args.family if args.family.is_absolute() or args.root is None else args.root / args.family
    try:
        family, validation_report = load_family(family_path)
    except SpecError as error:
        print(json.dumps({'status': 'FAIL', 'error': str(error)}, indent=2))
        return 2

    if args.fault:
        records = plant(family, matrix(family), args.fault)
        try:
            validate(family, records)
        except SpecError as error:
            print(json.dumps({'fault': args.fault, 'expected': 'fail', 'actual': 'fail',
                              'error': str(error)}, indent=2))
            return 0
        print(json.dumps({'fault': args.fault, 'expected': 'fail', 'actual': 'pass',
                          'error': 'planted fault did NOT fire'}, indent=2))
        return 1

    records = matrix(family)
    checks = validate(family, records)
    if args.self_test or not args.freeze:
        print(json.dumps({'family_id': family['family_id'], 'family_validation': validation_report,
                          **checks, 'defined': True, 'frozen': False}, indent=2))
        return 0
    try:
        report = freeze(family, family_path, args.out, args.root)
    except SpecError as error:
        print(json.dumps({'status': 'FAIL', 'error': str(error)}, indent=2))
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
