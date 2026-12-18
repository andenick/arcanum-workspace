"""
rdb_triage_route.py — Robert Database Framework v1.0
LOCAL-MODEL triage routing for table-metadata enrichment.

WHAT THIS IS
------------
A CPU-side orchestration harness that cuts the biggest Opus-token sink in the
Robert DB pipeline (robert-db-enrich). Instead of an Opus subagent drafting every
table's metadata, the local champion model (gemma-4-31B, GBNF-constrained) DRAFTS
each field locally; a deterministic checker + confidence gate then decides, per
table:

  * AUTO   -> straight to a JSONL patch (merged by the unchanged rdb_merge_patches.py)
  * REVIEW -> flagged for an Opus subagent (only the low-confidence minority)

"LLM proposes, deterministic checker disposes" (the A4 principle). The local
draft is schema-valid by construction (scripts/triage/patch_record.gbnf), so the
existing merger does ZERO new work and the JSONL patch contract is preserved
verbatim. Subagents/this harness NEVER touch robertdb.sqlite.

HARD CONSTRAINTS honored
------------------------
* NO GPU here. The model call is `call_local_model()`, a CLEARLY-MARKED stub the
  user wires to an ALREADY-RUNNING local llama-server (see LOCAL_TRIAGE.md).
  This file NEVER launches a server, never loads a model, never runs inference.
* Behind a flag, default OFF. The orchestrator (robert-db-enrich) only calls this
  when robertdb_config.json sets kb.enrich_triage.mode != "off". Default is "off"
  so the current Opus-subagent path stays the default.
* Non-destructive: writes only into enrichment/patches/<run_id>/ (auto patches)
  and enrichment/triage/<run_id>/ (review queue + report). Never edits the DB.
* The honesty contract is enforced, not bypassed: a missing/unsure field becomes
  null+not_captured or agent_inferred; the gate routes anything weak to Opus.

CLI
---
  # Dry-run with the built-in MOCK model (NO GPU) — proves routing end to end:
  python rdb_triage_route.py --config CFG --run-id TRIAGE_x --doc DOC --mock

  # Live (user runs this AFTER launching llama-server per the handoff):
  python rdb_triage_route.py --config CFG --run-id TRIAGE_x --doc DOC \
      --endpoint http://localhost:8080

This script reads the table list from robertdb.sqlite (READ-ONLY: it opens the DB
only to SELECT the pending tables + their source CSV relpaths; it issues no writes).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

SKILL_SCRIPTS = Path(__file__).resolve().parent.parent      # .../robert-db/scripts
sys.path.insert(0, str(SKILL_SCRIPTS))

from rdb_lib import (  # noqa: E402
    Config, utcnow, die,
    BASIS_VOCAB, PAGE_BASIS_VOCAB, TRANSCRIPTION_VOCAB, OBS_STATUS_VOCAB,
    METADATA_FIELDS, atomic_write_text,
)

SCRIPT_NAME = "rdb_triage_route.py"
SCRIPT_VERSION = "1.0.0"
GRAMMAR_PATH = Path(__file__).resolve().parent / "patch_record.gbnf"

# Metadata fields the LOCAL model is asked to draft (a subset of METADATA_FIELDS;
# table_notes is harvest-only, page_basis is a qualifier handled with page).
DRAFTABLE_FIELDS = (
    "title_raw", "title_translit", "title_en", "page", "units",
    "footnotes", "period_coverage", "geography",
)
ENRICH_CONF_VOCAB = {"high", "medium", "low"}

# ---------------------------------------------------------------------------
# Confidence gate policy (see docs/LOCAL_TRIAGE.md §"Confidence gate")
# ---------------------------------------------------------------------------
# A table's local draft is AUTO-accepted only if ALL of these hold; otherwise it
# is routed to Opus REVIEW. The thresholds are conservative on purpose: the goal
# is to AUTO the easy majority and never silently auto-commit a shaky draft.
DEFAULT_GATE = {
    # Model's self-reported confidence floor for auto-accept.
    "min_confidence": "high",            # one of high|medium|low (>= this rank)
    # If the model invents a title_raw the source can't support, that is the
    # costliest error. Auto-accept a from_source claim only if the harness can
    # confirm the value's tokens actually appear in the provided source text.
    "require_from_source_grounding": True,
    # Tables flagged hard-to-read get reviewed regardless of model confidence.
    "review_if_transcription_in": ["R", "X"],
    # A draft that recovered NOTHING (all null/not_captured) is auto-OK as an
    # honest negative ONLY if the model is confident the metadata is truly absent;
    # otherwise an empty draft is a cue that the model couldn't parse the context.
    "review_if_all_not_captured_and_conf_below": "high",
    # Cap: never auto-accept more than this share without at least sampling. The
    # orchestrator may set this; here it is informational (reported, not enforced
    # per-table) so a project can require an Opus spot-check ratio.
    "max_auto_fraction": 1.0,
}
_CONF_RANK = {"low": 1, "medium": 2, "high": 3}


# ===========================================================================
#  >>>>>>>>>>>>>>>>>>>>>>>  LOCAL MODEL CALL — STUB  <<<<<<<<<<<<<<<<<<<<<<<<<
# ===========================================================================
def call_local_model(endpoint: str, prompt: str, grammar: str,
                     *, timeout: int = 600) -> str:
    """Query an ALREADY-RUNNING local llama-server and return the raw JSON string.

    *** USER WIRES THE LIVE PATH; THIS HARNESS NEVER LAUNCHES A SERVER. ***

    This is the single GPU-touching seam. It is deliberately a thin, dependency-free
    POST so the user can point it at the gemma-4-31B llama-server they launched under
    single-launch preflight (see docs/LOCAL_TRIAGE.md). It mirrors the proven
    local race-harness client (race_harness/http_client.py): POST /v1/chat/completions,
    stream:false, reasoning_format:"none" (the A4 "<think> conflicts with grammar"
    gotcha — thinking MUST be off), grammar = GBNF text.

    If --mock is passed on the CLI, the harness uses mock_local_model() instead and
    this function is never called (so a dry-run needs no GPU and no server).
    """
    import time
    import urllib.request

    url = endpoint.rstrip("/")
    if not url.endswith("/v1/chat/completions"):
        url += "/v1/chat/completions"
    body = {
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 1024,
        "temperature": 0.0,          # deterministic drafting
        "stream": False,
        "reasoning_format": "none",  # A4 gotcha: disable <think> or grammar conflicts
        "grammar": grammar,          # llama.cpp GBNF — schema-valid by construction
        "cache_prompt": True,
    }
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    for attempt in range(3):         # transient-retry only; never fabricate
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.loads(r.read())
            return data["choices"][0]["message"]["content"].strip()
        except Exception as e:        # noqa: BLE001
            if attempt == 2:
                raise RuntimeError(f"local model call failed after retries: {e}")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("unreachable")
# ===========================================================================


def mock_local_model(prompt: str, table_uid: str, ctx: dict) -> str:
    """Deterministic, NO-GPU stand-in for call_local_model used by --mock.

    Returns a grammar-shaped JSON string. It fabricates NOTHING from the table_uid;
    it draws only from the `ctx` (source text/CSV header) the harness passed in, so
    the dry-run faithfully exercises BOTH gate branches (grounded-AUTO and
    ungrounded/low-conf-REVIEW) without any model. The behavior is keyed off simple
    cues in ctx so the test fixtures can drive specific routing outcomes.
    """
    src = (ctx.get("source_text") or "")
    header = ctx.get("csv_header") or []
    title = ctx.get("_mock_title")          # a title visible in src => from_source
    page = ctx.get("_mock_page")
    confidence = ctx.get("_mock_confidence", "high")
    rec: dict = {}
    fb: dict = {}
    if ctx.get("_mock_claim_from_source"):
        # Simulate a model that CLAIMS from_source for a title not in the context
        # (the costliest hallucination the gate must catch).
        rec["title_raw"] = title
        fb["title_raw"] = "from_source"
    elif title and title in src:
        rec["title_raw"] = title
        fb["title_raw"] = "from_source"
        rec["title_en"] = ctx.get("_mock_title_en", title)
        fb["title_en"] = "agent_inferred"
    else:
        rec["title_raw"] = None
        fb["title_raw"] = "not_captured"
    if page is not None:
        rec["page"] = str(page)
        rec["page_basis"] = "exact" if str(page) in src else "chunk_derived"
        fb["page"] = "from_source" if str(page) in src else "agent_inferred"
    if header:
        rec["units"] = ctx.get("_mock_units", "thousand rubles")
        fb["units"] = "agent_inferred"
    rec["field_basis"] = fb
    rec["transcription_status"] = ctx.get("_mock_transcription", "H")
    rec["enrichment_confidence"] = confidence
    if ctx.get("_mock_taxonomy"):
        rec["taxonomy_suggestions"] = ctx["_mock_taxonomy"]
    return json.dumps(rec, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Deterministic checker — validate the local draft's shape & vocab (cheap mirror
# of rdb_merge_patches.validate_line so we route, not crash, on a bad draft).
# ---------------------------------------------------------------------------
def check_draft(raw: str) -> tuple[dict | None, list[str]]:
    """Parse + structurally validate a local draft. Returns (record|None, problems).
    A non-empty `problems` list means the draft cannot be auto-trusted -> REVIEW."""
    problems: list[str] = []
    try:
        rec = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, [f"draft not valid JSON: {e}"]
    if not isinstance(rec, dict):
        return None, ["draft is not a JSON object"]

    fb = rec.get("field_basis")
    if not isinstance(fb, dict):
        problems.append("missing/invalid field_basis")
        fb = {}
    # Every drafted metadata field must carry an in-vocab basis.
    for f in DRAFTABLE_FIELDS:
        if f in rec:
            b = fb.get(f)
            if b is None:
                problems.append(f"field_basis missing for {f}")
            elif b not in BASIS_VOCAB:
                problems.append(f"basis {b!r} for {f} not in vocab")
    if rec.get("page_basis") is not None and rec["page_basis"] not in PAGE_BASIS_VOCAB:
        problems.append(f"page_basis {rec['page_basis']!r} not in vocab")
    ts = rec.get("transcription_status")
    if ts is not None and ts not in TRANSCRIPTION_VOCAB:
        problems.append(f"transcription_status {ts!r} not in vocab")
    if ts == "V":
        problems.append("draft claimed transcription_status=V (reserved for audit)")
    os_ = rec.get("obs_status")
    if os_ is not None and os_ not in OBS_STATUS_VOCAB:
        problems.append(f"obs_status {os_!r} not in vocab")
    conf = rec.get("enrichment_confidence")
    if conf not in ENRICH_CONF_VOCAB:
        problems.append("missing/invalid enrichment_confidence")
    return rec, problems


# ---------------------------------------------------------------------------
# Confidence gate — decide AUTO vs REVIEW for a checked draft.
# ---------------------------------------------------------------------------
def gate(rec: dict, ctx: dict, gate_cfg: dict) -> tuple[str, list[str]]:
    """Return ('auto'|'review', reasons). reasons explains a REVIEW route."""
    reasons: list[str] = []
    conf = rec.get("enrichment_confidence", "low")
    if _CONF_RANK.get(conf, 0) < _CONF_RANK[gate_cfg["min_confidence"]]:
        reasons.append(f"confidence {conf} < {gate_cfg['min_confidence']}")

    ts = rec.get("transcription_status")
    if ts in set(gate_cfg.get("review_if_transcription_in", [])):
        reasons.append(f"transcription_status={ts} (hard-to-read)")

    fb = rec.get("field_basis", {})
    # from_source grounding check: a from_source claim must be supported by the
    # source text the harness provided. If we cannot confirm the value's presence,
    # the claim is unsafe to auto-commit -> review (do NOT silently downgrade; an
    # Opus reviewer decides whether it's from_source or agent_inferred).
    if gate_cfg.get("require_from_source_grounding", True):
        src = ctx.get("source_text") or ""
        for f in DRAFTABLE_FIELDS:
            if fb.get(f) == "from_source":
                val = rec.get(f)
                if val and str(val) not in src:
                    reasons.append(f"ungrounded from_source claim on {f}")

    # All-not_captured + not fully confident => the model likely couldn't parse.
    drafted = [f for f in DRAFTABLE_FIELDS if f in rec]
    all_nc = drafted and all(rec.get(f) is None for f in drafted)
    floor = gate_cfg.get("review_if_all_not_captured_and_conf_below", "high")
    if all_nc and _CONF_RANK.get(conf, 0) < _CONF_RANK[floor]:
        reasons.append("recovered nothing and not fully confident")

    return ("review" if reasons else "auto"), reasons


# ---------------------------------------------------------------------------
# Patch assembly — turn an AUTO draft into a PATCH_CONTRACT line. The harness
# injects identity keys deterministically and tags provenance.
# ---------------------------------------------------------------------------
def to_patch_line(rec: dict, *, table_uid: str, doc_id: str, run_id: str) -> dict:
    """Build a contract-shaped patch dict for an AUTO-accepted draft.

    Provenance tag: enrichment patches carry their basis per field; we additionally
    stamp a `verification_status` of 'auto_local' so downstream (and the audit) can
    tell A4-drafted-auto rows from Opus-reviewed and human-verified rows. This rides
    in quality_observations (a sidecar field the merger preserves) AND is the value
    the audit spot-check upgrades to 'V' — see the gate policy doc."""
    out: dict = {"table_uid": table_uid, "doc_id": doc_id, "run_id": run_id}
    fb = dict(rec.get("field_basis", {}))
    for f in DRAFTABLE_FIELDS:
        if f in rec:
            out[f] = rec[f]
    if "page" in out and rec.get("page_basis"):
        out["page_basis"] = rec["page_basis"]
    out["field_basis"] = {k: v for k, v in fb.items() if k in METADATA_FIELDS}
    for opt in ("obs_status", "transcription_status", "taxonomy_suggestions",
                "concordance_hint", "enrichment_confidence"):
        if rec.get(opt) is not None:
            out[opt] = rec[opt]
    # Provenance stamp (auto vs reviewed). Kept in quality_observations so it
    # survives the merge as an organize-inbox sidecar; never claims 'V'.
    obs = list(rec.get("quality_observations") or [])
    obs.append("verification_status=auto_local")          # A4 gemma-4-31B draft
    out["quality_observations"] = obs
    return out


def build_prompt(ctx: dict, table_uid: str) -> str:
    """Assemble the local-model drafting prompt. The model is asked ONLY to draft
    the metadata payload (no identity keys), grounded strictly in the provided
    context. The honesty rules are embedded verbatim."""
    header = ctx.get("csv_header") or []
    return (
        "You recover honest metadata for ONE extracted data table. Output EXACTLY "
        "one JSON object matching the supplied grammar. Do not add prose.\n\n"
        "HONESTY RULES (HARD):\n"
        "- A field is \"from_source\" ONLY if its value appears verbatim in the "
        "SOURCE TEXT below. Translations/transliterations are always "
        "\"agent_inferred\".\n"
        "- If you cannot see a field, set it to null with field_basis "
        "\"not_captured\". NEVER invent titles, pages, units, or footnotes.\n"
        "- transcription_status is YOUR read fidelity (H/L/R/X); never V.\n"
        "- Set enrichment_confidence honestly (high only if you are sure).\n\n"
        f"CSV HEADER: {json.dumps(header, ensure_ascii=False)}\n"
        f"SOURCE TEXT (the chunk context for this table):\n"
        f"{ctx.get('source_text') or '[none provided]'}\n"
    )


# ---------------------------------------------------------------------------
# Context loader — read the source CSV header + nearby chunk text for a table.
# Pure read; mirrors the enrich subagent's "where to look" without an LLM.
# ---------------------------------------------------------------------------
def load_context(cfg: Config, source_relpath: str, doc_id: str) -> dict:
    ctx: dict = {"csv_header": [], "source_text": ""}
    csv_path = cfg.project_root / source_relpath
    try:
        import csv as _csv
        with open(csv_path, "r", encoding="utf-8", newline="") as f:
            r = _csv.reader(f)
            ctx["csv_header"] = next(r, [])
    except Exception:  # noqa: BLE001
        pass
    # Best-effort chunk context: find a chunk number in the CSV filename and read
    # the matching body file. This is intentionally simple; the live harness can
    # be extended per project layout. Failure => empty source_text (=> from_source
    # claims will be ungrounded => routed to REVIEW, the safe default).
    import re
    m = re.search(r"chunks?_(\d+)", Path(source_relpath).name)
    doc_dir = cfg.kb_root / doc_id
    if m and doc_dir.is_dir():
        n = m.group(1)
        texts = list(doc_dir.glob(f"*{n}*.md")) + list((doc_dir / "Text").glob(f"*{n}*.md"))
        for t in texts[:2]:
            try:
                ctx["source_text"] += t.read_text(encoding="utf-8")[:8000] + "\n"
            except Exception:  # noqa: BLE001
                pass
    return ctx


def select_tables(cfg: Config, doc_id: str | None, limit: int | None) -> list[dict]:
    """READ-ONLY select of pending tables (+ source relpath) from the DB."""
    if not cfg.db_path.exists():
        die(f"robertdb.sqlite not found: {cfg.db_path}")
    con = sqlite3.connect(f"file:{cfg.db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    q = ("SELECT table_uid, doc_id, source_relpath FROM xtables "
         "WHERE enrichment_status='pending' AND is_marker_file=0")
    params: list = []
    if doc_id:
        q += " AND doc_id=?"
        params.append(doc_id)
    q += " ORDER BY table_uid"
    if limit:
        q += f" LIMIT {int(limit)}"
    rows = [dict(r) for r in con.execute(q, params).fetchall()]
    con.close()
    return rows


def run_triage(cfg: Config, run_id: str, *, doc_id: str | None, endpoint: str | None,
               use_mock: bool, gate_cfg: dict, limit: int | None,
               tables_override: list[dict] | None = None) -> dict:
    """Core loop. Returns a summary dict. Writes auto patches + review queue."""
    grammar = GRAMMAR_PATH.read_text(encoding="utf-8")
    tables = tables_override if tables_override is not None else \
        select_tables(cfg, doc_id, limit)

    patch_dir = cfg.enrich_dir / "patches" / run_id
    triage_dir = cfg.enrich_dir / "triage" / run_id
    auto_lines: dict[str, list[str]] = {}          # doc_id -> patch lines
    review_records: list[dict] = []
    counts = Counter()

    for t in tables:
        tuid, tdoc, relpath = t["table_uid"], t["doc_id"], t["source_relpath"]
        ctx = t.get("_ctx") or load_context(cfg, relpath, tdoc)
        prompt = build_prompt(ctx, tuid)
        try:
            if use_mock:
                raw = mock_local_model(prompt, tuid, ctx)
            else:
                if not endpoint:
                    die("--endpoint required when not --mock")
                raw = call_local_model(endpoint, prompt, grammar)
        except Exception as e:  # noqa: BLE001 — model/transport error => REVIEW, never fabricate
            counts["model_error_to_review"] += 1
            review_records.append({"table_uid": tuid, "doc_id": tdoc,
                                   "source_relpath": relpath,
                                   "route": "review", "reasons": [f"model error: {e}"],
                                   "draft": None})
            continue

        rec, problems = check_draft(raw)
        if rec is None or problems:
            counts["bad_draft_to_review"] += 1
            review_records.append({"table_uid": tuid, "doc_id": tdoc,
                                   "source_relpath": relpath, "route": "review",
                                   "reasons": problems or ["unparseable draft"],
                                   "draft": raw})
            continue

        route, reasons = gate(rec, ctx, gate_cfg)
        if route == "auto":
            line = to_patch_line(rec, table_uid=tuid, doc_id=tdoc, run_id=run_id)
            auto_lines.setdefault(tdoc, []).append(
                json.dumps(line, ensure_ascii=False))
            counts["auto"] += 1
        else:
            review_records.append({"table_uid": tuid, "doc_id": tdoc,
                                   "source_relpath": relpath, "route": "review",
                                   "reasons": reasons, "draft": rec})
            counts["review"] += 1

    # Write AUTO patches (one .jsonl per doc — exactly the contract layout the
    # merger consumes). These are merged by rdb_merge_patches.py unchanged.
    written = []
    for tdoc, lines in auto_lines.items():
        outp = patch_dir / f"{tdoc}.jsonl"
        atomic_write_text(outp, "\n".join(lines) + ("\n" if lines else ""))
        written.append(str(outp))

    # Write the REVIEW queue + a triage manifest the enrich orchestrator hands to
    # Opus subagents (only these tables cost Opus tokens now).
    if review_records:
        rq = triage_dir / "review_queue.jsonl"
        atomic_write_text(rq, "".join(
            json.dumps(r, ensure_ascii=False) + "\n" for r in review_records))

    total = sum(counts[k] for k in ("auto", "review", "bad_draft_to_review",
                                    "model_error_to_review"))
    summary = {
        "run_id": run_id, "doc_filter": doc_id, "mock": use_mock,
        "tables_seen": len(tables), "auto": counts["auto"],
        "review": counts["review"] + counts["bad_draft_to_review"]
                  + counts["model_error_to_review"],
        "review_breakdown": {"gate": counts["review"],
                             "bad_draft": counts["bad_draft_to_review"],
                             "model_error": counts["model_error_to_review"]},
        "auto_fraction": round(counts["auto"] / total, 4) if total else 0.0,
        "patches_written": written,
        "review_queue": str(triage_dir / "review_queue.jsonl") if review_records else None,
        "gate_policy": gate_cfg,
        "generated_at": utcnow(),
    }
    atomic_write_text(triage_dir / "TRIAGE_REPORT.json",
                      json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


def resolve_gate(cfg: Config) -> dict:
    """Merge config-supplied gate overrides over DEFAULT_GATE. Config key:
    kb.enrich_triage.gate (optional)."""
    g = dict(DEFAULT_GATE)
    user = (cfg.raw.get("kb", {}).get("enrich_triage", {}) or {}).get("gate", {})
    if isinstance(user, dict):
        g.update(user)
    return g


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Robert DB local-model enrichment triage")
    ap.add_argument("--config", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--doc", help="restrict to one doc_id (else all pending)")
    ap.add_argument("--endpoint", help="running llama-server base URL (live mode)")
    ap.add_argument("--mock", action="store_true",
                    help="use the built-in NO-GPU mock model (dry-run)")
    ap.add_argument("--limit", type=int, help="cap number of tables (smoke tests)")
    args = ap.parse_args(argv)

    try:
        cfg = Config(args.config)
    except Exception as e:  # noqa: BLE001
        die(f"config error: {e}")

    # Flag gate: default OFF. Live runs require the config to opt in; --mock is
    # always allowed (it is a CPU test and writes nothing to the DB).
    mode = (cfg.raw.get("kb", {}).get("enrich_triage", {}) or {}).get("mode", "off")
    if not args.mock and mode == "off":
        die("kb.enrich_triage.mode is 'off' (default). Enable it in robertdb_config.json "
            "to run live triage, or pass --mock for a CPU dry-run. See "
            "docs/LOCAL_TRIAGE.md.")

    gate_cfg = resolve_gate(cfg)
    summary = run_triage(cfg, args.run_id, doc_id=args.doc, endpoint=args.endpoint,
                         use_mock=args.mock, gate_cfg=gate_cfg, limit=args.limit)

    print(f"rdb_triage_route [{'MOCK' if args.mock else 'LIVE'}] run_id={args.run_id}")
    print(f"  tables seen   : {summary['tables_seen']}")
    print(f"  AUTO -> patch : {summary['auto']}")
    print(f"  REVIEW -> Opus: {summary['review']}  {summary['review_breakdown']}")
    print(f"  auto fraction : {summary['auto_fraction']:.1%}")
    for p in summary["patches_written"]:
        print(f"  wrote patch   : {p}")
    if summary["review_queue"]:
        print(f"  review queue  : {summary['review_queue']}")
    print(f"  report        : {cfg.enrich_dir / 'triage' / args.run_id / 'TRIAGE_REPORT.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
