"""Pinned cache-import / offline source loader for a family (C7). Never fetches over the network.

Every table id, series id, URL, unit text and selector comes from the family's
SOURCE_REQUESTS.json; this module holds none of them. Adapters: source_adapters.py.

    load_sources.py --spec <BUILD_CONFIG.json|SOURCE_REQUESTS.json> --mode fetch|offline|restamp --output <dir>
    load_sources.py --self-test --output <scratch dir>
    load_sources.py --fault missing_required_year|wrong_unit|changed_source_id --output <scratch dir>

--mode fetch    imports the existing hash-pinned local caches; the manifest says so.
--mode offline  requires a matching existing manifest and output hash (offline == fetched-cached).
--mode restamp  after an ADAPTER/LOADER code change: re-normalizes, and only when the normalized bytes
                are identical to the manifest's, rewrites the manifest's code hashes (every closed
                family's manifest must be restamped this way after any adapter change; a changed
                normalization refuses).
No artifact may contain a credential (C7 gate). A declared source may never be the manifest or the
normalized file this run writes (a manifest cannot be a declared source of its own spec).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_adapters import FIELDS, SourceError, normalize  # noqa: E402

CREDENTIAL_PATTERNS = [
    r'(?i)\bapi[_-]?key\b\s*[:=]\s*\S+',
    r'(?i)\bregistrationkey\b\s*[:=]\s*\S+',
    r'(?i)[?&](api_?key|apikey|key|token|registrationkey)=[^&\s"\']+',
    r'(?i)\b(password|passwd|secret|client_secret)\b\s*[:=]\s*\S+',
    r'(?i)\bbearer\s+[A-Za-z0-9._-]{16,}',
    r'(?i)(key|token|auth|credential)[^\n]{0,24}\b[0-9a-f]{32}\b',  # 32-hex agency key beside a key word
]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def manifest_digest(manifest: dict) -> str:
    """Hash every field except the self-hash."""
    return hashlib.sha256(canonical({k: v for k, v in manifest.items() if k != "manifest_sha256"})).hexdigest()


def credential_scan(label: str, text: str) -> list[dict]:
    hits = []
    for pattern in CREDENTIAL_PATTERNS:
        for match in re.finditer(pattern, text):
            hits.append({"artifact": label, "pattern": pattern,
                         "span": [match.start(), match.end()],
                         "redacted": match.group(0)[:6] + "..."})
    return hits


def load_spec(path: Path) -> tuple[dict, Path, list[dict]]:
    """Accept SOURCE_REQUESTS or a BUILD_CONFIG pointing at its source_requests."""
    path = path.resolve()
    original = path
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    allowed_write_root = config.get("allowed_write_root")
    if allowed_write_root is None and config.get("allowed_write_roots"):
        allowed_write_root = config["allowed_write_roots"][0]
    fingerprints = [{"path": path.as_posix(), "sha256": sha(path)}]
    if "source_requests" in config:
        relative = Path(config["source_requests"])
        root = Path(config.get("campaign_dir", path.resolve().parents[1]))
        path = relative if relative.is_absolute() else root / relative
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        fingerprints.append({"path": path.as_posix(), "sha256": sha(path)})
    if allowed_write_root is not None:
        config["allowed_write_root"] = allowed_write_root
    if config.get("schema_version") != 1 or not isinstance(config.get("sources"), list):
        raise SourceError(f"Unsupported spec schema in {original}")
    if len({s["source_id"] for s in config["sources"]}) != len(config["sources"]):
        raise SourceError("Duplicate source_id in spec")
    return config, Path(config.get("base_dir", path.parent)).resolve(), fingerprints


def code_hashes() -> dict:
    return {name: sha(Path(__file__).parent / name) for name in ("source_adapters.py", "load_sources.py")}


def run(spec_path: Path, mode: str, output: Path) -> dict:
    """Verify all pinned evidence before importing or validating normalized cells."""
    config, base, specs = load_spec(spec_path)
    output = output.resolve()
    allowed = Path(config.get("allowed_write_root", spec_path.resolve().parents[1])).resolve()
    if not output.is_relative_to(allowed):
        raise SourceError(f"Output outside declared allowed_write_root: {output}")
    manifest_path = output / "SOURCE_MANIFEST.json"
    data_path = output / "NORMALIZED_INPUTS.csv"
    old = None
    if mode in ("offline", "restamp"):
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("manifest_sha256") != manifest_digest(old):
            raise SourceError("Manifest hash mismatch")
        if old["spec_files"] != specs:
            raise SourceError("Frozen spec hash mismatch")
        if sha(data_path) != old["normalized_sha256"]:
            raise SourceError("Existing normalized file hash mismatch")
    rows = []
    sources = []
    own_outputs = {manifest_path.resolve(), data_path.resolve()}
    for source in config["sources"]:
        path = Path(source["path"])
        path = (path if path.is_absolute() else base / path).resolve()
        if path in own_outputs:
            raise SourceError(f"{source['source_id']}: a manifest cannot be a declared source of the "
                              f"spec that declares it ({path.name})")
        if not source.get("sha256") or sha(path) != source["sha256"]:
            raise SourceError(f"Source hash mismatch: {source['source_id']}")
        if not source.get("rights"):
            raise SourceError(f"Missing source rights declaration: {source['source_id']}")
        metadata = []
        for evidence in source.get("metadata_evidence", []):
            candidate = Path(evidence["path"])
            candidate = candidate if candidate.is_absolute() else base / candidate
            if sha(candidate) != evidence["sha256"]:
                raise SourceError(f"Metadata hash mismatch: {source['source_id']}")
            metadata.append(dict(path=candidate.resolve().as_posix(), sha256=evidence["sha256"]))
        normalized = normalize(path, source)
        rows.extend(normalized)
        sources.append(dict(source_id=source["source_id"], path=path.as_posix(), sha256=source["sha256"],
                            adapter=source["adapter"], rights=source["rights"], metadata_evidence=metadata,
                            selectors_sha256=hashlib.sha256(canonical({"selectors": source.get("selectors", [])})).hexdigest(),
                            normalized_records=len(normalized),
                            status="pinned_cache_import" if normalized else "evidence_only_not_normalized"))
    identities = [tuple(row[f] for f in FIELDS if f not in {"value", "raw_locator", "unit", "vintage"}) for row in rows]
    if len(identities) != len(set(identities)):
        raise SourceError("Duplicate global normalized identity")
    rows.sort(key=lambda row: tuple(str(row[field]) for field in FIELDS if field != "value"))
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = buffer.getvalue()
    data = payload.encode("utf-8")
    data_hash = hashlib.sha256(data).hexdigest()
    hashes = code_hashes()
    if mode == "restamp":
        if old["sources"] != sources or old["normalized_sha256"] != data_hash:
            raise SourceError("Restamp refused: the normalization changed under the new code; "
                              "this is a new freeze iteration, not a restamp")
        previous = old["code_sha256"]
        old["code_sha256"] = hashes
        old["restamps"] = old.get("restamps", []) + [
            {"restamped_utc": datetime.now(timezone.utc).isoformat(),
             "previous_code_sha256": previous, "normalized_sha256_unchanged": data_hash}]
        old["manifest_sha256"] = manifest_digest(old)
        text = json.dumps(old, indent=2, ensure_ascii=False) + "\n"
        tmp = manifest_path.with_name(manifest_path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, manifest_path)
        return dict(status="restamped", normalized_records=len(rows), normalized_sha256=data_hash,
                    code_changed=previous != hashes, credential_hits=0)
    if old is not None:
        if old["sources"] != sources or old["code_sha256"] != hashes or old["normalized_sha256"] != data_hash:
            raise SourceError("Offline source/code/normalization does not match frozen manifest")
        return dict(status="offline_verified", normalized_records=len(rows), normalized_sha256=data_hash,
                    credential_hits=0)
    if mode != "fetch":
        raise SourceError(f"Unknown mode {mode}")
    output.mkdir(parents=True, exist_ok=True)
    manifest = dict(schema_version=1, mode="pinned_cache_import_no_network",
                    created_utc=datetime.now(timezone.utc).isoformat(), spec_files=specs,
                    code_sha256=hashes, sources=sources, normalized_path=data_path.as_posix(),
                    normalized_records=len(rows), normalized_sha256=data_hash)
    manifest["manifest_sha256"] = manifest_digest(manifest)
    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    hits = credential_scan("SOURCE_MANIFEST.json", manifest_text) + credential_scan("NORMALIZED_INPUTS.csv", payload)
    if hits:
        raise SourceError(f"Credential-shaped material in an emitted artifact: {hits}")
    manifest_bytes = manifest_text.encode("utf-8")
    prior = {path: path.read_bytes() if path.exists() else None for path in (data_path, manifest_path)}
    staged = []
    replaced = []
    try:
        for destination, content in ((data_path, data), (manifest_path, manifest_bytes)):
            with tempfile.NamedTemporaryFile(dir=output, prefix=".sr-stage-", delete=False) as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
                temporary = Path(handle.name)
            staged.append(temporary)
            if temporary.read_bytes() != content:
                raise SourceError("Staged artifact bytes differ")
            if destination == manifest_path:
                candidate = json.loads(temporary.read_text(encoding="utf-8"))
                if candidate["manifest_sha256"] != manifest_digest(candidate):
                    raise SourceError("Staged manifest integrity failure")
        for destination, temporary in zip((data_path, manifest_path), staged):
            os.replace(temporary, destination)
            replaced.append(destination)
    except Exception:
        for destination in replaced:
            if prior[destination] is None:
                destination.unlink(missing_ok=True)
            else:
                with tempfile.NamedTemporaryFile(dir=output, prefix=".sr-restore-", delete=False) as handle:
                    handle.write(prior[destination])
                    restore = Path(handle.name)
                os.replace(restore, destination)
        raise
    finally:
        for temporary in staged:
            temporary.unlink(missing_ok=True)
    assert sha(data_path) == data_hash
    return dict(status="pinned_cache_import_no_network", normalized_records=len(rows),
                normalized_sha256=data_hash, credential_hits=0)


# ------------------------------------------------------------------- self-test

SELF_TEST_CSV = (
    "year,value,unit,raw_locator\n"
    "2001,10.5,index 2017=100,rowA\n"
    "2002,11.5,index 2017=100,rowB\n"
    "2003,12.5,index 2017=100,rowC\n"
)


def build_self_test(scratch: Path, fault: str | None) -> tuple[Path, Path]:
    """Write a synthetic pinned source plus its SOURCE_REQUESTS, optionally faulted."""
    if scratch.exists():
        shutil.rmtree(scratch)
    (scratch / "cache").mkdir(parents=True)
    source_file = scratch / "cache" / "selftest_series.csv"
    source_file.write_text(SELF_TEST_CSV, encoding="utf-8")
    selector = {"line_id": "SELFTEST_LINE", "table_id": "SELFTEST_TABLE", "variable": "selftest_value",
                "unit": "index 2017=100", "expected_unit_text": "index 2017=100",
                "required_years": [2001, 2002, 2003],
                "columns": {"year": "year", "value": "value", "unit": "unit", "raw_locator": "raw_locator"}}
    source = {"source_id": "SELFTEST_CSV", "path": "cache/selftest_series.csv",
              "sha256": sha(source_file), "adapter": "csv",
              "rights": "synthetic harness fixture; no external rights involved",
              "vintage": "harness self-test", "selectors": [selector]}
    if fault == "missing_required_year":
        selector["required_years"] = [2001, 2002, 2003, 2004]
    elif fault == "wrong_unit":
        selector["expected_unit_text"] = "millions of dollars"
    spec = {"schema_version": 1, "base_dir": str(scratch), "status": "HARNESS_SELF_TEST",
            "allowed_write_root": str(scratch), "sources": [source]}
    spec_path = scratch / "SOURCE_REQUESTS.json"
    spec_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return spec_path, scratch / "out"


def self_test(scratch: Path) -> dict:
    """Round-trip fetch then offline on a synthetic pinned source."""
    spec_path, out = build_self_test(scratch, None)
    fetched = run(spec_path, "fetch", out)
    offline = run(spec_path, "offline", out)
    ok = (fetched["normalized_records"] == 3 and offline["status"] == "offline_verified"
          and offline["normalized_sha256"] == fetched["normalized_sha256"])
    return {"self_test": "load_sources", "scratch": str(scratch), "fetch": fetched,
            "offline": offline, "offline_equals_fetch": ok, "status": "PASS" if ok else "FAIL"}


def fault_test(scratch: Path, fault: str) -> dict:
    """Plant one contract fault and require the loader to reject it."""
    if fault == "changed_source_id":
        spec_path, out = build_self_test(scratch, None)
        run(spec_path, "fetch", out)
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        spec["sources"][0]["source_id"] = "SELFTEST_CSV_RENAMED"
        spec_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        attempt = ("offline", spec_path, out)
    else:
        spec_path, out = build_self_test(scratch, fault)
        attempt = ("fetch", spec_path, out)
    mode, spec_path, out = attempt
    try:
        run(spec_path, mode, out)
    except SourceError as error:
        return {"fault": fault, "expected": "fail", "actual": "fail", "error": str(error)[:400]}
    except Exception as error:  # a fault must fire as a contract error, not a crash class
        return {"fault": fault, "expected": "fail", "actual": "fail",
                "error_type": type(error).__name__, "error": str(error)[:400]}
    return {"fault": fault, "expected": "fail", "actual": "pass", "error": "planted fault did NOT fire"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="load_sources.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--mode", choices=("fetch", "offline", "restamp"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--fault", choices=("missing_required_year", "wrong_unit", "changed_source_id"))
    args = parser.parse_args(argv)

    if args.self_test or args.fault:
        if not args.output:
            parser.error("--self-test/--fault need --output <scratch dir> (never a default location)")
        scratch = args.output.resolve()
        if args.fault:
            result = fault_test(scratch, args.fault)
            print(json.dumps(result, indent=2))
            return 0 if result["actual"] == "fail" else 1
        result = self_test(scratch)
        print(json.dumps(result, indent=2))
        return 0 if result["status"] == "PASS" else 1
    if not (args.spec and args.mode and args.output):
        parser.error("--spec, --mode and --output are required outside --self-test/--fault")
    try:
        print(json.dumps(run(args.spec, args.mode, args.output), indent=2))
    except SourceError as error:
        print(json.dumps({"status": "FAIL", "error": str(error)[:800]}, indent=2))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
