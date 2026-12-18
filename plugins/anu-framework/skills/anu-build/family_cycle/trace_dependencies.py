"""Family dependency-edge tracer (C1 of the family cycle).

Emits `DEPENDENCY_EDGES.csv`:
    producer,consumer,component,read_path,write_path,dependency_kind,evidence_locus

dependency_kind is one of
  registry_reference_requires_code_confirmation  a series id named inside another series' registry
                                                 entry. A LEAD, not proof: C1 lists these, C6 may
                                                 not rely on one until code confirms it.
  import                                         a processor module imports another processor module
                                                 (ast-parsed, resolved inside the --code-roots).
  declared_io                                    a processor source carries a string literal naming a
                                                 chopped/data path of a cohort series.
  dryrun_io_trace                                observed file opens of a producer executed under a
                                                 `sys.addaudithook` observer (--dryrun). The hook
                                                 observes; it never rejects (a tracer, not a clean room).

Series ids are recognised by --series-id-regex (default: the Anu Series ID spec prefixes S, D, XS).
Registries are read through the anu-extension census (dict or list-form registries).

Usage
    trace_dependencies.py --root <project> --registries <mod>/series_registry.json [...] \
        --series @ids.txt --code-roots <mod>/code [...] --out DEPENDENCY_EDGES.csv [--dryrun <script.py>]
Exit codes
    0 edges written · 2 usage/IO error · 5 --dryrun target raised
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fc_common import (census_module, module_of_registry, project_root, rel,  # noqa: E402
                       resolve)

CENSUS = census_module()
EDGE_COLUMNS = ['producer', 'consumer', 'component', 'read_path', 'write_path',
                'dependency_kind', 'evidence_locus']
DEFAULT_SERIES_RE = r'\b(?:XS|S|D)\d{3,4}(?:-[A-Z0-9-]+)?\b'
REFERENCE_FIELDS = ('components', 'depends_on', 'construction', 'extension')
IO_HINT = re.compile(r'(chopped|data/(final|source|intermediate)|series_registry\.json)', re.I)
EXIT_USAGE = 2
EXIT_DRYRUN = 5


def registry_edges(module: str, sid: str, entry: dict, registry_path: Path, chopped: Path,
                   series_re: re.Pattern, root: Path) -> list[dict]:
    """Series ids named in another series' registry entry (leads, not proof)."""
    edges: list[dict] = []
    located: dict[str, str] = {}
    for field in REFERENCE_FIELDS:
        if field in entry:
            for dep in series_re.findall(json.dumps(entry[field], ensure_ascii=False)):
                located.setdefault(dep, field)
    for dep in sorted(set(series_re.findall(json.dumps(entry, ensure_ascii=False)))):
        if dep == sid or dep.startswith(sid + '-'):
            continue
        field = located.get(dep)
        locus = f'{rel(registry_path, root)}::series.{sid}'
        if field:
            locus += f'.{field}'
        edges.append({'producer': f'{module}:{dep}', 'consumer': f'{module}:{sid}',
                      'component': dep, 'read_path': '', 'write_path': rel(chopped, root),
                      'dependency_kind': 'registry_reference_requires_code_confirmation',
                      'evidence_locus': locus})
    return edges


def _module_index(code_roots: list[Path]) -> dict[str, Path]:
    index: dict[str, Path] = {}
    for croot in code_roots:
        if not croot.is_dir():
            continue
        for path in sorted(croot.rglob('*.py')):
            if '__pycache__' in path.parts:
                continue
            index.setdefault(path.stem, path)
            index.setdefault(f'{croot.name}.{path.stem}', path)
    return index


def import_edges(code_roots: list[Path], pattern: re.Pattern | None, root: Path) -> list[dict]:
    """`import x` / `from x import y` edges among processor files inside the code roots."""
    index = _module_index(code_roots)
    edges: list[dict] = []
    for croot in code_roots:
        if not croot.is_dir():
            continue
        for path in sorted(croot.rglob('*.py')):
            if '__pycache__' in path.parts:
                continue
            text = path.read_text(encoding='utf-8-sig', errors='replace')
            if pattern is not None and not (pattern.search(path.name) or pattern.search(text)):
                continue
            try:
                tree = ast.parse(text, str(path))
            except SyntaxError as exc:
                edges.append({'producer': '', 'consumer': rel(path, root), 'component': '',
                              'read_path': '', 'write_path': '', 'dependency_kind': 'import',
                              'evidence_locus': f'{rel(path, root)}:0 UNPARSEABLE {exc.msg}'})
                continue
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                for name in names:
                    for candidate in (name, name.split('.')[-1]):
                        target = index.get(candidate)
                        if target is not None and target != path:
                            edges.append({'producer': rel(target, root), 'consumer': rel(path, root),
                                          'component': candidate, 'read_path': rel(target, root),
                                          'write_path': '', 'dependency_kind': 'import',
                                          'evidence_locus': f'{rel(path, root)}:{node.lineno}'})
                            break
    return edges


def declared_io_edges(code_roots: list[Path], targets: list[tuple[str, str]],
                      pattern: re.Pattern | None, series_re: re.Pattern, root: Path) -> list[dict]:
    """String literals inside processors naming chopped/data paths of the cohort."""
    edges: list[dict] = []
    wanted = {sid for _, sid in targets}
    for croot in code_roots:
        if not croot.is_dir():
            continue
        for path in sorted(croot.rglob('*.py')):
            if '__pycache__' in path.parts:
                continue
            text = path.read_text(encoding='utf-8-sig', errors='replace')
            if pattern is not None and not (pattern.search(path.name) or pattern.search(text)):
                continue
            try:
                tree = ast.parse(text, str(path))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                    continue
                literal = node.value
                if not IO_HINT.search(literal):
                    continue
                hits = {s for s in series_re.findall(literal) if s.split('-')[0] in wanted}
                hits |= {s for s in wanted if s in path.name}
                for sid in sorted(hits):
                    writing = 'chopped' in literal.lower() and 'write' in text.lower()
                    edges.append({'producer': sid, 'consumer': rel(path, root), 'component': sid,
                                  'read_path': '' if writing else literal,
                                  'write_path': literal if writing else '',
                                  'dependency_kind': 'declared_io',
                                  'evidence_locus': f'{rel(path, root)}:{node.lineno}'})
    return edges


def dryrun_edges(script: Path, root: Path) -> list[dict]:
    """Run `script` under a sys.addaudithook observer and record every in-project file open."""
    log: dict[str, set[str]] = {'reads': set(), 'writes': set()}

    def audit(event: str, args: tuple) -> None:
        if event == 'open' and args and isinstance(args[0], (str, bytes, os.PathLike)):
            try:
                path = Path(os.fsdecode(args[0])).resolve()
            except (ValueError, OSError):
                return
            mode, flags = (args + (None, None))[1:3]
            writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)))
            log['writes' if writing else 'reads'].add(str(path))

    sys.addaudithook(audit)
    runpy.run_path(str(script), run_name='__main__')
    edges: list[dict] = []
    for kind, paths in (('read', log['reads']), ('write', log['writes'])):
        for raw in sorted(paths):
            path = Path(raw)
            if not path.is_relative_to(root):
                continue
            edges.append({'producer': rel(path, root) if kind == 'read' else rel(script, root),
                          'consumer': rel(script, root) if kind == 'read' else rel(path, root),
                          'component': path.stem,
                          'read_path': rel(path, root) if kind == 'read' else '',
                          'write_path': rel(path, root) if kind == 'write' else '',
                          'dependency_kind': 'dryrun_io_trace',
                          'evidence_locus': f'{rel(script, root)}::sys.addaudithook::open:{kind}'})
    return edges


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='trace_dependencies.py', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=None, help='project root (default: cwd)')
    parser.add_argument('--registries', nargs='+', required=True)
    parser.add_argument('--series', nargs='+', required=True)
    parser.add_argument('--code-roots', nargs='*', default=[])
    parser.add_argument('--out', required=True)
    parser.add_argument('--dryrun', default=None,
                        help='python script to execute under the audit hook (dryrun_io_trace edges)')
    parser.add_argument('--kinds', nargs='*', default=None,
                        help='restrict to these dependency_kind values')
    parser.add_argument('--series-id-regex', default=DEFAULT_SERIES_RE,
                        help=f'regex recognising series ids in registry entries and literals (default {DEFAULT_SERIES_RE})')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = project_root(args.root)
    series_re = re.compile(args.series_id_regex)
    registries: dict[str, Path] = {}
    for raw in args.registries:
        path = resolve(root, raw)
        registries[module_of_registry(path)] = path
    try:
        tokens = []
        for tok in args.series:
            tokens.append('@' + str(resolve(root, tok[1:])) if tok.startswith('@') else tok)
        targets = CENSUS.resolve_targets(CENSUS.parse_series(tokens), registries)
    except (KeyError, ValueError, OSError) as exc:
        print(f'FAIL trace_dependencies: {exc}', file=sys.stderr)
        return EXIT_USAGE

    loaded = {m: CENSUS.series_map(json.loads(p.read_text(encoding='utf-8-sig')))
              for m, p in registries.items()}
    edges: list[dict] = []
    for module, sid in targets:
        entry = loaded[module].get(sid)
        if entry is None:
            print(f'FAIL trace_dependencies: {module}:{sid} not in registry', file=sys.stderr)
            return EXIT_USAGE
        chopped = registries[module].parent / 'chopped' / f'{sid}.csv'
        edges.extend(registry_edges(module, sid, entry, registries[module], chopped, series_re, root))

    code_roots = [resolve(root, r) for r in (args.code_roots or [])]
    pattern = re.compile(r'\b(?:' + '|'.join(sorted({s for _, s in targets})) + r')(?:\b|[-_])') \
        if targets else None
    if code_roots:
        edges.extend(import_edges(code_roots, pattern, root))
        edges.extend(declared_io_edges(code_roots, targets, pattern, series_re, root))

    dryrun_status = 'not_requested'
    if args.dryrun:
        script = resolve(root, args.dryrun)
        try:
            edges.extend(dryrun_edges(script, root))
            dryrun_status = 'ok'
        except Exception as exc:  # noqa: BLE001 - the traced script owns the failure
            print(f'FAIL dryrun {rel(script, root)}: {type(exc).__name__}: {exc}', file=sys.stderr)
            return EXIT_DRYRUN

    if args.kinds:
        edges = [e for e in edges if e['dependency_kind'] in set(args.kinds)]
    seen, unique = set(), []
    for edge in edges:
        key = tuple(edge[c] for c in EDGE_COLUMNS)
        if key not in seen:
            seen.add(key)
            unique.append(edge)
    out = resolve(root, args.out)
    CENSUS.cwrite(out, unique, EDGE_COLUMNS)
    counts: dict[str, int] = {}
    for edge in unique:
        counts[edge['dependency_kind']] = counts.get(edge['dependency_kind'], 0) + 1
    print(json.dumps({'edges': len(unique), 'by_kind': counts, 'series': len(targets),
                      'dryrun': dryrun_status, 'out': rel(out, root)}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
