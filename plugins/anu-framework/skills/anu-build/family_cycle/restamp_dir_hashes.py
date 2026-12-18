"""Re-stamp CYCLE_STATE artifact hashes recorded as 'MISSING' for paths that are directories.

An older hasher recorded every directory as 'MISSING'. This tool touches only artifact_hashes
entries whose value is 'MISSING' and whose path is an existing directory; it never changes a status
or a timestamp, and it writes through cycle_state's own hash-and-recheck commit (a foreign write
refuses with exit 3).

    restamp_dir_hashes.py --root <project> --family <F>/spec/FAMILY.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cycle_state as cs  # noqa: E402
from fc_common import project_root, resolve  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='restamp_dir_hashes.py', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', default=None, help='project root (default: cwd)')
    ap.add_argument('--family', required=True)
    a = ap.parse_args(argv)
    root = project_root(a.root)
    path = cs.state_path(resolve(root, a.family))
    state, refusal = cs.check_and_load(path, False, root)
    if refusal:
        print('FAIL', refusal)
        return 3
    changed = []
    for st in state['stages']:
        for key, value in list(st.get('artifact_hashes', {}).items()):
            p = resolve(root, key)
            if value == 'MISSING' and p.is_dir():
                st['artifact_hashes'][key] = cs.evidence_hash(p)
                changed.append(f"{st['stage_id']}:{key}")
    if changed:
        cs.commit(path, state)
    print(json.dumps({'restamped': changed}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
