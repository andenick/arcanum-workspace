#!/usr/bin/env python3
"""
prepareHDARP v6.0 Engine — State-Aware Preparation for HDARP
==============================================================

Four-phase computational engine for PDF preparation:
  Phase 1 (diagnose):  Inventory, classify docs, detect failure modes
  Phase 2 (remediate): Fix manifests, phantoms, chunk mismatches, catalog gaps
  Phase 3 (prepare):   Chunk new PDFs, assign batches, update state
  Phase 4 (verify):    Cross-check all artifacts, generate report

Canonical Location: ${CLAUDE_PLUGIN_ROOT}/scripts/preparehdarp_v6_engine.py

Usage:
    python preparehdarp_v6_engine.py diagnose  --project-root PATH --batch-state PATH --scope SCOPE --output MANIFEST.json
    python preparehdarp_v6_engine.py remediate --manifest MANIFEST.json [--dry-run]
    python preparehdarp_v6_engine.py prepare   --manifest MANIFEST.json --splitter-path PATH
    python preparehdarp_v6_engine.py verify    --manifest MANIFEST.json --output REPORT.md
    python preparehdarp_v6_engine.py full      --project-root PATH --batch-state PATH --scope SCOPE

Author: HDARP suite maintainers
Version: 1.0.0
Date: 2026-04-27
"""

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Ensure stdout/stderr can emit non-ASCII (Cyrillic, etc.) on Windows
# without UnicodeEncodeError on cp1252 consoles.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, OSError):
    pass


# =============================================================================
# CONSTANTS
# =============================================================================

DOC_STATES = [
    "CLEAN_PREPARED",
    "STALE_MANIFEST",
    "CHUNK_MISMATCH",
    "PHANTOM_PENDING",
    "NEEDS_PREPARATION",
    "PREFLIGHT_DEFERRED",
    "QUARANTINED",
    "DUPLICATE",
    "IN_PROGRESS_PARTIAL",
    "ALREADY_PROCESSED",
]

STATUS_RANK = {
    "DEPRECATED": 0, "EMPTY": 0, "SKIPPED": 1,
    "PENDING": 2, "DEFERRED_TO_OCR": 3, "PREPARED": 4,
    "BLOCKED": 4, "SPECIAL": 4, "IN_PROGRESS": 5,
    "PARTIAL_DEFERRED": 5, "COMPLETE": 6, "VERIFIED": 7, "ARCHIVED": 8,
}

TERMINAL_STATES = {"COMPLETE", "VERIFIED", "ARCHIVED"}
ACTIVE_STATES = {"IN_PROGRESS", "PARTIAL_DEFERRED"}
SKIP_STATES = TERMINAL_STATES | ACTIVE_STATES | {"DEFERRED_TO_OCR", "BLOCKED", "DEPRECATED", "SKIPPED", "SPECIAL", "EMPTY"}

CONTENT_FILTER_KEYWORDS = {
    "marxist_heterodox": ["hilferding", "marx", "marxian", "finance capital", "grundrisse", "kapital", "accumulation of capital"],
    "bank_crisis_narrative": ["panic of", "too big to fail", "collapse of", "financial crisis", "meltdown", "banking crisis"],
    "historical_bank_regulation": ["postmodern bank", "deposit insurance", "bank regulation", "banking act of"],
    "complexity_abm": ["agent-based", "complexity and the economy", "emergent macroeconomics", "end of theory"],
}

LIBGEN_OPAQUE_PATTERN = re.compile(r"^XXXX_")
MIN_PDF_SIZE_KB = 10


# =============================================================================
# HELPERS
# =============================================================================

def ts() -> str:
    return datetime.now().isoformat()


def file_size_mb(path: str) -> float:
    return os.path.getsize(path) / (1024 * 1024)


def file_size_kb(path: str) -> float:
    return os.path.getsize(path) / 1024


def md5_hash(path: str, first_n_bytes: int = 8192) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        h.update(f.read(first_n_bytes))
    return h.hexdigest()


def safe_read_json(path: str) -> Optional[Dict]:
    # utf-8-sig tolerates files written with a BOM (some PowerShell/legacy
    # writers add one) and is identical to utf-8 for BOM-less files.
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def safe_write_json(path: str, data: Dict, backup: bool = True):
    if backup and os.path.exists(path):
        bak = f"{path}.bak_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        shutil.copy2(path, bak)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except Exception as e:
        print(f"ERROR writing {path}: {e}")
        if os.path.exists(tmp) and not os.path.exists(path):
            print("Recovering: renaming .tmp to target")
            os.rename(tmp, path)
        elif not os.path.exists(path) and backup:
            print("CRITICAL: Target file lost. Check backups.")
        raise


def lock_acquire(state_path: str, agent_id: str = "preparehdarp_v6", timeout: int = 60) -> bool:
    lock_path = state_path + ".lock"
    if os.path.exists(lock_path):
        age = time.time() - os.path.getmtime(lock_path)
        if age < timeout:
            print(f"WARNING: Lock file exists ({age:.0f}s old). Another agent may be writing.")
            time.sleep(30)
            if os.path.exists(lock_path):
                age2 = time.time() - os.path.getmtime(lock_path)
                if age2 < timeout:
                    print("ERROR: Lock still held after 30s wait. Aborting.")
                    return False
    with open(lock_path, "w") as f:
        f.write(json.dumps({"agent": agent_id, "acquired": ts()}))
    return True


def lock_release(state_path: str):
    lock_path = state_path + ".lock"
    if os.path.exists(lock_path):
        os.remove(lock_path)


def parse_scope(scope_str: str) -> Dict[str, Any]:
    """Parse scope string into structured scope dict."""
    if not scope_str:
        return {"type": "smart_default"}
    if scope_str.isdigit():
        return {"type": "count", "count": int(scope_str)}
    if scope_str.startswith("wave="):
        waves = [w.strip() for w in scope_str.split("=", 1)[1].split(",")]
        return {"type": "wave", "waves": waves}
    if scope_str.startswith("batch="):
        batch_spec = scope_str.split("=", 1)[1]
        if "-" in batch_spec:
            parts = batch_spec.split("-")
            return {"type": "batch_range", "start": parts[0], "end": parts[1]}
        return {"type": "batch", "batch_id": batch_spec}
    if scope_str.startswith("folder="):
        return {"type": "folder", "folder": scope_str.split("=", 1)[1]}
    return {"type": "smart_default"}


def matches_content_filter(filename: str, size_mb: float = 0, pages: int = 0) -> Optional[str]:
    """Check if a filename matches any content-filter preflight pattern."""
    lower = filename.lower()
    for rule_name, keywords in CONTENT_FILTER_KEYWORDS.items():
        for kw in keywords:
            if kw in lower:
                return rule_name
    if LIBGEN_OPAQUE_PATTERN.match(filename) and size_mb > 5 and pages > 50:
        return "libgen_opaque"
    return None


# =============================================================================
# PHASE 1: DIAGNOSE
# =============================================================================

def diagnose(project_root: str, batch_state_path: str, scope: Dict,
             catalog_path: Optional[str] = None, output_path: Optional[str] = None) -> Dict:
    """Build complete inventory, classify documents, detect failure modes."""
    print(f"\n{'='*70}")
    print("PHASE 1: DISCOVERY + DIAGNOSIS")
    print(f"{'='*70}\n")

    result = {
        "phase": "diagnose",
        "timestamp": ts(),
        "project_root": project_root,
        "batch_state_path": batch_state_path,
        "scope": scope,
        "documents": {},
        "failure_modes": {},
        "summary": {},
    }

    # Load BATCH_STATE
    batch_state = safe_read_json(batch_state_path)
    if not batch_state:
        print(f"ERROR: Cannot read BATCH_STATE.json at {batch_state_path}")
        result["error"] = "Cannot read BATCH_STATE.json"
        _write_manifest(result, output_path)
        return result

    batches = batch_state.get("batches", {})
    print(f"Loaded BATCH_STATE: {len(batches)} batches")

    # Load catalog
    catalog_entries = _load_catalog(project_root, catalog_path)
    print(f"Loaded catalog: {len(catalog_entries)} entries")

    # Discover HDARP_Processing directories
    hdarp_dir = os.path.join(project_root, "Technical", "HDARP_Processing")
    hdarp_docs = {}
    if os.path.isdir(hdarp_dir):
        for entry in os.scandir(hdarp_dir):
            if entry.is_dir() and not entry.name.startswith(("_", ".")):
                hdarp_docs[entry.name] = entry.path

    print(f"Found {len(hdarp_docs)} HDARP_Processing document directories")

    # Load batch plan CSV for resolving PENDING batches without document lists
    batch_plan_docs = _load_batch_plan(project_root)

    # Build batch-to-doc mapping from BATCH_STATE
    batch_doc_map = {}
    doc_batch_map = {}
    for bid, bdata in batches.items():
        raw_docs = bdata.get("documents")
        if isinstance(raw_docs, list) and raw_docs:
            docs_list = raw_docs
        elif bid in batch_plan_docs:
            docs_list = batch_plan_docs[bid]
        else:
            docs_list = []
        wave = bdata.get("wave", "UNASSIGNED")
        status = bdata.get("status", "UNKNOWN")
        batch_doc_map[bid] = {
            "status": status,
            "wave": wave,
            "docs": docs_list,
            "total_chunks": bdata.get("total_chunks", 0),
            "total_documents": bdata.get("total_documents", 0),
        }
        for doc in docs_list:
            doc_id = doc if isinstance(doc, str) else doc.get("document_id", str(doc))
            doc_batch_map[doc_id] = bid

    # Scope filtering
    in_scope_batches = _filter_batches_by_scope(batch_doc_map, scope)
    print(f"Scope filter: {len(in_scope_batches)} batches in scope")

    # Classify each document
    fm_counts = {f"FM-{i:02d}": 0 for i in range(1, 16)}
    doc_classifications = {}

    for bid in sorted(in_scope_batches):
        binfo = batch_doc_map[bid]
        bstatus = binfo["status"]

        # Get document list
        docs_list = binfo["docs"]
        if not docs_list:
            # Phantom batch check (FM-04): only phantom if no documents AND no total_documents
            total_docs = binfo.get("total_documents", 0)
            if bstatus == "PENDING" and total_docs == 0 and binfo.get("total_chunks", 0) == 0:
                doc_classifications[f"__phantom__{bid}"] = {
                    "batch_id": bid,
                    "state": "PHANTOM_PENDING",
                    "wave": binfo["wave"],
                    "reason": "No documents in batch entry and total_documents=0",
                }
                fm_counts["FM-04"] += 1
            elif bstatus == "PENDING" and total_docs > 0:
                doc_classifications[f"__unresolved__{bid}"] = {
                    "batch_id": bid,
                    "state": "NEEDS_PREPARATION",
                    "wave": binfo["wave"],
                    "reason": f"PENDING with total_documents={total_docs} but no document list (batch plan lookup failed)",
                    "total_chunks": binfo.get("total_chunks", 0),
                }
            continue

        if bstatus in TERMINAL_STATES:
            for doc in docs_list:
                doc_id = doc if isinstance(doc, str) else doc.get("document_id", str(doc))
                doc_classifications[doc_id] = {
                    "batch_id": bid,
                    "state": "ALREADY_PROCESSED",
                    "batch_status": bstatus,
                    "wave": binfo["wave"],
                }
            continue

        if bstatus in ACTIVE_STATES:
            for doc in docs_list:
                doc_id = doc if isinstance(doc, str) else doc.get("document_id", str(doc))
                doc_classifications[doc_id] = {
                    "batch_id": bid,
                    "state": "IN_PROGRESS_PARTIAL",
                    "batch_status": bstatus,
                    "wave": binfo["wave"],
                }
            continue

        if bstatus == "DEFERRED_TO_OCR":
            for doc in docs_list:
                doc_id = doc if isinstance(doc, str) else doc.get("document_id", str(doc))
                doc_classifications[doc_id] = {
                    "batch_id": bid,
                    "state": "ALREADY_PROCESSED",
                    "batch_status": bstatus,
                    "wave": binfo["wave"],
                }
            continue

        # PENDING or PREPARED — need deeper inspection
        for doc in docs_list:
            if isinstance(doc, str):
                doc_id = doc
                doc_source_path = None
            else:
                # Some batches use 'doc_id', others use 'document_id'.
                doc_id = doc.get("document_id") or doc.get("doc_id") or str(doc)
                doc_source_path = doc.get("source_path")

            # Resolve source_path relative to project root for existence check
            resolved_source = None
            if doc_source_path:
                candidate = doc_source_path
                if not os.path.isabs(candidate):
                    candidate = os.path.join(project_root, candidate)
                if os.path.exists(candidate):
                    resolved_source = candidate

            cls = _classify_document(doc_id, bid, bstatus, binfo["wave"],
                                     hdarp_docs, project_root, fm_counts,
                                     source_path=resolved_source)
            if doc_source_path:
                cls["source_path"] = doc_source_path
            doc_classifications[doc_id] = cls

    # Also check for unassigned docs in HDARP_Processing not in any batch
    known_doc_ids = set(doc_classifications.keys())
    for doc_name, doc_path in hdarp_docs.items():
        if doc_name not in known_doc_ids and doc_name not in doc_batch_map:
            chunks_dir = os.path.join(doc_path, "chunks")
            if os.path.isdir(chunks_dir) and _count_chunk_pdfs(chunks_dir) > 0:
                doc_classifications[doc_name] = {
                    "batch_id": None,
                    "state": "STALE_MANIFEST",
                    "wave": "UNASSIGNED",
                    "reason": "Has chunks but no BATCH_STATE entry",
                }
                fm_counts["FM-03"] += 1

    # Summarize
    state_counts = {}
    for cls in doc_classifications.values():
        s = cls["state"]
        state_counts[s] = state_counts.get(s, 0) + 1

    result["documents"] = doc_classifications
    result["failure_modes"] = {k: v for k, v in fm_counts.items() if v > 0}
    result["summary"] = {
        "total_documents_scanned": len(doc_classifications),
        "state_distribution": state_counts,
        "failure_modes_detected": sum(1 for v in fm_counts.values() if v > 0),
        "batches_in_scope": len(in_scope_batches),
    }

    print(f"\nClassification Summary:")
    for state, count in sorted(state_counts.items()):
        print(f"  {state}: {count}")
    print(f"\nFailure modes detected:")
    for fm, count in sorted(fm_counts.items()):
        if count > 0:
            print(f"  {fm}: {count}")

    _write_manifest(result, output_path)
    return result


def _classify_document(doc_id: str, batch_id: str, batch_status: str, wave: str,
                       hdarp_docs: Dict, project_root: str, fm_counts: Dict,
                       source_path: Optional[str] = None) -> Dict:
    """Classify a single document into one of 10 states.

    source_path: absolute path to source PDF if known (from batch plan).
    If provided and the file exists, the doc is eligible for re-preparation
    even when no HDARP_Processing directory exists.
    """
    base = {"batch_id": batch_id, "wave": wave}
    doc_path = hdarp_docs.get(doc_id)

    # No HDARP_Processing directory at all
    if not doc_path or not os.path.isdir(doc_path):
        # If we know the source PDF still exists, this is recoverable —
        # the chunks were likely cleaned up and we need to re-chunk.
        if source_path and os.path.exists(source_path):
            base["state"] = "NEEDS_PREPARATION"
            base["reason"] = (
                "Source PDF exists; chunks missing on disk — "
                f"re-prepare (batch_status={batch_status})"
            )
            return base
        if batch_status == "PENDING":
            base["state"] = "NEEDS_PREPARATION"
            base["reason"] = "PENDING, no HDARP_Processing directory"
            return base
        base["state"] = "PHANTOM_PENDING"
        base["reason"] = "No directory and not PENDING (no source PDF found)"
        fm_counts["FM-04"] += 1
        return base

    chunks_dir = os.path.join(doc_path, "chunks")
    manifest_path = os.path.join(doc_path, "manifest.json")
    chunk_count = _count_chunk_pdfs(chunks_dir) if os.path.isdir(chunks_dir) else 0
    manifest = safe_read_json(manifest_path)

    # No chunks on disk
    if chunk_count == 0:
        if batch_status == "PREPARED":
            base["state"] = "CHUNK_MISMATCH"
            base["reason"] = "PREPARED but no chunk files on disk"
            fm_counts["FM-03"] += 1
            return base
        base["state"] = "NEEDS_PREPARATION"
        base["reason"] = "Directory exists but no chunks"
        return base

    # Chunks exist — check manifest
    if not manifest:
        base["state"] = "STALE_MANIFEST"
        base["reason"] = "Chunks exist but manifest missing or unreadable"
        base["chunk_count"] = chunk_count
        fm_counts["FM-01"] += 1
        return base

    manifest_version = manifest.get("hdarp_version", "unknown")
    manifest_chunks = manifest.get("chunks_created", 0)

    # Check chunk count mismatch (FM-03)
    if abs(chunk_count - manifest_chunks) > 0:
        # Check for bisected chunks (FM-14)
        bisected = _count_bisected_chunks(chunks_dir)
        if bisected > 0 and chunk_count == manifest_chunks + bisected:
            fm_counts["FM-14"] += 1
            base["bisected_chunks"] = bisected
        else:
            base["state"] = "CHUNK_MISMATCH"
            base["reason"] = f"Manifest says {manifest_chunks} chunks, filesystem has {chunk_count}"
            base["manifest_chunks"] = manifest_chunks
            base["actual_chunks"] = chunk_count
            fm_counts["FM-03"] += 1
            return base

    # Check manifest version (FM-01)
    if manifest_version != "6.0":
        base["state"] = "STALE_MANIFEST"
        base["reason"] = f"Manifest version {manifest_version}, expected 6.0"
        base["manifest_version"] = manifest_version
        base["chunk_count"] = chunk_count
        fm_counts["FM-01"] += 1
        return base

    # Check 2-digit numbering (FM-15)
    if chunk_count >= 100:
        two_digit = _has_two_digit_chunks(chunks_dir)
        if two_digit:
            fm_counts["FM-15"] += 1
            base["two_digit_chunks"] = True

    # Check for oversized single pages (FM-07)
    oversized = _count_oversized_chunks(manifest)
    if oversized > 0:
        fm_counts["FM-07"] += 1
        base["oversized_single_pages"] = oversized

    # Check content filter (FM-10)
    filter_match = matches_content_filter(doc_id)
    if filter_match and batch_status == "PREPARED":
        fm_counts["FM-10"] += 1
        base["state"] = "PREFLIGHT_DEFERRED"
        base["reason"] = f"Retroactive content-filter match: {filter_match}"
        base["content_filter_rule"] = filter_match
        return base

    # All checks passed
    base["state"] = "CLEAN_PREPARED"
    base["chunk_count"] = chunk_count
    base["manifest_version"] = manifest_version
    return base


def _filter_batches_by_scope(batch_doc_map: Dict, scope: Dict) -> Set[str]:
    """Return set of batch IDs matching the scope."""
    all_ids = set(batch_doc_map.keys())
    scope_type = scope.get("type", "smart_default")

    if scope_type == "smart_default":
        return all_ids

    if scope_type == "wave":
        waves = set(scope["waves"])
        return {bid for bid, b in batch_doc_map.items() if b.get("wave") in waves}

    if scope_type == "batch":
        bid = scope["batch_id"]
        return {bid} if bid in all_ids else set()

    if scope_type == "batch_range":
        start_num = _batch_num(scope["start"])
        end_num = _batch_num(scope["end"])
        return {bid for bid in all_ids if start_num <= _batch_num(bid) <= end_num}

    if scope_type == "count":
        # First N PENDING batches
        pending = sorted([bid for bid, b in batch_doc_map.items() if b["status"] == "PENDING"],
                         key=_batch_num)
        return set(pending[:scope["count"]])

    return all_ids


def _batch_num(bid: str) -> int:
    m = re.search(r"(\d+)", bid)
    return int(m.group(1)) if m else 0


def _count_chunk_pdfs(chunks_dir: str) -> int:
    if not os.path.isdir(chunks_dir):
        return 0
    return sum(1 for f in os.listdir(chunks_dir) if f.endswith(".pdf"))


def _count_bisected_chunks(chunks_dir: str) -> int:
    if not os.path.isdir(chunks_dir):
        return 0
    return sum(1 for f in os.listdir(chunks_dir)
               if f.endswith(".pdf") and re.search(r"_chunk_\d+_[a-z]+\.pdf$", f))


def _has_two_digit_chunks(chunks_dir: str) -> bool:
    for f in os.listdir(chunks_dir):
        m = re.match(r".*_chunk_(\d+)\.pdf$", f)
        if m and int(m.group(1)) >= 100 and len(m.group(1)) <= 2:
            return True
    return False


def _count_oversized_chunks(manifest: Dict) -> int:
    count = 0
    for chunk in manifest.get("chunks", []):
        if isinstance(chunk, dict) and chunk.get("status") == "OVERSIZED_SINGLE_PAGE":
            count += 1
    return count


def _load_catalog(project_root: str, catalog_path: Optional[str] = None) -> Dict[str, Dict]:
    """Load HDARP_MASTER_CATALOG.csv into a dict keyed by document_id."""
    paths_to_try = []
    if catalog_path:
        paths_to_try.append(catalog_path)
    paths_to_try.extend([
        os.path.join(project_root, "Technical", "Catalogs", "HDARP_MASTER_CATALOG.csv"),
        os.path.join(project_root, "Technical", "HDARP_MASTER_CATALOG.csv"),
        os.path.join(project_root, "Technical", "HDARP_Processing", "HDARP_MASTER_CATALOG.csv"),
    ])

    for p in paths_to_try:
        if os.path.exists(p):
            entries = {}
            try:
                with open(p, "r", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        doc_id = row.get("document_id", "").strip()
                        if doc_id:
                            entries[doc_id] = row
            except Exception:
                continue
            return entries
    return {}


def _load_batch_plan(project_root: str) -> Dict[str, List]:
    """Load HDARP_BATCH_PLAN_v2.csv to resolve batch→document mappings."""
    plan_paths = [
        os.path.join(project_root, "Technical", "HDARP_Processing", "HDARP_BATCH_PLAN_v2.csv"),
        os.path.join(project_root, "Technical", "HDARP_Processing", "HDARP_BATCH_PLAN.csv"),
    ]
    for p in plan_paths:
        if os.path.exists(p):
            batch_docs: Dict[str, List] = {}
            try:
                with open(p, "r", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        bid = row.get("batch_id", "").strip()
                        doc_id = row.get("document_id", "").strip()
                        source = row.get("source_path", "").strip()
                        if bid and doc_id:
                            if bid not in batch_docs:
                                batch_docs[bid] = []
                            # Only add unique doc_id per batch (large docs span multiple rows)
                            existing_ids = [d if isinstance(d, str) else d.get("document_id", "") for d in batch_docs[bid]]
                            if doc_id not in existing_ids:
                                batch_docs[bid].append({
                                    "document_id": doc_id,
                                    "source_path": source,
                                    "pages": int(row.get("pages", 0) or 0),
                                })
                print(f"Loaded batch plan: {len(batch_docs)} batches with document assignments")
                return batch_docs
            except Exception as e:
                print(f"WARNING: Failed to read batch plan {p}: {e}")
    print("No batch plan CSV found — PENDING batches without document lists will be unresolvable")
    return {}


def _write_manifest(result: Dict, output_path: Optional[str]):
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
        print(f"\nManifest written to: {output_path}")


# =============================================================================
# PHASE 2: REMEDIATE
# =============================================================================

def remediate(manifest_path: str, dry_run: bool = False) -> Dict:
    """Apply remediations for detected failure modes."""
    print(f"\n{'='*70}")
    print(f"PHASE 2: REMEDIATION {'(DRY RUN)' if dry_run else ''}")
    print(f"{'='*70}\n")

    manifest = safe_read_json(manifest_path)
    if not manifest:
        print("ERROR: Cannot read preparation manifest")
        return {"error": "Cannot read manifest"}

    project_root = manifest["project_root"]
    batch_state_path = manifest["batch_state_path"]
    docs = manifest.get("documents", {})
    actions = []

    # Load BATCH_STATE for modifications
    batch_state = safe_read_json(batch_state_path)
    if not batch_state:
        print("ERROR: Cannot read BATCH_STATE.json")
        return {"error": "Cannot read BATCH_STATE"}

    # Load batch plan for promotion logic
    batch_plan_docs = _load_batch_plan(project_root)

    state_modified = False
    catalog_rows_to_add = []

    for doc_id, cls in docs.items():
        state = cls["state"]

        # FM-01: Stale manifest → upgrade
        if state == "STALE_MANIFEST":
            hdarp_path = os.path.join(project_root, "Technical", "HDARP_Processing", doc_id)
            mpath = os.path.join(hdarp_path, "manifest.json")
            if os.path.exists(mpath):
                action = f"FM-01: Upgrade manifest for {doc_id} ({cls.get('manifest_version', '?')} -> 6.0)"
                if not dry_run:
                    _upgrade_manifest(mpath)
                actions.append(action)

        # FM-03: Chunk mismatch
        elif state == "CHUNK_MISMATCH":
            actual = cls.get("actual_chunks", 0)
            manifest_count = cls.get("manifest_chunks", 0)
            if actual > manifest_count:
                action = f"FM-03: Update manifest chunk count for {doc_id} ({manifest_count} -> {actual})"
                if not dry_run:
                    hdarp_path = os.path.join(project_root, "Technical", "HDARP_Processing", doc_id)
                    mpath = os.path.join(hdarp_path, "manifest.json")
                    _fix_chunk_count(mpath, actual)
                actions.append(action)
            elif actual < manifest_count and actual > 0:
                action = f"FM-03: Chunk deficit for {doc_id} ({actual} < {manifest_count}), demoting to PENDING for rechunk"
                if not dry_run:
                    bid = cls.get("batch_id")
                    if bid and bid in batch_state.get("batches", {}):
                        batch_state["batches"][bid]["status"] = "PENDING"
                        state_modified = True
                actions.append(action)
            elif actual == 0:
                action = f"FM-03: No chunks for {doc_id}, marking NEEDS_PREPARATION"
                cls["state"] = "NEEDS_PREPARATION"
                actions.append(action)

        # FM-04: Phantom PENDING
        elif state == "PHANTOM_PENDING":
            bid = cls.get("batch_id")
            if bid and bid in batch_state.get("batches", {}):
                action = f"FM-04: Deprecate phantom batch {bid}"
                if not dry_run:
                    batch_state["batches"][bid]["status"] = "DEPRECATED"
                    batch_state["batches"][bid]["notes"] = (
                        batch_state["batches"][bid].get("notes", "") +
                        f" | phantom_cleanup_v6.0 {ts()}"
                    ).strip(" |")
                    state_modified = True
                actions.append(action)

        # FM-10: Retroactive content-filter match
        elif state == "PREFLIGHT_DEFERRED":
            bid = cls.get("batch_id")
            rule = cls.get("content_filter_rule", "unknown")
            action = f"FM-10: Defer {doc_id} to OCR queue (rule: {rule})"
            if not dry_run and bid and bid in batch_state.get("batches", {}):
                batch_state["batches"][bid]["status"] = "DEFERRED_TO_OCR"
                ocr_queue = batch_state.setdefault("ocr_pending_queue", [])
                ocr_queue.append({
                    "doc_id": doc_id,
                    "batch_id": bid,
                    "reason": f"retroactive_preflight:{rule}",
                    "added": ts(),
                })
                state_modified = True
            actions.append(action)

    # FM-05: Catalog backfill
    catalog_entries = _load_catalog(project_root)
    backfill_count = 0
    for doc_id, cls in docs.items():
        if cls["state"] in ("CLEAN_PREPARED", "STALE_MANIFEST") and doc_id not in catalog_entries:
            if not doc_id.startswith("__phantom__"):
                backfill_count += 1
                hdarp_path = os.path.join(project_root, "Technical", "HDARP_Processing", doc_id)
                mpath = os.path.join(hdarp_path, "manifest.json")
                m = safe_read_json(mpath)
                catalog_rows_to_add.append({
                    "document_id": doc_id,
                    "batch_id": cls.get("batch_id", ""),
                    "hdarp_status": "PREPARED",
                    "category": "",
                    "source_path": m.get("source_pdf", "") if m else "",
                    "total_pages": m.get("total_pages", 0) if m else 0,
                    "total_size_mb": m.get("source_size_mb", 0) if m else 0,
                    "density_category": m.get("density_category", "") if m else "",
                    "chunk_count": m.get("chunks_created", 0) if m else 0,
                    "chunks_complete": 0,
                    "quality_score": "",
                    "tables_extracted": "",
                    "equations_extracted": "",
                    "figures_extracted": "",
                    "preparation_date": m.get("preparation_date", ts()) if m else ts(),
                    "processing_date": "",
                    "completion_date": "",
                    "processing_agent": "",
                    "notes": "backfill_v6.0",
                })

    if backfill_count > 0:
        actions.append(f"FM-05: Backfill {backfill_count} catalog rows")
        if not dry_run:
            _append_catalog_rows(project_root, catalog_rows_to_add)

    # FM-08: Stale next_to_process
    current_ntp = batch_state.get("next_to_process", "")
    if current_ntp:
        ntp_batch = batch_state.get("batches", {}).get(current_ntp, {})
        ntp_status = ntp_batch.get("status", "UNKNOWN")
        if ntp_status not in ("PENDING", "PREPARED"):
            # Recompute
            new_ntp = _find_next_prepared(batch_state, manifest.get("scope", {}))
            if new_ntp and new_ntp != current_ntp:
                action = f"FM-08: Update stale next_to_process ({current_ntp} [{ntp_status}] -> {new_ntp})"
                if not dry_run:
                    batch_state["next_to_process"] = new_ntp
                    state_modified = True
                actions.append(action)

    # Reclassify remediated docs BEFORE batch promotion
    for doc_id, cls in docs.items():
        if cls["state"] == "STALE_MANIFEST":
            cls["state"] = "CLEAN_PREPARED"
            cls["remediated"] = True
        elif cls["state"] == "CHUNK_MISMATCH" and cls.get("actual_chunks", 0) > cls.get("manifest_chunks", 0):
            cls["state"] = "CLEAN_PREPARED"
            cls["remediated"] = True

    # Promote PENDING batches to PREPARED (runs AFTER reclassification)
    # Build set of doc_ids confirmed as CLEAN_PREPARED
    clean_doc_ids = {doc_id for doc_id, cls in docs.items() if cls["state"] == "CLEAN_PREPARED"}

    # Check each in-scope PENDING batch: if ALL its documents are clean, promote
    hdarp_dir = os.path.join(project_root, "Technical", "HDARP_Processing")
    for bid in list(batch_state.get("batches", {}).keys()):
        bdata = batch_state["batches"][bid]
        if bdata.get("status") != "PENDING":
            continue
        bwave = bdata.get("wave", "")
        # Only promote batches whose wave is in scope
        scope_waves = manifest.get("scope", {}).get("waves", [])
        if scope_waves and bwave not in scope_waves:
            continue

        # Check if this batch's documents have chunks on disk
        raw_docs = bdata.get("documents")
        if isinstance(raw_docs, list) and raw_docs:
            batch_doc_ids = [d if isinstance(d, str) else d.get("document_id", "") for d in raw_docs]
        elif bid in batch_plan_docs:
            batch_doc_ids = [d["document_id"] if isinstance(d, dict) else d for d in batch_plan_docs.get(bid, [])]
        else:
            batch_doc_ids = []

        if not batch_doc_ids:
            continue

        # A batch is promotable if ALL its docs are confirmed CLEAN_PREPARED
        # OR if all docs have chunks on disk (for multi-batch docs)
        all_ready = True
        for did in batch_doc_ids:
            if did in clean_doc_ids:
                continue
            # Check filesystem directly for multi-batch docs
            doc_dir = os.path.join(hdarp_dir, did)
            chunks_dir = os.path.join(doc_dir, "chunks")
            if os.path.isdir(chunks_dir) and _count_chunk_pdfs(chunks_dir) > 0:
                continue
            all_ready = False
            break

        if all_ready:
            action = f"PROMOTE: {bid} PENDING -> PREPARED (docs verified on disk)"
            if not dry_run:
                bdata["status"] = "PREPARED"
                bdata["prepared_date"] = ts()
                state_modified = True
            actions.append(action)

    # Write modified BATCH_STATE
    if state_modified and not dry_run:
        if lock_acquire(batch_state_path):
            batch_state["last_updated"] = ts()
            safe_write_json(batch_state_path, batch_state)
            lock_release(batch_state_path)
            print(f"BATCH_STATE.json updated with {sum(1 for a in actions if not a.startswith('FM-05'))} changes")
        else:
            print("WARNING: Could not acquire lock on BATCH_STATE.json")

    # Update manifest with remediation results
    manifest["remediation"] = {
        "timestamp": ts(),
        "dry_run": dry_run,
        "actions": actions,
        "total_actions": len(actions),
    }

    safe_write_json(manifest_path, manifest, backup=False)

    print(f"\nRemediation actions: {len(actions)}")
    for a in actions[:20]:
        print(f"  {a}")
    if len(actions) > 20:
        print(f"  ... and {len(actions) - 20} more")

    return manifest


def _upgrade_manifest(manifest_path: str):
    m = safe_read_json(manifest_path)
    if not m:
        return
    old_version = m.get("hdarp_version", "unknown")
    shutil.copy2(manifest_path, f"{manifest_path}.bak_v{old_version}")
    m["hdarp_version"] = "6.0"
    m.setdefault("chunk_numbering", "2-digit")
    m.setdefault("content_filter_checked", False)
    m.setdefault("preparation_agent", f"upgraded_from_{old_version}")
    m.setdefault("catalog_entry_created", True)
    m.setdefault("batch_state_updated", True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)


def _fix_chunk_count(manifest_path: str, actual_count: int):
    m = safe_read_json(manifest_path)
    if not m:
        return
    m["chunks_created"] = actual_count
    m["chunk_count_fixed"] = True
    m["chunk_count_fixed_date"] = ts()
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)


def _find_next_prepared(batch_state: Dict, scope: Dict) -> Optional[str]:
    batches = batch_state.get("batches", {})
    candidates = []
    for bid, b in batches.items():
        if b.get("status") == "PREPARED":
            candidates.append(bid)
    if not candidates:
        for bid, b in batches.items():
            if b.get("status") == "PENDING":
                candidates.append(bid)
    if candidates:
        return sorted(candidates, key=_batch_num)[0]
    return None


def _append_catalog_rows(project_root: str, rows: List[Dict]):
    """Append rows to HDARP_MASTER_CATALOG.csv."""
    paths_to_try = [
        os.path.join(project_root, "Technical", "Catalogs", "HDARP_MASTER_CATALOG.csv"),
        os.path.join(project_root, "Technical", "HDARP_MASTER_CATALOG.csv"),
        os.path.join(project_root, "Technical", "HDARP_Processing", "HDARP_MASTER_CATALOG.csv"),
    ]
    target = None
    for p in paths_to_try:
        if os.path.exists(p):
            target = p
            break
    if not target:
        target = paths_to_try[0]
        os.makedirs(os.path.dirname(target), exist_ok=True)

    if not rows:
        return

    fieldnames = list(rows[0].keys())
    file_exists = os.path.exists(target)

    if file_exists:
        shutil.copy2(target, f"{target}.bak_{datetime.now().strftime('%Y%m%d_%H%M%S')}")

    mode = "a" if file_exists else "w"
    with open(target, mode, newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)

    print(f"  Appended {len(rows)} rows to {target}")


# =============================================================================
# PHASE 3: PREPARE
# =============================================================================

def prepare(manifest_path: str, splitter_path: str) -> Dict:
    """Chunk new PDFs, assign batches, update BATCH_STATE and catalog."""
    print(f"\n{'='*70}")
    print("PHASE 3: PREPARATION")
    print(f"{'='*70}\n")

    manifest = safe_read_json(manifest_path)
    if not manifest:
        print("ERROR: Cannot read preparation manifest")
        return {"error": "Cannot read manifest"}

    project_root = manifest["project_root"]
    batch_state_path = manifest["batch_state_path"]
    docs = manifest.get("documents", {})

    # Filter to NEEDS_PREPARATION only
    to_prepare = {doc_id: cls for doc_id, cls in docs.items()
                  if cls["state"] == "NEEDS_PREPARATION"}

    if not to_prepare:
        print("Nothing to prepare — all documents are already in a known state.")
        manifest["preparation"] = {"timestamp": ts(), "documents_prepared": 0}
        safe_write_json(manifest_path, manifest, backup=False)
        return manifest

    print(f"Documents to prepare: {len(to_prepare)}")

    # Load BATCH_STATE
    batch_state = safe_read_json(batch_state_path)
    if not batch_state:
        print("ERROR: Cannot read BATCH_STATE.json")
        return {"error": "Cannot read BATCH_STATE"}

    hdarp_dir = os.path.join(project_root, "Technical", "HDARP_Processing")
    os.makedirs(hdarp_dir, exist_ok=True)

    # Find source PDFs for each document
    source_map = _find_source_pdfs(project_root, to_prepare)
    if not source_map:
        print("WARNING: No source PDFs found for any document to prepare")
        return manifest

    print(f"Found source PDFs for {len(source_map)} documents")

    # Pre-flight checks
    prepared_docs = []
    deferred_docs = []
    quarantined_docs = []

    for doc_id, source_pdf in sorted(source_map.items()):
        size_kb = file_size_kb(source_pdf)

        # FM-13: Corrupted/tiny PDF
        if size_kb < MIN_PDF_SIZE_KB:
            quarantined_docs.append((doc_id, source_pdf, f"Too small: {size_kb:.1f} KB"))
            continue

        # Check PDF readability
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(source_pdf)
            pages = len(reader.pages)
            if pages == 0:
                quarantined_docs.append((doc_id, source_pdf, "0 pages"))
                continue
        except Exception as e:
            quarantined_docs.append((doc_id, source_pdf, f"Unreadable: {str(e)[:80]}"))
            continue

        # Content-filter preflight
        size_mb = size_kb / 1024
        filter_match = matches_content_filter(doc_id, size_mb, pages)
        if filter_match:
            deferred_docs.append((doc_id, source_pdf, filter_match, pages))
            continue

        prepared_docs.append((doc_id, source_pdf, pages))

    print(f"  Ready to chunk: {len(prepared_docs)}")
    print(f"  Content-filter deferred: {len(deferred_docs)}")
    print(f"  Quarantined: {len(quarantined_docs)}")

    # Chunk each document
    chunked_results = []
    for doc_id, source_pdf, pages in prepared_docs:
        doc_dir = os.path.join(hdarp_dir, doc_id)
        os.makedirs(os.path.join(doc_dir, "chunks"), exist_ok=True)
        os.makedirs(os.path.join(doc_dir, "output"), exist_ok=True)

        print(f"\n  Chunking: {doc_id} ({pages} pages)")
        cmd = [
            sys.executable, splitter_path,
            source_pdf, doc_dir,
            "--manifest-version", "6.0",
            "--chunk-digits", "3",
            "--quiet",
        ]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode == 0:
                mpath = os.path.join(doc_dir, "manifest.json")
                m = safe_read_json(mpath)
                chunk_count = m.get("chunks_created", 0) if m else 0
                chunked_results.append((doc_id, chunk_count, pages))
                # Add v6 fields to manifest
                if m:
                    m["content_filter_checked"] = True
                    m["preparation_agent"] = "preparehdarp_v6.0"
                    m["catalog_entry_created"] = True
                    m["batch_state_updated"] = True
                    with open(mpath, "w", encoding="utf-8") as f:
                        json.dump(m, f, indent=2)
                print(f"    -> {chunk_count} chunks")
            else:
                print(f"    ERROR: {result.stderr[:200]}")
                quarantined_docs.append((doc_id, source_pdf, f"Splitter failed: {result.stderr[:100]}"))
        except subprocess.TimeoutExpired:
            print(f"    ERROR: Timeout (120s)")
            quarantined_docs.append((doc_id, source_pdf, "Splitter timeout"))

    # Assign batches (10-chunk / finish-document rule)
    new_batches = _assign_batches(chunked_results, batch_state)
    print(f"\n  Assigned {len(chunked_results)} documents to {len(new_batches)} new batches")

    # Handle deferred docs
    for doc_id, source_pdf, rule, pages in deferred_docs:
        ocr_queue = batch_state.setdefault("ocr_pending_queue", [])
        ocr_queue.append({
            "doc_id": doc_id,
            "source_pdf": source_pdf,
            "reason": f"preflight:{rule}",
            "pages": pages,
            "added": ts(),
        })

    # Update BATCH_STATE with new batches
    if new_batches or deferred_docs or quarantined_docs:
        if lock_acquire(batch_state_path):
            for batch_id, batch_data in new_batches.items():
                batch_state["batches"][batch_id] = batch_data
            if new_batches:
                first_new = sorted(new_batches.keys(), key=_batch_num)[0]
                if not batch_state.get("next_to_process") or \
                   _batch_num(first_new) < _batch_num(batch_state.get("next_to_process", "BATCH_" + "99999")):
                    batch_state["next_to_process"] = first_new
            batch_state["last_updated"] = ts()
            batch_state["last_prepared"] = sorted(new_batches.keys(), key=_batch_num)[-1] if new_batches else batch_state.get("last_prepared")
            safe_write_json(batch_state_path, batch_state)
            lock_release(batch_state_path)
            print(f"  BATCH_STATE.json updated with {len(new_batches)} new batches")
        else:
            print("  WARNING: Could not acquire lock on BATCH_STATE.json")

    # Initialize catalog entries for prepared docs
    catalog_rows = []
    for doc_id, chunk_count, pages in chunked_results:
        hdarp_path = os.path.join(hdarp_dir, doc_id)
        m = safe_read_json(os.path.join(hdarp_path, "manifest.json"))
        catalog_rows.append({
            "document_id": doc_id,
            "batch_id": _find_doc_batch(doc_id, new_batches),
            "hdarp_status": "PREPARED",
            "category": "",
            "source_path": m.get("source_pdf", "") if m else "",
            "total_pages": pages,
            "total_size_mb": round(m.get("source_size_mb", 0), 2) if m else 0,
            "density_category": m.get("density_category", "") if m else "",
            "chunk_count": chunk_count,
            "chunks_complete": 0,
            "quality_score": "",
            "tables_extracted": "",
            "equations_extracted": "",
            "figures_extracted": "",
            "preparation_date": ts(),
            "processing_date": "",
            "completion_date": "",
            "processing_agent": "",
            "notes": "preparehdarp_v6.0",
        })
    if catalog_rows:
        _append_catalog_rows(project_root, catalog_rows)

    # Update manifest
    manifest["preparation"] = {
        "timestamp": ts(),
        "documents_prepared": len(chunked_results),
        "documents_deferred": len(deferred_docs),
        "documents_quarantined": len(quarantined_docs),
        "new_batches": list(new_batches.keys()),
        "quarantine_list": [(d, p, r) for d, p, r in quarantined_docs],
    }
    safe_write_json(manifest_path, manifest, backup=False)
    return manifest


def _find_source_pdfs(project_root: str, to_prepare: Dict) -> Dict[str, str]:
    """Find source PDF paths for documents that need preparation."""
    source_map = {}

    # First, check if any docs have explicit source_path from batch plan
    for doc_id, cls in to_prepare.items():
        if doc_id.startswith(("__phantom__", "__unresolved__")):
            continue
        sp = cls.get("source_path", "")
        if sp and os.path.exists(sp):
            source_map[doc_id] = sp

    # For remaining docs, search Inputs/
    remaining = {d: c for d, c in to_prepare.items()
                 if d not in source_map and not d.startswith(("__phantom__", "__unresolved__"))}
    if not remaining:
        return source_map

    inputs_dir = os.path.join(project_root, "Inputs")
    if not os.path.isdir(inputs_dir):
        return source_map

    # Build index of all PDFs in Inputs/
    pdf_index = {}
    for root, dirs, files in os.walk(inputs_dir):
        for f in files:
            if f.lower().endswith(".pdf"):
                stem = Path(f).stem
                pdf_index[stem] = os.path.join(root, f)
                normalized = re.sub(r"[^a-zA-Z0-9_]", "_", stem)
                pdf_index[normalized] = os.path.join(root, f)

    for doc_id in remaining:
        if doc_id in pdf_index:
            source_map[doc_id] = pdf_index[doc_id]
        else:
            normalized = re.sub(r"[^a-zA-Z0-9_]", "_", doc_id)
            if normalized in pdf_index:
                source_map[doc_id] = pdf_index[normalized]

    return source_map


def _assign_batches(chunked_results: List[Tuple], batch_state: Dict) -> Dict[str, Dict]:
    """Assign prepared documents to batches using 10-chunk / finish-document rule."""
    if not chunked_results:
        return {}

    # Find next available batch ID
    existing_ids = set(batch_state.get("batches", {}).keys())
    max_num = max((_batch_num(bid) for bid in existing_ids), default=0)
    next_num = max_num + 1

    new_batches = {}
    current_batch_docs = []
    current_batch_chunks = 0

    for doc_id, chunk_count, pages in chunked_results:
        # Large doc gets its own batch(es)
        if chunk_count > 10:
            # Finish current batch first if non-empty
            if current_batch_docs:
                bid = f"BATCH_{next_num}"
                new_batches[bid] = _make_batch_entry(bid, current_batch_docs, current_batch_chunks)
                next_num += 1
                current_batch_docs = []
                current_batch_chunks = 0

            # Large doc: split into batches of 10 chunks each
            remaining = chunk_count
            while remaining > 0:
                batch_chunks = min(10, remaining)
                bid = f"BATCH_{next_num}"
                new_batches[bid] = _make_batch_entry(
                    bid, [(doc_id, chunk_count, pages)],
                    batch_chunks, exclusive=True
                )
                next_num += 1
                remaining -= batch_chunks
            continue

        # Would adding this doc exceed 10 chunks?
        if current_batch_chunks + chunk_count > 10 and current_batch_docs:
            # Finish current batch
            bid = f"BATCH_{next_num}"
            new_batches[bid] = _make_batch_entry(bid, current_batch_docs, current_batch_chunks)
            next_num += 1
            current_batch_docs = []
            current_batch_chunks = 0

        current_batch_docs.append((doc_id, chunk_count, pages))
        current_batch_chunks += chunk_count

    # Flush remaining
    if current_batch_docs:
        bid = f"BATCH_{next_num}"
        new_batches[bid] = _make_batch_entry(bid, current_batch_docs, current_batch_chunks)

    return new_batches


def _make_batch_entry(batch_id: str, docs: List[Tuple], total_chunks: int,
                      exclusive: bool = False) -> Dict:
    total_pages = sum(p for _, _, p in docs)
    return {
        "batch_id": batch_id,
        "status": "PREPARED",
        "hdarp_version": "6.0",
        "campaign": "preparehdarp_v6",
        "wave": docs[0][0].split("_")[0] if docs else "UNASSIGNED",
        "prepared_date": ts(),
        "total_documents": len(docs),
        "total_chunks": total_chunks,
        "total_pages": total_pages,
        "documents": [
            {"document_id": d, "chunks_total": c, "chunks_complete": 0, "status": "PENDING", "pages": p}
            for d, c, p in docs
        ],
        "exclusive": exclusive,
    }


def _find_doc_batch(doc_id: str, new_batches: Dict) -> str:
    for bid, bdata in new_batches.items():
        for doc in bdata.get("documents", []):
            did = doc if isinstance(doc, str) else doc.get("document_id", "")
            if did == doc_id:
                return bid
    return ""


# =============================================================================
# PHASE 4: VERIFY
# =============================================================================

def verify(manifest_path: str, output_path: Optional[str] = None) -> Dict:
    """Cross-check all artifacts and generate report."""
    print(f"\n{'='*70}")
    print("PHASE 4: VERIFICATION + REPORT")
    print(f"{'='*70}\n")

    manifest = safe_read_json(manifest_path)
    if not manifest:
        print("ERROR: Cannot read preparation manifest")
        return {"error": "Cannot read manifest"}

    project_root = manifest["project_root"]
    batch_state_path = manifest["batch_state_path"]
    docs = manifest.get("documents", {})

    issues = []
    stats = {"chunks_verified": 0, "manifests_verified": 0, "catalog_verified": 0}

    # Load current state
    batch_state = safe_read_json(batch_state_path) or {}
    catalog = _load_catalog(project_root)

    hdarp_dir = os.path.join(project_root, "Technical", "HDARP_Processing")

    # Verify each prepared/remediated document
    prepared_docs = [d for d, c in docs.items()
                     if c["state"] in ("CLEAN_PREPARED",) and not d.startswith("__phantom__")]

    # Spot-check 5% of chunks (minimum 5, maximum 50)
    sample_size = max(5, min(50, len(prepared_docs) // 20))
    import random
    sample = random.sample(prepared_docs, min(sample_size, len(prepared_docs)))

    for doc_id in sample:
        doc_dir = os.path.join(hdarp_dir, doc_id)
        chunks_dir = os.path.join(doc_dir, "chunks")
        mpath = os.path.join(doc_dir, "manifest.json")

        # Check chunks exist and are non-zero
        if os.path.isdir(chunks_dir):
            for chunk_file in os.listdir(chunks_dir):
                if chunk_file.endswith(".pdf"):
                    fpath = os.path.join(chunks_dir, chunk_file)
                    if os.path.getsize(fpath) == 0:
                        issues.append(f"Zero-byte chunk: {doc_id}/{chunk_file}")
                    stats["chunks_verified"] += 1

        # Check manifest ↔ filesystem concordance
        m = safe_read_json(mpath)
        if m:
            manifest_chunks = m.get("chunks_created", 0)
            actual_chunks = _count_chunk_pdfs(chunks_dir) if os.path.isdir(chunks_dir) else 0
            if manifest_chunks != actual_chunks:
                issues.append(f"Chunk mismatch post-remediation: {doc_id} (manifest={manifest_chunks}, fs={actual_chunks})")
            stats["manifests_verified"] += 1

        # Check catalog entry exists
        if doc_id in catalog:
            stats["catalog_verified"] += 1
        else:
            issues.append(f"Missing catalog entry: {doc_id}")

    # Check BATCH_STATE integrity
    batches = batch_state.get("batches", {})
    batch_ids_seen = set()
    for bid, bdata in batches.items():
        if bid in batch_ids_seen:
            issues.append(f"Duplicate batch ID: {bid}")
        batch_ids_seen.add(bid)
        if bdata.get("status") == "PREPARED" and bdata.get("total_documents", 0) == 0:
            docs_list = bdata.get("documents", [])
            if not docs_list:
                issues.append(f"PREPARED batch with no documents: {bid}")

    # Generate report
    report = _generate_report(manifest, stats, issues)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"Report written to: {output_path}")
    else:
        print(report)

    manifest["verification"] = {
        "timestamp": ts(),
        "issues": issues,
        "stats": stats,
        "verdict": "PASS" if not issues else f"ISSUES ({len(issues)})",
    }
    safe_write_json(manifest_path, manifest, backup=False)
    return manifest


def _generate_report(manifest: Dict, stats: Dict, issues: List[str]) -> str:
    """Generate the HDARP v6.0 Preparation Report markdown."""
    docs = manifest.get("documents", {})
    scope = manifest.get("scope", {})
    prep = manifest.get("preparation", {})
    remed = manifest.get("remediation", {})

    # Count states
    state_counts = {}
    for cls in docs.values():
        s = cls["state"]
        state_counts[s] = state_counts.get(s, 0) + 1

    lines = [
        "# HDARP v6.0 Preparation Report",
        f"**Project**: {os.path.basename(manifest.get('project_root', ''))}",
        f"**Scope**: {json.dumps(scope)}",
        f"**Run**: {manifest.get('timestamp', 'unknown')}",
        "",
        "---",
        "",
        "## Section 1: Discovery Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Documents scanned | {len(docs)} |",
    ]

    for state in DOC_STATES:
        count = state_counts.get(state, 0)
        if count > 0:
            lines.append(f"| {state} | {count} |")

    # Failure modes
    fm = manifest.get("failure_modes", {})
    if fm:
        lines.extend(["", "### Issues Detected", ""])
        for fm_id, count in sorted(fm.items()):
            lines.append(f"- **{fm_id}**: {count} occurrences")

    # Remediation
    if remed:
        lines.extend([
            "",
            "---",
            "",
            "## Section 2: Actions Taken",
            "",
            f"### Remediation ({remed.get('total_actions', 0)} actions)",
            "",
        ])
        for action in remed.get("actions", [])[:30]:
            lines.append(f"- {action}")
        if remed.get("total_actions", 0) > 30:
            lines.append(f"- ... and {remed['total_actions'] - 30} more")

    # Preparation
    if prep:
        lines.extend([
            "",
            f"### Preparation",
            f"- Documents prepared: {prep.get('documents_prepared', 0)}",
            f"- Documents deferred to OCR: {prep.get('documents_deferred', 0)}",
            f"- Documents quarantined: {prep.get('documents_quarantined', 0)}",
            f"- New batches created: {len(prep.get('new_batches', []))}",
        ])
        if prep.get("new_batches"):
            batch_list = prep["new_batches"]
            lines.append(f"- Batch range: {batch_list[0]} — {batch_list[-1]}")

    # Verification
    lines.extend([
        "",
        "---",
        "",
        "## Section 3: Verification",
        "",
        f"- Chunks spot-checked: {stats.get('chunks_verified', 0)}",
        f"- Manifests verified: {stats.get('manifests_verified', 0)}",
        f"- Catalog entries verified: {stats.get('catalog_verified', 0)}",
        f"- Issues found: {len(issues)}",
    ])
    if issues:
        lines.append("")
        for issue in issues[:20]:
            lines.append(f"- WARNING: {issue}")

    # Next steps
    lines.extend([
        "",
        "---",
        "",
        "## Section 4: Next Steps",
        "",
    ])
    if prep and prep.get("new_batches"):
        batches = prep["new_batches"]
        lines.append(f"**Ready for processing**: {len(batches)} new PREPARED batches ({batches[0]} — {batches[-1]})")
        lines.append(f"**Command**: `/sphdarp 5`")
    if prep and prep.get("documents_deferred", 0) > 0:
        lines.append(f"**OCR needed**: {prep['documents_deferred']} documents in ocr_pending_queue")
        lines.append(f"**Command**: `/sraffa-ocr --chunks DOC_ID`")
    if prep and prep.get("quarantine_list"):
        lines.append(f"**Manual review needed**: {len(prep['quarantine_list'])} quarantined PDFs")

    return "\n".join(lines)


# =============================================================================
# FULL: Run all 4 phases
# =============================================================================

def run_full(project_root: str, batch_state_path: str, scope_str: str,
             splitter_path: str, output_dir: Optional[str] = None):
    """Run all 4 phases in sequence."""
    scope = parse_scope(scope_str)

    if not output_dir:
        output_dir = os.path.join(project_root, "Technical")
    os.makedirs(output_dir, exist_ok=True)

    manifest_path = os.path.join(output_dir, "preparehdarp_v6_manifest.json")
    report_path = os.path.join(output_dir, "HDARP_v6.0_PREPARATION_REPORT.md")

    # Phase 1
    diagnose(project_root, batch_state_path, scope, output_path=manifest_path)

    # Phase 2
    remediate(manifest_path)

    # Phase 3
    prepare(manifest_path, splitter_path)

    # Phase 4
    verify(manifest_path, output_path=report_path)

    print(f"\n{'='*70}")
    print("ALL PHASES COMPLETE")
    print(f"{'='*70}")
    print(f"  Manifest: {manifest_path}")
    print(f"  Report:   {report_path}")


# =============================================================================
# CLI
# =============================================================================

def main():
    if len(sys.argv) < 2:
        print("prepareHDARP v6.0 Engine")
        print("=" * 50)
        print("\nUsage:")
        print("  python preparehdarp_v6_engine.py diagnose  --project-root PATH --batch-state PATH --scope SCOPE --output MANIFEST.json")
        print("  python preparehdarp_v6_engine.py remediate --manifest MANIFEST.json [--dry-run]")
        print("  python preparehdarp_v6_engine.py prepare   --manifest MANIFEST.json --splitter-path PATH")
        print("  python preparehdarp_v6_engine.py verify    --manifest MANIFEST.json --output REPORT.md")
        print("  python preparehdarp_v6_engine.py full      --project-root PATH --batch-state PATH --scope SCOPE")
        sys.exit(1)

    command = sys.argv[1]
    args = sys.argv[2:]

    def get_arg(flag: str, default: Optional[str] = None) -> Optional[str]:
        for i, a in enumerate(args):
            if a == flag and i + 1 < len(args):
                return args[i + 1]
        return default

    def has_flag(flag: str) -> bool:
        return flag in args

    if command == "diagnose":
        project_root = get_arg("--project-root")
        batch_state = get_arg("--batch-state")
        scope_str = get_arg("--scope", "")
        output = get_arg("--output")
        catalog = get_arg("--catalog")
        if not project_root or not batch_state:
            print("ERROR: --project-root and --batch-state required")
            sys.exit(1)
        diagnose(project_root, batch_state, parse_scope(scope_str), catalog, output)

    elif command == "remediate":
        manifest_path = get_arg("--manifest")
        dry_run = has_flag("--dry-run")
        if not manifest_path:
            print("ERROR: --manifest required")
            sys.exit(1)
        remediate(manifest_path, dry_run)

    elif command == "prepare":
        manifest_path = get_arg("--manifest")
        splitter_path = get_arg("--splitter-path",
                                os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf_splitter_orchestrator.py"))
        if not manifest_path:
            print("ERROR: --manifest required")
            sys.exit(1)
        prepare(manifest_path, splitter_path)

    elif command == "verify":
        manifest_path = get_arg("--manifest")
        output = get_arg("--output")
        if not manifest_path:
            print("ERROR: --manifest required")
            sys.exit(1)
        verify(manifest_path, output)

    elif command == "full":
        project_root = get_arg("--project-root")
        batch_state = get_arg("--batch-state")
        scope_str = get_arg("--scope", "")
        splitter_path = get_arg("--splitter-path",
                                os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf_splitter_orchestrator.py"))
        output_dir = get_arg("--output-dir")
        if not project_root or not batch_state:
            print("ERROR: --project-root and --batch-state required")
            sys.exit(1)
        run_full(project_root, batch_state, scope_str, splitter_path, output_dir)

    else:
        print(f"Unknown command: {command}")
        sys.exit(1)


if __name__ == "__main__":
    main()
