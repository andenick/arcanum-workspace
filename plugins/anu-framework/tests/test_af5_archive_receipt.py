#!/usr/bin/env python3
"""Anu v12.4 — anu-archive replay receipt + artifact_identity.

The archive carries the clean-room replay receipt under validation/ and records it in
MANIFEST.json with `artifact_identity` (sha256 of every certified artifact, and whether the
archived bytes are those bytes). A14: receipt present, hash-matched, certifying (absent ->
WARN). A15: an archived copy of a certified artifact that carries other bytes FAILs.

Fixtures are synthetic and built in tmp_path.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE.parents[0]
IMPL = WS / "skills" / "anu-archive" / "generate_archive_package.py"
CONTROLS = ("undeclared_read", "out_of_room_write", "pinned_source_write",
            "network_connect", "network_dns", "subprocess")


def _load():
    spec = importlib.util.spec_from_file_location("af5_archive", IMPL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load()


def _project(tmp_path: Path) -> tuple[Path, str]:
    proj = tmp_path / "SynArc"
    (proj / "Technical" / "reference-replicator" / "data").mkdir(parents=True)
    (proj / "Technical" / "series_registry.json").write_text(
        json.dumps({"project": "SynArc", "series": {}}), encoding="utf-8")
    out = proj / "Technical" / "reference-replicator" / "data" / "result.csv"
    out.write_text("year,value\n2001,3.0\n", encoding="utf-8")
    (proj / "Technical" / "reference-replicator" / "replicate.py").write_text("print('x')\n",
                                                                        encoding="utf-8")
    return proj, hashlib.sha256(out.read_bytes()).hexdigest()


def _receipt(tmp_path: Path, digest: str, status: str = "PASS_REPLAY") -> Path:
    r = {"schema": "ANU_REPLAY_RECEIPT_1", "status": status, "attempt_id": "20260922_000000_abc123",
         "rounds": 2, "negative_controls": {n: True for n in CONTROLS},
         "closure_audit": {"verdict": "PASS"}, "artifact_identity": {"data/result.csv": digest}}
    path = tmp_path / f"REPLAY_RECEIPT_{status}.json"
    path.write_text(json.dumps(r, indent=2), encoding="utf-8")
    return path


def test_manifest_records_receipt_and_artifact_identity(tmp_path: Path):
    proj, digest = _project(tmp_path)
    archive, manifest = A.build_archive(proj, "0.1", _receipt(tmp_path, digest))
    rr = manifest["replay_receipt"]
    assert rr["path"] == "validation/REPLAY_RECEIPT.json" and rr["certifying"] is True
    ai = manifest["artifact_identity"]
    assert ai["certified_count"] == 1 and len(ai["identity_sha256"]) == 64
    assert ai["artifacts"][0]["archived"] == "matches"
    failures, warnings = A.validate_archive(archive)
    assert not [f for f in failures if f.startswith(("A14", "A15"))], failures
    assert not [w for w in warnings if w.startswith("A14")]


def test_tampered_certified_artifact_fails_A15(tmp_path: Path):
    proj, digest = _project(tmp_path)
    archive, _ = A.build_archive(proj, "0.1", _receipt(tmp_path, digest))
    (archive / "code" / "data" / "result.csv").write_text("year,value\n2001,99\n",
                                                          encoding="utf-8")
    failures, _ = A.validate_archive(archive)
    assert any(f.startswith("A15") for f in failures), failures


def test_non_certifying_receipt_fails_A14_and_absent_warns(tmp_path: Path):
    proj, digest = _project(tmp_path)
    archive, manifest = A.build_archive(proj, "0.1", _receipt(tmp_path, digest, "FAIL"))
    assert manifest["replay_receipt"]["certifying"] is False
    failures, _ = A.validate_archive(archive)
    assert any(f.startswith("A14") and "PASS_REPLAY" in f for f in failures), failures
    archive2, manifest2 = A.build_archive(proj, "0.2")
    assert "replay_receipt" not in manifest2
    _, warnings = A.validate_archive(archive2)
    assert any(w.startswith("A14") for w in warnings)
