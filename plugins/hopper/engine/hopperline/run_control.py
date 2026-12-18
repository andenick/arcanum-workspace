"""CPU-only run receipts and conservative supervision predicates.

No process launching, killing, model imports or production-path defaults live here.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def digest(path: Path, algorithm: str = "sha256") -> str:
    h = hashlib.new(algorithm)
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path: Path, payload: dict) -> None:
    """Replace a complete flushed receipt; any write failure reaches the caller."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        # Windows readers/AV can briefly deny replace; never fall back to a
        # truncating write. Bounded retries still propagate supervisory failure.
        for attempt in range(21):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 20:
                    raise
                time.sleep(0.025)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def bind_inputs(pdfs: list[Path], manifest: Path, expected_hash: str) -> list[str]:
    """Require exact CSV path population and content keys, not a filtering hint.

    Accepts authoring CSV md5,staged or proposed CSV md5,staged_path,source_sha256.
    Relative paths are rejected to avoid dependence on a launcher's cwd.
    """
    manifest = Path(manifest)
    if digest(manifest) != expected_hash:
        raise ValueError("input manifest SHA-256 mismatch")
    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    declared = {}
    for row in rows:
        path = Path(row.get("staged_path") or row.get("staged") or "")
        key = row.get("md5", "").lower()
        if not path.is_absolute() or len(key) != 32 or any(c not in "0123456789abcdef" for c in key):
            raise ValueError("invalid manifest path or md5")
        resolved = str(path.resolve()).casefold()
        if resolved in declared or key in [r[0] for r in declared.values()]:
            raise ValueError("duplicate manifest path or key")
        declared[resolved] = (key, row.get("source_sha256"))
    actual = [str(Path(p).resolve()).casefold() for p in pdfs]
    if not rows or len(actual) != len(set(actual)) or set(actual) != set(declared):
        raise ValueError("run PDF population differs from manifest")
    keys = []
    for pdf, resolved in zip(pdfs, actual):
        key, sha = declared[resolved]
        if digest(pdf, "md5") != key or (sha and digest(pdf) != sha):
            raise ValueError(f"input content mismatch: {pdf}")
        keys.append(key)
    # Recheck the manifest after the potentially long source-byte verification.
    if digest(manifest) != expected_hash:
        raise ValueError("manifest changed during binding")
    return keys


def claim_lease(path: Path, identity: dict) -> dict:
    """Atomic exclusive creation. Existing/uncertain leases are NEVER reclaimed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(identity, stream)
        stream.flush()
        os.fsync(stream.fileno())
    return identity


def release_lease(path: Path, identity: dict) -> None:
    """Release only an unchanged own lease; owner must resolve all stale leases."""
    if json.loads(Path(path).read_text(encoding="utf-8")) != identity:
        raise RuntimeError("lease ownership changed; refusing release")
    Path(path).unlink()


def launch_holds(progress: dict, run_id: str, manifest_hash: str, *,
                 c_free: float, d_free: float, gpu_clear: bool,
                 foreign_owner: bool, lease_owned: bool, legacy_kill: bool,
                 pid_identity_matches: bool, heartbeat_fresh: bool) -> list[str]:
    """Pure fail-closed launch guard; unknown boolean evidence must be False."""
    holds = []
    if not isinstance(progress, dict) or not progress:
        holds.append("missing_or_malformed_progress")
        progress = {}
    if progress.get("run_id") != run_id:
        holds.append("wrong_run")
    if progress.get("input_manifest_sha256") != manifest_hash:
        holds.append("wrong_manifest")
    for name, ok in (("disk_c", c_free >= 20), ("disk_d", d_free >= 80),
                     ("gpu_clear", gpu_clear is True), ("foreign_owner", foreign_owner is False),
                     ("lease", lease_owned is True), ("pid_start_identity", pid_identity_matches is True),
                     ("heartbeat", heartbeat_fresh is True), ("legacy_kill", legacy_kill is False)):
        if not ok:
            holds.append(name)
    return holds


def arm_launch_claim(lease_path: Path, identity: dict, readiness_path: Path,
                     expected_code_hashes: dict, guard_evidence: dict,
                     *, explicit_arm: bool = False) -> dict:
    """Claim a one-launch transaction, never spawn or remove a brake.

    The authorized caller supplies fresh resource/process evidence (including
    current legacy-kill policy across all environment scopes), then owns a single
    launch and its exit receipt. Crash/uncertainty requires manual lease recovery.
    This launch lease is distinct from observer and engine leases.
    """
    import psutil
    if explicit_arm is not True:
        raise ValueError("explicit arm is required")
    ready = json.loads(Path(readiness_path).read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc).timestamp()
    age = now - datetime.fromisoformat(ready["heartbeat_utc"]).timestamp()
    observer = ready["observer_identity"]
    observer_lease = Path(ready["observer_lease_path"])
    if json.loads(observer_lease.read_text(encoding="utf-8")) != observer:
        raise ValueError("observer lease identity mismatch")
    started = datetime.fromisoformat(observer["process_start_utc"]).timestamp()
    if (ready.get("ready") is not True or ready.get("observer_alive") is not True
            or ready.get("observer_mode") != "observe_only" or not 0 <= age <= 120
            or ready.get("run_id") != identity["run_id"]
            or ready.get("input_manifest_sha256") != identity["input_manifest_sha256"]
            or abs(psutil.Process(observer["pid"]).create_time() - started) >= 0.001):
        raise ValueError("observer readiness/identity mismatch or stale receipt")
    if not expected_code_hashes or ready.get("code_hashes") != expected_code_hashes:
        raise ValueError("observer code pins differ")
    if any(digest(Path(p)) != sha for p, sha in expected_code_hashes.items()):
        raise ValueError("control code changed after review")
    # A resource preflight must be recent, explicit and checked before claiming.
    evidence = dict(guard_evidence)
    evidence_age = now - datetime.fromisoformat(evidence.pop("observed_utc")).timestamp()
    if not 0 <= evidence_age <= 30:
        raise ValueError("resource preflight stale")
    holds = launch_holds(evidence.pop("progress"), identity["run_id"],
                         identity["input_manifest_sha256"], **evidence)
    if holds:
        raise ValueError("launch blocked: " + ",".join(holds))
    return claim_lease(lease_path, identity)


def validate_artifacts(floor: Path, manifests: list, expected_keys: list[str]) -> dict:
    """Count exact nonempty assembled artifacts; bounded mechanical proof only."""
    from engine.validate import validate_doc
    expected = set(expected_keys)
    failures, checked = [], []
    keys = [m.md5 for m in manifests]
    if not expected or len(keys) != len(set(keys)) or set(keys) != expected:
        failures.append("expected_key_population")
    outputs = (Path(floor) / "Outputs").resolve()
    for m in manifests:
        try:
            root = (outputs / m.doc_id).resolve()
            if root.parent != outputs:
                raise ValueError("artifact path escapes Outputs")
            mp, cp, md = root / "manifest.json", root / "content_list.json", root / (m.doc_id + ".md")
            stored = json.loads(mp.read_text(encoding="utf-8"))
            blocks = json.loads(cp.read_text(encoding="utf-8"))
            derived = root / ("hdarp" if (root / "hdarp").is_dir() else "artifacts")
            groups = [list(derived.glob("FULL_TEXT_chunks_*.md")),
                      list((derived / "CSV_Tables").glob("*")),
                      list((derived / "equations").glob("equations_chunks_*.tex")),
                      list((derived / "figures").glob("figures_chunks_*.md"))]
            structural = validate_doc(derived)
            if (stored.get("md5") != m.md5 or stored.get("doc_id") != m.doc_id
                    or stored.get("status") != "ASSEMBLED" or m.status != "ASSEMBLED"
                    or not isinstance(blocks, list) or not blocks or not md.read_text(encoding="utf-8").strip()
                    or stored.get("stats", {}).get("n_blocks") != len(blocks)
                    or structural.get("ok") is not True or structural.get("chunks", 0) <= 0
                    or not all(groups) or any(not p.is_file() or not p.stat().st_size for g in groups for p in g)):
                raise ValueError("missing, empty or inconsistent assembled artifacts")
            checked.append({"md5": m.md5, "doc_id": m.doc_id, "root": str(root),
                            "structural_validation": structural,
                            "files": {str(p.relative_to(root)): digest(p)
                                      for p in [mp, cp, md] + [p for g in groups for p in g]}})
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            failures.append(f"{m.doc_id}: {exc}")
    return {"expected_count": len(expected_keys), "validated_count": len(checked),
            "failures": failures, "artifacts": checked,
            "passed": not failures and len(checked) == len(expected_keys)}


def verify_completion_proof(progress: dict) -> bool:
    """Recheck the run's exact keyed artifacts, never trust count-only claims."""
    from types import SimpleNamespace
    try:
        proof = progress["artifact_validation"]
        keys = progress["input_keys"]
        count = progress["input_count"]
        entries = proof["artifacts"]
        if (type(count) is not int or count <= 0 or len(keys) != count or len(set(keys)) != count
                or progress.get("active_owned_workers") != [] or progress.get("terminal_exceptions") != []
                or progress.get("error_count") != 0 or proof.get("passed") is not True
                or proof.get("failures") != [] or proof.get("expected_count") != count
                or proof.get("validated_count") != count or len(entries) != count):
            return False
        outputs = Path(progress["output_root"]).resolve()
        manifests = []
        for entry in entries:
            root = Path(entry["root"]).resolve()
            if root.parent != outputs or root.name != entry["doc_id"]:
                return False
            for relative, sha in entry["files"].items():
                file = (root / relative).resolve()
                if not file.is_relative_to(root) or digest(file) != sha:
                    return False
            manifests.append(SimpleNamespace(md5=entry["md5"],doc_id=entry["doc_id"],status="ASSEMBLED"))
        fresh = validate_artifacts(outputs.parent, manifests, keys)
        return fresh["passed"] and fresh["artifacts"] == entries
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        return False


class Progress:
    """Run-bound receipt. Initial, phase and final writes are never throttled."""

    def __init__(self, path: Path, run_id: str, manifest_hash: str | None, count: int):
        import psutil  # CPU process identity only; failure must stop supervised use.
        started = datetime.fromtimestamp(psutil.Process(os.getpid()).create_time(), timezone.utc).isoformat()
        self.path = Path(path)
        self.data = dict(schema_version=1, run_id=run_id, input_manifest_sha256=manifest_hash,
                         input_count=count, pid=os.getpid(), process_start_utc=started,
                         phase="init", status="initializing", heartbeat_utc=utc_now(),
                         last_completed_doc=None, pass_counts={"extract": 0, "describe": 0, "assemble": 0,
                                                               "quarantined": 0}, error_count=0,
                         terminal_reason=None, actual_model_identity=None)
        self.data["terminal_exceptions"] = []
        self.write()

    def write(self, **changes) -> None:
        self.data.update(changes)
        self.data["heartbeat_utc"] = utc_now()
        atomic_json(self.path, self.data)

    def completed(self, stage: str, doc_id: str) -> None:
        self.data["pass_counts"][stage] += 1
        self.write(last_completed_doc=doc_id)
