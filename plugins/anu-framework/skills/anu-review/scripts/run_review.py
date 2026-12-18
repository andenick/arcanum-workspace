#!/usr/bin/env python3
"""
run_review.py - Anu Review orchestrator (contract v5.3, repaired 2026-10-09)

Implements the anu-review SKILL.md contract as written:

* D1-D12 are the weighted dimensions (weights 6/5/8/9/10/8/9/12/6/8/7/12 = 100%).
* D10 is ONE formula: 0.35*D10a + 0.55*D10b + 0.10*D10c (no bonus).
* D13 (Data Authenticity) and D14 (Outward-Facing Intelligibility) are GATES.
  A failing D13 forces INCOMPLETE; a missing/unverified D13 cannot reach COMPLETE;
  EXEMPLARY needs D14 >= 90; D14 < 90 blocks external distribution.
* The mandatory source-material reading (SKILL "Mandatory Source Material Reading") is
  a receipt the reviewer supplies.  No receipt => the level is UNVERIFIED, never a
  presence-based COMPLETE.  Missing evidence is UNVERIFIED, not PASS.
* The eight legacy presence checks (token/file-existence scans) are kept only as
  *diagnostics*; they carry weight 0 and cannot raise the level.

What this program can and cannot establish
------------------------------------------
Mechanical (computed from files on disk): D3 D4 D5 D6 D7 D9 D12, D10a, D13 items 1-3/5/6,
D0 presence.  Not mechanical, so they come from the evidence receipt (``--evidence``) or
stay UNVERIFIED: D1, D2, D8 execution, D10b, D10c, D11, D13 item 4 (values trace to a
source), D14, and the source-reading receipt itself.  A receipt value may only LOWER a
mechanical score (effective = min), never raise it.  The program cannot tell whether a
receipt is honest: real original-source reads remain the reviewer's job.

Evidence receipt (JSON)::

    {"schema": "anu-review-evidence-v1",
     "source_reading": {"performed": true, "reader": "...", "claims_checked": 3,
                        "values_traced": true},
     "dimension_scores": {"D1": 0-100, "D2": 0-100, "D11": 0-100},
     "d8_execution": {"required": n, "passed": n},
     "d10": {"d10a": 0-100 (optional cap), "d10b": 0-100, "d10c": 0-100},
     "d14": {"score": 0-100}}

Backward compatibility: ``run_chapter_review(chapter_num, project_root, chapter_title,
series_ids)`` and the CLI arguments are unchanged; ``evidence`` is a new optional
keyword.  ``dimensions`` is now keyed ``D1``..``D12`` (it was ``dpr``, ``epr``, ...);
the legacy checks moved to ``ChapterReview.diagnostics``.
"""

import csv
import io
import json
import re
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from validate_dpr import validate_chapter_dprs  # noqa: E402
from validate_epr import validate_epr_file  # noqa: E402

CONTRACT_VERSION = "5.3"

# D1-D12 weights (percent of 100).  Sum must be exactly 100.
WEIGHTS: Dict[str, float] = {
    "D1": 6, "D2": 5, "D3": 8, "D4": 9, "D5": 10, "D6": 8,
    "D7": 9, "D8": 12, "D9": 6, "D10": 8, "D11": 7, "D12": 12,
}
DIM_NAMES: Dict[str, str] = {
    "D1": "KB Completeness", "D2": "Absorption Quality", "D3": "Research Coverage",
    "D4": "Decomposition Coverage", "D5": "DPR Completeness", "D6": "EPR Completeness",
    "D7": "Chopped Validation", "D8": "Replicator Scripts", "D9": "Extenbook Quality",
    "D10": "Viz Integration & Quality", "D11": "Test Coverage", "D12": "Documentation",
}
assert abs(sum(WEIGHTS.values()) - 100.0) < 1e-9

# D10 sub-weights: ONE formula (SKILL v5.3 amendment).  D10c is NOT a bonus.
D10_WEIGHTS = (0.35, 0.55, 0.10)

SYNTHETIC_STATUSES = {
    "synthetic", "placeholder", "approximated", "frozen", "estimated",
    "estimated_from_benchmarks",
}
NON_BOOK_CLASSES = {"theoretical", "extension_only"}
RANDOM_RE = re.compile(
    r"\b(?:np|numpy)\.random\b|^\s*import\s+random\b|^\s*from\s+random\s+import\b"
    r"|\brandom\.(?:seed|rand|random|randint|choice|choices|normal|uniform|sample|shuffle)\b",
    re.MULTILINE,
)
EXTENBOOK_SHEETS = ("Data", "Provenance", "Research", "Construction")


# --------------------------------------------------------------------------- dataclasses
@dataclass
class DimensionScore:
    """Score for a single review dimension.

    ``score`` is a fraction 0..1, or None when the dimension is UNVERIFIED (no mechanical
    basis and no receipt).  ``basis`` says where the number came from.
    """
    name: str
    weight: float
    score: Optional[float]
    max_score: float = 1.0
    details: str = ""
    issues: List[str] = field(default_factory=list)
    basis: str = "mechanical"

    @property
    def verified(self) -> bool:
        return self.score is not None

    @property
    def weighted_score(self) -> float:
        return (self.score or 0.0) * self.weight

    @property
    def percentage(self) -> float:
        return ((self.score or 0.0) / self.max_score) * 100 if self.max_score > 0 else 0


@dataclass
class ChapterReview:
    """Complete review results for a chapter."""
    chapter_number: int
    chapter_title: str
    series_ids: List[str]
    series_count: int
    dimensions: Dict[str, DimensionScore]
    overall_score: float                      # fraction 0..1; provisional when dims are unverified
    certification_level: str                  # EXEMPLARY|COMPLETE|ADEQUATE|INCOMPLETE|UNVERIFIED
    gaps: List[str]
    action_items: List[Tuple[str, str]]       # (priority, action)
    timestamp: str
    contract_version: str = CONTRACT_VERSION
    d0: Dict[str, Any] = field(default_factory=dict)
    d13: Dict[str, Any] = field(default_factory=dict)
    d14: Dict[str, Any] = field(default_factory=dict)
    blockers: List[str] = field(default_factory=list)
    unverified: List[str] = field(default_factory=list)
    provisional: bool = True
    external_distribution: str = "NOT_ASSESSED"
    source_reading: Dict[str, Any] = field(default_factory=dict)
    validation_class_partition: Dict[str, int] = field(default_factory=dict)
    diagnostics: Dict[str, DimensionScore] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)
    limits: List[str] = field(default_factory=list)


# --------------------------------------------------------------------------- scoring primitives
def compute_d10(d10a: float, d10b: float, d10c: float) -> float:
    """D10 = 0.35*D10a + 0.55*D10b + 0.10*D10c (percent in, percent out). No bonus."""
    wa, wb, wc = D10_WEIGHTS
    return wa * d10a + wb * d10b + wc * d10c


def get_certification_level(score: float) -> str:
    """Score band only (score as a fraction).  Gates are applied by decide_certification."""
    if score >= 0.95:
        return "EXEMPLARY"
    elif score >= 0.85:
        return "COMPLETE"
    elif score >= 0.70:
        return "ADEQUATE"
    else:
        return "INCOMPLETE"


def decide_certification(
    score: float,
    d13_verdict: Optional[str],
    d14: Optional[float],
    source_receipt: bool,
    all_verified: bool,
    blockers: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Apply the SKILL v5.2/v5.3 certification rules.  ``score`` is percent (0-100).

    * any blocker or D13 FAIL                       -> INCOMPLETE (D13: "regardless of the weighted score")
    * D13 not PASS (missing/UNVERIFIED), no source-reading receipt, or any D1-D12
      dimension unverified                          -> UNVERIFIED (never COMPLETE/EXEMPLARY)
    * otherwise the score band, with EXEMPLARY needing D14 >= 90 (else COMPLETE)
    * external distribution: APPROVED only with D14 >= 90 and level COMPLETE/EXEMPLARY;
      BLOCKED when D14 < 90; NOT_ASSESSED when D14 is missing.
    """
    blockers = list(blockers or [])
    reasons: List[str] = []
    if blockers:
        level = "INCOMPLETE"
        reasons.append("blocker(s): " + "; ".join(blockers))
    elif d13_verdict == "FAIL":
        level = "INCOMPLETE"
        reasons.append("D13 Data Authenticity FAIL forces INCOMPLETE regardless of score")
    elif d13_verdict != "PASS":
        level = "UNVERIFIED"
        reasons.append(f"D13 verdict is {d13_verdict!r}, not PASS: COMPLETE/EXEMPLARY unavailable")
    elif not source_receipt:
        level = "UNVERIFIED"
        reasons.append("no valid source-material-reading receipt (SKILL: mandatory before scoring)")
    elif not all_verified:
        level = "UNVERIFIED"
        reasons.append("one or more of D1-D12 has no evidence (UNVERIFIED is not PASS)")
    else:
        level = get_certification_level(score / 100.0)
        if level == "EXEMPLARY" and (d14 is None or d14 < 90):
            level = "COMPLETE"
            reasons.append("EXEMPLARY needs D14 >= 90; capped at COMPLETE")
    if d14 is None:
        external = "NOT_ASSESSED"
        reasons.append("D14 not assessed: external distribution not approved")
    elif d14 < 90:
        external = "BLOCKED"
        reasons.append(f"D14 = {d14:g} < 90: external distribution blocked")
    elif level in ("COMPLETE", "EXEMPLARY"):
        external = "APPROVED"
    else:
        external = "NOT_ASSESSED"
        reasons.append("D14 passes but the level does not permit distribution")
    return {"level": level, "external_distribution": external, "reasons": reasons}


# --------------------------------------------------------------------------- file helpers
def _read_json(path: Path) -> Tuple[Any, Optional[str]]:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except FileNotFoundError:
        return None, f"{path.name} not found"
    except Exception as exc:  # malformed JSON, encoding
        return None, f"{path.name} unreadable: {exc}"


def _first_existing(*cands: Path) -> Optional[Path]:
    for c in cands:
        if c.exists():
            return c
    return None


@dataclass
class Layout:
    tech: Path
    registry: Path
    docs_dir: Path
    research_dir: Path
    chopped_dir: Optional[Path]
    extenbook_dir: Optional[Path]
    figures_dir: Optional[Path]
    shiny_dir: Optional[Path]
    loading_dir: Optional[Path]
    processing_dir: Optional[Path]
    validation_dir: Optional[Path]
    legacy_data_dir: Path
    legacy_app_root: Path
    legacy_docs_dir: Path


DEFAULT_REVIEW_LAYOUT = {
    "viz_app_root": "Technical/ShinyApp",
    "anu_app_root": "Technical/AnuShinyApp",
    "absorbed_data_dir": "absorbed",
}


def load_review_layout(project_root) -> dict:
    """Return the project's review layout, defaults merged with the registry.

    Reads `review_layout` from <project>/Technical/series_registry.json (falling
    back to <project>/series_registry.json). Keys: viz_app_root, anu_app_root,
    absorbed_data_dir.
    """
    layout = dict(DEFAULT_REVIEW_LAYOUT)
    for candidate in (Path(project_root) / "Technical" / "series_registry.json",
                      Path(project_root) / "series_registry.json"):
        if not candidate.exists():
            continue
        try:
            reg = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        declared = reg.get("review_layout") if isinstance(reg, dict) else None
        if isinstance(declared, dict):
            layout.update({k: v for k, v in declared.items() if isinstance(v, str)})
        break
    return layout


def resolve_layout(project_root: Path) -> Layout:
    """Find the module's directories.  Supports the Anu v12 module layout
    (series_registry.json at the module root) and the legacy R Shiny layout
    whose directories come from the registry's `review_layout` block (neutral defaults)."""
    root = Path(project_root)
    cfg = load_review_layout(root)
    viz_root = root / cfg["viz_app_root"]
    tech = _first_existing(
        *(c for c in (root, root / "Technical") if (c / "series_registry.json").exists())
    ) or (root / "Technical" if (root / "Technical").exists() else root)
    docs = _first_existing(tech / "docs" / "series", viz_root / "docs" / "series") \
        or (tech / "docs" / "series")
    rep = tech / "ANU_REPLICATOR"
    return Layout(
        tech=tech,
        registry=tech / "series_registry.json",
        docs_dir=docs,
        research_dir=_first_existing(tech / "research", viz_root / "research") or (tech / "research"),
        chopped_dir=_first_existing(tech / "chopped", rep / "data" / "final-data" / "chopped"),
        extenbook_dir=_first_existing(tech / "extenbooks", rep / "data" / "final-data" / "extenbooks"),
        figures_dir=_first_existing(tech / "figures", rep / "data" / "final-data" / "figures"),
        shiny_dir=_first_existing(tech / "shiny", rep / "data" / "final-data" / "shiny"),
        loading_dir=_first_existing(tech / "code" / "L01_loaders", rep / "scripts" / "loading"),
        processing_dir=_first_existing(tech / "code" / "P02_processors", rep / "scripts" / "processing"),
        validation_dir=_first_existing(tech / "code" / "V03_validators", rep / "scripts" / "validation"),
        legacy_data_dir=viz_root / "data" / cfg["absorbed_data_dir"],
        legacy_app_root=root / cfg["anu_app_root"],
        legacy_docs_dir=viz_root / "docs" / "series",
    )


def load_registry(path: Path) -> Tuple[Optional[Dict[str, Dict[str, Any]]], Optional[str]]:
    obj, err = _read_json(path)
    if err:
        return None, err
    series = obj.get("series", obj) if isinstance(obj, dict) else obj
    if isinstance(series, list):
        out = {}
        for e in series:
            if isinstance(e, dict):
                sid = e.get("series_id") or e.get("id")
                if sid:
                    out[str(sid)] = e
        series = out
    if not isinstance(series, dict) or not all(isinstance(v, dict) for v in series.values()):
        return None, "series_registry.json has no recognisable series mapping"
    return series, None


def resolve_scope(reg: Optional[Dict[str, Any]], chapter: int, series_ids: Optional[List[str]]) -> List[str]:
    if series_ids:
        return list(series_ids)
    if not reg:
        return []
    if chapter and chapter > 0:
        return [s for s, e in reg.items() if e.get("chapter") == chapter]
    return list(reg)


# --------------------------------------------------------------------------- CSV validation (D7 / data integrity)
_EMPTY = {"", "na", "nan", "n/a", "."}
_LONG_NUMERIC = {"year", "value", "x_value", "value_interval", "x_interval"}


def _is_num(cell: str) -> bool:
    c = cell.strip().lower()
    if c in _EMPTY:
        return True
    try:
        float(c)
        return True
    except ValueError:
        return False


def validate_csv_file(path: Path) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Validate a chopped / chapter data CSV (wide with 'year' first column, or long with
    a 'subseries_id' column).  Returns (ok, issues, info)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except Exception as exc:
        return False, [f"{path.name}: unreadable ({exc})"], {}
    rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
    if len(rows) < 2:
        return False, [f"{path.name}: fewer than 2 non-empty rows (needs a header and data)"], {}
    hi = next((i for i, r in enumerate(rows[:3]) if r and r[0].strip().lower() == "year"), None)
    if hi is None:
        return False, [f"{path.name}: no header row with 'year' as first column in the first 3 rows"], {}
    header = [h.strip() for h in rows[hi]]
    data = rows[hi + 1:]
    issues: List[str] = []
    if len(header) < 2:
        issues.append(f"{path.name}: header has no data column")
    if not data:
        issues.append(f"{path.name}: no data rows")
    long_fmt = "subseries_id" in [h.lower() for h in header]
    numeric_cols = (
        [i for i, h in enumerate(header) if h.lower() in _LONG_NUMERIC] if long_fmt
        else list(range(len(header)))
    )
    bad = 0
    for r in data:
        if len(r) > len(header):
            bad += 1
            continue
        for i in numeric_cols:
            if i < len(r) and not _is_num(r[i]):
                bad += 1
                break
        if r and not r[0].strip():
            bad += 1
    if bad:
        issues.append(f"{path.name}: {bad} data row(s) with non-numeric or mis-shaped cells")
    if not long_fmt:
        dup = {h for h in header if header.count(h) > 1}
        if dup:
            issues.append(f"{path.name}: duplicate column ids {sorted(dup)}")
    info: Dict[str, Any] = {"long": long_fmt, "rows": len(data), "columns": header}
    if long_fmt:
        sidx, yidx = header.index(next(h for h in header if h.lower() == "subseries_id")), 0
        vidx = next((i for i, h in enumerate(header) if h.lower() == "value"), None)
        seen: Dict[Tuple[str, str], str] = {}
        conflicts = 0
        for r in data:
            if len(r) <= max(sidx, yidx) or vidx is None or vidx >= len(r):
                continue
            key = (r[sidx], r[yidx])
            if key in seen and seen[key] != r[vidx]:
                conflicts += 1
            seen[key] = r[vidx]
        if conflicts:
            issues.append(f"{path.name}: {conflicts} conflicting duplicate (subseries, year) keys")
        info["subseries"] = sorted({r[sidx] for r in data if len(r) > sidx})
    return (not issues), issues, info


# --------------------------------------------------------------------------- evidence receipt
def _pct(x: Any) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if 0.0 <= v <= 100.0 else None


def interpret_evidence(evidence: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    ev = evidence if isinstance(evidence, dict) else {}
    issues: List[str] = []
    sr = ev.get("source_reading") if isinstance(ev.get("source_reading"), dict) else {}
    claims = sr.get("claims_checked")
    source_ok = bool(sr.get("performed") is True and isinstance(claims, int) and claims >= 1)
    if evidence and not source_ok:
        issues.append("source_reading receipt is not valid (needs performed=true and claims_checked>=1)")
    dims: Dict[str, float] = {}
    for k, v in (ev.get("dimension_scores") or {}).items():
        p = _pct(v)
        if p is None:
            issues.append(f"dimension_scores[{k}]={v!r} ignored (not 0-100)")
        else:
            dims[str(k)] = p
    d8 = ev.get("d8_execution") if isinstance(ev.get("d8_execution"), dict) else None
    d8pct = None
    if d8:
        req, passed = d8.get("required"), d8.get("passed")
        if isinstance(req, (int, float)) and isinstance(passed, (int, float)) and req > 0 and 0 <= passed <= req:
            d8pct = 100.0 * passed / req
        else:
            issues.append("d8_execution ignored (needs 0 <= passed <= required, required > 0)")
    d10 = {k: _pct(v) for k, v in (ev.get("d10") or {}).items() if k in ("d10a", "d10b", "d10c")}
    d14 = _pct((ev.get("d14") or {}).get("score")) if isinstance(ev.get("d14"), dict) else None
    return {
        "source_ok": source_ok,
        "source": sr,
        "values_traced": sr.get("values_traced") if isinstance(sr.get("values_traced"), bool) else None,
        "dims": dims, "d8": d8pct, "d10": d10, "d14": d14, "issues": issues,
        "present": bool(evidence),
    }


# --------------------------------------------------------------------------- mechanical dimensions
def _dim(key: str, pct: Optional[float], details: str, issues: List[str], basis: str) -> DimensionScore:
    return DimensionScore(
        name=DIM_NAMES[key], weight=WEIGHTS[key] / 100.0,
        score=None if pct is None else max(0.0, min(1.0, pct / 100.0)),
        details=details, issues=issues, basis=basis,
    )


def _with_receipt(key: str, mech: Optional[float], ev: Dict[str, Any]) -> Tuple[Optional[float], str]:
    """effective = min(mechanical, receipt); receipt alone supplies non-mechanical dims."""
    rec = ev["dims"].get(key)
    if mech is None and rec is None:
        return None, "unverified"
    if mech is None:
        return rec, "receipt"
    if rec is None:
        return mech, "mechanical"
    return min(mech, rec), "mechanical+receipt(min)"


def _mean(xs: List[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def score_d3(lay: Layout, scope: List[str], reg: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    issues, done, need = [], 0, 0
    for sid in scope:
        if (reg.get(sid) or {}).get("tier") == 2:
            continue
        need += 1
        data, err = _read_json(lay.research_dir / f"{sid}_research.json")
        if err or not isinstance(data, dict):
            issues.append(f"{sid}: research JSON missing or unreadable")
            continue
        ok = bool(data.get("entries") or data.get("methodology_description")) and \
            bool(data.get("methodology_summary")) and bool(data.get("citations") or data.get("source_citation"))
        if ok:
            done += 1
        else:
            issues.append(f"{sid}: research JSON lacks entries / methodology_summary / citations")
    pct = 100.0 * done / need if need else 100.0
    return pct, f"{done}/{need} complete research JSONs", issues


def score_d4(lay: Layout, scope: List[str], reg: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    issues, score_sum, need = [], 0.0, 0
    for sid in scope:
        if (reg.get(sid) or {}).get("tier") == 2:
            continue
        need += 1
        p = lay.docs_dir / f"{sid}_DECOMPOSITION.md"
        if not p.exists():
            issues.append(f"{sid}: DECOMPOSITION missing")
            continue
        t = p.read_text(encoding="utf-8", errors="replace")
        items = [
            bool(re.search(r"quick reference", t, re.I)),
            "|---" in t or "| ---" in t,
            bool(re.search(r"construction|steps|recipe", t, re.I)),
            "mermaid" in t.lower() or "flowchart" in t.lower() or "graph " in t.lower(),
            bool(re.search(r"methodolog|formula|source", t, re.I)),
        ]
        score_sum += sum(items) / len(items)
        if not all(items):
            issues.append(f"{sid}: DECOMPOSITION lacks {5 - sum(items)} of 5 checklist items")
    pct = 100.0 * score_sum / need if need else 100.0
    return pct, f"{need} decompositions checked", issues


def score_d5(lay: Layout, scope: List[str], reg: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    tier1 = [s for s in scope if (reg.get(s) or {}).get("tier") != 2]
    if not tier1:
        return 100.0, "no Tier 1 series", []
    score, results = validate_chapter_dprs(lay.docs_dir, tier1)
    issues = [f"{r.series_id}: {i}" for r in results for i in r.issues if "may be acceptable" not in i]
    return 100.0 * score, f"{sum(1 for r in results if r.file_exists)}/{len(tier1)} DPRs exist (section-token validator)", issues


def needs_epr(entry: Dict[str, Any]) -> bool:
    return entry.get("content_type") in (None, "time_series")  # SKILL: extensions apply to time_series only


def score_d6(lay: Layout, scope: List[str], reg: Dict[str, Any], eprs: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    issues, vals = [], []
    for sid in scope:
        e = reg.get(sid) or {}
        if not needs_epr(e):
            continue
        r = eprs.get(sid)
        if r is None or not r.file_exists:
            vals.append(0.0)
            issues.append(f"{sid}: EPR missing")
        else:
            vals.append(r.score)
            issues.extend(f"{sid}: {i}" for i in r.issues if not i.startswith("FLAG"))
    pct = 100.0 * _mean(vals) if vals else 100.0
    return pct, f"{len(vals)} series need an EPR (others exempt: no extension)", issues


def score_d7(lay: Layout, scope: List[str], reg: Dict[str, Any], chapter: int, meta_text: Optional[str]) -> Tuple[float, str, List[str], List[str]]:
    issues, blockers = [], []
    if lay.chopped_dir is not None:
        vals = []
        for sid in scope:
            if (reg.get(sid) or {}).get("tier") == 2:
                continue
            p = _first_existing(lay.chopped_dir / f"{sid}.csv", lay.chopped_dir / f"{sid}_chopped.csv")
            if p is None:
                vals.append(0.0)
                issues.append(f"{sid}: chopped CSV missing")
                continue
            ok, iss, info = validate_csv_file(p)
            items = [1.0, 1.0 if ok else 0.0]
            if meta_text is not None and info.get("subseries"):
                missing = [s for s in info["subseries"] if f'"{s}"' not in meta_text]
                items.append(0.0 if missing else 1.0)
                if missing:
                    issues.append(f"{sid}: {len(missing)} subseries without SUBSERIES_METADATA entry (V10)")
            if not ok:
                issues.extend(iss)
                blockers.append(f"data file malformed: {p.name}")
            vals.append(_mean(items))
        return 100.0 * _mean(vals) if vals else 100.0, f"{len(vals)} chopped CSVs checked", issues, blockers
    # R Shiny layout: chapter data CSVs
    d = lay.legacy_data_dir
    main = _first_existing(d / f"chapter_{chapter:02d}_data.csv", d / f"chapter_{chapter}_data.csv")
    ext = _first_existing(d / f"chapter_{chapter:02d}_extended.csv", d / f"chapter_{chapter}_extended.csv")
    if main is None:
        return 0.0, "no chapter data CSV", [f"Missing chapter_{chapter}_data.csv"], []
    ok, iss, _ = validate_csv_file(main)
    if not ok:
        issues.extend(iss)
        blockers.append(f"data file malformed: {main.name}")
    if ext is not None:
        ok2, iss2, _ = validate_csv_file(ext)
        if not ok2:
            issues.extend(iss2)
            blockers.append(f"data file malformed: {ext.name}")
        ok = ok and ok2
    return (100.0 if ok else 0.0), "legacy chapter data CSV validated", issues, blockers


def score_d8_presence(lay: Layout, scope: List[str], reg: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    issues, have, need = [], 0, 0
    for sid in scope:
        tier1 = (reg.get(sid) or {}).get("tier") != 2
        for d, label, required in ((lay.loading_dir, "loader", True), (lay.processing_dir, "processor", tier1)):
            if not required:
                continue
            need += 1
            if d is not None and any(d.glob(f"*{sid}*")):
                have += 1
            else:
                issues.append(f"{sid}: {label} script missing")
    pct = 100.0 * have / need if need else 0.0
    return pct, f"{have}/{need} L/P scripts present (presence only; execution needs a receipt)", issues


def _extenbook_ok(p: Path) -> Tuple[bool, str]:
    try:
        with zipfile.ZipFile(p) as z:
            wb = z.read("xl/workbook.xml").decode("utf-8", errors="replace")
    except Exception as exc:
        return False, f"unreadable workbook ({exc})"
    names = re.findall(r'<sheet[^>]*\bname="([^"]+)"', wb) + re.findall(r"<sheet[^>]*\bname='([^']+)'", wb)
    missing = [s for s in EXTENBOOK_SHEETS if s not in names]
    return (not missing), (f"missing sheets {missing}" if missing else "ok")


def score_d9(lay: Layout, scope: List[str], reg: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    issues, ok_n, need = [], 0, 0
    for sid in scope:
        if (reg.get(sid) or {}).get("tier") == 2:
            continue
        need += 1
        p = None if lay.extenbook_dir is None else lay.extenbook_dir / f"{sid}_extenbook.xlsx"
        if p is None or not p.exists():
            issues.append(f"{sid}: extenbook missing")
            continue
        ok, why = _extenbook_ok(p)
        if ok:
            ok_n += 1
        else:
            issues.append(f"{sid}: extenbook {why}")
    pct = 100.0 * ok_n / need if need else 100.0
    return pct, f"{ok_n}/{need} extenbooks with the 4 required sheets (year formatting not inspected)", issues


def score_d10a(lay: Layout, scope: List[str], reg: Dict[str, Any], chapter: int, meta_text: Optional[str]) -> Tuple[float, str, List[str]]:
    issues, passed, total = [], 0, 0
    # figure CSVs
    figs = sorted({f for s in scope for f in (reg.get(s) or {}).get("figures", []) if str(f).startswith("Fig")})
    if figs:
        total += 1
        miss = [f for f in figs if lay.figures_dir is None or not (lay.figures_dir / f"{f}.csv").exists()]
        if miss:
            issues.append(f"figure CSVs missing: {miss}")
        else:
            passed += 1
    # chapter CSV
    chs = sorted({(reg.get(s) or {}).get("chapter") or chapter for s in scope if (reg.get(s) or {}).get("chapter") or chapter})
    if chs:
        total += 1
        miss = [c for c in chs if lay.shiny_dir is None or not (lay.shiny_dir / f"chapter_{int(c):02d}.csv").exists()]
        if miss:
            issues.append(f"shiny chapter CSV missing for chapters {miss}")
        else:
            passed += 1
    # series_catalog.json
    total += 1
    cat, err = _read_json(lay.tech / "series_catalog.json")
    cat_series = cat.get("series", cat) if isinstance(cat, dict) else {}
    miss = [s for s in scope if s not in cat_series] if not err else list(scope)
    if miss:
        issues.append(f"series_catalog.json lacks {len(miss)} scoped series")
    else:
        passed += 1
    # SUBSERIES_METADATA coverage
    total += 1
    if meta_text is None:
        issues.append("SUBSERIES_METADATA.json missing")
    else:
        miss = [s for s in scope if f'"{s}"' not in meta_text and f'"{s}-' not in meta_text]
        if miss:
            issues.append(f"SUBSERIES_METADATA lacks entries for {len(miss)} scoped series")
        else:
            passed += 1
    return 100.0 * passed / total, f"{passed}/{total} data-artifact checks (figure CSVs, chapter CSV, catalog, subseries metadata)", issues


def score_d12(lay: Layout, scope: List[str], reg: Dict[str, Any]) -> Tuple[float, str, List[str]]:
    led, err = _read_json(lay.tech / "ANU_LEDGER.json")
    arts = led.get("artifacts") if isinstance(led, dict) else None
    flags = ("research", "dpr", "epr", "decomposition", "loader", "processor", "validator", "chopped", "extenbook")
    issues, vals = [], []
    if isinstance(arts, dict):
        for sid in scope:
            a = arts.get(sid)
            if not a:
                vals.append(0.0)
                issues.append(f"{sid}: not in ANU_LEDGER.json")
                continue
            got = [bool(a.get(f)) for f in flags]
            vals.append(sum(got) / len(got))
            if not all(got):
                issues.append(f"{sid}: ledger artifacts false: {[f for f, g in zip(flags, got) if not g]}")
        return 100.0 * _mean(vals), "ANU_LEDGER.json per-series artifact coverage", issues
    for sid in scope:
        got = [
            (lay.research_dir / f"{sid}_research.json").exists(),
            (lay.docs_dir / f"{sid}_DPR.md").exists(),
            (lay.docs_dir / f"{sid}_DECOMPOSITION.md").exists(),
        ]
        vals.append(sum(got) / 3)
    return 100.0 * _mean(vals), "no ledger: research/DPR/decomposition presence ratio", issues


# --------------------------------------------------------------------------- gates
D13_ITEMS = [
    ("D13-1", "no np.random / random in any L## or P## script"),
    ("D13-2", 'no "data_quality": "estimated_from_benchmarks" in series_registry.json'),
    ("D13-3", 'no "status": "synthetic" (or placeholder/approximated/frozen) in series_registry.json'),
    ("D13-4", "every CSV value traces to an identifiable source (source-reading receipt)"),
    ("D13-5", "EPRs with faithfulness < 50% are flagged for data acquisition"),
    ("D13-6", "validation-class honesty: no theoretical/extension-only series under book_period_validated"),
]


def run_d13(lay: Layout, scope: List[str], reg: Optional[Dict[str, Any]], reg_err: Optional[str],
            eprs: Dict[str, Any], ev: Dict[str, Any]) -> Dict[str, Any]:
    st: Dict[str, Tuple[str, str]] = {}
    # item 1 -- scripts
    hits = []
    for d in (lay.loading_dir, lay.processing_dir):
        if d is None:
            continue
        for sid in scope:
            for p in d.glob(f"*{sid}*"):
                if p.suffix.lower() in (".py", ".r") and RANDOM_RE.search(p.read_text(encoding="utf-8", errors="replace")):
                    hits.append(p.name)
    st["D13-1"] = ("FAIL", f"random-number use in {sorted(set(hits))}") if hits else ("PASS", "no random-number use in scoped L/P scripts")
    if reg is None:
        for k in ("D13-2", "D13-3", "D13-6"):
            st[k] = ("UNVERIFIED", reg_err or "registry unavailable")
    else:
        missing = [s for s in scope if s not in reg]
        if missing:
            for k in ("D13-2", "D13-3", "D13-6"):
                st[k] = ("UNVERIFIED", f"series not in registry: {missing}")
        else:
            bad2 = [s for s in scope if json.dumps(reg[s]).find("estimated_from_benchmarks") >= 0]
            st["D13-2"] = ("FAIL", f"estimated_from_benchmarks in {bad2}") if bad2 else ("PASS", "none")
            bad3 = [
                s for s in scope
                if str(reg[s].get("status", "")).lower() in SYNTHETIC_STATUSES
                or str(reg[s].get("status", "")).lower().startswith("synthetic")
                or reg[s].get("synthetic") is True
            ]
            st["D13-3"] = ("FAIL", f"synthetic/placeholder status in {bad3}") if bad3 else ("PASS", "none")
            bad6 = [
                s for s in scope
                if str(reg[s].get("status", "")) == "book_period_validated"
                and (reg[s].get("content_type") == "theoretical" or reg[s].get("validation_class") in NON_BOOK_CLASSES)
            ]
            bad6 += [
                s for s in scope
                if (str(reg[s].get("status", "")) == "theoretical_validated" and reg[s].get("validation_class") not in (None, "theoretical"))
                or (str(reg[s].get("status", "")) == "extension_only_validated" and reg[s].get("validation_class") not in (None, "extension_only"))
            ]
            st["D13-6"] = ("FAIL", f"validation-class mislabel in {sorted(set(bad6))}") if bad6 else ("PASS", "none")
    # item 4 -- receipt only
    vt = ev["values_traced"]
    st["D13-4"] = (
        ("PASS", "receipt: values traced") if vt is True and ev["source_ok"]
        else ("FAIL", "receipt says values do not trace") if vt is False
        else ("UNVERIFIED", "no source-reading receipt asserting values_traced")
    )
    # item 5 -- EPR faithfulness
    flagged = [s for s in scope if eprs.get(s) is not None and eprs[s].file_exists and eprs[s].faithfulness_flag]
    st["D13-5"] = ("FAIL", f"faithfulness < 50% for {flagged}") if flagged else ("PASS", "no EPR below 50%")
    items = [{"id": i, "text": t, "status": st[i][0], "detail": st[i][1]} for i, t in D13_ITEMS]
    passed = sum(1 for it in items if it["status"] == "PASS")
    verdict = "FAIL" if any(it["status"] == "FAIL" for it in items) else (
        "UNVERIFIED" if any(it["status"] == "UNVERIFIED" for it in items) else "PASS")
    return {"verdict": verdict, "score": 100.0 * passed / len(items), "items": items}


def run_d0(lay: Layout) -> Dict[str, Any]:
    names = ["VALIDATION_REPORT.json", "DECISION_LOG.md", "ASSUMPTIONS.md", "provenance_index.json"]
    base = [lay.tech, lay.tech / "docs", lay.tech / "ANU_REPLICATOR" / "docs"]
    present = {n: any((b / n).exists() for b in base) for n in names}
    manifest_needed = lay.processing_dir is not None and any(lay.processing_dir.glob("M*"))
    if manifest_needed:
        present["ADJUSTMENT_MANIFEST.json"] = any((b / "ADJUSTMENT_MANIFEST.json").exists() for b in base)
    critical_fail = []
    for b in base:
        p = b / "VALIDATION_REPORT.json"
        if p.exists():
            data, _ = _read_json(p)
            txt = json.dumps(data)
            for chk in ("V01", "V04", "V08"):
                if re.search(rf'"{chk}[^}}]*FAIL', txt):
                    critical_fail.append(chk)
    return {"present": present, "missing": [k for k, v in present.items() if not v], "critical_fail": critical_fail}


# --------------------------------------------------------------------------- legacy presence checks (diagnostics only)
def check_data_file_integrity(data_dir: Path, chapter_num: int, series_ids: List[str]) -> DimensionScore:
    """Legacy presence check. DIAGNOSTIC ONLY: file existence, not data validity."""
    issues = []
    main_exists = any((data_dir / f).exists() for f in (f"chapter_{chapter_num:02d}_data.csv", f"chapter_{chapter_num}_data.csv"))
    ext_exists = any((data_dir / f).exists() for f in (f"chapter_{chapter_num:02d}_extended.csv", f"chapter_{chapter_num}_extended.csv"))
    if not main_exists:
        issues.append(f"Missing chapter_{chapter_num}_data.csv")
    if not ext_exists:
        issues.append(f"Missing chapter_{chapter_num}_extended.csv (may be acceptable)")
    score = ((1.0 if main_exists else 0.0) + (1.0 if ext_exists else 0.5)) / 2
    return DimensionScore("Data File Integrity", 0.0, score, details=f"Main CSV: {'yes' if main_exists else 'no'}, Extended CSV: {'yes' if ext_exists else 'no'} (existence only)", issues=issues, basis="diagnostic")


def check_series_mapping(data_loader_path: Path, chapter_num: int, series_ids: List[str]) -> DimensionScore:
    """Legacy token scan of data_loader.R. DIAGNOSTIC ONLY."""
    if not data_loader_path.exists():
        return DimensionScore("Series Mapping", 0.0, 0.0, details="data_loader.R not found", issues=["data_loader.R file not found"], basis="diagnostic")
    content = data_loader_path.read_text(encoding="utf-8")
    pattern = f"CH{chapter_num}_SERIES_MAPPING"
    if pattern not in content:
        return DimensionScore("Series Mapping", 0.0, 0.0, details=f"{pattern} not found", issues=[f"{pattern} not defined in data_loader.R"], basis="diagnostic")
    found, issues = 0, []
    for sid in series_ids:
        if re.search(rf"{sid}\s*=\s*list\(", content):
            found += 1
        else:
            issues.append(f"{sid} not found in mapping")
    return DimensionScore("Series Mapping", 0.0, found / len(series_ids) if series_ids else 1.0, details=f"{found}/{len(series_ids)} series mapped (token scan)", issues=issues, basis="diagnostic")


def check_chart_builders(chart_builder_path: Path, chapter_num: int) -> DimensionScore:
    """Legacy token scan of chart_builder.R. DIAGNOSTIC ONLY: R code is never executed."""
    if not chart_builder_path.exists():
        return DimensionScore("Chart Builder Integration", 0.0, 0.0, details="chart_builder.R not found", issues=["chart_builder.R file not found"], basis="diagnostic")
    content = chart_builder_path.read_text(encoding="utf-8")
    helper = f"is_chapter{chapter_num}_series"
    has_helper = helper in content
    has_builders = bool(re.search(rf"build_.*chapter.*{chapter_num}|CHAPTER.*{chapter_num}", content, re.IGNORECASE))
    score = ((1.0 if has_helper else 0.5) + (1.0 if has_builders else 0.7)) / 2
    return DimensionScore("Chart Builder Integration", 0.0, score, details=f"Helper token: {has_helper}, builder token: {has_builders} (never executed)", issues=[] if has_helper else [f"Missing {helper} function"], basis="diagnostic")


def check_test_coverage(tests_dir: Path, chapter_num: int) -> DimensionScore:
    """Legacy token scan of the R test file. DIAGNOSTIC ONLY: tests are never run."""
    path = _first_existing(tests_dir / f"test_chapter_{chapter_num:02d}.R", tests_dir / f"test_chapter_{chapter_num}.R")
    if not path:
        return DimensionScore("Test Coverage", 0.0, 0.0, details="Test file not found", issues=[f"Missing test_chapter_{chapter_num:02d}.R"], basis="diagnostic")
    content = path.read_text(encoding="utf-8")
    required = [("CHAPTER_METADATA", r"CHAPTER_METADATA"), ("Series Mapping", r"SERIES_MAPPING"),
                ("Data Files", r"data.*csv|file\.exists"), ("DPR Files", r"DPR|dpr_path"),
                ("EPR Files", r"EPR|epr_path"), ("Figure Catalog", r"figure.*catalog|FIGURE")]
    found = [n for n, p in required if re.search(p, content, re.IGNORECASE)]
    return DimensionScore("Test Coverage", 0.0, len(found) / len(required), details=f"{len(found)}/{len(required)} test-section tokens (tests not run)", issues=[f"Missing tests for: {n}" for n, _ in required if n not in found], basis="diagnostic")


def check_catalog_consistency(catalog_path: Path, chapter_num: int, series_ids: List[str]) -> DimensionScore:
    """Legacy figure-catalog scan. DIAGNOSTIC ONLY."""
    if not catalog_path.exists():
        return DimensionScore("Catalog Consistency", 0.0, 0.0, details="FIGURE_SERIES_CATALOG.json not found", issues=["Catalog file not found"], basis="diagnostic")
    cat, err = _read_json(catalog_path)
    if err or not isinstance(cat, dict):
        return DimensionScore("Catalog Consistency", 0.0, 0.0, details=f"Error reading catalog: {err}", issues=[f"Error reading catalog: {err}"], basis="diagnostic")
    figs = [(k, v) for k, v in cat.items() if isinstance(v, dict) and v.get("chapter") == chapter_num]
    if not figs:
        return DimensionScore("Catalog Consistency", 0.0, 0.5, details="No figures found for chapter", issues=["No figures assigned to this chapter in catalog"], basis="diagnostic")
    good, issues = 0, []
    for k, v in figs:
        if v.get("series_ids") and v.get("description"):
            good += 1
        else:
            issues.append(f"{k}: missing series_ids or description")
    return DimensionScore("Catalog Consistency", 0.0, good / len(figs), details=f"{good}/{len(figs)} figures complete", issues=issues, basis="diagnostic")


def check_knowledge_base(docs_dir: Path, series_ids: List[str]) -> DimensionScore:
    """Legacy DPR keyword scan. DIAGNOSTIC ONLY: not a reading of the Knowledge Base."""
    total = 0.0
    for sid in series_ids:
        p = docs_dir / f"{sid}_DPR.md"
        if not p.exists():
            continue
        c = p.read_text(encoding="utf-8")
        total += (bool(re.search(r"https?://", c)) + bool(re.search(r">\s*[\"'].+[\"']", c)) + bool(re.search(r"source|Source|SOURCE", c))) / 3
    avg = total / len(series_ids) if series_ids else 0.0
    return DimensionScore("Knowledge Base Integration", 0.0, avg, details=f"DPR keyword presence {avg:.0%} (NOT a source reading)", issues=[] if avg >= 0.7 else ["Incomplete web research or source documentation"], basis="diagnostic")


# --------------------------------------------------------------------------- orchestration
def run_chapter_review(
    chapter_num: int,
    project_root: Path,
    chapter_title: str = "",
    series_ids: Optional[List[str]] = None,
    evidence: Optional[Dict[str, Any]] = None,
) -> ChapterReview:
    """Run a review for a chapter (or the whole module with chapter_num=0).

    Reads only; writes nothing.  Returns a ChapterReview whose ``certification_level``
    follows the SKILL contract (see module docstring).
    """
    lay = resolve_layout(Path(project_root))
    ev = interpret_evidence(evidence)
    reg, reg_err = load_registry(lay.registry)
    scope = resolve_scope(reg, chapter_num, series_ids)
    regs = reg or {}
    gaps: List[str] = list(ev["issues"])
    blockers: List[str] = []
    limits = [
        "P02 pointer-runner targets (family code outside the module) are not followed by the D13-1 scan",
        "D5 uses the token-section DPR validator; D9 inspects sheet names, not year formatting",
        "receipt honesty cannot be verified by this program; original-source reads remain the reviewer's job",
    ]
    if reg_err:
        gaps.append(f"Registry: {reg_err}")
    if not scope:
        blockers.append("no series in scope (empty --series and no registry match)")

    meta_path = _first_existing(lay.tech / "SUBSERIES_METADATA.json",
                                (lay.shiny_dir / "SUBSERIES_METADATA.json") if lay.shiny_dir else lay.tech / "SUBSERIES_METADATA.json")
    meta_text = meta_path.read_text(encoding="utf-8", errors="replace") if meta_path else None

    eprs = {sid: validate_epr_file(lay.docs_dir / f"{sid}_EPR.md") for sid in scope}

    dims: Dict[str, DimensionScore] = {}

    def put(key: str, mech: Optional[float], details: str, issues: List[str]) -> None:
        eff, basis = _with_receipt(key, mech, ev)
        if basis == "receipt":
            details = "score supplied by the evidence receipt (no mechanical basis)"
        elif basis == "mechanical+receipt(min)":
            details += f"; receipt value {ev['dims'][key]:.2f} applied as a cap"
        dims[key] = _dim(key, eff, details, issues, basis)

    put("D1", None, "needs original-source reading: supply via evidence receipt", [])
    put("D2", None, "needs absorbed-database inspection: supply via evidence receipt", [])
    if scope:
        pct, det, iss = score_d3(lay, scope, regs); put("D3", pct, det, iss)
        pct, det, iss = score_d4(lay, scope, regs); put("D4", pct, det, iss)
        pct, det, iss = score_d5(lay, scope, regs); put("D5", pct, det, iss)
        pct, det, iss = score_d6(lay, scope, regs, eprs); put("D6", pct, det, iss)
        pct, det, iss, blk = score_d7(lay, scope, regs, chapter_num, meta_text); put("D7", pct, det, iss)
        blockers.extend(blk)
        pres, pdet, piss = score_d8_presence(lay, scope, regs)
        if ev["d8"] is None:
            dims["D8"] = _dim("D8", None, pdet + " -- execution unverified (no d8_execution receipt)", piss, "unverified")
        else:
            dims["D8"] = _dim("D8", min(pres, ev["d8"]), pdet + f"; executed {ev['d8']:.0f}%", piss, "mechanical+receipt(min)")
        pct, det, iss = score_d9(lay, scope, regs); put("D9", pct, det, iss)
        a_mech, adet, aiss = score_d10a(lay, scope, regs, chapter_num, meta_text)
        a = a_mech if ev["d10"].get("d10a") is None else min(a_mech, ev["d10"]["d10a"])
        b, c = ev["d10"].get("d10b"), ev["d10"].get("d10c")
        if b is None or c is None:
            dims["D10"] = _dim("D10", None, f"D10a = {a:.2f}; D10b/D10c need the receipt ({adet})", aiss, "unverified")
        else:
            d10 = compute_d10(a, b, c)
            f1 = f"D10 = 0.35*{a:.2f} + 0.55*{b:.2f} + 0.10*{c:.2f} = {d10:.2f}"
            dims["D10"] = _dim("D10", d10, f1, aiss, "mechanical(D10a)+receipt(D10b,D10c)")
        pct, det, iss = score_d12(lay, scope, regs); put("D12", pct, det, iss)
    else:
        for k in ("D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D12"):
            dims[k] = _dim(k, None, "no series in scope", [], "unverified")
    put("D11", None, "needs executed-validation evidence: supply via evidence receipt", [])
    dims = {k: dims[k] for k in WEIGHTS}

    # gates
    d13 = run_d13(lay, scope, reg, reg_err, eprs, ev)
    d14_score = ev["d14"]
    d14 = {"score": d14_score,
           "verdict": "UNVERIFIED" if d14_score is None else ("PASS" if d14_score >= 90 else "BLOCK")}
    d0 = run_d0(lay)

    # score (provisional until every dimension is verified)
    verified = [d for d in dims.values() if d.verified]
    wsum = sum(d.weight for d in verified)
    overall = sum(d.weighted_score for d in verified) / wsum if wsum else 0.0
    all_verified = len(verified) == len(dims)
    unverified = [k for k, d in dims.items() if not d.verified]

    dec = decide_certification(
        score=overall * 100.0, d13_verdict=d13["verdict"], d14=d14_score,
        source_receipt=ev["source_ok"], all_verified=all_verified, blockers=blockers,
    )

    # gaps / action items
    for k, d in dims.items():
        gaps.extend(f"[{k}] {i}" for i in d.issues)
    for it in d13["items"]:
        if it["status"] == "FAIL":
            gaps.append(f"[D13] {it['text']}: {it['detail']}")
    gaps.extend(f"[D0] missing {m}" for m in d0["missing"])
    gaps.extend(f"[blocker] {b}" for b in blockers)

    diagnostics: Dict[str, DimensionScore] = {}
    if lay.legacy_app_root.exists() or lay.legacy_data_dir.exists():
        sids = scope
        diagnostics = {
            "data": check_data_file_integrity(lay.legacy_data_dir, chapter_num, sids),
            "mapping": check_series_mapping(lay.legacy_app_root / "R" / "data_loader.R", chapter_num, sids),
            "charts": check_chart_builders(lay.legacy_app_root / "R" / "chart_builder.R", chapter_num),
            "tests": check_test_coverage(lay.legacy_app_root / "tests", chapter_num),
            "catalog": check_catalog_consistency(lay.legacy_data_dir / "catalogs" / "FIGURE_SERIES_CATALOG.json", chapter_num, sids),
            "knowledge": check_knowledge_base(lay.legacy_docs_dir, sids),
        }
        for dd in diagnostics.values():
            dd.weight, dd.basis = 0.0, "diagnostic"

    actions: List[Tuple[str, str]] = []
    for b in blockers:
        actions.append(("HIGH", f"Resolve blocker: {b}"))
    if d13["verdict"] == "FAIL":
        actions.append(("HIGH", "D13 FAIL: remove synthetic/placeholder data or random generators; certification is INCOMPLETE"))
    elif d13["verdict"] == "UNVERIFIED":
        actions.append(("HIGH", "D13 UNVERIFIED: supply the source-reading receipt and registry evidence"))
    if not ev["source_ok"]:
        actions.append(("HIGH", "Perform and record the mandatory source-material reading (evidence receipt)"))
    for k in unverified:
        actions.append(("MED", f"Provide evidence for {k} {DIM_NAMES[k]}"))
    for k, d in dims.items():
        if d.verified and d.score < 0.7:
            actions.append(("HIGH" if d.weight >= 0.10 else "MED", f"Address {k} {d.name}: {d.details}"))
        elif d.verified and d.score < 0.9:
            actions.append(("LOW", f"Improve {k} {d.name}: {d.details}"))
    if d14_score is None:
        actions.append(("MED", "Assess D14 (outward-facing intelligibility) before any external distribution"))
    elif d14_score < 90:
        actions.append(("HIGH", f"D14 = {d14_score:g} < 90: remediate before external distribution"))

    partition: Dict[str, int] = {}
    for sid in scope:
        vc = (regs.get(sid) or {}).get("validation_class", "unclassified")
        partition[str(vc)] = partition.get(str(vc), 0) + 1

    return ChapterReview(
        chapter_number=chapter_num, chapter_title=chapter_title, series_ids=scope,
        series_count=len(scope), dimensions=dims, overall_score=overall,
        certification_level=dec["level"], gaps=gaps, action_items=actions,
        timestamp=datetime.now().isoformat(), d0=d0, d13=d13, d14=d14,
        blockers=blockers, unverified=unverified, provisional=not all_verified,
        external_distribution=dec["external_distribution"],
        source_reading={"valid": ev["source_ok"], **{k: v for k, v in ev["source"].items()}},
        validation_class_partition=partition, diagnostics=diagnostics,
        reasons=dec["reasons"], limits=limits,
    )


def review_to_dict(review: ChapterReview) -> Dict[str, Any]:
    """JSON-serialisable view of a review (used by --json-out)."""
    return {
        "contract_version": review.contract_version, "chapter": review.chapter_number,
        "series": review.series_ids, "certification_level": review.certification_level,
        "score_percent": round(review.overall_score * 100, 3), "provisional": review.provisional,
        "unverified_dimensions": review.unverified, "external_distribution": review.external_distribution,
        "reasons": review.reasons, "blockers": review.blockers,
        "dimensions": {k: {"name": d.name, "weight_percent": d.weight * 100,
                           "score_percent": None if d.score is None else round(d.score * 100, 3),
                           "basis": d.basis, "details": d.details, "n_issues": len(d.issues)}
                       for k, d in review.dimensions.items()},
        "d13": review.d13, "d14": review.d14, "d0": review.d0,
        "validation_class_partition": review.validation_class_partition,
        "source_reading": review.source_reading, "limits": review.limits,
        "diagnostics_not_scored": {k: {"name": d.name, "score_percent": None if d.score is None else round(d.score * 100, 1),
                                       "details": d.details} for k, d in review.diagnostics.items()},
        "timestamp": review.timestamp,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run Anu Review (contract v5.3) for a chapter or module (chapter 0 = all)")
    parser.add_argument("chapter", type=int, help="Chapter number to review (0 = every series in the registry)")
    parser.add_argument("--project", type=str, default=".", help="Project / module root path")
    parser.add_argument("--title", type=str, default="", help="Chapter title")
    parser.add_argument("--series", type=str, nargs="+", help="Series IDs to check (default: registry chapter match)")
    parser.add_argument("--evidence", type=str, default=None, help="Evidence receipt JSON (see module docstring)")
    parser.add_argument("--json-out", type=str, default=None, help="Write the review as JSON to this path")

    args = parser.parse_args()

    evidence = None
    if args.evidence:
        evidence, e_err = _read_json(Path(args.evidence))
        if e_err:
            print(f"evidence receipt not usable: {e_err}", file=sys.stderr)
            evidence = None

    review = run_chapter_review(
        chapter_num=args.chapter, project_root=Path(args.project),
        chapter_title=args.title, series_ids=args.series, evidence=evidence,
    )

    print(f"\n{'=' * 60}")
    print(f"  ANU REVIEW (contract v{review.contract_version}): Chapter {review.chapter_number}")
    print(f"{'=' * 60}")
    tag = " (provisional: unverified dimensions excluded)" if review.provisional else ""
    print(f"  Score: {review.overall_score:.2%}{tag}")
    print(f"  Level: {review.certification_level}")
    print(f"  D13: {review.d13.get('verdict')} ({review.d13.get('score', 0):.0f})   "
          f"D14: {review.d14.get('score')} [{review.d14.get('verdict')}]   "
          f"External distribution: {review.external_distribution}")
    print(f"  Series: {review.series_count}")
    print(f"{'=' * 60}")
    print("\nDimension Scores:")
    for key, dim in review.dimensions.items():
        val = "UNVERIFIED" if dim.score is None else f"{dim.score:.0%}"
        print(f"  {key:<3} {dim.name}: {val} [{dim.basis}] ({dim.details})")
    for r in review.reasons:
        print(f"  note: {r}")
    if review.diagnostics:
        print("\nLegacy diagnostics (weight 0, cannot raise the level):")
        for dd in review.diagnostics.values():
            print(f"  {dd.name}: {dd.score:.0%} ({dd.details})")
    if review.action_items:
        print("\nAction Items:")
        for priority, action in review.action_items:
            print(f"  [{priority}] {action}")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(review_to_dict(review), indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8", newline="\n")
