"""Per-family CYCLE_STATE.json writer — the single writer of a family's cycle state.

Stages are C1..C21 (the canonical family cycle, docs/ANU_FAMILY_CYCLE_STANDARD.md).
Terminal statuses: done | deferred-with-evidence | impossible-with-proof | cancelled.

Hash-and-recheck: every write re-reads the file and recomputes the digest recorded at the last
write (`sha256_of_previous_write`, taken over the on-disk bytes with that field set to 64 zeros);
a foreign edit - content or formatting - refuses the write with exit 3 unless --force-merge says
the merge is already done.

Gate discipline (exit 4, a gate refusal - lessons: a lost lane's claim that did not reproduce; a
terminal bookkeeping state cannot convert an absence into a product; residuals that vanish between
handoffs):
  * `done` is refused when any --evidence path is absent (recorded as MISSING) unless
    --allow-missing-evidence names why the absence is the evidence;
  * `deferred-with-evidence` and `impossible-with-proof` need at least one existing evidence path;
  * C21 `done` is refused while any of C1..C20 is not terminal.
Directories are hashed as `dir:<sha256 of the sorted relpath\\tsha256 manifest>`, never MISSING;
the state file itself (and lock/tmp siblings) is left out of a directory manifest - a hash cannot
cover itself, so evidence `spec/` stays re-verifiable after later state writes.

ITERATION_LOG single writer: lanes stage rows in `spec/ITERATION_STAGED/<lane>.jsonl`; only the
orchestrator runs --iterlog-append, which allocates the next free IT-NNNN id under
hash-and-recheck and an exclusive lock, so concurrent lanes can never collide on ids.

Usage
    cycle_state.py --root <project> --family F/spec/FAMILY.json --init
    cycle_state.py --root <project> --family F/spec/FAMILY.json --stage C7 --status done \
        --evidence a.json b.csv --gate-result "loaders=3/3 faults fired; offline==fetched"
    cycle_state.py --root <project> --family F/spec/FAMILY.json --show
    cycle_state.py --root <project> --family F/spec/FAMILY.json --iterlog-append staged.jsonl
Exit codes
    0 ok · 2 usage/IO error · 3 foreign write detected · 4 gate refusal
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fc_common import (STAGES, jwrite_bytes, project_root, rel, resolve,  # noqa: E402
                       sha_bytes, sha_file)

STATUSES = ['pending', 'in_progress', 'done', 'deferred-with-evidence',
            'impossible-with-proof', 'cancelled']
TERMINAL = {'done', 'deferred-with-evidence', 'impossible-with-proof', 'cancelled'}
EXIT_USAGE = 2
EXIT_FOREIGN_WRITE = 3
EXIT_GATE = 4
PLACEHOLDER = '0' * 64
# A hash cannot cover itself: an evidence directory that holds the state file (e.g. spec/) is
# hashed without it, or the recorded hash would be stale at the very next write.
SELF_EXCLUDE = frozenset({'CYCLE_STATE.json', 'CYCLE_STATE.json.tmp', 'CYCLE_STATE.json.lock',
                          'ITERATION_LOG.jsonl.lock', 'ITERATION_LOG.jsonl.tmp'})


def evidence_hash(path: Path) -> str:
    return sha_file(path, SELF_EXCLUDE)


class ForeignWrite(RuntimeError):
    """The file changed between the read and the write (a second writer is live)."""


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


class _Lock:
    """Exclusive create-lock beside a file; refuses after `timeout` seconds."""

    def __init__(self, target: Path, timeout: float = 10.0) -> None:
        self.path = target.with_name(target.name + '.lock')
        self.timeout = timeout
        self.fd = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                if time.monotonic() > deadline:
                    raise ForeignWrite(f'lock held: {self.path.as_posix()} (another writer)')
                time.sleep(0.05)

    def __exit__(self, *exc) -> None:
        if self.fd is not None:
            os.close(self.fd)
        self.path.unlink(missing_ok=True)


def iterlog_append(log_path: Path, row: dict) -> str:
    """Append one row to ITERATION_LOG.jsonl with the next free IT-NNNN id (single writer)."""
    with _Lock(log_path):
        before = sha_file(log_path)
        lines = [ln for ln in log_path.read_text(encoding='utf-8').splitlines() if ln.strip()] \
            if log_path.is_file() else []
        used = set()
        for ln in lines:
            try:
                used.add(json.loads(ln).get('iteration_id', ''))
            except json.JSONDecodeError:
                continue
        n = len(lines) + 1
        while f'IT-{n:04d}' in used:
            n += 1
        row = {**row, 'iteration_id': f'IT-{n:04d}'}
        if sha_file(log_path) != before:
            raise ForeignWrite('ITERATION_LOG changed during append (foreign writer)')
        payload = ''.join(ln + '\n' for ln in lines) + json.dumps(row, ensure_ascii=False) + '\n'
        jwrite_bytes(log_path, payload.encode('utf-8'))
        return row['iteration_id']


def serialize(state: dict, digest: str) -> bytes:
    """Canonical bytes of the state with `sha256_of_previous_write` set to `digest`."""
    body = {k: (digest if k == 'sha256_of_previous_write' else v) for k, v in state.items()}
    if 'sha256_of_previous_write' not in body:
        body['sha256_of_previous_write'] = digest
    text = json.dumps(body, ensure_ascii=False, indent=2) + '\n'
    json.loads(text)
    return text.encode('utf-8')


def state_path(family_json: Path) -> Path:
    """FAMILY.json lives in <F>/spec/; CYCLE_STATE.json is its sibling."""
    return family_json.parent / 'CYCLE_STATE.json'


def blank_state(family: dict) -> dict:
    return {'family_id': family.get('family_id', ''), 'plan': family.get('plan', ''),
            'state_row': family.get('item_row', ''), 'writer': 'orchestrator',
            'sha256_of_previous_write': '',
            'stages': [{'stage_id': s, 'status': 'pending', 'started_utc': '', 'closed_utc': '',
                        'gate_evidence_paths': [], 'gate_result': '', 'artifact_hashes': {},
                        'blocked_on': '', 'iteration_refs': []} for s in STAGES]}


def check_and_load(path: Path, force: bool, root: Path | None = None) -> tuple[dict, str | None]:
    """Re-read the file and recompute the digest recorded at the last write."""
    raw = path.read_bytes()
    state = json.loads(raw.decode('utf-8-sig'))
    recorded = state.get('sha256_of_previous_write', '')
    actual = sha_bytes(serialize(state, PLACEHOLDER))
    where = rel(path, root) if root else path.as_posix()
    if recorded != actual and not force:
        return state, (f'Foreign write detected on {where}: recorded '
                       f'{(recorded or "<none>")[:16]}… but the file now hashes to {actual[:16]}…. '
                       f'Re-read and merge, then pass --force-merge.')
    if recorded == actual and raw != serialize(state, recorded) and not force:
        # same content, different bytes: someone rewrote the file (formatting, encoding, BOM)
        return state, (f'Foreign write detected on {where}: the content digest matches but the bytes '
                       f'are not the canonical serialization (a formatting/encoding rewrite). '
                       f'Re-read and merge, then pass --force-merge.')
    return state, None


def commit(path: Path, state: dict) -> str:
    """Stamp the content digest into the file and write it atomically."""
    digest = sha_bytes(serialize(state, PLACEHOLDER))
    jwrite_bytes(path, serialize(state, digest))
    state['sha256_of_previous_write'] = digest
    return digest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='cycle_state.py', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--root', default=None, help='project root (default: cwd)')
    parser.add_argument('--family', required=True, help='path to the family FAMILY.json')
    parser.add_argument('--init', action='store_true', help='create spec/CYCLE_STATE.json (C1..C21 pending)')
    parser.add_argument('--stage', choices=STAGES, help='stage to update')
    parser.add_argument('--status', choices=STATUSES, help='new status for --stage')
    parser.add_argument('--evidence', nargs='*', default=None, metavar='PATH',
                        help='gate evidence paths (hashed into artifact_hashes)')
    parser.add_argument('--gate-result', default=None, help='gate verdict text (state counts, not adjectives)')
    parser.add_argument('--blocked-on', default=None)
    parser.add_argument('--iteration-ref', nargs='*', default=None)
    parser.add_argument('--show', action='store_true', help='print the current state')
    parser.add_argument('--force-merge', action='store_true',
                        help='write despite a foreign-write hash mismatch (merge already done)')
    parser.add_argument('--allow-missing-evidence', default=None, metavar='REASON',
                        help='permit `done` with an absent evidence path; the reason is appended to gate_result')
    parser.add_argument('--iterlog-append', metavar='ROW_JSON_FILE',
                        help='append each JSON row of this file (one per line) to spec/ITERATION_LOG.jsonl '
                             'with orchestrator-allocated IT-NNNN ids (single writer)')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = project_root(args.root)
    family_json = resolve(root, args.family)
    if not family_json.is_file():
        print(f'FAIL cycle_state: no FAMILY.json at {rel(family_json, root)}', file=sys.stderr)
        return EXIT_USAGE
    family = json.loads(family_json.read_text(encoding='utf-8-sig'))
    path = state_path(family_json)

    if args.iterlog_append:
        staged = resolve(root, args.iterlog_append)
        ids = []
        try:
            for ln in staged.read_text(encoding='utf-8').splitlines():
                if ln.strip():
                    row = json.loads(ln)
                    row.pop('iteration_id', None)
                    ids.append(iterlog_append(family_json.parent / 'ITERATION_LOG.jsonl', row))
        except ForeignWrite as exc:
            print(f'FAIL {exc}', file=sys.stderr)
            return EXIT_FOREIGN_WRITE
        print(json.dumps({'action': 'iterlog-append', 'appended': ids}))
        return 0

    if args.init:
        if path.is_file():
            state, refusal = check_and_load(path, args.force_merge, root)
            if refusal:
                print(f'FAIL {refusal}', file=sys.stderr)
                return EXIT_FOREIGN_WRITE
            print(json.dumps({'action': 'init', 'result': 'already_initialized',
                              'path': rel(path, root), 'stages': len(state['stages'])}))
            return 0
        state = blank_state(family)
        digest = commit(path, state)
        print(json.dumps({'action': 'init', 'path': rel(path, root), 'stages': len(state['stages']),
                          'sha256': digest}))
        return 0

    if not path.is_file():
        print(f'FAIL cycle_state: {rel(path, root)} does not exist; run --init first', file=sys.stderr)
        return EXIT_USAGE
    state, refusal = check_and_load(path, args.force_merge, root)
    if refusal:
        print(f'FAIL {refusal}', file=sys.stderr)
        return EXIT_FOREIGN_WRITE

    if args.show or not args.stage:
        summary = {'family_id': state.get('family_id'), 'state_row': state.get('state_row'),
                   'path': rel(path, root),
                   'terminal': sum(1 for s in state['stages'] if s['status'] in TERMINAL),
                   'total': len(state['stages']),
                   'stages': {s['stage_id']: s['status'] for s in state['stages']}}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    if not args.status:
        print('FAIL cycle_state: --stage requires --status', file=sys.stderr)
        return EXIT_USAGE
    row = next((s for s in state['stages'] if s['stage_id'] == args.stage), None)
    if row is None:
        print(f'FAIL cycle_state: unknown stage {args.stage}', file=sys.stderr)
        return EXIT_USAGE

    paths, hashes = None, None
    if args.evidence is not None:
        paths, hashes = [], {}
        for raw in args.evidence:
            candidate = resolve(root, raw)
            paths.append(rel(candidate, root))
            hashes[rel(candidate, root)] = evidence_hash(candidate) or 'MISSING'
    # ---- gate discipline ----------------------------------------------------------------
    missing = sorted(k for k, v in (hashes or {}).items() if v == 'MISSING')
    if args.status == 'done' and missing and not args.allow_missing_evidence:
        print(f'FAIL gate: {args.stage} done with absent evidence {missing}; an absence is not a '
              f'product (pass --allow-missing-evidence "<reason>" only when the absence IS the evidence)',
              file=sys.stderr)
        return EXIT_GATE
    if args.status in ('deferred-with-evidence', 'impossible-with-proof'):
        present = [k for k, v in (hashes or {}).items() if v != 'MISSING']
        if not present:
            print(f'FAIL gate: {args.status} needs at least one existing --evidence path', file=sys.stderr)
            return EXIT_GATE
    if args.stage == 'C21' and args.status == 'done':
        open_stages = [s['stage_id'] for s in state['stages']
                       if s['stage_id'] != 'C21' and s['status'] not in TERMINAL]
        if open_stages:
            print(f'FAIL gate: C21 cannot close while {open_stages} are not terminal', file=sys.stderr)
            return EXIT_GATE

    stamp = now_utc()
    if args.status == 'in_progress' and not row['started_utc']:
        row['started_utc'] = stamp
    if args.status in TERMINAL:
        if not row['started_utc']:
            row['started_utc'] = stamp
        row['closed_utc'] = stamp
    else:
        row['closed_utc'] = ''
    row['status'] = args.status
    if args.gate_result is not None:
        row['gate_result'] = args.gate_result
    if missing and args.allow_missing_evidence:
        row['gate_result'] = (row['gate_result'] + ' | ' if row['gate_result'] else '') + \
            f'absent evidence accepted: {args.allow_missing_evidence}'
    if args.blocked_on is not None:
        row['blocked_on'] = args.blocked_on
    if args.iteration_ref is not None:
        row['iteration_refs'] = list(args.iteration_ref)
    if paths is not None:
        row['gate_evidence_paths'] = paths
        row['artifact_hashes'] = hashes
    digest = commit(path, state)
    print(json.dumps({'action': 'stage', 'stage': args.stage, 'status': args.status,
                      'path': rel(path, root), 'sha256': digest,
                      'terminal': sum(1 for s in state['stages'] if s['status'] in TERMINAL),
                      'total': len(state['stages'])}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
