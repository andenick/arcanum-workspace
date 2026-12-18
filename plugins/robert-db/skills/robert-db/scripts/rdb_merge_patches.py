"""
rdb_merge_patches.py — Robert Database Framework v1.0 enrichment merge stage.

Validates and transactionally merges enrichment JSONL patch files (one object
per line, one line per table) into robertdb.sqlite per docs/PATCH_CONTRACT.md.
Enrichment agents never write the DB directly; this script is the only merger.

CLI:
    python rdb_merge_patches.py --config <path> --run-id <ENR_...>
        [--patch-dir <dir>] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from rdb_lib import (  # noqa: E402
    Config, open_db, assert_project, RunLedger, record_basis, utcnow, die,
    BASIS_VOCAB, PAGE_BASIS_VOCAB, TRANSCRIPTION_VOCAB, OBS_STATUS_VOCAB,
    METADATA_FIELDS, QUALIFIER_FIELDS, atomic_write_text,
)

COLUMN_ROLE_VOCAB = {"dimension", "measure", "metadata_embedded", "unknown"}

SCRIPT_NAME = "rdb_merge_patches.py"
SCRIPT_VERSION = "1.0.0"

FOOTNOTE_CAP = 2000
TRUNC_MARKER = "…[truncated]"
ENRICH_CONF_VOCAB = {"high", "medium", "low"}

# Metadata fields that map to an xtables column (page_basis is column too).
XTABLE_META_COLS = {
    "title_raw", "title_translit", "title_en", "page", "page_basis",
    "units", "footnotes", "table_notes", "period_coverage", "geography",
}

# Sidecar-only keys (not merged into relational tables).
SIDECAR_KEYS = ("taxonomy_suggestions", "concordance_hint", "quality_observations")


class LineReject(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def validate_line(con, rec: dict, warnings: list) -> dict:
    """Validate one patch record. Raise LineReject on any violation.
    Returns a normalized record dict ready to merge."""
    if not isinstance(rec, dict):
        raise LineReject("line is not a JSON object")

    table_uid = rec.get("table_uid")
    doc_id = rec.get("doc_id")
    if not table_uid:
        raise LineReject("missing table_uid")
    if not doc_id:
        raise LineReject("missing doc_id")

    xt = con.execute(
        "SELECT doc_id FROM xtables WHERE table_uid=?", (table_uid,)).fetchone()
    if xt is None:
        raise LineReject(f"table_uid {table_uid!r} not in xtables")
    if xt["doc_id"] != doc_id:
        raise LineReject(
            f"doc_id {doc_id!r} != xtables.doc_id {xt['doc_id']!r}")

    field_basis = rec.get("field_basis", {})
    if field_basis is None:
        # tolerate field_basis:null the same as an absent key — the per-field
        # auto-repairs below fill in the weakest honest claim per present field.
        field_basis = {}
        warnings.append(f"{table_uid}: treated field_basis:null as empty")
    if not isinstance(field_basis, dict):
        raise LineReject("field_basis must be an object")

    # Auto-repair: agents commonly swap page_basis vocabulary into field_basis.page
    # (and vice versa). The intent is unambiguous, so repair with a warning
    # rather than rejecting the line.
    fb_page = field_basis.get("page")
    if fb_page in PAGE_BASIS_VOCAB and fb_page not in BASIS_VOCAB:
        pb = rec.get("page_basis")
        if pb in BASIS_VOCAB and pb not in PAGE_BASIS_VOCAB:
            field_basis["page"], rec["page_basis"] = pb, fb_page  # straight swap
        else:
            if not pb or pb not in PAGE_BASIS_VOCAB:
                rec["page_basis"] = fb_page
            field_basis["page"] = "agent_inferred"
        warnings.append(f"{table_uid}: repaired swapped page/page_basis vocabulary")
    if rec.get("page_basis") in BASIS_VOCAB and rec.get("page_basis") not in PAGE_BASIS_VOCAB:
        # basis word left in page_basis with no usable swap partner
        rec["page_basis"] = "not_captured" if rec.get("page") is None else "approx"
        warnings.append(f"{table_uid}: replaced invalid page_basis with fallback")

    # page_basis vocab. Auto-repair basis-style synonyms the way page provenance
    # maps onto the page_basis vocabulary (csv/printed page = exact; context/
    # derived = chunk_derived; absent = not_captured; otherwise approx).
    # MUST run BEFORE the field_basis coverage gate below: a repairable synonym
    # (e.g. 'printed_folio') otherwise disables the
    # field_basis.page auto-repair and hard-rejects the whole line.
    if "page_basis" in rec and rec["page_basis"] is not None:
        pbv = rec["page_basis"]
        if pbv not in PAGE_BASIS_VOCAB:
            pl = str(pbv).lower()
            if any(k in pl for k in ("not_captured", "absent", "missing", "none", "null")):
                rec["page_basis"] = "not_captured"
            elif any(k in pl for k in ("csv", "header", "printed", "verbatim", "source", "exact")):
                rec["page_basis"] = "exact"
            elif any(k in pl for k in ("context", "derive", "chunk", "infer", "text")):
                rec["page_basis"] = "chunk_derived"
            else:
                rec["page_basis"] = "approx"
            warnings.append(f"{table_uid}: mapped page_basis {pbv!r} -> {rec['page_basis']}")

    # Auto-repair: 'page' present with a valid page_basis but no field_basis.page —
    # the basis intent is recoverable (exact pages read from source → from_source is
    # NOT assumable; default to agent_inferred, the weaker claim).
    if "page" in rec and "page" not in field_basis and rec.get("page_basis") in PAGE_BASIS_VOCAB:
        field_basis["page"] = "not_captured" if rec["page"] is None else "agent_inferred"
        warnings.append(f"{table_uid}: defaulted missing field_basis.page to "
                        f"{field_basis['page']}")

    # Auto-repair: auxiliary fields (notes, transliterations) missing a basis get
    # the weakest non-negative claim. Core fields (title_raw/page/units/footnotes)
    # stay strict — a missing basis there rejects the line.
    for aux in ("table_notes", "title_translit", "title_en", "period_coverage",
                "geography", "units", "footnotes"):
        if aux in rec and aux not in field_basis:
            field_basis[aux] = "not_captured" if rec[aux] is None else "agent_inferred"
            warnings.append(f"{table_uid}: defaulted missing field_basis.{aux}")

    # Auto-repair: field_basis key synonyms -> canonical field names. The basis
    # claim is unambiguous (it names the title field under a variant key —
    # some processors wrote 'table_title'); rename rather than reject.
    for syn, canon in (("table_title", "title_raw"), ("title", "title_raw")):
        if syn in field_basis and canon in rec and canon not in field_basis:
            field_basis[canon] = field_basis.pop(syn)
            warnings.append(f"{table_uid}: renamed field_basis.{syn} -> {canon}")

    # Which metadata fields are present in the record.
    present_meta = [k for k in METADATA_FIELDS if k in rec]
    # field_basis must cover every metadata field present (qualifier fields like
    # page_basis ride on their parent field's basis and are exempt).
    for f in present_meta:
        if f in QUALIFIER_FIELDS:
            continue
        if f not in field_basis:
            raise LineReject(f"field_basis missing for present field {f!r}")
    # Drop field_basis entries for keys that are not real xtables metadata fields
    # (agents sometimes add basis for obs_status, taxonomy_suggestions, etc. — those
    # are not basis-governed). Keep only metadata fields + page.
    for k in [k for k in field_basis if k not in METADATA_FIELDS and k != "page"]:
        del field_basis[k]
        warnings.append(f"{table_uid}: dropped spurious field_basis key {k!r}")

    # All basis values in vocab. Auto-repair common agent synonyms for the
    # source-visible bases (the intent is unambiguous): a basis naming where the
    # value was *seen* (csv header, full-text, verbatim, printed) is from_source;
    # one naming derivation (inferred/derived/context/translated/translit) is agent_inferred.
    for f, b in list(field_basis.items()):
        if isinstance(b, dict):
            # Variant shape {"basis": "...", "notes": ...} — unwrap the basis key.
            b = b.get("basis")
            field_basis[f] = b
            warnings.append(f"{table_uid}: unwrapped dict-shaped field_basis.{f}")
        if isinstance(b, str) and b in BASIS_VOCAB:
            continue
        bl = str(b).lower()
        if any(k in bl for k in ("not_captured", "absent", "missing", "none")):
            field_basis[f] = "not_captured"
        elif any(k in bl for k in ("csv", "header", "verbatim", "printed", "source",
                                   "from_text", "data")):
            field_basis[f] = "from_source"
        elif any(k in bl for k in ("infer", "derive", "context", "translat", "translit",
                                   "reconstruct", "assess", "agent")):
            field_basis[f] = "agent_inferred"
        else:
            raise LineReject(f"invalid basis {b!r} for field {f!r}")
        warnings.append(f"{table_uid}: mapped basis {b!r} -> {field_basis[f]} for {f}")

    # transcription_status vocab (V verified / H high-conf / L low-conf /
    # R reconstructed / X illegible). Auto-repair common agent synonyms; drop to
    # NULL (the field is optional) rather than reject if truly unmappable.
    if "transcription_status" in rec and rec["transcription_status"] is not None:
        ts = rec["transcription_status"]
        if ts not in TRANSCRIPTION_VOCAB:
            tl = str(ts).lower()
            if any(k in tl for k in ("verif", "checked")):
                rec["transcription_status"] = "V"
            elif any(k in tl for k in ("illeg", "unread", "garbl")):
                rec["transcription_status"] = "X"
            elif any(k in tl for k in ("reconstruct", "inferred")):
                rec["transcription_status"] = "R"
            elif any(k in tl for k in ("partial", "suspect", "low", "ragged", "poor")):
                rec["transcription_status"] = "L"
            elif any(k in tl for k in ("complete", "clean", "good", "high", "ok", "full")):
                rec["transcription_status"] = "H"
            else:
                rec["transcription_status"] = None
            warnings.append(f"{table_uid}: mapped transcription_status {ts!r} -> "
                            f"{rec['transcription_status']}")

    # obs_status vocab (SDMX CL_OBS_STATUS). Map common word-form synonyms to
    # codes; drop to NULL (optional field) rather than reject if unmappable
    # (e.g. processing words like "extracted" carry no SDMX meaning).
    if "obs_status" in rec and rec["obs_status"] is not None:
        os_ = rec["obs_status"]
        if os_ not in OBS_STATUS_VOCAB:
            ol = str(os_).lower()
            mapping = [(("normal", "actual", "final", "ok"), "A"),
                       (("break",), "B"), (("definition", "differ"), "D"),
                       (("estimat",), "E"), (("provisional", "prelim"), "P"),
                       (("low reliab", "uncertain", "unreliable"), "U"),
                       (("imputed",), "I"), (("missing", "not applicable", "n/a"), "M")]
            rec["obs_status"] = next((code for keys, code in mapping
                                      if any(k in ol for k in keys)), None)
            warnings.append(f"{table_uid}: mapped obs_status {os_!r} -> {rec['obs_status']}")

    # enrichment_confidence vocab. Auto-repair the common numeric variant
    # (0..1 score -> high/medium/low) — the intent is unambiguous.
    if "enrichment_confidence" in rec and rec["enrichment_confidence"] is not None:
        ec = rec["enrichment_confidence"]
        if isinstance(ec, (int, float)) and 0 <= ec <= 1:
            rec["enrichment_confidence"] = ("high" if ec >= 0.85
                                            else "medium" if ec >= 0.6 else "low")
            warnings.append(f"{table_uid}: mapped numeric confidence {ec} -> "
                            f"{rec['enrichment_confidence']}")
        elif ec not in ENRICH_CONF_VOCAB:
            raise LineReject(
                f"invalid enrichment_confidence {rec['enrichment_confidence']!r}")

    # columns entries validity. Unambiguous problems are repaired/dropped with a
    # warning (a bad column entry must not sink the table's metadata line).
    cols = rec.get("columns") or []   # tolerate columns:null (agents emit it)
    if cols and not isinstance(cols, list):
        raise LineReject("columns must be a list")
    kept_cols = []
    ROLE_ALIASES = {"metadata": "metadata_embedded", "meta": "metadata_embedded",
                    "total": "measure", "value": "measure", "label": "dimension"}
    for c in cols:
        if not isinstance(c, dict) or "col_index" not in c:
            warnings.append(f"{table_uid}: dropped column entry without col_index")
            continue
        ci = c["col_index"]
        exists = con.execute(
            "SELECT 1 FROM columns WHERE table_uid=? AND col_index=?",
            (table_uid, ci)).fetchone()
        if exists is None:
            warnings.append(f"{table_uid}: dropped column entry (col_index {ci} not in DB)")
            continue
        if c.get("role") is not None and c["role"] not in COLUMN_ROLE_VOCAB:
            alias = ROLE_ALIASES.get(str(c["role"]).lower())
            if alias:
                c["role"] = alias
                warnings.append(f"{table_uid}: repaired column role alias (col_index {ci})")
            else:
                c["role"] = None
                warnings.append(f"{table_uid}: cleared invalid column role (col_index {ci})")
        if c.get("basis") is not None and c["basis"] not in BASIS_VOCAB:
            c["basis"] = "agent_inferred"
            warnings.append(f"{table_uid}: repaired invalid column basis (col_index {ci})")
        kept_cols.append(c)
    rec["columns"] = kept_cols

    # Footnote cap (warn + truncate, not a reject).
    if rec.get("footnotes") is not None and isinstance(rec["footnotes"], str):
        if len(rec["footnotes"]) > FOOTNOTE_CAP:
            keep = FOOTNOTE_CAP - len(TRUNC_MARKER)
            rec["footnotes"] = rec["footnotes"][:keep] + TRUNC_MARKER
            warnings.append(f"footnotes truncated for {table_uid}")

    # Write the repaired field_basis back onto the record: when the incoming line
    # had no "field_basis" key, the dict above is the .get() default and all the
    # auto-repairs would otherwise be lost — merge_line would re-fetch a fresh
    # empty dict and KeyError on the first basis lookup (2026-07-10 incident).
    rec["field_basis"] = field_basis
    rec["_present_meta"] = present_meta
    return rec


def merge_line(con, cfg, rec: dict, run_id: str,
               merged_field_counter: Counter, sidecar_rows: list) -> bool:
    """Merge one validated record. Returns True if >=1 field was merged."""
    table_uid = rec["table_uid"]
    field_basis = rec.get("field_basis", {})
    any_merged = False

    for field in rec["_present_meta"]:
        if field in QUALIFIER_FIELDS:
            continue  # qualifiers are applied alongside their parent field below
        value = rec[field]
        if isinstance(value, (list, dict)):
            # Agent emitted a non-scalar for a scalar metadata field. Coerce to
            # text (join a list, JSON a dict) rather than crash the whole merge
            # on the sqlite bind — never abort the run for one malformed field.
            if isinstance(value, list):
                value = "; ".join(str(v) for v in value if v is not None) or None
            else:
                value = json.dumps(value, ensure_ascii=False)
            print(f"  WARN: {table_uid}: coerced non-scalar {field} to text")
        basis = field_basis[field]
        # record_basis returns False when blocked by no-downgrade rank.
        wrote = record_basis(con, table_uid, field, basis, run_id,
                             detail=f"enrichment patch {run_id}")
        if not wrote:
            continue
        # Qualifier ride-along: a merged 'page' carries its page_basis.
        if field == "page" and value is not None and rec.get("page_basis"):
            con.execute("UPDATE xtables SET page_basis=? WHERE table_uid=?",
                        (rec["page_basis"], table_uid))
        # null-with-not_captured: provenance only, xtables column left untouched.
        if value is None and basis == "not_captured":
            merged_field_counter[field] += 1
            any_merged = True
            continue
        if value is None:
            # null with a non-not_captured basis: honest negative, set column NULL.
            con.execute(
                f"UPDATE xtables SET {field}=NULL WHERE table_uid=?", (table_uid,))
        else:
            con.execute(
                f"UPDATE xtables SET {field}=? WHERE table_uid=?",
                (value, table_uid))
        merged_field_counter[field] += 1
        any_merged = True

    # Column-level recoveries. (Tolerate columns:null or a stray non-dict entry —
    # an agent emitting null/garbage here must not abort the whole merge.)
    cols = rec.get("columns") or []
    if not isinstance(cols, list):
        cols = []
    for c in cols:
        if not isinstance(c, dict) or "col_index" not in c:
            continue
        ci = c["col_index"]
        sets, params = [], []
        for col_field in ("header_en", "units", "role", "basis"):
            if col_field in c and c[col_field] is not None:
                sets.append(f"{col_field}=?")
                params.append(c[col_field])
        if sets:
            params.extend([table_uid, ci])
            con.execute(
                f"UPDATE columns SET {', '.join(sets)}"
                f" WHERE table_uid=? AND col_index=?", params)
            merged_field_counter[f"columns.{ci}"] += 1
            any_merged = True

    # obs_status / transcription_status: set only when currently NULL.
    if rec.get("obs_status") is not None:
        cur = con.execute(
            "SELECT obs_status FROM xtables WHERE table_uid=?", (table_uid,)).fetchone()
        if cur["obs_status"] is None:
            con.execute("UPDATE xtables SET obs_status=? WHERE table_uid=?",
                        (rec["obs_status"], table_uid))
            merged_field_counter["obs_status"] += 1
            any_merged = True
    if rec.get("transcription_status") is not None:
        cur = con.execute(
            "SELECT transcription_status FROM xtables WHERE table_uid=?",
            (table_uid,)).fetchone()
        # a harvest-time mechanical default (a value with NO
        # field_provenance row for transcription_status) may be replaced by an agent's
        # per-table assessment; an assessed value (provenance row present) or 'V' (audit
        # spot-check only) is never overwritten. The assessment is recorded in
        # field_provenance as agent_inferred so a replay is idempotent. Additive.
        prov = con.execute(
            "SELECT basis FROM field_provenance WHERE table_uid=? AND field_name='transcription_status'",
            (table_uid,)).fetchone()
        replaceable_default = (cur["transcription_status"] is not None and prov is None
                               and cur["transcription_status"] != "V")
        if cur["transcription_status"] is None or replaceable_default:
            con.execute(
                "UPDATE xtables SET transcription_status=? WHERE table_uid=?",
                (rec["transcription_status"], table_uid))
            record_basis(con, table_uid, "transcription_status", "agent_inferred", run_id,
                         detail=f"agent per-table assessment{' (replaced mechanical default ' + cur['transcription_status'] + ')' if replaceable_default else ''}")
            merged_field_counter["transcription_status"] += 1
            any_merged = True

    # Sidecar (organization hints) — append regardless of field merges.
    has_sidecar = any(rec.get(k) for k in SIDECAR_KEYS)
    if has_sidecar:
        sidecar_rows.append({
            "table_uid": table_uid,
            "run_id": run_id,
            "suggestions": rec.get("taxonomy_suggestions"),
            "hint": rec.get("concordance_hint"),
            "observations": rec.get("quality_observations"),
        })

    # On >=1 merged field: enrichment_status='enriched', updated_at=now.
    if any_merged:
        con.execute(
            "UPDATE xtables SET enrichment_status='enriched', updated_at=?"
            " WHERE table_uid=?", (utcnow(), table_uid))
        # retire the harvest-time NO_TITLE_CAPTURED flag once a title has
        # actually landed (native sidecar or agent patch). The flag describes a state that no
        # longer holds; leaving it inflates the flag count and the audit report. Additive.
        con.execute(
            "DELETE FROM quality_flags WHERE table_uid=? AND flag_code='NO_TITLE_CAPTURED'"
            " AND EXISTS (SELECT 1 FROM xtables x WHERE x.table_uid=? AND x.title_raw IS NOT NULL AND x.title_raw<>'')",
            (table_uid, table_uid))

    return any_merged


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robert DB enrichment patch merge")
    ap.add_argument("--config", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--patch-dir")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    try:
        cfg = Config(args.config)
    except Exception as e:
        die(f"config error: {e}")

    patch_dir = (Path(args.patch_dir) if args.patch_dir
                 else cfg.enrich_dir / "patches" / args.run_id)
    if not patch_dir.is_dir():
        die(f"patch dir not found: {patch_dir}")

    jsonl_files = sorted(p for p in patch_dir.glob("*.jsonl")
                         if p.name != "_rejected.jsonl")
    if not jsonl_files:
        die(f"no patch .jsonl files in {patch_dir}")

    con = open_db(cfg)
    assert_project(con, cfg)

    ledger = RunLedger(con, cfg, stage="enrich_merge",
                       script_name=SCRIPT_NAME, script_version=SCRIPT_VERSION,
                       mode="dry_run" if args.dry_run else "merge")

    merged_field_counter: Counter = Counter()
    reject_reason_counter: Counter = Counter()
    sidecar_rows: list = []
    rejected_records: list = []
    n_files = 0
    n_ok = 0
    n_rejected = 0
    tables_enriched: set = set()

    for fpath in jsonl_files:
        n_files += 1
        warnings: list = []
        file_rejects: list = []
        try:
            con.execute("BEGIN")
            # utf-8-sig tolerates a BOM that some agents prepend to shard files
            # (a leading BOM would otherwise fail the JSON parse of line 1).
            for line_no, raw in enumerate(
                    fpath.read_text(encoding="utf-8-sig").splitlines(), start=1):
                if not raw.strip():
                    continue
                try:
                    try:
                        rec = json.loads(raw)
                    except json.JSONDecodeError as e:
                        # Common cause: a Cyrillic transliteration renders the hard
                        # sign ъ as a literal " inside a string value (e.g.
                        # pod"yomno, s"emka), which breaks JSON. Repair the
                        # letter-"-letter pattern (an unescaped quote flanked by
                        # word chars is never a real JSON delimiter) and retry once.
                        repaired = re.sub(r'(?<=[A-Za-zА-Яа-я])"(?=[A-Za-zА-Яа-я])',
                                          "'", raw)
                        try:
                            rec = json.loads(repaired)
                            warnings.append(f"line {line_no} {fpath.name}: repaired "
                                            "unescaped transliteration quote")
                        except json.JSONDecodeError:
                            raise LineReject(f"JSON parse error: {e}")
                    rec = validate_line(con, rec, warnings)
                    if not args.dry_run:
                        did = merge_line(con, cfg, rec, args.run_id,
                                         merged_field_counter, sidecar_rows)
                        if did:
                            tables_enriched.add(rec["table_uid"])
                    else:
                        # dry-run: count would-merge fields without writes.
                        if rec["_present_meta"] or rec.get("columns") \
                                or rec.get("obs_status") or rec.get("transcription_status"):
                            tables_enriched.add(rec["table_uid"])
                    n_ok += 1
                except LineReject as lr:
                    n_rejected += 1
                    reject_reason_counter[lr.reason] += 1
                    rec_obj = {"line_no": line_no, "file": fpath.name,
                               "reason": lr.reason, "raw": raw}
                    file_rejects.append(rec_obj)
                    rejected_records.append(rec_obj)
            if args.dry_run:
                con.execute("ROLLBACK")
            else:
                con.execute("COMMIT")
        except Exception as e:
            con.execute("ROLLBACK")
            die(f"merge failed for {fpath.name}: {e}", code=1)

        for w in warnings:
            print(f"  WARN: {w}")
        # Rejected lines -> _rejected.jsonl (append), even in dry-run report.
        if file_rejects and not args.dry_run:
            rej_path = patch_dir / "_rejected.jsonl"
            existing = rej_path.read_text(encoding="utf-8") if rej_path.exists() else ""
            new_lines = "".join(json.dumps(r, ensure_ascii=False) + "\n"
                                for r in file_rejects)
            atomic_write_text(rej_path, existing + new_lines)

    # Sidecar inbox append.
    if sidecar_rows and not args.dry_run:
        inbox = cfg.enrich_dir / "organize_inbox.jsonl"
        existing = inbox.read_text(encoding="utf-8") if inbox.exists() else ""
        new_lines = "".join(json.dumps(r, ensure_ascii=False) + "\n"
                            for r in sidecar_rows)
        atomic_write_text(inbox, existing + new_lines)

    ledger.n_processed = n_ok
    ledger.n_errors = n_rejected
    ledger.finish(notes=f"files={n_files} ok={n_ok} rejected={n_rejected}"
                        + (" (dry-run)" if args.dry_run else ""))
    con.commit()

    # Report.
    mode = "DRY-RUN" if args.dry_run else "MERGE"
    print(f"rdb_merge_patches [{mode}] run_id={args.run_id}")
    print(f"  files processed : {n_files}")
    print(f"  lines ok        : {n_ok}")
    print(f"  lines rejected  : {n_rejected}")
    if reject_reason_counter:
        print("  reject reasons:")
        for reason, cnt in reject_reason_counter.most_common():
            print(f"    {cnt:4d}  {reason}")
    if merged_field_counter:
        print("  fields merged by name:")
        for field, cnt in merged_field_counter.most_common():
            print(f"    {cnt:4d}  {field}")
    print(f"  tables enriched : {len(tables_enriched)}")
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
