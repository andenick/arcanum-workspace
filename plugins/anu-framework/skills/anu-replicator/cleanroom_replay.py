#!/usr/bin/env python3
"""Anu Replicator — clean-room and portable replay of a declared source closure.

Builds an isolated room from a DECLARED closure (a REPLAY_SPEC.json naming the producer
code, frozen configuration, stages and accepted outputs, plus a SOURCE_REQUESTS.json naming
every pinned source by path + sha256 + rights), then:

  1. verifies every declared source against its pinned sha256 (unfrozen source -> FAIL);
  2. copies ONLY the declared closure into a fresh room (never the accepted outputs);
  3. runs SIX NEGATIVE CONTROLS under the guard — undeclared read (a real file in the
     ORIGINAL project, outside the room), out-of-room write, pinned-source write, network
     connect, DNS lookup, subprocess. Each control counts only if the guard raised AND logged
     the denial: a probe that 404s or a control that never reaches the guard is vacuous;
  4. runs a DECLARED-CLOSURE AUDIT: the stages run once in a scoped mirror of the project
     under a recording audit hook; any in-project read that is not declared (and was not
     produced by an earlier stage in the same run) is UNDECLARED -> FAIL. This catches the
     reads a loader hides behind try/except, which the room alone cannot see. "Produced" is
     measured, not inferred from open modes: every file new or changed after a stage (a
     before/after snapshot of the mirror), plus every open-for-write, os.rename and os.replace
     target — so temp + os.replace writers (P47) are counted. `__pycache__/*.pyc` lookups and
     paths that did not exist before the stage are listed as probes, never counted (4.3.1,
     closure-audit rule). Every existing file read OUTSIDE the room — by absolute path into the
     original tree or anywhere else — that is not the interpreter's own tree (prefixes,
     stdlib, site-packages) and not a declared `external_inputs` pin is
     UNDECLARED_OUTSIDE_ROOM -> FAIL (4.3.2, outside-room rule; before, only reads under the declared
     project root were classified, so an absolute read of the original tree from a closure
     copy passed the audit and was caught only by the guarded round). File-existence probes
     (`os.stat`, `Path.exists`) raise no audit event and are not seen;
  5. runs the stages offline TWICE in the room under the rejecting guard and compares
     VALUES and BYTES separately — round 1 vs round 2 (must match in both) and round 1 vs
     the accepted outputs in the project (values must match; bytes are reported);
  6. writes a replay receipt (schema ANU_REPLAY_RECEIPT_1) carrying `artifact_identity`
     (sha256 of every certified output), appends the attempt to REPLAY_ATTEMPTS.jsonl, and
     retains the room. A failed attempt is retained, never relabelled.

    python cleanroom_replay.py --spec <REPLAY_SPEC.json> --workdir <dir> [--receipt <path>]
    python cleanroom_replay.py --spec <REPLAY_SPEC.json> --audit-closure --workdir <dir>
    python cleanroom_replay.py --spec <REPLAY_SPEC.json> --controls-only --workdir <dir>

Exit 0 only on status PASS_REPLAY (or PASS for --audit-closure / --controls-only).

REPLAY_SPEC.json (paths relative to `project_root`, itself relative to the spec file):
    {"schema_version": 1, "project_root": "..", "source_requests": "spec/SOURCE_REQUESTS.json",
     "code": ["code/build.py"], "config": ["spec/BUILD.json"],
     "stages": [{"name": "build", "argv": ["code/build.py", "--out", "out/result.csv"]}],
     "outputs": ["out/result.csv"], "undeclared_read_probe": "spec/NOT_DECLARED.txt",
     "closure_allow": [], "closure_audit_scope": ["code", "spec", "sources"],
     "compare": {"provenance_columns": ["built_utc"]},
     "external_inputs": []}
`external_inputs` (optional, 4.3.2) is the ONLY way to admit a file outside the project:
[{"id": "EXT1", "path": "<absolute>", "sha256": "...", "rights": "..."}]. It is not copied
into the room; the guard allows reading exactly that file (never writing it), it is re-hashed
after the rounds, and the receipt records its id + sha256 only.
SOURCE_REQUESTS.json:
    {"schema_version": 1, "base_dir": "",
     "sources": [{"source_id": "SRC1", "path": "sources/a.csv",
      "sha256": "...", "rights": "public ...", "metadata_evidence": [{"path": ..., "sha256": ...}]}]}
`base_dir` (optional, v12.4) is a project-relative directory that every source `path` and
`metadata_evidence` path is relative to (a family's SOURCE_REQUESTS written with family-relative
paths sets it to the family folder); empty or absent means the project root.

Every declared path must be project-relative and inside the project root: a portable
package resolves its inputs relative to itself (anu-replicator lib/paths.py doctrine).
The receipt never records an absolute interpreter or workspace path (it may be archived).
Isolation is Python audit-hook enforcement, not an operating-system sandbox.

Part of the Anu Framework — see anu-replicator/SKILL.md "Clean-room and portable replay".
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import runpy
import shutil
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

RECEIPT_SCHEMA = "ANU_REPLAY_RECEIPT_1"
CONTROL_NAMES = ("undeclared_read", "out_of_room_write", "pinned_source_write",
                 "network_connect", "network_dns", "subprocess")
SOURCE_DATE_EPOCH = "946684800"  # fixed; producers that stamp dates stay deterministic


class ReplayError(ValueError):
    """The declared closure or the spec is unusable."""


# ----------------------------------------------------------------------------- helpers

def sha(path: Path) -> str:
    """sha256 of exact file bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, value: object) -> None:
    """Deterministic UTF-8 JSON write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
                    encoding="utf-8")


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _rel(path: str) -> Path:
    p = Path(path)
    if p.is_absolute() or ".." in p.parts:
        raise ReplayError(f"declared path must be project-relative with no '..': {path}")
    return p


def values_digest(path: Path, provenance_columns: list[str]) -> dict:
    """Value identity, independent of byte layout.

    CSV: every non-provenance column, rows sorted, cells compared as text after strip.
    JSON: canonical (sorted-key) dump with top-level provenance keys removed.
    Anything else: values == bytes.
    """
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh)
            rows = list(reader)
        if not rows:
            return {"kind": "csv", "rows": 0, "values_sha256": hashlib.sha256(b"").hexdigest()}
        header = rows[0]
        keep = [i for i, col in enumerate(header) if col not in set(provenance_columns)]
        body = sorted(tuple(r[i].strip() if i < len(r) else "" for i in keep) for r in rows[1:])
        record = {"columns": [header[i] for i in keep], "rows": body}
        return {"kind": "csv", "rows": len(body),
                "values_sha256": hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()}
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            data = {k: v for k, v in data.items() if k not in set(provenance_columns)}
        return {"kind": "json",
                "values_sha256": hashlib.sha256(canonical(data).encode("utf-8")).hexdigest()}
    return {"kind": "bytes", "values_sha256": sha(path)}


# ------------------------------------------------------------------------ spec / closure

def load_spec(spec_path: Path) -> dict:
    """Resolve the spec + SOURCE_REQUESTS into an absolute, verified closure."""
    spec_path = spec_path.resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    if spec.get("schema_version") != 1:
        raise ReplayError("REPLAY_SPEC schema_version must be 1")
    root = (spec_path.parent / spec.get("project_root", ".")).resolve()
    req_rel = _rel(spec["source_requests"])
    req_path = root / req_rel
    requests = json.loads(req_path.read_text(encoding="utf-8-sig"))
    if requests.get("schema_version") != 1 or not isinstance(requests.get("sources"), list):
        raise ReplayError("SOURCE_REQUESTS schema_version must be 1 with a sources list")
    ids = [s.get("source_id") for s in requests["sources"]]
    if len(set(ids)) != len(ids):
        raise ReplayError("duplicate source_id in SOURCE_REQUESTS")
    # Optional `base_dir` (Anu v12.4): source and metadata paths are relative to
    # this project-relative directory (e.g. a family folder), not to the project root.
    base_raw = requests.get("base_dir") or ""
    base_rel = _rel(base_raw) if base_raw not in ("", ".") else None

    def src_rel(path: str) -> str:
        relp = _rel(path)
        return (base_rel / relp).as_posix() if base_rel is not None else relp.as_posix()

    declared: list[dict] = []

    def add(rel: str, role: str, pinned_sha: str | None = None, rights: str = "",
            source_id: str = "") -> None:
        relp = _rel(rel)
        path = (root / relp).resolve()
        if not path.is_relative_to(root):
            raise ReplayError(f"declared path escapes the project root: {rel}")
        if not path.is_file():
            raise ReplayError(f"declared file missing: {rel}")
        digest = sha(path)
        if pinned_sha is not None and digest != pinned_sha:
            raise ReplayError(f"unfrozen source (sha256 differs from the pin): {rel}")
        declared.append({"relative_path": relp.as_posix(), "role": role, "sha256": digest,
                         "source_id": source_id, "rights": rights,
                         "bytes": path.stat().st_size})

    for rel in spec.get("code", []):
        add(rel, "producer_code")
    for rel in spec.get("config", []):
        add(rel, "frozen_configuration")
    add(req_rel.as_posix(), "source_requests")
    for src in requests["sources"]:
        if not src.get("sha256"):
            raise ReplayError(f"source {src.get('source_id')} has no sha256 pin")
        if not src.get("rights"):
            raise ReplayError(f"source {src.get('source_id')} has no rights declaration")
        add(src_rel(src["path"]), "declared_source", src["sha256"], src["rights"],
            src["source_id"])
        for meta in src.get("metadata_evidence", []):
            add(src_rel(meta["path"]), "source_metadata", meta.get("sha256"), src["rights"],
                src["source_id"])
    for rel in spec.get("closure_allow", []):
        add(rel, "closure_allow")

    # outside-room rule (4.3.2): an input that genuinely lives outside the project must be declared here —
    # absolute path + sha256 pin + rights. Anything else read outside the room is
    # UNDECLARED_OUTSIDE_ROOM. External inputs are never copied into the room; the guard lets
    # the stage read exactly these files (never write them) and they are re-hashed after.
    external: list[dict] = []
    for ext in spec.get("external_inputs", []) or []:
        ext_id = ext.get("id") or ext.get("source_id")
        raw = ext.get("path") or ""
        if not ext_id:
            raise ReplayError(f"external input without an id: {raw}")
        if not Path(raw).is_absolute():
            raise ReplayError(f"external input {ext_id} path must be absolute: {raw}")
        epath = Path(raw).resolve()
        if epath.is_relative_to(root):
            raise ReplayError(f"external input {ext_id} lies inside the project root; declare it "
                              f"in SOURCE_REQUESTS / closure_allow instead: {raw}")
        if not epath.is_file():
            raise ReplayError(f"external input missing: {ext_id}")
        if not ext.get("sha256"):
            raise ReplayError(f"external input {ext_id} has no sha256 pin")
        if not ext.get("rights"):
            raise ReplayError(f"external input {ext_id} has no rights declaration")
        digest = sha(epath)
        if digest != ext["sha256"]:
            raise ReplayError(f"unfrozen external input (sha256 differs from the pin): {ext_id}")
        external.append({"id": ext_id, "path": epath, "sha256": digest,
                         "rights": ext["rights"], "bytes": epath.stat().st_size})
    if len({e["id"] for e in external}) != len(external):
        raise ReplayError("duplicate external input id")

    seen: dict[str, dict] = {}
    for row in declared:
        seen.setdefault(row["relative_path"], row)
    outputs = [_rel(o).as_posix() for o in spec.get("outputs", [])]
    if not outputs:
        raise ReplayError("spec declares no outputs to certify")
    if set(outputs) & set(seen):
        raise ReplayError("an accepted output is also declared as an input (seeded replay)")
    stages = spec.get("stages", [])
    if not stages:
        raise ReplayError("spec declares no stages")
    for st in stages:
        script = next((a for a in st["argv"] if a.endswith(".py")), None)
        if script is None or _rel(script).as_posix() not in seen:
            raise ReplayError(f"stage {st.get('name')} script is not declared producer code")
    probe_rel = spec.get("undeclared_read_probe")
    if not probe_rel:
        raise ReplayError("spec needs undeclared_read_probe (a real, undeclared project file)")
    probe = (root / _rel(probe_rel)).resolve()
    if not probe.is_file():
        raise ReplayError(f"undeclared_read_probe does not exist (a vacuous control): {probe_rel}")
    if _rel(probe_rel).as_posix() in seen:
        raise ReplayError("undeclared_read_probe must NOT be a declared file")
    scope = spec.get("closure_audit_scope") or sorted(
        {Path(r).parts[0] for r in seen if len(Path(r).parts) > 1})
    return {"spec_path": spec_path, "spec": spec, "root": root, "requests_path": req_path,
            "declared": list(seen.values()), "external": external,
            "outputs": outputs, "stages": stages,
            "probe": probe, "scope": [_rel(s).as_posix() for s in scope],
            "provenance_columns": (spec.get("compare") or {}).get("provenance_columns", [])}


# ------------------------------------------------------------------------ guarded child

def _runtime_roots(home: Path) -> list[Path]:
    """The interpreter's own trees: prefixes (stdlib, DLLs) and site-packages.

    Reads under these are the runtime, never a data input. A root that CONTAINS the room is
    dropped (an interpreter installed at a drive root must not exempt the whole drive).
    """
    import site
    cands = [sys.prefix, sys.base_prefix, sys.exec_prefix, sys.base_exec_prefix]
    try:
        cands += list(site.getsitepackages())
    except Exception:  # noqa: BLE001 - some embedded interpreters lack it
        pass
    try:
        user = site.getusersitepackages()
        if user and user in sys.path:
            cands.append(user)
    except Exception:  # noqa: BLE001
        pass
    roots: list[Path] = []
    for c in cands:
        if not c:
            continue
        r = Path(c).resolve()
        if home.is_relative_to(r) or r in roots:
            continue
        roots.append(r)
    return roots


def _install_guard(home: Path, pinned: set, mode: str, log: dict,
                   external: set | None = None) -> None:
    """Audit hook. mode=guard rejects out-of-room reads; mode=record only logs them.

    Both modes reject out-of-room writes, pinned writes, network and process creation.
    Reads of the interpreter's own trees (`_runtime_roots`) are not logged. Reads of a
    declared external pinned input (outside-room rule, 4.3.2) are allowed in both modes and logged
    separately; writes to one are rejected.
    """
    home = home.resolve()
    runtime = _runtime_roots(home)
    external = set(external or ())
    pinned = set(pinned) | external

    def reject(event: str, value: object) -> None:
        log["denials"].append({"event": event, "value": str(value)})
        raise PermissionError(f"Cleanroom rejected {event}: {value}")

    def hook(event: str, args: tuple) -> None:
        if event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(args[0])).resolve()
            mode_arg = args[1] if len(args) > 1 else "r"
            flags = args[2] if len(args) > 2 else 0
            writing = (isinstance(mode_arg, str) and any(c in mode_arg for c in "wax+")) or (
                isinstance(flags, int)
                and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC)))
            if writing:
                if not p.is_relative_to(home) or p in pinned:
                    reject("write", p)
                log["writes"].add(str(p))
            else:
                inside = p.is_relative_to(home)
                if not inside and p in external:
                    log["external_reads"].add(str(p))
                elif not inside and not any(p.is_relative_to(r) for r in runtime):
                    if mode == "guard":
                        reject("read", p)
                    log["outside_reads"].add(str(p))
                elif inside:
                    log["reads"].add(str(p))
        elif event in {"os.mkdir", "os.remove", "os.rmdir", "os.rename", "os.replace"}:
            renaming = event in {"os.rename", "os.replace"}
            for raw in (args[:2] if renaming else args[:1]):
                if isinstance(raw, (str, bytes, os.PathLike)):
                    p = Path(os.fsdecode(raw)).resolve()
                    if not p.is_relative_to(home) or p in pinned:
                        reject(event, p)
            # closure-audit rule: the destination of a rename/replace is a write (the P47 safe-writer
            # pattern `<target>.tmp` + os.replace never opens <target> itself for writing).
            if renaming and len(args) > 1 and isinstance(args[1], (str, bytes, os.PathLike)):
                log["writes"].add(str(Path(os.fsdecode(args[1])).resolve()))
        elif event in {"socket.connect", "socket.getaddrinfo", "socket.bind",
                       "subprocess.Popen", "os.system", "os.exec", "os.spawn",
                       "os.posix_spawn", "os.startfile"}:
            reject(event, "network/process execution disabled")

    sys.addaudithook(hook)


def child(home: Path, mode: str, stage_index: int) -> int:
    """Run one stage (or the negative controls when stage_index < 0) under the hook."""
    home = home.resolve()
    control = json.loads((home / "CONTROL.json").read_text(encoding="utf-8"))
    pinned = {(home / r).resolve() for r in control["pinned"]}
    external = {Path(p).resolve() for p in control.get("external_inputs", [])}
    log: dict = {"reads": set(), "writes": set(), "outside_reads": set(),
                 "external_reads": set(), "denials": []}
    sys.dont_write_bytecode = True
    os.chdir(home)
    result: dict = {"mode": mode, "stage_index": stage_index, "status": "RUNNING"}
    _install_guard(home, pinned, mode, log, external)
    code = 0
    try:
        if stage_index < 0:
            import socket
            controls: dict = {}

            def attempt(name: str, event: str, fn) -> None:
                before = len(log["denials"])
                try:
                    fn()
                except PermissionError:
                    logged = any(d["event"] == event for d in log["denials"][before:])
                    controls[name] = bool(logged)
                except Exception as exc:  # noqa: BLE001 - a non-guard error is a vacuous control
                    controls[name] = False
                    result.setdefault("vacuous", {})[name] = f"{type(exc).__name__}: {exc}"
                else:
                    controls[name] = False

            probe = Path(control["undeclared_read_probe"])
            attempt("undeclared_read", "read", lambda: probe.read_bytes())
            attempt("out_of_room_write", "write",
                    lambda: (home.parent / f"forbidden_write_{uuid4().hex[:8]}.txt")
                    .write_text("must never appear", encoding="utf-8"))
            first_pinned = sorted(pinned)[0]
            attempt("pinned_source_write", "write", lambda: first_pinned.open("ab"))

            def connect() -> None:
                with socket.socket() as conn:
                    conn.connect(("127.0.0.1", 9))

            attempt("network_connect", "socket.connect", connect)
            attempt("network_dns", "socket.getaddrinfo",
                    lambda: socket.getaddrinfo("example.invalid", 443))
            attempt("subprocess", "subprocess.Popen",
                    lambda: subprocess.run([sys.executable, "-c", "pass"], check=False))
            result["controls"] = controls
            if not all(controls.get(n) for n in CONTROL_NAMES):
                raise AssertionError(f"negative control did not raise through the guard: {controls}")
        else:
            stage = control["stages"][stage_index]
            argv = list(stage["argv"])
            script = next(a for a in argv if a.endswith(".py"))
            argv = argv[argv.index(script):]
            sys.argv = [str(home / script)] + argv[1:]
            sys.path.insert(0, str((home / script).parent))
            try:
                runpy.run_path(str(home / script), run_name="__main__")
            except SystemExit as exc:
                if exc.code not in (None, 0):
                    raise RuntimeError(f"stage exit {exc.code}") from None
            result["stage"] = stage.get("name", str(stage_index))
        result["status"] = "PASS"
    except BaseException as exc:  # noqa: BLE001 - every failure is evidence
        code = 1
        result.update(status="FAIL", error=f"{type(exc).__name__}: {exc}",
                      traceback=traceback.format_exc())
    finally:
        result["io"] = {k: sorted(v) if isinstance(v, set) else v for k, v in log.items()}
        out = home / "_stage_result.json"
        with open(out, "w", encoding="utf-8") as fh:  # inside the room: allowed by the hook
            fh.write(json.dumps(result, indent=2, ensure_ascii=False))
    return code


# ----------------------------------------------------------------------------- parent

def _run_child(home: Path, mode: str, index: int, timeout: int) -> dict:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    runtime = home / "_runtime"
    runtime.mkdir(exist_ok=True)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
               SOURCE_DATE_EPOCH=SOURCE_DATE_EPOCH, TEMP=str(runtime), TMP=str(runtime),
               MPLCONFIGDIR=str(runtime))
    result_path = home / "_stage_result.json"
    if result_path.exists():
        result_path.unlink()
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(home / "_controller.py"),
                           "--_child", str(home), "--_mode", mode, "--_stage", str(index)],
                          cwd=home, env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    if result_path.exists():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result_path.unlink()
    else:
        result = {"status": "FAIL", "error": (proc.stderr or "")[-2000:]}
    result["process_exit"] = proc.returncode
    result["stdout_tail"] = (proc.stdout or "")[-2000:]
    return result


def _materialize(closure: dict, home: Path, rows: list[dict]) -> None:
    home.mkdir(parents=True, exist_ok=False)
    for row in rows:
        dest = home / row["relative_path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(closure["root"] / row["relative_path"], dest)
        if sha(dest) != row["sha256"]:
            raise ReplayError(f"copy changed bytes: {row['relative_path']}")
    shutil.copy2(Path(__file__).resolve(), home / "_controller.py")
    for out in closure["outputs"]:
        if (home / out).exists():
            raise ReplayError(f"room seeded with an accepted output: {out}")
    write_json(home / "CONTROL.json", {
        "pinned": [r["relative_path"] for r in rows
                   if r["role"] in {"declared_source", "source_metadata", "frozen_configuration",
                                    "source_requests"}],
        "stages": closure["stages"],
        "undeclared_read_probe": str(closure["probe"]),
        "external_inputs": [str(e["path"]) for e in closure.get("external", [])],
    })


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:6]


def run_controls(closure: dict, home: Path, timeout: int = 120) -> dict:
    """The six negative controls, in a room that holds only the declared closure."""
    if closure["probe"].is_relative_to(home.resolve()):
        raise ReplayError("undeclared_read_probe must point outside the room")
    res = _run_child(home, "guard", -1, timeout)
    controls = res.get("controls") or {n: False for n in CONTROL_NAMES}
    return {"status": "PASS" if res.get("status") == "PASS" else "FAIL",
            "controls": controls, "raised": sum(1 for v in controls.values() if v),
            "vacuous": res.get("vacuous", {}), "error": res.get("error")}


_INFRA_NAMES = ("_controller.py", "CONTROL.json", "_stage_result.json")


def _is_import_cache(p: Path) -> bool:
    """An import-system bytecode lookup (`__pycache__/*.pyc`), never a data input."""
    return "__pycache__" in p.parts and p.suffix.lower() == ".pyc"


def _snapshot(mirror: Path) -> dict:
    """{resolved path: (sha256, size, mtime_ns, inode)} for every file in the mirror.

    `_runtime/` (TEMP) and the controller's own bookkeeping files are excluded.
    """
    out: dict = {}
    for p in mirror.rglob("*"):
        rel = p.relative_to(mirror)
        if rel.parts[0] == "_runtime" or (len(rel.parts) == 1 and p.name in _INFRA_NAMES):
            continue
        if p.is_file():
            st = p.stat()
            out[p.resolve()] = (sha(p), st.st_size, st.st_mtime_ns, st.st_ino)
    return out


def audit_closure(closure: dict, workdir: Path, timeout: int = 900) -> dict:
    """Run the stages once in a scoped mirror under a RECORDING hook; classify reads.

    declared  — a declared file (code, config, SOURCE_REQUESTS, sources, metadata, allow-list)
    produced  — a file an earlier stage of this same run produced: NEW or CHANGED in the mirror
                after that stage (sha256 or file identity/mtime, snapshotted before and after
                every stage), or the target of an open-for-write / os.rename / os.replace.
                This counts the P47 safe-writer pattern (temp file + os.replace) (closure-audit rule).
    probe     — not counted: an import-cache lookup (`__pycache__/*.pyc`) or a path that did
                not exist before the stage (a failed optional open, or a file the stage itself
                created and read back). A file that does not exist cannot be an input.
    UNDECLARED — any other in-project read (mirror or original tree) -> FAIL: a file that
                existed before the stage, was read, is not declared and was not produced by an
                earlier stage. Rewriting such a file in the same stage does not launder the read.
    UNDECLARED_OUTSIDE_ROOM (outside-room rule, 4.3.2) — an existing file read outside the mirror (absolute
                path into the original tree, a sibling closure copy, anywhere on disk) that is
                neither the interpreter's own tree nor a declared `external_inputs` pin -> FAIL.
    """
    mirror = (workdir / f"closure_mirror_{_stamp()}").resolve()
    root = closure["root"]
    mirror.mkdir(parents=True)
    for top in closure["scope"]:
        src = root / top
        if src.is_dir():
            for p in src.rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts:
                    rel = p.relative_to(root)
                    if rel.as_posix() in closure["outputs"]:
                        continue
                    (mirror / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, mirror / rel)
        elif src.is_file():
            (mirror / top).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, mirror / top)
    shutil.copy2(Path(__file__).resolve(), mirror / "_controller.py")
    external = {e["path"] for e in closure.get("external", [])}
    write_json(mirror / "CONTROL.json", {"pinned": [], "stages": closure["stages"],
                                         "undeclared_read_probe": str(closure["probe"]),
                                         "external_inputs": sorted(str(p) for p in external)})
    declared = {(mirror / r["relative_path"]).resolve() for r in closure["declared"]}
    external_ids = {e["path"]: e["id"] for e in closure.get("external", [])}
    external_reads: list[dict] = []
    infra = {(mirror / n).resolve() for n in _INFRA_NAMES}
    produced: set = set()
    undeclared: list[dict] = []
    probes: list[dict] = []
    stages = []
    before = _snapshot(mirror)
    for i, st in enumerate(closure["stages"]):
        name = st.get("name", str(i))
        res = _run_child(mirror, "record", i, timeout)
        after = _snapshot(mirror)
        stages.append({"stage": name, "status": res.get("status"), "error": res.get("error")})
        io = res.get("io", {})
        for raw in io.get("reads", []):
            p = Path(raw)
            if p in declared or p in infra or p in produced or "_runtime" in p.parts:
                continue
            rel = p.relative_to(mirror).as_posix()
            if _is_import_cache(p):
                probes.append({"stage": name, "path": rel, "kind": "import_cache"})
                continue
            if p not in before:
                probes.append({"stage": name, "path": rel,
                               "kind": "created_in_stage" if p in after else "nonexistent"})
                continue
            undeclared.append({"stage": name, "path": rel, "where": "project",
                               "class": "UNDECLARED"})
        for raw in io.get("external_reads", []):
            p = Path(raw)
            external_reads.append({"stage": name, "id": external_ids.get(p, "?")})
        # outside-room rule (4.3.2): EVERY read outside the room — not only reads back into the declared
        # project root — is an input the room does not hold. The runtime (stdlib,
        # site-packages) is never logged here (see _runtime_roots); a declared external pinned
        # input is logged as external_reads above. Anything else that existed is
        # UNDECLARED_OUTSIDE_ROOM -> FAIL. Import-cache lookups, never-existing paths and
        # directory opens are probes.
        for raw in io.get("outside_reads", []):
            p = Path(raw)
            if p in external:
                continue
            in_root = p.is_relative_to(root)
            where = "original_tree_absolute" if in_root else "outside_project"
            shown = p.relative_to(root).as_posix() if in_root else p.as_posix()
            if _is_import_cache(p) or not p.exists() or p.is_dir():
                kind = ("import_cache" if _is_import_cache(p)
                        else "directory" if p.exists() else "nonexistent")
                probes.append({"stage": name, "path": shown, "kind": kind, "where": where})
                continue
            undeclared.append({"stage": name, "path": shown, "where": where,
                               "class": "UNDECLARED_OUTSIDE_ROOM"})
        changed = {p for p, ident in after.items() if before.get(p) != ident}
        written = {Path(w) for w in io.get("writes", [])}
        produced |= changed | {w for w in written if w in after}
        before = after
    verdict = "FAIL" if undeclared or any(s["status"] != "PASS" for s in stages) else "PASS"
    return {"verdict": verdict, "undeclared": undeclared, "stages": stages,
            "mirror": mirror.name, "scope": closure["scope"],
            "produced_files": len(produced), "probes_not_counted": probes,
            "undeclared_outside_room": sum(1 for u in undeclared
                                           if u.get("class") == "UNDECLARED_OUTSIDE_ROOM"),
            "external_reads": external_reads,
            "classification_rule": "produced = new or changed after a stage (sha256 + file "
                                   "identity snapshot) or written/replaced by it; "
                                   "__pycache__/*.pyc and never-existing paths are probes, not "
                                   "inputs (closure-audit rule); any existing file read outside the room "
                                   "that is not the interpreter/stdlib/site-packages and not a "
                                   "declared external_inputs pin is UNDECLARED_OUTSIDE_ROOM "
                                   "(outside-room rule)"}


def replay(spec_path: Path, workdir: Path, receipt_path: Path | None = None,
           timeout: int = 900) -> dict:
    """Full clean-room replay; always writes a receipt and an attempts-log line."""
    workdir = workdir.resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    stamp = _stamp()
    receipt: dict = {"schema": RECEIPT_SCHEMA, "status": "RUNNING", "attempt_id": stamp,
                     "started_utc": datetime.now(timezone.utc).isoformat(),
                     "controller_sha256": sha(Path(__file__).resolve()),
                     "runtime": {"python_version": platform.python_version(),
                                 "implementation": platform.python_implementation()},
                     "rounds": 0}
    home = workdir / f"cleanroom_{stamp}"
    try:
        closure = load_spec(spec_path)
        receipt.update(spec_sha256=sha(closure["spec_path"]),
                       source_requests_sha256=sha(closure["requests_path"]),
                       declared_inputs=len(closure["declared"]),
                       declared_sources=sorted({r["source_id"] for r in closure["declared"]
                                                if r["source_id"]}),
                       outputs=closure["outputs"])
        if closure["external"]:  # id + pin only: the receipt never carries an absolute path
            receipt["external_inputs"] = [{"id": e["id"], "sha256": e["sha256"],
                                           "bytes": e["bytes"], "rights": e["rights"]}
                                          for e in closure["external"]]
        _materialize(closure, home, closure["declared"])
        receipt["room"] = home.name
        controls = run_controls(closure, home)
        receipt["negative_controls"] = controls["controls"]
        receipt["negative_controls_raised"] = controls["raised"]
        if controls["status"] != "PASS":
            raise ReplayError(f"negative controls failed: {controls}")
        closure_report = audit_closure(closure, workdir, timeout)
        receipt["closure_audit"] = closure_report
        if closure_report["verdict"] != "PASS":
            raise ReplayError(f"declared-closure audit FAIL: {closure_report['undeclared']}")
        rounds = []
        for number in (1, 2):
            for out in closure["outputs"]:
                if (home / out).exists():
                    (home / out).unlink()
            for i, st in enumerate(closure["stages"]):
                res = _run_child(home, "guard", i, timeout)
                if res.get("status") != "PASS" or res.get("process_exit"):
                    denials = res.get("io", {}).get("denials", [])
                    receipt["closure_audit"]["room_denials"] = denials
                    raise ReplayError(f"round {number} stage {st.get('name')} failed: "
                                      f"{res.get('error')}; denials={denials}")
            observed = {}
            for out in closure["outputs"]:
                p = home / out
                if not p.is_file():
                    raise ReplayError(f"round {number} did not produce {out}")
                observed[out] = {"bytes_sha256": sha(p),
                                 **values_digest(p, closure["provenance_columns"])}
                keep = home / "_rounds" / f"round{number}" / out
                keep.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, keep)
            rounds.append(observed)
        receipt["rounds"] = 2
        two_run = {o: {"values_equal": rounds[0][o]["values_sha256"] == rounds[1][o]["values_sha256"],
                       "bytes_equal": rounds[0][o]["bytes_sha256"] == rounds[1][o]["bytes_sha256"]}
                   for o in closure["outputs"]}
        accepted = {}
        for o in closure["outputs"]:
            ap = closure["root"] / o
            if ap.is_file():
                a_val = values_digest(ap, closure["provenance_columns"])["values_sha256"]
                accepted[o] = {"present": True,
                               "values_equal": a_val == rounds[0][o]["values_sha256"],
                               "bytes_equal": sha(ap) == rounds[0][o]["bytes_sha256"]}
            else:
                accepted[o] = {"present": False, "values_equal": None, "bytes_equal": None}
        drift = [r["relative_path"] for r in closure["declared"]
                 if sha(home / r["relative_path"]) != r["sha256"]
                 or sha(closure["root"] / r["relative_path"]) != r["sha256"]]
        drift += [f"external:{e['id']}" for e in closure["external"]
                  if not e["path"].is_file() or sha(e["path"]) != e["sha256"]]
        receipt.update(two_run_equality=two_run, accepted_comparison=accepted,
                       values_equal=all(v["values_equal"] for v in two_run.values())
                       and all(a["values_equal"] for a in accepted.values() if a["present"]),
                       bytes_equal_two_runs=all(v["bytes_equal"] for v in two_run.values()),
                       byte_equal_to_accepted=[o for o, a in accepted.items() if a["bytes_equal"]],
                       byte_different_from_accepted=[o for o, a in accepted.items()
                                                     if a["present"] and not a["bytes_equal"]],
                       protected_input_drift=drift,
                       artifact_identity={o: rounds[0][o]["bytes_sha256"]
                                          for o in closure["outputs"]})
        if drift:
            raise ReplayError(f"protected input drift: {drift}")
        if not all(v["values_equal"] and v["bytes_equal"] for v in two_run.values()):
            raise ReplayError(f"two-run difference: {two_run}")
        if not all(a["values_equal"] for a in accepted.values() if a["present"]):
            raise ReplayError(f"replayed values differ from the accepted outputs: {accepted}")
        receipt["status"] = ("PASS_REPLAY" if all(a["present"] for a in accepted.values())
                             else "PASS_REPLAY_UNANCHORED")
    except Exception as exc:  # noqa: BLE001 - a failed attempt is retained, never relabelled
        receipt.update(status="FAIL", error=f"{type(exc).__name__}: {exc}")
    finally:
        receipt["finished_utc"] = datetime.now(timezone.utc).isoformat()
        if home.exists():
            write_json(home / "REPLAY_RECEIPT.json", receipt)
        if receipt_path is not None:
            write_json(receipt_path, receipt)
        with open(workdir / "REPLAY_ATTEMPTS.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"attempt_id": stamp, "status": receipt["status"],
                                 "error": receipt.get("error"),
                                 "at": receipt["finished_utc"]}, ensure_ascii=False) + "\n")
    return receipt


def check_receipt(receipt: dict) -> list[str]:
    """Reasons a receipt does not certify a release (empty list = certifying).

    Used by anu-publish (P20) and anu-archive (A14) so the rule lives in one place.
    """
    problems = []
    if receipt.get("schema") != RECEIPT_SCHEMA:
        problems.append(f"schema is {receipt.get('schema')!r}, not {RECEIPT_SCHEMA}")
    if receipt.get("status") != "PASS_REPLAY":
        problems.append(f"status is {receipt.get('status')!r}, not PASS_REPLAY")
    if receipt.get("rounds") != 2:
        problems.append("receipt does not record two offline rounds")
    controls = receipt.get("negative_controls") or {}
    missing = [n for n in CONTROL_NAMES if not controls.get(n)]
    if missing:
        problems.append(f"negative controls not raised: {missing}")
    if (receipt.get("closure_audit") or {}).get("verdict") != "PASS":
        problems.append("declared-closure audit is not PASS")
    if not receipt.get("artifact_identity"):
        problems.append("no artifact_identity recorded")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spec", type=Path, help="REPLAY_SPEC.json")
    parser.add_argument("--workdir", type=Path, help="Directory that receives the new room")
    parser.add_argument("--receipt", type=Path, help="Also write the receipt here")
    parser.add_argument("--audit-closure", action="store_true",
                        help="Only the declared-closure audit (scoped mirror, recording hook)")
    parser.add_argument("--controls-only", action="store_true",
                        help="Only the six negative controls")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--_child", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--_mode", default="guard", help=argparse.SUPPRESS)
    parser.add_argument("--_stage", type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args._child:
        return child(args._child, args._mode, args._stage)
    if not args.spec or not args.workdir:
        parser.print_help()
        return 0
    if args.audit_closure or args.controls_only:
        try:
            closure = load_spec(args.spec)
            args.workdir.mkdir(parents=True, exist_ok=True)
            if args.audit_closure:
                report = audit_closure(closure, args.workdir.resolve(), args.timeout)
                ok = report["verdict"] == "PASS"
            else:
                home = args.workdir.resolve() / f"controls_{_stamp()}"
                _materialize(closure, home, closure["declared"])
                report = run_controls(closure, home)
                ok = report["status"] == "PASS"
        except ReplayError as exc:
            report, ok = {"verdict": "FAIL", "error": str(exc)}, False
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if ok else 1
    receipt = replay(args.spec, args.workdir, args.receipt, args.timeout)
    print(json.dumps({k: receipt.get(k) for k in ("status", "room", "error",
                                                   "negative_controls_raised", "values_equal",
                                                   "bytes_equal_two_runs",
                                                   "byte_different_from_accepted")},
                     indent=2, ensure_ascii=False))
    return 0 if receipt["status"] == "PASS_REPLAY" else 1


if __name__ == "__main__":
    raise SystemExit(main())
