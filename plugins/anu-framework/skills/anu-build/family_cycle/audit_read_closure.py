"""Declared-source closure audit for a family's producers (C7-C9, and again at C20).

Runs one or more frozen stage commands (BUILD_CONFIG.json `stage_commands`) under a Python audit
hook that records every file the process opens for reading, then classifies each in-project read:

  declared   - a SOURCE_REQUESTS.json `sources[].path` or `metadata_evidence[].path`, or a path in
               `closure_allow` (BUILD_CONFIG.json / SOURCE_REQUESTS.json) for spec inputs such as
               module registries
  family     - inside the family's own campaign dir (its spec/, code/, data/, sources/ ...)
  engine     - inside this family_cycle directory
  UNDECLARED - any other file under --project-root  ->  exit 1

Reads outside --project-root (the interpreter, site-packages, temp) are not classified. A loader
that hides an undeclared read behind try/except is still caught: the hook sees the open.
Run only where executing the producer is already sanctioned (the family's own C8/C9 build or a
clean-room snapshot) — producers write their outputs.

    audit_read_closure.py --spec <BUILD_CONFIG.json> --stage <name> [--stage ...] \
        --project-root <project> --out <json>
    audit_read_closure.py --self-test --scratch <dir>   (expected-red: a planted undeclared read FAILs)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

WRAPPER = r'''
import json, os, runpy, sys
_log = sys.argv[1]; _script = sys.argv[2]; _args = sys.argv[3:]
_seen = set()
def _hook(event, args):
    if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
        mode = args[1] if len(args) > 1 else "r"
        if isinstance(mode, str) and ("w" in mode or "a" in mode or "x" in mode) and "+" not in mode:
            return
        try:
            _seen.add(os.path.abspath(os.fsdecode(args[0])))
        except Exception:
            pass
sys.addaudithook(_hook)
sys.argv = [_script] + _args
code = 0
try:
    runpy.run_path(_script, run_name="__main__")
except SystemExit as e:
    code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
finally:
    with open(_log, "w", encoding="utf-8") as fh:
        json.dump(sorted(_seen), fh)
sys.exit(code)
'''


def norm(p: str | Path) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def load_declared(spec_path: Path, project: Path) -> tuple[set[str], Path, list[str]]:
    config = json.loads(spec_path.read_text(encoding='utf-8-sig'))
    campaign = Path(config.get('campaign_dir') or spec_path.resolve().parents[1])
    allow = list(config.get('closure_allow', []))
    declared: set[str] = set()
    req_rel = config.get('source_requests')
    if req_rel:
        req_path = Path(req_rel) if Path(req_rel).is_absolute() else campaign / req_rel
        if req_path.is_file():
            req = json.loads(req_path.read_text(encoding='utf-8-sig'))
            base = Path(req.get('base_dir', campaign))
            allow += req.get('closure_allow', [])
            for s in req.get('sources', []):
                p = Path(s['path'])
                declared.add(norm(p if p.is_absolute() else base / p))
                for ev in s.get('metadata_evidence', []):
                    q = Path(ev['path'])
                    declared.add(norm(q if q.is_absolute() else base / q))
            declared.add(norm(req_path))
    for a in allow:
        p = Path(a)
        declared.add(norm(p if p.is_absolute() else project / p))
    declared.add(norm(spec_path))
    return declared, campaign, allow


def classify(paths: list[str], declared: set[str], campaign: Path, project: Path) -> dict:
    out = {'declared': [], 'family': [], 'engine': [], 'UNDECLARED': []}
    proj, camp, eng = norm(project), norm(campaign), norm(HERE)
    for p in paths:
        n = norm(p)
        if not n.startswith(proj + os.sep) or not os.path.isfile(p):
            continue
        if n in declared:
            out['declared'].append(p)
        elif n.startswith(camp + os.sep):
            out['family'].append(p)
        elif n.startswith(eng + os.sep):
            out['engine'].append(p)
        else:
            out['UNDECLARED'].append(p)
    return out


def run_stage(argv: list[str], cwd: str | None, scratch: Path) -> tuple[int, list[str]]:
    script_idx = next(i for i, a in enumerate(argv) if a.endswith('.py'))
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as td:
        log = Path(td) / 'reads.json'
        wrapper = Path(td) / 'closure_wrapper.py'
        wrapper.write_text(WRAPPER, encoding='utf-8')
        cmd = argv[:script_idx] + [str(wrapper), str(log), argv[script_idx]] + argv[script_idx + 1:]
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding='utf-8', errors='replace')
        reads = json.loads(log.read_text(encoding='utf-8')) if log.is_file() else []
        return proc.returncode, reads


def audit(spec_path: Path, stages: list[str], project: Path, scratch: Path | None = None) -> dict:
    config = json.loads(spec_path.read_text(encoding='utf-8-sig'))
    declared, campaign, _allow = load_declared(spec_path, project)
    scratch = scratch or (campaign / 'verification' / '_closure_scratch')
    report = {'spec': str(spec_path), 'project_root': str(project), 'stages': [], 'undeclared_total': 0}
    for name in stages:
        cmd = config['stage_commands'][name]
        code, reads = run_stage(cmd['argv'], cmd.get('cwd'), scratch)
        cls = classify(reads, declared, campaign, project)
        report['stages'].append({'stage': name, 'exit_code': code,
                                 'counts': {k: len(v) for k, v in cls.items()},
                                 'undeclared': cls['UNDECLARED']})
        report['undeclared_total'] += len(cls['UNDECLARED'])
    report['verdict'] = 'FAIL' if report['undeclared_total'] else 'PASS'
    report['gate_line'] = (f"closure_undeclared={report['undeclared_total']} over "
                           f"{len(stages)} stage(s)")
    return report


def self_test(scratch: Path) -> dict:
    """Synthetic family: one producer reads a declared source (PASS); a planted variant also reads an
    undeclared in-project file (must FAIL)."""
    if scratch.exists():
        shutil.rmtree(scratch)
    fam = scratch / 'FAMILY_X'
    (fam / 'code').mkdir(parents=True)
    (fam / 'spec').mkdir()
    (fam / 'sources').mkdir()
    outside = scratch / 'OUTSIDE_SHARED.csv'
    outside.write_text('year,value\n2001,1\n', encoding='utf-8')
    src = fam / 'sources' / 'declared.csv'
    src.write_text('year,value\n2001,2\n', encoding='utf-8')
    (fam / 'spec' / 'SOURCE_REQUESTS.json').write_text(json.dumps(
        {'schema_version': 1, 'base_dir': str(fam), 'sources': [{'source_id': 'S', 'path': 'sources/declared.csv'}]}),
        encoding='utf-8')
    good = fam / 'code' / 'good.py'
    good.write_text(f'open(r"{src}").read()\n', encoding='utf-8')
    bad = fam / 'code' / 'bad.py'
    bad.write_text(f'open(r"{src}").read()\ntry:\n    open(r"{outside}").read()\nexcept OSError:\n    pass\n',
                   encoding='utf-8')
    py = sys.executable
    cfg = {'campaign_dir': str(fam), 'source_requests': 'spec/SOURCE_REQUESTS.json',
           'stage_commands': {'good': {'cwd': str(fam), 'argv': [py, str(good)]},
                              'bad': {'cwd': str(fam), 'argv': [py, str(bad)]}}}
    spec = fam / 'spec' / 'BUILD_CONFIG.json'
    spec.write_text(json.dumps(cfg), encoding='utf-8')
    ok = audit(spec, ['good'], scratch, scratch / '_tmp')
    red = audit(spec, ['bad'], scratch, scratch / '_tmp')
    passed = ok['verdict'] == 'PASS' and red['verdict'] == 'FAIL' and red['undeclared_total'] == 1
    result = {'self_test': 'audit_read_closure', 'clean_producer': ok['verdict'],
              'planted_undeclared_read': red['verdict'],
              'undeclared_found': [Path(p).name for p in red['stages'][0]['undeclared']],
              'status': 'PASS' if passed else 'FAIL'}
    shutil.rmtree(scratch, ignore_errors=True)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='audit_read_closure.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--spec', type=Path)
    ap.add_argument('--stage', action='append', default=[])
    ap.add_argument('--project-root', type=Path, default=None, help='project root (default: cwd)')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--scratch', type=Path, default=None,
                    help='scratch dir for the wrapper/log (default: <campaign>/verification/_closure_scratch)')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        if not a.scratch:
            ap.error('--self-test needs --scratch <dir> (never a default location)')
        r = self_test(a.scratch.resolve())
        print(json.dumps(r, indent=2))
        return 0 if r['status'] == 'PASS' else 1
    if not (a.spec and a.stage):
        ap.error('--spec and at least one --stage are required')
    project = (a.project_root or Path.cwd()).resolve()
    r = audit(a.spec, a.stage, project, a.scratch.resolve() if a.scratch else None)
    text = json.dumps(r, indent=2, ensure_ascii=False)
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(text + '\n', encoding='utf-8')
    print(text)
    return 1 if r['verdict'] == 'FAIL' else 0


if __name__ == '__main__':
    raise SystemExit(main())
