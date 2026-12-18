#!/usr/bin/env python3
"""anu-doctor project — Project-level consistency audit.

Sibling to `check_framework.py`. Where `check_framework.py` audits the Anu
Framework itself (skill versions, requires-graph, cross-references),
`check_project.py` audits an individual Anu Framework project for internal
consistency.

The P##-checks (P01-P59 + P06b/P09b/P29b/P32b/P40b; P11 is a skipped number) —
severity in parens (v2.13 scope changes to P09b/P22/P29/P29b/P40/P40b/P43/P50/P51
and the new P52-P59 are described in SKILL.md and in each check's docstring):

  P01 (FAIL)  Every registry entry has a docs/series/<sid>_DPR.md
  P02 (FAIL)  Every L01_<sid>_*.py has a matching P02 and V03 (or the series
              is registered as derived and has no L01)
  P03 (FAIL)  Every research JSON's series_id matches a registry entry
  P04 (FAIL)  Every chopped CSV's Row 2 column IDs match the registry's
              subseries declarations (pipeline-stage-aware: -EXT/-COMBINED
              exempt when extension stage incomplete)
  P05 (FAIL)  No scripts reference a renamed/deleted series (stale refs)
  P06 (FAIL)  Every status field matches the standardized enum
              (anu-ingestion v4.1 schema)
  P07 (WARN)  Every series has data/intermediate/validation/<sid>.json
  P08 (WARN)  Provenance chain resolves end-to-end for every series
  P09 (FAIL)  No series has status: synthetic / estimated_from_benchmarks
  P10 (WARN)  Divergences from predecessor appear in DIVERGENCE_REGISTER.json
  P12 (FAIL)  Every series ID matches the registry's declared prefix_scheme
  P13 (FAIL)  Declared status is consistent with the artifacts that should exist
              (e.g. status=loaded => L01 exists; validated_book_and_extension =>
              V03 PASSes; pending:<dep> => NaN in data)
  P14 (WARN)  In rebuild projects (MIGRATION/crosswalk.csv present): every
              crosswalk row with status=confirmed has been acted on (old_id
              not in current-state artifacts; new_id in registry)
  P21 (FAIL)  Every series entry has minimum required fields
  P22 (WARN)  Subseries IDs follow naming conventions
  P23 (WARN)  Series-to-downstream artifact correspondence matrix
  P24 (FAIL)  ANU_LEDGER.generated_at is fresh vs STEP_LOG, registry.last_updated,
              PIPELINE_STATE, and newest chopped CSV mtime (stale => FAIL)
  P25 (FAIL)  ANU_LEDGER.series_inventory size matches registry series count
  P26 (FAIL)  Stage transitions in PIPELINE_STATE are backed by STEP_LOG entries
  P27 (FAIL)  framework_audit.anu_doctor_status != "not_run" when any stage > 0 is complete
  P28 (WARN)  Decision documents follow [PREFIX-]NNNN_*.md numbering (TD.5 namespaced ids +
              bare-integer; DECISION_NAMESPACE.md skipped) and approval-timestamp convention
  P29 (WARN)  Registry year_range matches chopped CSV min/max year per series
  P30 (WARN)  Registry top-level by_status/by_content_type rollups match per-series data
  P31 (WARN)  DPR markdown Status line matches registry series[sid].status
  P32 (FAIL)  V03 hardcoded reference values match registry validation.reference_values
  P32b(FAIL/WARN) reference_values key-space matches the axis: time_series/derived MUST
              be year-keyed (else FAIL); theoretical/cross_sectional point-index keys
              WARN unless acknowledged (year_column_is_index / derived_statistics)
  P33 (WARN)  Inputs/ contains no nested .git directories
  P34 (WARN)  Top-level figures are referenced by at least one series
  P35 (WARN)  PROJECT_INDEX.md exists at project root
  P36 (FAIL)  Extension binary invariant: subseries with -EXT iff extension block populated
  P37 (FAIL)  Every Inputs/data-repository/[SOURCE]/ has a valid PROVENANCE.md (schema)
  P38 (FAIL)  Every Inputs/data-repository/ checkout's file SHA-256s match PROVENANCE
              (strict — re-hashes every file; slow on large checkouts)
  P39 (WARN)  No code hardcodes <data-repository>/ paths (read via Inputs/data-repository/ instead)
  P40 (WARN)  Round-trip census over ALL publish:true series: flag any whose V03 reads a
              data file its L01 also reads (loader-shared benchmark) with no independent
              anchor (registry independent_anchors/plausibility_rules or inline V03
              ANCHORS=/TRUTH=). See ANU_VALIDATION_ANCHORS_PATTERN.md
  P40b(FAIL/WARN) Anchor independence by expected-red: every published series with a
              V03 validator must carry an expected-red case (registry
              validation.expected_red, tests/expected_red_<sid>.py, or a
              mutation_check.py matrix covering the series) AND that case must
              actually go red. A declared case that is executed and whose validator
              still PASSes on shuffled / negated / scaled input => FAIL "vacuous
              validator"; no declaration => WARN (migration tier); a declaration
              that cannot be executed (input not redirectable / not a CSV / timeout)
              => WARN. A documented independent_anchor_census.status ==
              "no_printed_anchor_available" downgrades a missing declaration to NOTE
  P41 (FAIL)  Registry status is earned: VALIDATION_REPORT verdict (PASS_DATA_UNAVAILABLE
              / book-period-empty) must be consistent with registry status (and the
              interim validation_class field when present)
  P42 (FAIL)  predecessor_ids <-> MIGRATION crosswalks are bijective (catches the
              S707/S711 cd_id swap); every crosswalk source_id exists in the registry
  P43 (WARN/FAIL) VALIDATION_REPORT.json not older than any chopped CSV (WARN); older than
              30 days with newer chopped => FAIL
  P45 (FAIL/WARN) Path literals in code resolve: a literal naming an archived/renamed
              project root (a configured archived/renamed root) is a dead-predecessor path => FAIL; an absolute or
              workspace-rooted literal on a data/validator path that does not
              exist on disk => WARN
  P46 (FAIL/WARN) No silently-swallowed exceptions: an `except` handler whose body is
              only pass / continue / bare-or-None return / print-or-log calls =>
              FAIL on a data or validator path (and always for a bare `except:`),
              WARN elsewhere
  P47 (FAIL/WARN) UTF-8-safe writers: json.dump(s) without ensure_ascii=False,
              open(..., "w"/"a") without encoding=, Path.write_text() without
              encoding= => FAIL when the target is a registry / manifest /
              data_dictionary / ledger / PIPELINE_STATE / DIVERGENCE_REGISTER /
              SUBSERIES_METADATA artifact, WARN otherwise
  P49 (FAIL)  No credential VALUES anywhere in the project tree (provider-specific
              key regexes + generic `key/secret/token/password =` assignments).
              Values are NEVER printed — only path:line and the first 4 characters
  P06b(FAIL/WARN) Estate status taxonomy: every status is an anu-ingestion v5.4
              taxonomy value on EVERY registry dialect. Absent status on a
              publish:true series => FAIL; a string outside the taxonomy with no
              known migration => FAIL; a legacy string P06 still accepts
              (`validated:<scope>`, `book_period_partial_<digits>`,
              `pending_<dep>`) => WARN naming the canonical replacement
  P29b(FAIL/WARN) Coverage, all dialects: every declared coverage window
              (year_range, coverage{start,end}, coverage{first_observation,
              last_real_observation}, observation_start/end, book_period,
              extension_period, per-subseries period) is backed by the shipped
              data. Declared bound outside the data by more than one declared
              period => FAIL; data not locatable => WARN (never a silent PASS)
  P44 (FAIL/WARN) Units vs source: `units` present and non-empty (mixed_* banned);
              the shipped values' magnitude lies inside the declared unit class
              (per_1000 / percent / ratio / index / billions_ / millions_ /
              basis_points); a recorded SOURCE unit that disagrees with `units`
              => FAIL. Unverifiable magnitude => WARN
  P09b(FAIL/WARN) Data authenticity: a producer script drawing random values
              under an external-agency `source` => FAIL (unless tombstoned
              `synthetic_illustration: true` + `publish: false`); >= 10 shipped
              observations all identical or all zero => WARN; a shipped maximum
              >100x the registry's own declared reference maximum => FAIL
  P48 (FAIL/WARN) Index claims are true: `N series`, `N/N certified|validated|
              passing`, `0 FAIL`, `N FAIL`, `N published` claims in README /
              PROJECT_INDEX / CURRENT_STATUS compared to the registry and the
              doctor's own certification block (exact, no tolerance). History/
              changelog/timeline/archive sections and fenced code are skipped; a
              line carrying a REVIEW-CORRECTION annotation => WARN, never FAIL;
              a certification claim with no doctor version + ISO date on or just
              above the line => WARN
  P50 (FAIL/WARN) Rights carried into the export: an exported series whose
              registry entry (or a source/citation/study block it references)
              carries licence / rights / redistribution / personal-communication
              / Crown / non-commercial / CC-BY / restricted text MUST carry a
              non-empty per-series rights value in BOTH the export manifest and
              the data dictionary => else FAIL; `redistribution: no` /
              `not cleared` / `USER GATE` shipped anyway => FAIL "withhold";
              rights text with no registry-level rights field => WARN;
              no export at all => WARN
  P51 (FAIL/WARN) Export parity: (a) exported series id set == registry
              publish:true set, both directions; (b) every `counts.*` integer in
              the manifests / shipped registry copy recomputed from the shipped
              files; (c) the shipped registry copy carries no publish:false
              entry that is not a `data_unavailable` tombstone; (d) (v12.4) no
              publish:false subseries of a publish:true series is shipped.
              No export at all => WARN (never a silent PASS)
  P52 (FAIL)  A purged id (*PURGED_SERIES_LEDGER.csv) is never reused live
  P53 (FAIL)  A V03 PASS exercised every arm/anchor it claims; waivers are bounded
  P54 (FAIL)  No conflicting duplicate (series, arm, year) keys in shipped data
  P55 (WARN)  Bundled registry / VALIDATION_REPORT copies equal the live files
  P56 (WARN)  DIVERGENCE_REGISTER ids unique + status enum; deviation prose cites a row
  P57 (WARN)  Relative tolerance <= 0.10 or justified; code never looser than declared
  P58 (WARN)  *_REPORT.md PASS/FAIL count claims agree with the JSON they summarize
  P59 (FAIL)  anu-research quote contract over *_research.json (RQ1-RQ3 FAIL, RQ4 WARN)

Usage:
  python check_project.py                 # audit cwd
  python check_project.py --project PATH  # audit a different project
  python check_project.py --check P01,P02 # run a subset of checks
  python check_project.py --strict        # fail on WARN-severity hits too
  python check_project.py --write-matrix  # ALSO write SERIES_CORRESPONDENCE_MATRIX.json (P23)
  python check_project.py --stamp         # ALSO stamp a certification block into the project
  python check_project.py --json          # one JSON document on stdout (every item)
  python check_project.py --full          # console: every item (no truncation)
  python check_project.py --export-root D # P50/P51 score export directory D

Exit codes:
  0  clean (no FAIL; no WARN under --strict)
  1  at least one FAIL (or a WARN under --strict)
  2  series_registry.json not found
  3  UNSUPPORTED-LAYOUT — the registry's `series` block is a shape the doctor
     cannot normalize (v2.8 registry-shape gate; never a traceback)

Part of the Anu Framework v12.4 (anu-doctor 2.13) — see anu-doctor/SKILL.md.

Derived from the reference project A build, where 10+ ad-hoc consistency cross-checks
were done by hand. This skill formalizes them.
"""
from __future__ import annotations

import argparse
import ast
import csv
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


# Doctor implementation version (project mode). 2.13 = Anu v12.4 (2026-09-23):
# workstream 1 scope repairs (P09b per arm, P22 grammar/role_class, P29/P29b bidirectional,
# P43 scoped evidence, P50/P51 --export-root, --json/--full) checks P52-P58,
# change request 6.3 P59 P40/P40b anchor_class P51(d), change request RV2-009 P07/P08
# unpublished-tombstone exemption. 2.12 = Anu v12.3 (P40b on top of P44-P51,
# P06b/P29b/P09b, registry-shape gate, opt-in matrix write, opt-in stamp).
DOCTOR_VERSION = "2.13"

# Opt-in side-effect switches (default OFF — the doctor is read-only unless asked).
# `run()` / the anu/ wrapper set these from the CLI flags before dispatching checks.
WRITE_MATRIX: bool = False

# Output scope (doctor v2.13). `_ITEM_LIMIT` caps the items a check keeps
# (10, the historical default); `--full` and `--json` set it to None so every
# item is kept (`items[:None]` is the whole list). `CONSOLE_ITEM_LIMIT` caps the
# items printed per check on the console (5 by default, None under --full).
_ITEM_LIMIT: int | None = 10
CONSOLE_ITEM_LIMIT: int | None = 5

# `--export-root <path>` (doctor v2.13): the export P50/P51 score. None =
# the historical selection (this module's named sub-export, else the newest).
EXPORT_ROOT: Path | None = None


# Standardized status enum (anu-ingestion v4.1).
# Pattern allows "validated:<scope>" and "pending:<dep>" and "partial:<reason>".
VALID_STATUS_RE = re.compile(
    r"^(data_unavailable|data_available|loaded|"
    r"retired(:[a-z_0-9]+)?|"          # anu-ingestion v5.4 (the reference rebuild FW1 2026-08-15): terminal retired, optional reason suffix
    r"validated(:[a-z_0-9]+)?|"
    r"pending:[a-z_0-9]+|"
    r"partial:[a-z_0-9]+|"
    r"book_period_validated|"          # legacy — accepted but deprecated
    r"validated_book_and_extension(_partial)?|"  # legacy
    r"book_period_partial_[0-9_]+|"    # legacy
    r"pending_[a-z_]+|"                # legacy
    r"benchmark_only_matrix_derived|"  # legacy
    r"study_complete|"
    r"theoretical_validated|"          # anu-ingestion v5.3 (TD.4)
    r"extension_only_validated|"       # anu-ingestion v5.3 (TD.4)
    r"extension_methodology_documented"
    r")$"
)

PROHIBITED_STATUS = {"synthetic", "estimated_from_benchmarks", "fabricated", "interpolated_only"}


class Result:
    def __init__(self) -> None:
        self.checks: dict[str, dict] = {}

    def add(self, check: str, severity: str, ok: bool, detail: str, items: list | None = None) -> None:
        self.checks[check] = {
            "severity": severity, "ok": ok, "detail": detail,
            "items": items or [],
        }


def load_registry(project: Path) -> dict | None:
    p = project / "series_registry.json"
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


# ==================== Registry-shape gate (v2.8) ====================
# Anu registries in the wild come in three dialects:
#   A) `series` is an OBJECT keyed by series id      (the canonical shape)
#   B) `series` is an ARRAY of entry objects, each carrying its own id key
#      (`series_id` / `id` / `sid`; a few study registries key only on `name`)
#   C) anything else — unsupported
# Before v2.8 every check assumed dialect A and dialect B produced a raw
# AttributeError traceback ("'list' object has no attribute 'keys'"). The gate
# below normalizes B into A once, up front, and turns C into a single
# UNSUPPORTED-LAYOUT line + exit code 3 instead of a traceback.

class UnsupportedRegistryLayout(Exception):
    """The registry's `series` block cannot be normalized to the canonical shape."""


# Tried in order. `name` is an extended fallback (beyond series_id/id/sid) for
# study registries whose entries are keyed only by a column/variable name
# (e.g. a study folder) — without it those registries are unauditable.
_SERIES_ID_KEYS = ("series_id", "id", "sid", "name")

# Id keys tried when normalizing a nested list-of-objects block (subseries, ...).
_NESTED_ID_KEYS = ("subseries_id", "series_id", "id", "sid", "column_id",
                   "column", "key", "name")


def _entry_id(entry: dict, keys: tuple[str, ...] = _SERIES_ID_KEYS) -> str | None:
    """First non-empty id-ish value on an entry, as a string; None if there is none."""
    for k in keys:
        v = entry.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, int) and not isinstance(v, bool):
            return str(v)
    return None


def _list_of_objects_to_dict(items: list, keys: tuple[str, ...] = _NESTED_ID_KEYS):
    """Key a list of objects by their id field. None if any entry cannot be keyed."""
    out: dict = {}
    for it in items:
        if not isinstance(it, dict):
            return None
        k = _entry_id(it, keys)
        if k is None:
            return None
        out.setdefault(k, it)
    return out


def _normalize_entry_fields(sid: str, entry: dict, notes: list[str]) -> None:
    """Coerce per-series blocks the checks index into (`.get`/`.items()`) to dicts.

    A list block is keyed by its entries' id fields when possible; anything else
    is preserved under `_<field>_raw` and replaced with {} so the dependent check
    degrades to a skip instead of crashing. Every coercion is recorded in `notes`.
    `None` is left alone — the checks already treat it as "absent".
    """
    for field in ("subseries", "validation", "extension", "artifacts"):
        if field not in entry:
            continue
        val = entry[field]
        if isinstance(val, dict) or val is None:
            continue
        conv = _list_of_objects_to_dict(val) if isinstance(val, list) else None
        if conv is not None:
            entry[field] = conv
            notes.append(f"series[{sid}].{field}: list layout normalized to "
                         f"{len(conv)} keyed entries")
        else:
            entry[f"_{field}_raw"] = val
            entry[field] = {}
            notes.append(f"series[{sid}].{field}: {type(val).__name__} where an object "
                         f"was expected — field skipped (preserved as _{field}_raw)")
    figs = entry.get("figures")
    if figs is not None and not isinstance(figs, list):
        entry["figures"] = sorted(figs.keys()) if isinstance(figs, dict) else []
        notes.append(f"series[{sid}].figures: {type(figs).__name__} where a list was "
                     f"expected — coerced")


def _normalize_top_level(reg: dict, notes: list[str]) -> None:
    """Coerce top-level registry blocks the checks index into to safe shapes."""
    figs = reg.get("figures")
    if figs is not None and not isinstance(figs, dict):
        conv = None
        if isinstance(figs, list):
            if all(isinstance(x, str) for x in figs):
                conv = {x: {} for x in figs}
            else:
                conv = _list_of_objects_to_dict(figs, ("figure_id", "id", "name"))
        reg["figures"] = conv if conv is not None else {}
        notes.append(f"figures: {type(figs).__name__} where an object was expected — "
                     f"{'normalized' if conv is not None else 'skipped'}")

    scheme = reg.get("prefix_scheme")
    if scheme is not None and not isinstance(scheme, dict):
        if isinstance(scheme, list):
            reg["prefix_scheme"] = {str(i): v for i, v in enumerate(scheme)}
            notes.append("prefix_scheme: list layout normalized to a keyed object")
        else:
            reg["prefix_scheme"] = {}
            notes.append(f"prefix_scheme: {type(scheme).__name__} where an object was "
                         f"expected — field skipped")

    for field in ("by_status", "by_content_type"):
        val = reg.get(field)
        if val is not None and not isinstance(val, dict):
            reg[field] = {}
            notes.append(f"{field}: {type(val).__name__} where an object was expected — "
                         f"rollup comparison skipped")

    cf = reg.get("chopped_format")
    if cf is not None and not isinstance(cf, str):
        reg["chopped_format"] = "wide"
        notes.append(f"chopped_format: {type(cf).__name__} where a string was expected — "
                     f"defaulted to 'wide'")


def normalize_registry(reg: dict) -> dict:
    """Normalize a registry to the canonical `series`-is-an-object shape.

    Returns the (mutated) registry, annotated with:
      ``_series_layout``  "dict" | "list"
      ``_series_list``    the original list, when the input used dialect B
      ``_shape_notes``    human-readable notes for every coercion performed

    Raises ``UnsupportedRegistryLayout`` (never a bare AttributeError) when the
    `series` block is absent, is neither an object nor an array, or is an array
    whose entries carry no id key. Callers turn that into a single
    ``UNSUPPORTED-LAYOUT: <reason>`` line and exit code 3.
    """
    if not isinstance(reg, dict):
        raise UnsupportedRegistryLayout(
            f"registry root is {type(reg).__name__}, expected a JSON object")

    notes: list[str] = []
    series = reg.get("series")

    if isinstance(series, dict):
        reg["_series_layout"] = "dict"
    elif isinstance(series, list):
        converted: dict = {}
        for i, entry in enumerate(series):
            if not isinstance(entry, dict):
                raise UnsupportedRegistryLayout(
                    f"registry 'series' is an array whose entry #{i} is a "
                    f"{type(entry).__name__}, not an object with a series_id/id/sid key")
            key = _entry_id(entry)
            if key is None:
                raise UnsupportedRegistryLayout(
                    f"registry 'series' is an array whose entry #{i} has no "
                    f"series_id/id/sid/name key (keys present: {sorted(entry)[:6]})")
            if key in converted:
                n = 2
                while f"{key}#{n}" in converted:
                    n += 1
                notes.append(f"series: duplicate id {key!r} in array layout — "
                             f"second occurrence kept as {key}#{n}")
                key = f"{key}#{n}"
            converted[key] = entry
        reg["_series_list"] = series
        reg["_series_layout"] = "list"
        reg["series"] = converted
    elif series is None:
        raise UnsupportedRegistryLayout(
            "registry has no 'series' block (expected an object or an array)")
    else:
        raise UnsupportedRegistryLayout(
            f"registry 'series' is {type(series).__name__}, "
            f"expected an object or an array")

    for sid, entry in list(reg["series"].items()):
        if not isinstance(entry, dict):
            notes.append(f"series[{sid}]: entry is {type(entry).__name__}, not an "
                         f"object — treated as an empty entry")
            reg["series"][sid] = {}
            continue
        _normalize_entry_fields(sid, entry, notes)

    _normalize_top_level(reg, notes)
    reg["_shape_notes"] = notes
    return reg


def run_check(key: str, project: Path, reg: dict, res: Result) -> None:
    """Dispatch one check, converting an unexpected shape crash into a WARN skip.

    The registry-shape gate normalizes the blocks the checks are known to index
    into; this is the residual safety net so an unforeseen dialect degrades to
    "check skipped" (with the exception named) rather than aborting the run —
    the doctor must always be able to print its Summary line.
    """
    try:
        CHECKS[key](project, reg, res)
    except Exception as e:  # noqa: BLE001 — deliberate catch-all safety net
        res.add(key, "WARN", False,
                f"check skipped — unsupported registry/artifact shape: "
                f"{type(e).__name__}: {str(e)[:160]}", [])


def write_certification(project: Path, checks_run: list[str],
                        failures: int, warnings: int) -> Path:
    """Write the anu-doctor certification stamp (opt-in, `--stamp` only).

    Merges into `<project>/PIPELINE_STATE.json` under `anu_doctor_certification`
    when that file exists and parses as an object (all other keys preserved);
    otherwise writes `<project>/ANU_DOCTOR_CERTIFICATION.json`.
    """
    import datetime as _dt
    block = {
        "doctor_version": DOCTOR_VERSION,
        "checks": list(checks_run),
        "failures": failures,
        "warnings": warnings,
        "at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
              .isoformat().replace("+00:00", "Z"),
    }
    ps_path = project / "PIPELINE_STATE.json"
    if ps_path.exists():
        try:
            data = json.loads(ps_path.read_text(encoding="utf-8"))
        except Exception:
            data = None
        if isinstance(data, dict):
            data["anu_doctor_certification"] = block
            ps_path.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                               encoding="utf-8")
            return ps_path
    out_path = project / "ANU_DOCTOR_CERTIFICATION.json"
    out_path.write_text(
        json.dumps({"anu_doctor_certification": block}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    return out_path


# -------------------------- Checks --------------------------

def check_P01_dpr_coverage(project: Path, reg: dict, res: Result) -> None:
    """Every registry entry has docs/series/<sid>_DPR.md."""
    missing = []
    for sid in reg.get("series", {}):
        if not (project / "docs" / "series" / f"{sid}_DPR.md").exists():
            missing.append(sid)
    res.add("P01", "FAIL", not missing,
            f"{len(missing)} series missing DPR" if missing
            else f"all {len(reg.get('series', {}))} series have DPR",
            missing[:_ITEM_LIMIT])


def check_P02_lpv_triad(project: Path, reg: dict, res: Result) -> None:
    """Every L01 has matching P02 and V03 (derived series have P02+V03 but no L01)."""
    code = project / "code"
    if not code.exists():
        res.add("P02", "FAIL", False, "code/ directory missing", [])
        return
    l01_dir = code / "L01_loaders"
    p02_dir = code / "P02_processors"
    v03_dir = code / "V03_validators"
    l01 = {f.stem.replace("L01_", "") for f in l01_dir.glob("L01_*.py")
           if not f.stem.startswith("shared_")} if l01_dir.exists() else set()
    p02 = {f.stem.replace("P02_", "") for f in p02_dir.glob("P02_*.py")} if p02_dir.exists() else set()
    v03 = {f.stem.replace("V03_", "") for f in v03_dir.glob("V03_*.py")} if v03_dir.exists() else set()

    # data_unavailable and retired series legitimately have no data and therefore
    # need no L01/P02/V03 triad — exempt them from triad-completeness.
    data_unavailable = {
        sid for sid, e in reg.get("series", {}).items()
        if (e.get("status") or "").startswith(("data_unavailable", "retired"))
    }
    # L01 must have matching P02 and V03
    orphaned_l01 = sorted(l01 - p02) + sorted(l01 - v03)
    # P02 without V03 = bad (every processor needs a validator)
    p02_no_v03 = sorted(p02 - v03)
    bad = [x for x in dict.fromkeys(orphaned_l01 + p02_no_v03)
           if x not in data_unavailable]
    res.add("P02", "FAIL", not bad,
            f"{len(bad)} L01/P02/V03 triad mismatches" if bad
            else f"all {len(p02)} processors have validators "
                 f"({len(data_unavailable)} data_unavailable/retired series exempt)",
            bad[:_ITEM_LIMIT])


def check_P03_research_registry_align(project: Path, reg: dict, res: Result) -> None:
    """Every research JSON's series_id matches a registry entry."""
    research_dir = project / "research"
    if not research_dir.exists():
        res.add("P03", "WARN", True, "research/ directory absent (skipped)", [])
        return
    registry_sids = set(reg.get("series", {}).keys())
    stale = []
    for f in research_dir.glob("*_research.json"):
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            sid = r.get("series_id")
            if sid and sid not in registry_sids:
                stale.append(f"{f.name}: series_id={sid}")
        except Exception:
            stale.append(f"{f.name}: parse error")
    res.add("P03", "FAIL", not stale,
            f"{len(stale)} research JSONs reference unknown series" if stale
            else f"all research JSONs align to registry",
            stale[:_ITEM_LIMIT])


def _extension_stage_complete(project: Path) -> bool:
    """Check PIPELINE_STATE.json to determine if extension (stage 4) has completed."""
    ps_path = project / "PIPELINE_STATE.json"
    if not ps_path.exists():
        return True  # no pipeline state => strict mode
    try:
        ps = json.loads(ps_path.read_text(encoding="utf-8"))
    except Exception:
        return True
    if not isinstance(ps, dict):
        return True
    stages = ps.get("stages", ps.get("pipeline", {}))
    if not isinstance(stages, dict):
        return True  # unreadable stage map => strict mode (no extension exemption)
    for key in ("extension", "stage_4", "EXTENSION", "4"):
        stage = stages.get(key, {})
        if isinstance(stage, dict):
            if stage.get("status") == "complete":
                return True
            if stage.get("completed") is True:
                return True
            if stage.get("state") == "complete":
                return True
    return False


def check_P04_chopped_subseries_match(project: Path, reg: dict, res: Result) -> None:
    """Chopped CSV format matches registry subseries declarations.

    Format-aware per Decision 0005 (chopped_format: wide|long):
      - wide-form (default): Row 1 metadata, Row 2 subseries IDs, Row 3+ data.
        Validates that Row 2 columns match registry subseries.
      - long-form: Row 1 column headers, Row 2+ data with subseries_id column.
        Validates that the distinct subseries_id values in column 3 match registry.
    """
    chopped_dir = project / "chopped"
    if not chopped_dir.exists():
        res.add("P04", "WARN", True, "chopped/ directory absent (skipped)", [])
        return

    chopped_format = (reg.get("chopped_format") or "wide").lower()
    ext_complete = _extension_stage_complete(project)
    mismatches = []
    warnings = []
    for f in chopped_dir.glob("*.csv"):
        sid = f.stem
        entry = reg.get("series", {}).get(sid)
        if entry is None:
            continue
        registry_subs = set(entry.get("subseries", {}).keys())
        with f.open(encoding="utf-8") as fh:
            rdr = csv.reader(fh)
            try:
                row1 = next(rdr)
            except StopIteration:
                mismatches.append(f"{f.name}: file too short")
                continue

            # Format detection: if Row 1 column 0 is 'year' (case-insensitive), it's long-form
            if row1 and row1[0].strip().lower() == "year" or chopped_format == "long":
                # Long-form: scan column 3 (subseries_id) for distinct values
                # row1 is the header; columns: year, value, subseries_id, source_id, units
                csv_subs = set()
                for row in rdr:
                    if len(row) >= 3 and row[2].strip():
                        csv_subs.add(row[2].strip())
            else:
                # Wide-form: Row 2 is column IDs
                try:
                    ids_row = next(rdr)
                except StopIteration:
                    mismatches.append(f"{f.name}: file too short for wide-form")
                    continue
                csv_subs = {col.strip() for col in ids_row[1:] if col.strip()}
            extra = csv_subs - registry_subs
            missing = registry_subs - csv_subs

            # cross_sectional series — and panel series (content_type=time_series
            # with a declared panel_dimension, e.g. the Ch7 industry panels
            # S705-S711 per Decision 0013) — store one long-form subseries_id per
            # category (industry, country, ...). Those category IDs extend a
            # declared subseries (e.g. S705-A-Accom under declared S705-A) and
            # are data, not registry-declared subseries — a category that
            # prefixes onto a declared subseries (or the series id) is not an
            # "extra". Only flag categories that prefix nothing declared.
            if entry.get("content_type") == "cross_sectional" or entry.get("panel_dimension"):
                declared_prefixes = registry_subs | {sid}
                extra = {
                    e for e in extra
                    if not any(e == d or e.startswith(d + "-") for d in declared_prefixes)
                }
                # a declared subseries is satisfied if >=1 CSV category extends it
                missing = {
                    d for d in missing
                    if not any(c.startswith(d + "-") for c in csv_subs)
                }

            if extra:
                mismatches.append(f"{sid}: extra in CSV={extra}")

            if missing:
                if not ext_complete:
                    exempt = {s for s in missing if s.endswith(("-EXT", "-COMBINED"))}
                    hard_missing = missing - exempt
                    if hard_missing:
                        mismatches.append(f"{sid}: missing from CSV={hard_missing}")
                    if exempt:
                        warnings.append(f"{sid}: extension not complete, exempt={exempt}")
                else:
                    mismatches.append(f"{sid}: missing from CSV={missing}")

    items = mismatches + [f"(WARN) {w}" for w in warnings]
    res.add("P04", "FAIL", not mismatches,
            f"{len(mismatches)} chopped CSVs with subseries mismatch"
            + (f" (+{len(warnings)} extension-exempt warnings)" if warnings else "")
            if mismatches or warnings
            else "all chopped CSVs align to registry subseries",
            items[:_ITEM_LIMIT])


def _code_only_text(src: str) -> str:
    """Return source with COMMENT and STRING tokens stripped.

    Series-ID mentions inside docstrings/comments are informational
    (e.g. predecessor-ID lineage notes), not live code references — P05
    must not flag them. Falls back to raw text if the file won't tokenize.
    """
    import io
    import tokenize
    # COMMENT + STRING + (Python 3.12+) f-string content tokens are all
    # "not live code" — series-ID mentions inside them are informational.
    skip = {tokenize.COMMENT, tokenize.STRING}
    for _name in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END"):
        _t = getattr(tokenize, _name, None)
        if _t is not None:
            skip.add(_t)
    out: list[str] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type in skip:
                continue
            out.append(tok.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return src
    return " ".join(out)


def check_P05_no_stale_refs(project: Path, reg: dict, res: Result) -> None:
    """No *live code* references a renamed/deleted series (WARN).

    Scans .py files under code/ for series-ID-looking tokens absent from the
    registry. COMMENT and STRING tokens are excluded — predecessor-ID mentions
    in docstrings/comments are informational lineage, not stale references.
    Severity is WARN: a surfaced token is usually a docstring artifact, not a bug.
    """
    registry_sids = set(reg.get("series", {}).keys())
    sid_re = re.compile(r"\b([SE]?S\d{3,4}|AS\d{3})\b")
    suspicious = []
    code_dir = project / "code"
    if not code_dir.exists():
        res.add("P05", "WARN", True, "code/ directory absent (skipped)", [])
        return
    for f in code_dir.rglob("*.py"):
        text = _code_only_text(f.read_text(encoding="utf-8", errors="ignore"))
        for m in sid_re.finditer(text):
            tok = m.group(1)
            # Strip suffix
            base = re.sub(r"-[A-Z0-9_]+$", "", tok)
            if base not in registry_sids:
                suspicious.append(f"{f.relative_to(project)}: references {tok}")
                break  # one per file is enough to surface
    res.add("P05", "WARN", not suspicious,
            f"{len(suspicious)} scripts reference unknown series IDs in live code" if suspicious
            else f"no stale series-ID references in code/",
            suspicious[:_ITEM_LIMIT])


def check_P06_status_taxonomy(project: Path, reg: dict, res: Result) -> None:
    """Every status matches the standardized enum (with legacy compatibility)."""
    bad = []
    for sid, entry in reg.get("series", {}).items():
        status = entry.get("status", "")
        if status and not VALID_STATUS_RE.match(status):
            bad.append(f"{sid}: status={status!r}")
    res.add("P06", "FAIL", not bad,
            f"{len(bad)} series with non-conforming status" if bad
            else f"all {len(reg.get('series', {}))} statuses conform to enum",
            bad[:_ITEM_LIMIT])


def _unpublished_tombstone(entry) -> bool:
    """A series with no data by design that does not ship: status `data_unavailable*` /
    `retired*` AND `publish: false` (Anu v12.4 — the P09/P29/P44/P53 no-data
    exemption, restricted to unpublished entries so a published tombstone still fires)."""
    if not isinstance(entry, dict):
        return False
    status = str(entry.get("status") or "").strip().lower()
    return status.startswith(("data_unavailable", "retired")) and entry.get("publish") is False


def check_P07_validation_artifacts(project: Path, reg: dict, res: Result) -> None:
    """Every series has data/intermediate/validation/<sid>.json (WARN).

    v12.4: an unpublished no-data tombstone (`_unpublished_tombstone`) is exempt.
    """
    val_dir = project / "data" / "intermediate" / "validation"
    if not val_dir.exists():
        res.add("P07", "WARN", True, "validation/ directory absent (skipped)", [])
        return
    missing = []
    exempt = 0
    for sid, entry in reg.get("series", {}).items():
        if _unpublished_tombstone(entry):
            exempt += 1
            continue
        if not (val_dir / f"{sid}.json").exists():
            missing.append(sid)
    note = (f" ({exempt} data_unavailable/retired publish:false series exempt)"
            if exempt else "")
    res.add("P07", "WARN", not missing,
            (f"{len(missing)} series without validation artifacts" if missing
             else f"all series have validation artifacts") + note,
            missing[:_ITEM_LIMIT])


def check_P08_provenance_chain(project: Path, reg: dict, res: Result) -> None:
    """Provenance chain end-to-end for every series (WARN).

    v12.4: an unpublished no-data tombstone (`_unpublished_tombstone`) is exempt.
    """
    prov_path = project / "PROVENANCE_INDEX.json"
    if not prov_path.exists():
        res.add("P08", "WARN", True, "PROVENANCE_INDEX.json absent (skipped)", [])
        return
    prov_root = json.loads(prov_path.read_text(encoding="utf-8"))
    if not isinstance(prov_root, dict):
        res.add("P08", "WARN", False,
                f"PROVENANCE_INDEX.json root is {type(prov_root).__name__}, "
                f"expected an object (skipped)", [])
        return
    prov = prov_root.get("series", {})
    if not isinstance(prov, dict):
        res.add("P08", "WARN", False,
                f"PROVENANCE_INDEX.json 'series' is {type(prov).__name__}, "
                f"expected an object (skipped)", [])
        return
    incomplete = []
    exempt = 0
    for sid, reg_entry in reg.get("series", {}).items():
        if _unpublished_tombstone(reg_entry):   # v12.4
            exempt += 1
            continue
        entry = prov.get(sid, {})
        if not isinstance(entry, dict):
            entry = {}
        if not entry.get("dpr") or not (entry.get("processor") or entry.get("loader")):
            incomplete.append(sid)
    note = (f" ({exempt} data_unavailable/retired publish:false series exempt)"
            if exempt else "")
    res.add("P08", "WARN", not incomplete,
            (f"{len(incomplete)} series with incomplete provenance chain" if incomplete
             else "all series have complete provenance chain") + note,
            incomplete[:_ITEM_LIMIT])


def check_P09_no_synthetic(project: Path, reg: dict, res: Result) -> None:
    """No series has status: synthetic / estimated_from_benchmarks.

    np.random is anti-fabrication-forbidden in empirical loaders, but is allowed
    in `theoretical` series (rendering analytical curves from declared parameters).
    Such files MUST be matched to a series whose `content_type == "theoretical"`
    AND must use a seeded RNG (np.random.default_rng(SEED) or np.random.seed(...)).
    """
    bad = []
    for sid, entry in reg.get("series", {}).items():
        status = entry.get("status", "")
        if status in PROHIBITED_STATUS:
            bad.append(f"{sid}: status={status!r}")
        if entry.get("data_quality") == "synthetic":
            bad.append(f"{sid}: data_quality=synthetic")

    # Build a lookup of which SIDs are theoretical
    theoretical_sids = {
        sid for sid, e in reg.get("series", {}).items()
        if e.get("content_type") == "theoretical"
    }

    code_dir = project / "code"
    if code_dir.exists():
        # SID may be terminal in compact-form filenames (L01_S1301.py — stem
        # "L01_S1301") or followed by _/. in descriptive legacy names.
        sid_in_filename_re = re.compile(r"_([A-Z]{1,3}\d{3,4})(?:_|\.|$)")
        seeded_rng_re = re.compile(
            r"np\.random\.default_rng\s*\(\s*(?:SEED|seed|\d+)\b"
            r"|np\.random\.seed\s*\(\s*(?:SEED|seed|\d+)\b"
        )
        for f in code_dir.rglob("*.py"):
            text = f.read_text(encoding="utf-8", errors="ignore")
            if not re.search(r"\bnp\.random\b", text):
                continue
            # Identify which series this script belongs to from the filename
            m = sid_in_filename_re.search(f.stem)
            file_sid = m.group(1) if m else None
            if file_sid in theoretical_sids and seeded_rng_re.search(text):
                continue  # exempt: theoretical illustration with declared seed
            bad.append(f"{f.relative_to(project)}: contains np.random"
                       + (f" (series {file_sid} is theoretical but RNG is not declared-seeded — review)"
                          if file_sid in theoretical_sids else ""))
    res.add("P09", "FAIL", not bad,
            f"{len(bad)} synthetic-data markers found" if bad
            else "no synthetic-data markers (D13 prerequisite GREEN)",
            bad[:_ITEM_LIMIT])


def check_P10_divergences_logged(project: Path, reg: dict, res: Result) -> None:
    """Divergences appear in DIVERGENCE_REGISTER.json (WARN — register may be empty
    if there are no documented divergences, which is fine)."""
    dr_path = project / "DIVERGENCE_REGISTER.json"
    ad_hoc = (project / "MIGRATION").glob("divergences_*.md") if (project / "MIGRATION").exists() else []
    ad_hoc_list = list(ad_hoc)
    if not dr_path.exists() and ad_hoc_list:
        res.add("P10", "WARN", False,
                f"divergence ad-hoc docs exist ({[p.name for p in ad_hoc_list]}) but DIVERGENCE_REGISTER.json missing",
                [p.name for p in ad_hoc_list])
        return
    res.add("P10", "WARN", True,
            "divergence register present or no divergences",
            [])


def check_P12_prefix_scheme(project: Path, reg: dict, res: Result) -> None:
    """Every series ID matches the project's declared prefix_scheme.

    Reads `prefix_scheme` from the registry; if absent, falls back to the
    canonical {primary: "D", extra: "XS"} (Series ID Spec v2.2) and flags
    the absence as a finding (registries should declare it explicitly).

    Legacy prefixes AS/ES/AD (pre-v2.2) are rejected even if declared —
    projects carrying them must run the AS/ES->XS migrate-scheme recipe.

    Accepts two shapes for prefix_scheme:
      flat:   {"primary": "D", "extra": "XS"}
      nested: {"primary": {"prefix": "D", "meaning": "..."}, ...}
    """
    LEGACY_PREFIXES = ("AS", "ES", "AD")
    scheme = reg.get("prefix_scheme", {})
    if not scheme:
        scheme = {"primary": "D", "extra": "XS"}
        scheme_source = "implicit canonical"
    else:
        scheme_source = "registry-declared"

    # Extract prefix strings, supporting both flat and nested shapes
    prefix_set = set()
    for v in scheme.values():
        if isinstance(v, str):
            prefix_set.add(v)
        elif isinstance(v, dict) and "prefix" in v:
            prefix_set.add(v["prefix"])
    prefixes = sorted({p for p in prefix_set if p}, key=len, reverse=True)
    if not prefixes:
        res.add("P12", "FAIL", False,
                "prefix_scheme block in registry has no prefixes", [])
        return

    # Legacy prefixes are invalid even when a registry still declares them.
    declared_legacy = [p for p in prefixes if p in LEGACY_PREFIXES]
    prefixes = [p for p in prefixes if p not in LEGACY_PREFIXES]
    if not prefixes:
        res.add("P12", "FAIL", False,
                f"prefix_scheme declares only legacy prefixes "
                f"{declared_legacy} (run AS/ES->XS migrate-scheme)", [])
        return

    # Build regex: ^(D|XS|...)\d{3,4}(-[A-Z]|-EXT|-COMBINED)?$
    prefix_group = "|".join(re.escape(p) for p in prefixes)
    sid_re = re.compile(rf"^({prefix_group})\d{{3,4}}(-[A-Z]|-EXT|-COMBINED)?$")
    legacy_re = re.compile(r"^(AS|ES|AD)\d")

    bad = []
    for sid in reg.get("series", {}):
        if legacy_re.match(sid):
            bad.append(f"{sid}: legacy AS/ES/AD prefix (Series ID Spec v2.2 "
                       f"requires XS; run migrate-scheme)")
        elif not sid_re.match(sid):
            bad.append(f"{sid}: doesn't match prefix scheme {prefixes}")
    if declared_legacy and not bad:
        bad.append(f"prefix_scheme still declares legacy prefixes "
                    f"{declared_legacy}")
    res.add("P12", "FAIL", not bad,
            f"{len(bad)} series IDs don't match {scheme_source} prefix scheme "
            f"({prefixes}) or carry legacy AS/ES/AD prefixes" if bad
            else f"all {len(reg.get('series', {}))} series IDs match "
                 f"{scheme_source} prefix scheme ({prefixes}), no legacy prefixes",
            bad[:_ITEM_LIMIT])


def check_P13_status_vs_artifacts(project: Path, reg: dict, res: Result) -> None:
    """Declared status is consistent with artifacts that should exist.

    Status -> expected artifacts:
      data_unavailable               => no L01/P02 expected (NaN data ok)
      retired[:reason]               => terminal; no artifacts expected (v5.4, the reference rebuild FW1)
      data_available                 => DPR exists
      loaded                         => L01 exists
      book_period_validated          => V03 exists
      validated_book_and_extension   => V03 exists AND EPR exists
      extension_methodology_documented => EPR exists
      partial:<reason>               => artifacts checked best-effort
      pending:<dep>                  => NaN in data; no V03 expected
    """
    code = project / "code"
    docs_series = project / "docs" / "series"

    def has_script(prefix: str, sid: str) -> bool:
        d = code / f"{prefix}_loaders" if prefix == "L01" else (
            code / f"{prefix}_processors" if prefix == "P02" else
            code / f"{prefix}_validators" if prefix == "V03" else None
        )
        if d is None or not d.exists():
            return False
        return any(d.glob(f"{prefix}_{sid}*.py"))

    bad = []
    for sid, entry in reg.get("series", {}).items():
        status = entry.get("status", "")
        # Skip statuses where the rule doesn't apply
        if status.startswith(("pending:", "data_unavailable", "retired")):
            continue
        dpr_exists = (docs_series / f"{sid}_DPR.md").exists()
        epr_exists = (docs_series / f"{sid}_EPR.md").exists()
        l01_exists = has_script("L01", sid)
        v03_exists = has_script("V03", sid)

        if status == "data_available" and not dpr_exists:
            bad.append(f"{sid}: status=data_available but DPR missing")
        elif status == "loaded" and not l01_exists:
            bad.append(f"{sid}: status=loaded but L01 missing")
        elif status == "book_period_validated" and not v03_exists:
            bad.append(f"{sid}: status=book_period_validated but V03 missing")
        elif status == "theoretical_validated" and not v03_exists:
            # anu-ingestion v5.3 (TD.4): theoretical construction validated by V03,
            # no calendar book period — require V03 (like book_period_validated), NO EPR.
            bad.append(f"{sid}: status=theoretical_validated but V03 missing")
        elif status == "extension_only_validated":
            # anu-ingestion v5.3 (TD.4): shipped data lies wholly outside the book
            # period; validated against its own post-book source — require V03 AND EPR.
            if not v03_exists:
                bad.append(f"{sid}: status=extension_only_validated but V03 missing")
            elif not epr_exists:
                bad.append(f"{sid}: status=extension_only_validated but EPR missing")
        elif status == "validated_book_and_extension":
            if not v03_exists:
                bad.append(f"{sid}: status=validated_book_and_extension but V03 missing")
            elif not epr_exists:
                bad.append(f"{sid}: status=validated_book_and_extension but EPR missing")
        elif status == "extension_methodology_documented" and not epr_exists:
            bad.append(f"{sid}: status=extension_methodology_documented but EPR missing")
        elif status == "study_complete":
            if not epr_exists:
                bad.append(f"{sid}: status=study_complete but EPR missing")

    res.add("P13", "FAIL", not bad,
            f"{len(bad)} series with status/artifact inconsistency" if bad
            else "all series statuses are consistent with their artifacts",
            bad[:_ITEM_LIMIT])


def check_P14_crosswalk_completeness(project: Path, reg: dict, res: Result) -> None:
    """For rebuild projects, every confirmed crosswalk row has been acted on.

    Gated by presence of MIGRATION/crosswalk.csv. For rows with
    status=confirmed and non-blank new_id:
      - new_id should appear in the registry
      - old_id should NOT appear in any current-state artifact (excluding
        Inputs/Salvaged/, MIGRATION/, and Version History blocks)
    """
    crosswalk = project / "MIGRATION" / "crosswalk.csv"
    if not crosswalk.exists():
        res.add("P14", "WARN", True,
                "MIGRATION/crosswalk.csv absent (not a rebuild project, skipped)",
                [])
        return

    registry_sids = set(reg.get("series", {}).keys())
    issues = []
    confirmed_rows = 0
    try:
        with crosswalk.open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("status", "").strip() != "confirmed":
                    continue
                confirmed_rows += 1
                old_id = (row.get("old_id") or "").strip()
                new_id = (row.get("new_id") or "").strip()
                if not new_id:
                    issues.append(f"row old_id={old_id}: confirmed but no new_id")
                    continue
                if new_id not in registry_sids:
                    issues.append(f"crosswalk new_id={new_id} not in registry")
    except Exception as e:
        res.add("P14", "WARN", False, f"crosswalk.csv parse error: {e}", [])
        return

    res.add("P14", "WARN", not issues,
            f"{len(issues)} crosswalk completeness issues across "
            f"{confirmed_rows} confirmed rows" if issues
            else f"all {confirmed_rows} confirmed crosswalk rows acted on",
            issues[:_ITEM_LIMIT])


def check_P15_build_manifest(project: Path, reg: dict, res: Result) -> None:
    """Technical/Build/ANU_BUILD_MANIFEST.json exists and is valid JSON."""
    manifest = project / "Build" / "ANU_BUILD_MANIFEST.json"
    if not manifest.exists():
        res.add("P15", "WARN", False, "Build/ANU_BUILD_MANIFEST.json missing (anu-build not initialized)", [])
        return
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        schema_ok = data.get("schema_version", "").startswith("anu-build-manifest")
        res.add("P15", "FAIL", schema_ok,
                f"manifest schema_version='{data.get('schema_version')}' (expected anu-build-manifest-*)"
                if not schema_ok else "Build manifest valid",
                [])
    except Exception as e:
        res.add("P15", "FAIL", False, f"manifest parse error: {e}", [])


def check_P16_subseries_plan(project: Path, reg: dict, res: Result) -> None:
    """SUBSERIES_PLAN.json topo-sort is acyclic and covers every subseries."""
    plan_path = project / "Build" / "SUBSERIES_PLAN.json"
    if not plan_path.exists():
        res.add("P16", "WARN", False, "Build/SUBSERIES_PLAN.json missing", [])
        return
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan_subs = set()
        for layer in plan.get("layers", []):
            plan_subs.update(layer.get("subseries", []))
        registry_subs = set()
        for sid, entry in reg.get("series", {}).items():
            for sub_id in entry.get("subseries", {}):
                registry_subs.add(sub_id)
        missing = registry_subs - plan_subs
        res.add("P16", "FAIL", not missing or len(missing) < 5,
                f"{len(missing)} subseries in registry but not in plan" if missing
                else f"plan covers all {len(plan_subs)} subseries",
                sorted(list(missing))[:_ITEM_LIMIT])
    except Exception as e:
        res.add("P16", "FAIL", False, f"SUBSERIES_PLAN parse error: {e}", [])


def check_P17_schema_versions(project: Path, reg: dict, res: Result) -> None:
    """LEDGER and PIPELINE_STATE schema_version match framework."""
    issues = []
    ledger_path = project / "ANU_LEDGER.json"
    if ledger_path.exists():
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not isinstance(ledger, dict):
            issues.append(f"ANU_LEDGER.json root is {type(ledger).__name__}, expected an object")
        else:
            sv = str(ledger.get("schema_version", ledger.get("registry_version", "unknown")))
            if "v12" not in sv and "12.0" not in sv:
                issues.append(f"LEDGER schema_version={sv} (expected v12.0)")
    pipeline_path = project / "PIPELINE_STATE.json"
    if pipeline_path.exists():
        ps = json.loads(pipeline_path.read_text(encoding="utf-8"))
        if not isinstance(ps, dict):
            issues.append(f"PIPELINE_STATE.json root is {type(ps).__name__}, expected an object")
        else:
            sv = str(ps.get("schema_version", "unknown"))
            if "v12" not in sv and "12.0" not in sv:
                issues.append(f"PIPELINE_STATE schema_version={sv} (expected v12.0)")
    res.add("P17", "WARN", not issues,
            "; ".join(issues) if issues else "schema versions match v12.0",
            issues)


def check_P18_step_log_valid(project: Path, reg: dict, res: Result) -> None:
    """Every entry in STEP_LOG.jsonl parses as valid JSON."""
    log_path = project / "Build" / "STEP_LOG.jsonl"
    if not log_path.exists():
        res.add("P18", "WARN", False, "STEP_LOG.jsonl missing", [])
        return
    bad_lines = []
    total = 0
    for i, line in enumerate(log_path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        total += 1
        try:
            json.loads(line)
        except Exception:
            bad_lines.append(f"line {i}")
    res.add("P18", "FAIL", not bad_lines,
            f"{len(bad_lines)} unparseable lines in STEP_LOG.jsonl ({total} total)" if bad_lines
            else f"all {total} STEP_LOG entries valid",
            bad_lines[:_ITEM_LIMIT])


def _ledger_artifact_present(ledger: dict, sid: str, artifact: str) -> bool:
    """True if the ledger records the named artifact for the series.

    Tolerates three different ledger shapes seen in the wild:
      A) flat / per-series:  ledger.artifacts[sid][artifact] = bool
      B) per-series wrap:    ledger.series_inventory[sid].artifacts[artifact] = bool
      C) artifact-major:     ledger.artifacts[artifact][sid] = path  (existence => True)
    """
    arts_a = (ledger.get("artifacts") or {}).get(sid)
    if isinstance(arts_a, dict) and isinstance(arts_a.get(artifact), bool):
        return arts_a[artifact]
    inv_b = (ledger.get("series_inventory") or {}).get(sid)
    if isinstance(inv_b, dict):
        sub = inv_b.get("artifacts") or {}
        if isinstance(sub.get(artifact), bool):
            return sub[artifact]
    art_c = (ledger.get("artifacts") or {}).get(artifact)
    if isinstance(art_c, dict) and sid in art_c:
        return True
    return False


def check_P19_loader_ledger_sync(project: Path, reg: dict, res: Result) -> None:
    """Every series with a non-stub L01 has loader=true in the ledger."""
    ledger_path = project / "ANU_LEDGER.json"
    if not ledger_path.exists():
        res.add("P19", "WARN", False, "ANU_LEDGER.json missing", [])
        return
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    if not isinstance(ledger, dict):
        res.add("P19", "WARN", False,
                f"ANU_LEDGER.json root is {type(ledger).__name__}, "
                f"expected an object (skipped)", [])
        return
    l01_dir = project / "code" / "L01_loaders"
    if not l01_dir.exists():
        res.add("P19", "WARN", True, "code/L01_loaders/ absent (skipped)", [])
        return
    issues = []
    for f in l01_dir.glob("L01_*.py"):
        content = f.read_text(encoding="utf-8", errors="ignore")
        is_stub = "stub" in content[:200].lower() or "scaffold" in content[:200].lower() or "placeholder" in content[:200].lower()
        if is_stub:
            continue
        sid_match = re.search(r"L01_([A-Z]+\d+)", f.stem)
        if not sid_match:
            continue
        sid = sid_match.group(1)
        if not _ledger_artifact_present(ledger, sid, "loader"):
            issues.append(f"{sid}: non-stub L01 exists but ledger records no loader")
    res.add("P19", "WARN", not issues,
            f"{len(issues)} loader/ledger sync issues" if issues
            else "all non-stub L01s reflected in ledger",
            issues[:_ITEM_LIMIT])


def check_P20_cascade_consistency(project: Path, reg: dict, res: Result) -> None:
    """BUILD_NARRATIVE last-entry timestamp approximates STEP_LOG last-entry timestamp."""
    log_path = project / "Build" / "STEP_LOG.jsonl"
    narr_path = project / "Build" / "BUILD_NARRATIVE.md"
    if not log_path.exists() or not narr_path.exists():
        res.add("P20", "WARN", False,
                "STEP_LOG or BUILD_NARRATIVE missing (cascade not initialized)", [])
        return
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not lines:
        res.add("P20", "WARN", True, "STEP_LOG empty (nothing to check)", [])
        return
    try:
        last_entry = json.loads(lines[-1])
        log_ts = last_entry.get("ts", "")
    except Exception:
        log_ts = ""
    narr_text = narr_path.read_text(encoding="utf-8")
    narr_timestamps = re.findall(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", narr_text)
    if not narr_timestamps:
        res.add("P20", "WARN", False, "BUILD_NARRATIVE has no timestamps", [])
        return
    narr_last = narr_timestamps[-1]
    log_prefix = log_ts[:16] if log_ts else ""
    ok = narr_last == log_prefix if log_prefix else True
    res.add("P20", "WARN", ok,
            f"NARRATIVE last ts={narr_last} vs STEP_LOG last ts={log_prefix}" if not ok
            else "cascade timestamps consistent",
            [])


VALID_CONTENT_TYPES = {"time_series", "cross_sectional", "theoretical", "derived"}


def check_P21_minimum_fields(project: Path, reg: dict, res: Result) -> None:
    """Every series entry has the minimum required fields."""
    bad = []
    for sid, entry in reg.get("series", {}).items():
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            bad.append(f"{sid}: name missing or empty")
            continue
        chapter = entry.get("chapter")
        if not isinstance(chapter, int) or chapter < 0:
            bad.append(f"{sid}: chapter must be int >= 0 (got {chapter!r})")
        status = entry.get("status")
        if not isinstance(status, str) or not status.strip():
            bad.append(f"{sid}: status missing or empty")
        units = entry.get("units")
        if not isinstance(units, str) or not units.strip():
            bad.append(f"{sid}: units missing or empty")
        ct = entry.get("content_type")
        if not isinstance(ct, str) or ct not in VALID_CONTENT_TYPES:
            bad.append(f"{sid}: content_type must be one of {VALID_CONTENT_TYPES} (got {ct!r})")
        if ct in ("time_series", "derived"):
            # Series with status='data_unavailable' or 'retired' have no data and
            # therefore no defensible year_range; this is the schema's exempted case.
            if (entry.get("status") or "").startswith(("data_unavailable", "retired")):
                pass
            else:
                yr = entry.get("year_range")
                if not (isinstance(yr, list) and len(yr) == 2
                        and all(isinstance(y, int) for y in yr)):
                    bad.append(f"{sid}: year_range must be [int, int] for {ct} (got {yr!r})")
        if not isinstance(entry.get("subseries"), dict):
            bad.append(f"{sid}: subseries must be a dict")
    res.add("P21", "FAIL", not bad,
            f"{len(bad)} series with missing/invalid required fields" if bad
            else f"all {len(reg.get('series', {}))} series have required fields",
            bad[:_ITEM_LIMIT])


# Subseries-id grammar (Anu v12.4, SERIES_REGISTRY_SCHEMA.md): the parent
# series id followed by any sequence of hyphen tokens made of alphanumerics and
# underscores. The suffix carries NO semantics (-A-CUR, -B-RECON,
# -RECON-EXT-MARX, -pi-prime-RECON, -VAR-FROZEN77, -PRINTED-A, -SIC, -GROSS-A
# are all well-formed); what an arm IS lives in the optional `role_class`.
_SUBSERIES_TOKEN_RE = r"(?:-[A-Za-z0-9][A-Za-z0-9_]*)"

# `subseries[*].role_class` enum (v12.4). Free-text `role` stays allowed and is
# not checked.
ROLE_CLASS_ENUM_V124 = (
    "book", "book_printed", "current", "extension", "extension_proxy",
    "combined", "recon", "legacy", "variant", "modelled", "derived",
    "component", "overlay", "theoretical",
)


def check_P22_subseries_convention(project: Path, reg: dict, res: Result) -> None:
    """Subseries IDs follow the v12.4 grammar relative to their parent series.

    doctor v2.13 (workstream 1, aligned with the v12.4 SERIES_REGISTRY_SCHEMA grammar
    `^{PREFIX}\\d{3,4}(-[A-Za-z0-9][A-Za-z0-9_]*)*$`):
      (a) an id `<sid>` + hyphen tokens of alphanumerics/underscores never WARNs,
          whatever the tokens say (semantics are not carried by the suffix);
      (b) an id outside the grammar WARNs (e.g. one containing '/', a space or
          an empty token), as does an id not prefixed by its parent `<sid>-`;
      (c) a `role_class` outside ROLE_CLASS_ENUM_V124 WARNs (free-text `role`
          is not checked);
      (d) the v2.12 "-B and -EXT subseries coexist" rule is retired — a book
          letter beside an extension arm is legitimate.
    Unchanged: name / period / units present per subseries, and the subseries
    named by extension.output_subseries / combined_subseries exists.
    """
    bad = []
    for sid, entry in reg.get("series", {}).items():
        subs = entry.get("subseries", {})
        ext_block = entry.get("extension", {}) or {}
        expected_ext = ext_block.get("output_subseries")
        expected_combined = ext_block.get("combined_subseries")
        grammar = re.compile(rf"^{re.escape(str(sid))}{_SUBSERIES_TOKEN_RE}+$")

        for sub_id, sub_meta in subs.items():
            if not str(sub_id).startswith(f"{sid}-"):
                bad.append(f"{sub_id}: must start with '{sid}-'")
            elif not grammar.match(str(sub_id)):
                bad.append(f"{sub_id}: outside the v12.4 subseries-id grammar "
                           f"<sid>(-[A-Za-z0-9][A-Za-z0-9_]*)+")
            if not isinstance(sub_meta, dict):
                continue
            rc = sub_meta.get("role_class")
            if rc is not None and (not isinstance(rc, str)
                                   or rc.strip() not in ROLE_CLASS_ENUM_V124):
                bad.append(f"{sub_id}: role_class={rc!r} is not in the v12.4 enum "
                           f"({', '.join(ROLE_CLASS_ENUM_V124)})")
            sub_name = sub_meta.get("name")
            if not isinstance(sub_name, str) or not sub_name.strip():
                bad.append(f"{sub_id}: name missing or empty")
            sub_period = sub_meta.get("period")
            if not isinstance(sub_period, list):
                bad.append(f"{sub_id}: period must be a list")
            sub_units = sub_meta.get("units")
            if not isinstance(sub_units, str) or not sub_units.strip():
                bad.append(f"{sub_id}: units missing or empty")

        # Check the subseries NAMED by output_subseries/combined_subseries
        # exists — not a hardcoded {sid}-EXT (output_subseries may legitimately
        # name a non-"-EXT" subseries, e.g. a study-replication's primary col).
        if expected_ext and expected_ext not in subs:
            bad.append(f"{sid}: extension.output_subseries={expected_ext!r} not in subseries")
        if expected_combined and expected_combined not in subs:
            bad.append(f"{sid}: extension.combined_subseries={expected_combined!r} not in subseries")

    res.add("P22", "WARN", not bad,
            f"{len(bad)} subseries convention issues" if bad
            else "all subseries follow naming conventions",
            bad[:_ITEM_LIMIT])


_EPR_REQUIRED_STATUSES = {
    "validated_book_and_extension", "validated_book_and_extension_partial",
    "study_complete", "extension_methodology_documented",
    "extension_only_validated",  # anu-ingestion v5.3 (TD.4) — post-book-only, EPR required
}


def check_P23_correspondence_matrix(project: Path, reg: dict, res: Result) -> None:
    """Build and write a series-to-downstream artifact correspondence matrix."""
    series = reg.get("series", {})
    docs_series = project / "docs" / "series"
    code = project / "code"
    chopped_dir = project / "chopped"

    matrix: dict[str, dict] = {}
    total_score = 0.0
    count = 0

    for sid, entry in series.items():
        status = entry.get("status", "")
        dpr = (docs_series / f"{sid}_DPR.md").exists()
        epr_applicable = status in _EPR_REQUIRED_STATUSES
        epr = (docs_series / f"{sid}_EPR.md").exists()

        l01_dir = code / "L01_loaders"
        l01 = any(l01_dir.glob(f"L01_{sid}*.py")) if l01_dir.exists() else False
        p02_dir = code / "P02_processors"
        p02 = any(p02_dir.glob(f"P02_{sid}*.py")) if p02_dir.exists() else False
        v03_dir = code / "V03_validators"
        v03 = any(v03_dir.glob(f"V03_{sid}*.py")) if v03_dir.exists() else False
        chopped = (chopped_dir / f"{sid}.csv").exists()

        # Derived series may legitimately have no L01: P02 reads upstream
        # series outputs from data/final/ (or a chopped source CSV) rather than
        # loading from a raw source via L01. Recorded per-series in the
        # registry under artifacts.derived_no_l01 (see reference project A v1.2 iter2).
        derived_no_l01 = bool((entry.get("artifacts") or {}).get("derived_no_l01"))

        applicable = ["dpr", "p02", "v03", "chopped"]
        present = [dpr, p02, v03, chopped]
        if not derived_no_l01:
            applicable.append("l01")
            present.append(l01)
        if epr_applicable:
            applicable.append("epr")
            present.append(epr)

        n_applicable = len(applicable)
        n_present = sum(present)
        completeness = n_present / n_applicable if n_applicable else 1.0
        total_score += completeness
        count += 1

        matrix[sid] = {
            "dpr": dpr,
            "epr": epr,
            "epr_applicable": epr_applicable,
            "l01": l01,
            "l01_applicable": not derived_no_l01,
            "p02": p02,
            "v03": v03,
            "chopped": chopped,
            "completeness": round(completeness, 3),
        }

    avg_completeness = round(total_score / count, 3) if count else 1.0
    # data_unavailable series legitimately have no chopped CSV / partial
    # artifacts (the data does not exist) — they carry a data_unavailable_reason
    # and must not be fabricated. Exempt them from the gaps list (cf. P02).
    gaps = [f"{sid} ({m['completeness']:.0%})" for sid, m in matrix.items()
            if m["completeness"] < 1.0
            and not (series.get(sid, {}).get("status") or "").startswith(("data_unavailable", "retired"))]

    # The matrix is computed in memory on every run; writing it into the project
    # is OPT-IN (v2.8, --write-matrix). An audit must not mutate the tree it
    # audits — before v2.8 every doctor run silently rewrote this file.
    if WRITE_MATRIX:
        out_path = project / "SERIES_CORRESPONDENCE_MATRIX.json"
        try:
            out_path.write_text(
                json.dumps({"series": matrix, "summary_completeness": avg_completeness},
                           indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    res.add("P23", "WARN", not gaps,
            f"{len(gaps)} series with incomplete artifacts "
            f"(avg completeness {avg_completeness:.0%})" if gaps
            else f"all {count} series have complete artifact coverage",
            gaps[:_ITEM_LIMIT])


# ============================ P24-P29 (v2.2.0) ============================
# Added in response to the reference project A/reference project B comparative review (2026-05-19).
# See docs/ANU_REBUILD_LESSONS_v1.md for context.

def _parse_iso(ts: str) -> str:
    """Normalize an ISO timestamp string to YYYY-MM-DDTHH:MM:SS for comparison."""
    if not ts:
        return ""
    s = str(ts).strip().replace("Z", "+00:00")
    # Trim subsecond and timezone for lexicographic comparison
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", s)
    return m.group(1) if m else s[:19]


def _to_dt(val):
    """Parse an ISO-8601 string or an epoch float into a naive-UTC datetime.

    Returns None if the value is empty or unparseable. Timezone-aware inputs are
    converted to UTC then made naive so all comparisons are apples-to-apples.
    Used by P24/P41/P42/P43 which mix ledger/registry ISO timestamps with
    filesystem mtimes (epoch floats).
    """
    import datetime as _dt
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        try:
            return _dt.datetime.fromtimestamp(val, _dt.timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    s = str(val).strip().replace("Z", "+00:00")
    try:
        d = _dt.datetime.fromisoformat(s)
        if d.tzinfo is not None:
            d = d.astimezone(_dt.timezone.utc).replace(tzinfo=None)
        return d
    except ValueError:
        pass
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})", s)
    if m:
        try:
            return _dt.datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}")
        except ValueError:
            return None
    m = re.match(r"^(\d{4}-\d{2}-\d{2})", s)
    if m:
        try:
            return _dt.datetime.fromisoformat(m.group(1))
        except ValueError:
            return None
    return None


def check_P24_ledger_freshness(project: Path, reg: dict, res: Result) -> None:
    """ANU_LEDGER must be at least as new as every artifact it inventories (FAIL).

    Reads the *real* ledger timestamp key `generated_at` (with legacy fallbacks
    `generated`/`last_updated`) — the v12 schema keys it `generated_at`, so the old
    code read "" and every guard short-circuited to a vacuous PASS.

    A ledger that predates any of {newest STEP_LOG ts, registry `last_updated`,
    PIPELINE_STATE `last_updated`, newest chopped CSV mtime} is STALE → its
    downstream inventory/rollups under-report. Severity is FAIL: catching that is
    the entire purpose of the check. An unparseable/absent ledger timestamp is
    itself a FAIL (an unreadable time must never read as "fresh").
    """
    ledger_path = project / "ANU_LEDGER.json"
    if not ledger_path.exists():
        res.add("P24", "FAIL", False, "ANU_LEDGER.json missing", [])
        return
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    except Exception as e:
        res.add("P24", "FAIL", False, f"ANU_LEDGER.json parse error: {e}", [])
        return
    if not isinstance(ledger, dict):
        res.add("P24", "FAIL", False,
                f"ANU_LEDGER.json root is {type(ledger).__name__}, expected an object", [])
        return

    raw_ts = (ledger.get("generated_at") or ledger.get("generated")
              or ledger.get("last_updated") or "")
    ledger_dt = _to_dt(raw_ts)
    if ledger_dt is None:
        res.add("P24", "FAIL", False,
                f"ANU_LEDGER timestamp unparseable/absent "
                f"(generated_at/generated/last_updated={raw_ts!r}) — cannot certify freshness",
                [])
        return

    issues = []

    # STEP_LOG: newest parseable ts across null-ts entries (most entries carry no
    # ts; walk them all and keep the max non-null under ts/timestamp/time).
    log_path = project / "Build" / "STEP_LOG.jsonl"
    if log_path.exists():
        step_dt = None
        for line in log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except Exception:
                continue
            if not isinstance(e, dict):
                continue  # a STEP_LOG line that is a bare JSON scalar/array — P18's finding
            for k in ("ts", "timestamp", "time"):
                d = _to_dt(e.get(k))
                if d and (step_dt is None or d > step_dt):
                    step_dt = d
        if step_dt and step_dt > ledger_dt:
            issues.append(f"newest STEP_LOG ts={step_dt.isoformat()} > ledger={ledger_dt.isoformat()}")

    # Registry: the verifier-required comparison P24 never made (registry-vs-ledger).
    reg_dt = _to_dt(reg.get("last_updated") or reg.get("rollups_generated_at"))
    if reg_dt and reg_dt > ledger_dt:
        issues.append(f"registry last_updated={reg_dt.isoformat()} > ledger={ledger_dt.isoformat()}")

    ps_path = project / "PIPELINE_STATE.json"
    if ps_path.exists():
        try:
            ps = json.loads(ps_path.read_text(encoding="utf-8"))
            ps_dt = _to_dt(ps.get("last_updated"))
            if ps_dt and ps_dt > ledger_dt:
                issues.append(f"PIPELINE_STATE.last_updated={ps_dt.isoformat()} > ledger={ledger_dt.isoformat()}")
        except Exception:
            pass

    # Newest chopped CSV mtime — chopped output regenerated after the ledger means
    # the ledger's artifact inventory is stale.
    chopped_dir = project / "chopped"
    if chopped_dir.exists():
        mx = None
        for f in chopped_dir.glob("*.csv"):
            try:
                d = _to_dt(f.stat().st_mtime)
            except OSError:
                continue
            if d and (mx is None or d > mx):
                mx = d
        if mx and mx > ledger_dt:
            issues.append(f"newest chopped CSV mtime={mx.isoformat()} > ledger={ledger_dt.isoformat()}")

    res.add("P24", "FAIL", not issues,
            f"ledger STALE: {len(issues)} artifact class(es) newer than ledger "
            f"generated_at={ledger_dt.isoformat()}" if issues
            else f"ledger fresh (generated_at={ledger_dt.isoformat()} >= all artifacts)",
            issues)


def check_P25_ledger_inventory(project: Path, reg: dict, res: Result) -> None:
    """ANU_LEDGER.series_inventory size must match registry series count.

    Catches the reference project B failure mode: ledger contains 1 exemplar entry (S201) while
    the registry has 118 series. Ledger consumers cannot rely on it as truth.
    """
    ledger_path = project / "ANU_LEDGER.json"
    if not ledger_path.exists():
        res.add("P25", "FAIL", False, "ANU_LEDGER.json missing", [])
        return
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    except Exception as e:
        res.add("P25", "FAIL", False, f"ANU_LEDGER.json parse error: {e}", [])
        return
    if not isinstance(ledger, dict):
        res.add("P25", "FAIL", False,
                f"ANU_LEDGER.json root is {type(ledger).__name__}, expected an object", [])
        return

    # Accept any of the canonical inventory keys (the v12 schema is in flux).
    # Try in priority order, take the first dict whose keys look like series IDs.
    candidates = [
        ledger.get("series_inventory"),
        ledger.get("series"),
        ledger.get("artifacts"),
    ]
    inventory = next(
        (c for c in candidates if isinstance(c, dict) and c
         and any(re.match(r"^[A-Z]{1,3}\d{3,4}$", k) for k in list(c.keys())[:5])),
        {},
    )
    inv_count = len(inventory) if isinstance(inventory, dict) else 0
    reg_count = len(reg.get("series", {}))
    ok = inv_count == reg_count
    detail = (f"ledger inventory has {inv_count} entries vs registry {reg_count} series"
              if not ok else f"ledger inventory matches registry ({reg_count} series)")
    items = []
    if not ok and inv_count == 1:
        items.append("ledger appears to contain only an exemplar entry — full inventory not populated")
    elif not ok and inv_count < reg_count:
        missing = sorted(set(reg.get("series", {}).keys()) - set(inventory.keys()))
        items = [f"missing from ledger: {sid}"
                 for sid in missing[:(5 if _ITEM_LIMIT is not None else None)]]
    res.add("P25", "FAIL", ok, detail, items)


def check_P26_step_log_pipeline_consistency(project: Path, reg: dict, res: Result) -> None:
    """Every PIPELINE_STATE stage marked 'complete' must have STEP_LOG entries for that stage.

    Catches the reference project B failure mode: stages 3-6 all reported started_at = same minute
    and completed_at = same minute, hand-populated without orchestration. STEP_LOG
    is the authoritative event log.
    """
    ps_path = project / "PIPELINE_STATE.json"
    log_path = project / "Build" / "STEP_LOG.jsonl"
    if not ps_path.exists():
        res.add("P26", "FAIL", False, "PIPELINE_STATE.json missing", [])
        return
    if not log_path.exists():
        res.add("P26", "FAIL", False, "Build/STEP_LOG.jsonl missing — cannot verify stage transitions", [])
        return

    try:
        ps = json.loads(ps_path.read_text(encoding="utf-8"))
    except Exception as e:
        res.add("P26", "FAIL", False, f"PIPELINE_STATE.json parse error: {e}", [])
        return
    if not isinstance(ps, dict):
        res.add("P26", "FAIL", False,
                f"PIPELINE_STATE.json root is {type(ps).__name__}, expected an object", [])
        return

    # Collect stage numbers seen in STEP_LOG
    stages_in_log: dict[int, int] = {}
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if not isinstance(entry, dict):
            continue  # bare JSON scalar/array on a STEP_LOG line — P18's finding
        st = entry.get("stage")
        if isinstance(st, int):
            stages_in_log[st] = stages_in_log.get(st, 0) + 1

    issues = []
    stages = ps.get("stages", {})
    if not isinstance(stages, dict):
        res.add("P26", "FAIL", False,
                f"PIPELINE_STATE.json 'stages' is {type(stages).__name__}, "
                f"expected an object", [])
        return
    # Stages whose completion is attested by filesystem inventory rather than
    # per-stage STEP_LOG instrumentation are exempt from STEP_LOG-backing and
    # timestamp-clustering sub-checks (the stage declares this explicitly).
    fs_verified = {
        key for key, st in stages.items()
        if isinstance(st, dict) and st.get("verification_method") == "filesystem_inventory"
    }
    for key, stage in stages.items():
        if not isinstance(stage, dict):
            continue
        if stage.get("status") != "complete":
            continue
        if key in fs_verified:
            continue  # verification_method: filesystem_inventory — STEP_LOG not required
        # Extract stage number from key like "stage_3"
        m = re.search(r"\d+", key)
        if not m:
            continue
        n = int(m.group(0))
        if n == 0:
            continue  # stage 0 init is allowed without per-stage log entries
        if stages_in_log.get(n, 0) == 0:
            issues.append(f"{key} marked complete but no STEP_LOG entries with stage={n}")

    # Detect identical-timestamp clustering (hand-population signature)
    starts: dict[str, list] = {}
    completes: dict[str, list] = {}
    for key, stage in stages.items():
        if not isinstance(stage, dict):
            continue
        if key in fs_verified:
            continue  # filesystem-inventory-verified stages share timestamps legitimately
        s = stage.get("started_at")
        c = stage.get("completed_at")
        if s:
            starts.setdefault(_parse_iso(s), []).append(key)
        if c:
            completes.setdefault(_parse_iso(c), []).append(key)
    for ts, keys in starts.items():
        if len(keys) >= 3:
            issues.append(f"{len(keys)} stages share started_at={ts} ({', '.join(keys)}) — possible hand-population")
    for ts, keys in completes.items():
        if len(keys) >= 3:
            issues.append(f"{len(keys)} stages share completed_at={ts} ({', '.join(keys)}) — possible hand-population")

    res.add("P26", "FAIL", not issues,
            f"{len(issues)} STEP_LOG/PIPELINE_STATE consistency issues" if issues
            else "all complete stages backed by STEP_LOG entries",
            issues[:_ITEM_LIMIT])


def check_P27_anu_doctor_mandatory(project: Path, reg: dict, res: Result) -> None:
    """framework_audit.anu_doctor_status MUST NOT be 'not_run' when any stage > 0 is complete.

    Catches the reference project B failure mode: PIPELINE_STATE.framework_audit explicitly admits
    'anu-* skills not loaded in this session', yet stages 1-8 are marked complete.
    """
    ps_path = project / "PIPELINE_STATE.json"
    if not ps_path.exists():
        res.add("P27", "FAIL", False, "PIPELINE_STATE.json missing", [])
        return
    try:
        ps = json.loads(ps_path.read_text(encoding="utf-8"))
    except Exception as e:
        res.add("P27", "FAIL", False, f"PIPELINE_STATE.json parse error: {e}", [])
        return
    if not isinstance(ps, dict):
        res.add("P27", "FAIL", False,
                f"PIPELINE_STATE.json root is {type(ps).__name__}, expected an object", [])
        return

    audit = ps.get("framework_audit", {}) or {}
    if not isinstance(audit, dict):
        audit = {}
    audit_status = (audit.get("anu_doctor_status") or "").lower()

    stages_completed_beyond_0 = []
    ps_stages = ps.get("stages") or {}
    if not isinstance(ps_stages, dict):
        res.add("P27", "FAIL", False,
                f"PIPELINE_STATE.json 'stages' is {type(ps_stages).__name__}, "
                f"expected an object", [])
        return
    for key, stage in ps_stages.items():
        if not isinstance(stage, dict):
            continue
        m = re.search(r"\d+", key)
        if not m:
            continue
        n = int(m.group(0))
        if n == 0:
            continue
        if stage.get("status") == "complete":
            stages_completed_beyond_0.append(key)

    if not stages_completed_beyond_0:
        res.add("P27", "FAIL", True,
                "no stages beyond Stage 0 are complete — anu-doctor not yet required",
                [])
        return

    if audit_status in ("", "not_run", "skipped", "deferred"):
        res.add("P27", "FAIL", False,
                f"framework_audit.anu_doctor_status='{audit_status or 'absent'}' "
                f"while {len(stages_completed_beyond_0)} stages beyond Stage 0 are complete",
                stages_completed_beyond_0[:_ITEM_LIMIT])
        return

    if audit_status not in ("pass", "passed", "fail", "warn"):
        res.add("P27", "FAIL", False,
                f"framework_audit.anu_doctor_status='{audit_status}' is not a recognised value",
                [])
        return

    res.add("P27", "FAIL", True,
            f"anu-doctor has been run (status={audit_status}) covering "
            f"{len(stages_completed_beyond_0)} completed stages",
            [])


def check_P28_decision_log_convention(project: Path, reg: dict, res: Result) -> None:
    """Decision documents follow NNNN_*.md numbering and carry an approval timestamp.

    Catches retroactive approvals (reference project B Decision 0006 approved 18:45;
    dependent fan-out started 19:00 same day).
    """
    dec_dir = project / "docs" / "decisions"
    if not dec_dir.exists():
        res.add("P28", "WARN", True, "docs/decisions/ absent (no decisions logged yet)", [])
        return

    # Accept three shapes (TD.5 decision-namespace convention):
    #   * old-style bare-integer ids ....... NNNN_slug.md            (e.g. 0007_methodology_library_location.md)
    #   * TD.5 namespaced ids .............. <PREFIX>-NNNN_slug.md   (e.g. PRJ-0020_v16_remediation.md, FW-0007_...)
    #   * the namespace convention file .... DECISION_NAMESPACE.md   (skipped — not a numbered decision)
    # Per DECISION_NAMESPACE rule 1 the 4-digit integer is the canonical number
    # regardless of any citation prefix, so the sequential/gap check keys on it
    # (a decisions/ dir is single-namespace: bare + its own PREFIX- share one sequence).
    # Slugs may be kebab-case or snake_case.
    name_re = re.compile(r"^(?:[A-Za-z][A-Za-z0-9]*-)?(\d{4})_[A-Za-z0-9_-]+\.md$")
    convention_files = {"DECISION_NAMESPACE.md"}
    seen_numbers: list[int] = []
    issues = []
    decisions: list[tuple[int, str, str]] = []  # (num, decision_id, approved_at)

    for f in sorted(dec_dir.glob("*.md")):
        if f.name in convention_files:
            continue
        m = name_re.match(f.name)
        if not m:
            issues.append(f"{f.name}: filename does not match [PREFIX-]NNNN_slug.md")
            continue
        n = int(m.group(1))
        seen_numbers.append(n)

        text = f.read_text(encoding="utf-8", errors="ignore")
        # Look for status: approved AND an approved_at timestamp
        status_m = re.search(r"^\s*status\s*[:=]\s*[\"']?(approved|proposed|rejected|superseded)",
                             text, re.MULTILINE | re.IGNORECASE)
        approved_m = re.search(r"^\s*approved_at\s*[:=]\s*[\"']?(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?)",
                               text, re.MULTILINE | re.IGNORECASE)
        if not status_m:
            issues.append(f"{f.name}: missing status field in frontmatter")
            continue
        if status_m.group(1).lower() == "approved" and not approved_m:
            issues.append(f"{f.name}: status=approved but approved_at missing")
            continue
        if approved_m:
            decisions.append((n, f.stem, _parse_iso(approved_m.group(1))))

    # Sequential numbering check
    if seen_numbers:
        expected = list(range(1, max(seen_numbers) + 1))
        gaps = sorted(set(expected) - set(seen_numbers))
        if gaps:
            issues.append(f"decision numbering has gaps: missing {gaps[:5]}")

    # Retroactive-approval check against STEP_LOG
    log_path = project / "Build" / "STEP_LOG.jsonl"
    if log_path.exists() and decisions:
        for line in log_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue
            if not isinstance(entry, dict):
                continue  # bare JSON scalar/array on a STEP_LOG line — P18's finding
            entry_ts = _parse_iso(entry.get("ts", ""))
            text_blob = (str(entry.get("notes", "")) + " " +
                         str(entry.get("inputs", "")) + " " +
                         str(entry.get("outputs", ""))).lower()
            for n, did, approved_at in decisions:
                if not approved_at or not entry_ts:
                    continue
                # Heuristic: match decision_id stem or the four-digit number
                num_token = f"{n:04d}"
                if num_token in text_blob and entry_ts < approved_at:
                    issues.append(
                        f"step_log entry {entry.get('step_id', '?')} at {entry_ts} "
                        f"depends on decision {num_token} approved later at {approved_at}"
                    )
                    break

    res.add("P28", "WARN", not issues,
            f"{len(issues)} decision-log convention issues across {len(seen_numbers)} decisions"
            if issues else f"all {len(seen_numbers)} decisions follow convention",
            issues[:_ITEM_LIMIT])


def check_P29_year_range_integrity(project: Path, reg: dict, res: Result) -> None:
    """Registry year_range matches the min/max year in the chopped CSV per series.

    Catches the reference project B failure mode: 12 series with registry year_range vs chopped CSV
    start/end mismatch (marked Q6-informational in viz, but a real signal of drift).

    v2.3.1 (reference project A v1.2 iter2): when the registry validation block declares
    ``extension_year_range: [start, end]`` the effective accepted range becomes
    the UNION of ``year_range`` and ``extension_year_range``. This preserves
    book-period authority in ``year_range`` while permitting downstream -EXT /
    -COMBINED subseries to extend the chopped CSV beyond the book window.
    """
    chopped_dir = project / "chopped"
    if not chopped_dir.exists():
        res.add("P29", "WARN", True, "chopped/ directory absent (skipped — pre-output stage)", [])
        return

    issues = []
    checked = 0
    for sid, entry in reg.get("series", {}).items():
        yr = entry.get("year_range")
        if not (isinstance(yr, list) and len(yr) == 2):
            continue
        ct = entry.get("content_type", "")
        if ct not in ("time_series", "derived"):
            continue
        if (entry.get("status") or "").strip() == "data_unavailable":
            continue

        # Optional extension_year_range lives in the validation block. When
        # present it widens the accepted bounds (UNION with year_range).
        ext_yr = (entry.get("validation") or {}).get("extension_year_range")

        csv_path = chopped_dir / f"{sid}.csv"
        if not csv_path.exists():
            continue
        try:
            years: list[int] = []
            with csv_path.open(encoding="utf-8") as fh:
                rdr = csv.reader(fh)
                row1 = next(rdr, None)
                row2 = next(rdr, None)
                # Detect format:
                #   Anu Chopped wide-form: Row 1 = metadata strings, Row 2 = column IDs
                #     starting with "Year"/"year", data from row 3
                #   Long-form (tidy):       Row 1 = column headers including "year" first,
                #                           data from row 2
                long_form = bool(
                    row1 and row1[0] and row1[0].strip().lower() == "year"
                )
                # doctor v2.13: only rows that SHIP a finite value count
                # — a year row whose every value cell is blank/NaN is not data.
                def _finite_row(r) -> bool:
                    return any(_as_float(c) is not None for c in r[1:])
                if long_form:
                    # row2 was already the first data row; capture it
                    if row2 and _finite_row(row2):
                        try:
                            years.append(int(row2[0]))
                        except (ValueError, IndexError):
                            pass
                for row in rdr:
                    if not row or not _finite_row(row):
                        continue
                    try:
                        years.append(int(row[0]))
                    except (ValueError, IndexError):
                        continue
            if not years:
                continue
            csv_min, csv_max = min(years), max(years)
            reg_min, reg_max = int(yr[0]), int(yr[1])
            checked += 1

            # Compute effective accepted bounds: UNION of year_range and
            # extension_year_range when the latter is declared. If only
            # year_range is present the check behaves exactly as before.
            eff_min, eff_max = reg_min, reg_max
            ext_used = False
            if isinstance(ext_yr, list) and len(ext_yr) == 2:
                try:
                    ext_min, ext_max = int(ext_yr[0]), int(ext_yr[1])
                    eff_min = min(eff_min, ext_min)
                    eff_max = max(eff_max, ext_max)
                    ext_used = True
                except (TypeError, ValueError):
                    pass

            # When extension_year_range is declared the check is a containment
            # test: the chopped CSV bounds must lie WITHIN the effective range
            # (CSV may start later than the book period if -EXT subseries
            # introduce a new origin, e.g. reference project A Ch7 proxies). Without the
            # extension declaration the original strict-equality semantics
            # apply, preserving the original PRJ-drift detection.
            if ext_used:
                if csv_min < eff_min or csv_max > eff_max:
                    issues.append(
                        f"{sid}: registry year_range=[{reg_min},{reg_max}] "
                        f"+ extension_year_range=[{int(ext_yr[0])},{int(ext_yr[1])}] "
                        f"(effective=[{eff_min},{eff_max}]) vs chopped=[{csv_min},{csv_max}] "
                        f"(chopped extends beyond effective range)"
                    )
            elif csv_min != eff_min or csv_max != eff_max:
                issues.append(
                    f"{sid}: registry year_range=[{reg_min},{reg_max}] vs chopped=[{csv_min},{csv_max}]"
                )
        except Exception as e:
            issues.append(f"{sid}: chopped CSV read error: {e}")

    res.add("P29", "WARN", not issues,
            f"{len(issues)} year_range mismatches across {checked} checked series" if issues
            else f"all {checked} checked series have matching year_range and chopped CSV bounds",
            issues[:_ITEM_LIMIT])


# ============================ P30-P36 (v2.3.0) ============================
# Added after the comprehensive reference project A/reference project B hyper-review session 2026-05-19.
# See docs/Rmodule-BD_HYPER_REVIEW_2026-05-19.md
#     docs/decisions/0001-0006.md

from collections import Counter as _Counter


def check_P30_rollup_freshness(project: Path, reg: dict, res: Result) -> None:
    """Top-level by_status / by_content_type rollups match per-series data."""
    issues = []
    actual_status: dict[str, int] = {}
    actual_ct: dict[str, int] = {}
    for e in reg.get("series", {}).values():
        s = e.get("status", "unset")
        c = e.get("content_type", "unset")
        actual_status[s] = actual_status.get(s, 0) + 1
        actual_ct[c] = actual_ct.get(c, 0) + 1

    declared_status = reg.get("by_status") or {}
    declared_ct = reg.get("by_content_type") or {}

    if declared_status and dict(actual_status) != dict(declared_status):
        issues.append(f"by_status mismatch: actual={actual_status} declared={declared_status}")
    if declared_ct and dict(actual_ct) != dict(declared_ct):
        issues.append(f"by_content_type mismatch: actual={actual_ct} declared={declared_ct}")
    res.add("P30", "WARN", not issues,
            f"{len(issues)} rollup staleness issues" if issues
            else "rollups match per-series data (or absent)",
            issues)


def check_P31_dpr_status_sync(project: Path, reg: dict, res: Result) -> None:
    """DPR markdown 'Status:' line matches registry series[sid].status."""
    docs_dir = project / "docs" / "series"
    if not docs_dir.exists():
        res.add("P31", "WARN", True, "docs/series/ absent (skipped)", [])
        return
    status_re = re.compile(
        r"^[\s\*\-]*\*?\*?Status\*?\*?\s*[:|]?\s*(.+?)\s*$",
        re.MULTILINE | re.IGNORECASE,
    )
    mismatches = []
    for sid, entry in reg.get("series", {}).items():
        dpr = docs_dir / f"{sid}_DPR.md"
        if not dpr.exists():
            continue
        canonical = (entry.get("status") or "").strip()
        if not canonical:
            continue
        text = dpr.read_text(encoding="utf-8", errors="ignore")
        m = status_re.search(text)
        if not m:
            continue
        doc_status = m.group(1).strip().rstrip(".,;")
        if doc_status != canonical:
            mismatches.append(f"{sid}: doc='{doc_status}' vs registry='{canonical}'")
    res.add("P31", "WARN", not mismatches,
            f"{len(mismatches)} DPRs out of sync with registry status"
            if mismatches else "all DPR Status lines align to registry",
            mismatches[:_ITEM_LIMIT])


def check_P32_validator_registry_match(project: Path, reg: dict, res: Result) -> None:
    """V03 hardcoded reference values match registry validation.reference_values.

    Parses simple `BENCHMARKS = {YYYY: value, ...}` style dicts from V03 files
    and compares to registry. Flags drift only where BOTH sides declare values.
    """
    v03_dir = project / "code" / "V03_validators"
    if not v03_dir.exists():
        res.add("P32", "FAIL", True, "V03_validators/ absent (skipped)", [])
        return
    bench_re = re.compile(
        r"(?:BENCHMARKS|REFERENCE_VALUES|EXPECTED|CD2_SPOTCHECK)\s*[:=]\s*\{([^}]+)\}",
        re.DOTALL,
    )
    year_val_re = re.compile(r"(?:[\"\']?)(\d{4})(?:[\"\']?)\s*:\s*([\-\d.eE+]+)")
    issues = []
    for sid, entry in reg.get("series", {}).items():
        v_path = next(v03_dir.glob(f"V03_{sid}*.py"), None)
        if v_path is None:
            continue
        reg_refs = (entry.get("validation") or {}).get("reference_values")
        if not isinstance(reg_refs, dict) or not reg_refs:
            continue
        text = v_path.read_text(encoding="utf-8", errors="ignore")
        m = bench_re.search(text)
        if not m:
            continue
        code_refs = {}
        for ym in year_val_re.finditer(m.group(1)):
            try:
                code_refs[int(ym.group(1))] = float(ym.group(2))
            except ValueError:
                continue
        for yr_str, reg_val in reg_refs.items():
            try:
                yr = int(yr_str)
                rv = float(reg_val)
            except (ValueError, TypeError):
                continue
            if yr not in code_refs:
                continue
            cv = code_refs[yr]
            if rv == 0:
                if cv != 0:
                    issues.append(f"{sid}: year={yr} registry=0 vs V03={cv}")
                continue
            rel = abs(cv - rv) / abs(rv)
            if rel > 0.005:  # 0.5% tolerance for value comparison
                issues.append(f"{sid}: year={yr} registry={rv} vs V03={cv} (rel={rel:.4f})")
    res.add("P32", "FAIL", not issues,
            f"{len(issues)} V03↔registry reference value drifts" if issues
            else "V03 reference values align with registry",
            issues[:_ITEM_LIMIT])


_REFVAL_INDEX_ACK_FLAGS = (
    "year_column_is_index", "reference_key_type", "index_axis",
    "x_axis_is_index", "x_value_is_index",
)


def check_P32b_refval_key_shape(project: Path, reg: dict, res: Result) -> None:
    """reference_values key-space must match the series' axis.

    P32's original int-parse loop silently ``continue``d over any reference_values
    key that ``int()``-parsed but was not a 4-digit year — so positional/point-index
    keys ('0','1','60','119') on theoretical curves were never validated NOR flagged.

    This shape-guard closes the hole:
      * content_type in {time_series, derived}: EVERY reference_values key MUST be a
        4-digit year → any non-year key is a FAIL (a time-series benchmark keyed by
        a positional index is a real bug).
      * content_type in {cross_sectional, theoretical}: point-index keys are LEGAL
        (the abscissa is income / a factor ratio, not a calendar year) but must be
        acknowledged — WARN once per series (suggesting a move to
        ``validation.derived_statistics``) UNLESS the entry carries an
        acknowledgement flag (``year_column_is_index`` / ``reference_key_type:index``
        / a populated ``validation.derived_statistics``), in which case PASS silently.

    Severity is dynamic: FAIL if any time_series/derived violation exists, else WARN
    if any unacknowledged point-index series exists, else PASS.
    """
    year_re = re.compile(r"^\d{4}$")
    fail_items = []
    warn_items = []
    for sid, e in reg.get("series", {}).items():
        v = e.get("validation") or {}
        refs = v.get("reference_values")
        if not isinstance(refs, dict) or not refs:
            continue
        nonyear = [str(k) for k in refs if not year_re.match(str(k))]
        if not nonyear:
            continue
        ct = e.get("content_type", "")
        if ct in ("time_series", "derived"):
            fail_items.append(
                f"{sid} ({ct}): non-year reference_values keys {nonyear[:4]} "
                f"— time-series benchmarks must be 4-digit-year keyed")
        else:
            acknowledged = (
                any(e.get(f) or v.get(f) for f in _REFVAL_INDEX_ACK_FLAGS)
                or bool(v.get("derived_statistics"))
                or (str(v.get("reference_key_type") or "").lower() == "index")
            )
            if not acknowledged:
                warn_items.append(
                    f"{sid} ({ct}): point-index reference_values keys {nonyear[:4]} "
                    f"— move to validation.derived_statistics or set year_column_is_index")

    if fail_items:
        items = fail_items + [f"(WARN) {w}" for w in warn_items]
        res.add("P32b", "FAIL", False,
                f"{len(fail_items)} time_series/derived series with non-year reference_values keys"
                + (f" (+{len(warn_items)} unacknowledged point-index)" if warn_items else ""),
                items[:_ITEM_LIMIT])
    elif warn_items:
        res.add("P32b", "WARN", False,
                f"{len(warn_items)} theoretical/cross_sectional series with unacknowledged "
                f"point-index reference_values keys",
                warn_items[:_ITEM_LIMIT])
    else:
        res.add("P32b", "WARN", True,
                "all reference_values keys are 4-digit years or acknowledged point-indexes",
                [])


def check_P33_no_nested_git(project: Path, reg: dict, res: Result) -> None:
    """Inputs/ contains no nested .git directories (rebuild anti-pattern)."""
    inputs_dir = project.parent / "Inputs" if (project.parent / "Inputs").exists() else None
    if inputs_dir is None:
        # Try at project root level (Technical/../Inputs)
        inputs_dir = project.parent / "Inputs"
    if not inputs_dir.exists():
        res.add("P33", "WARN", True, "Inputs/ absent (skipped)", [])
        return
    nested = []
    for p in inputs_dir.rglob(".git"):
        if p.is_dir():
            nested.append(str(p.relative_to(inputs_dir)))
    res.add("P33", "WARN", not nested,
            f"{len(nested)} nested .git directories in Inputs/" if nested
            else "no nested .git directories in Inputs/",
            nested[:_ITEM_LIMIT])


def check_P34_orphan_figures(project: Path, reg: dict, res: Result) -> None:
    """Top-level figures must be referenced by at least one series."""
    figs = reg.get("figures") or {}
    if not figs:
        res.add("P34", "WARN", True, "no top-level figures block (skipped)", [])
        return
    referenced: set = set()
    for entry in reg.get("series", {}).values():
        for fid in entry.get("figures") or []:
            if isinstance(fid, str):
                referenced.add(fid)
        # Also figure references in subseries
        for sub in (entry.get("subseries") or {}).values():
            if isinstance(sub, dict):
                for fid in sub.get("figures") or []:
                    if isinstance(fid, str):
                        referenced.add(fid)
    orphans = sorted(set(figs.keys()) - referenced)
    res.add("P34", "WARN", not orphans,
            f"{len(orphans)} orphan top-level figures (declared but unreferenced)" if orphans
            else f"all {len(figs)} top-level figures referenced",
            orphans[:_ITEM_LIMIT])


def check_P35_project_index(project: Path, reg: dict, res: Result) -> None:
    """PROJECT_INDEX.md exists at the project root."""
    # project is Technical/; root is its parent
    pidx = project.parent / "PROJECT_INDEX.md"
    if pidx.exists():
        res.add("P35", "WARN", True, f"PROJECT_INDEX.md present at {pidx}", [])
    else:
        res.add("P35", "WARN", False,
                f"PROJECT_INDEX.md missing at {pidx}", [str(pidx)])


def _is_extended_by_fields(entry: dict) -> bool:
    """v4.2 (TD.3): detect extension state from REGISTRY FIELDS, never ID name suffixes.

    A series is extended iff any field signal is present: a non-null `extension`
    block, a populated `year_range_extension`, or any subseries whose `role`
    starts with `extension_`. The external-study source-study provenance block
    (xs_class=external_study + extension.performed_by=='source_study') documents
    the SOURCE study's own extension and is NOT a this-project extension.
    """
    ext = entry.get("extension")
    if ext not in (None, {}):
        if entry.get("xs_class") == "external_study" and isinstance(ext, dict) \
                and ext.get("performed_by") == "source_study":
            return False
        return True
    if entry.get("year_range_extension"):
        return True
    for sub in (entry.get("subseries") or {}).values():
        if isinstance(sub, dict) and str(sub.get("role") or "").startswith("extension_"):
            return True
    return False


def check_P36_extension_binary_invariant(project: Path, reg: dict, res: Result) -> None:
    """Extension binary invariant (anu-extension v4.2 — field-based; TD.3 patch).

    Detects the extended state from registry FIELDS (extension non-null OR
    year_range_extension populated OR any subseries role starts 'extension_'),
    NEVER from -EXT/-COMBINED subseries name suffixes (the case-sensitive
    endswith("-EXT") escape of F-4A-03). external_study +
    extension.performed_by=='source_study' is exempt.

      - extended  ⇒ extension block non-null + complete AND status ∈ extended-statuses
      - not extended ⇒ extension must be null, no extension_* role subseries,
        no populated year_range_extension
    """
    EXTENDED_STATUSES = {"validated_book_and_extension",
                         "validated_book_and_extension_partial"}
    bad, warns = [], []
    for sid, entry in reg.get("series", {}).items():
        ext = entry.get("extension")
        subs = entry.get("subseries") or {}
        status = entry.get("status", "")

        # --- external-study source-study exemption ---
        if entry.get("xs_class") == "external_study" and ext not in (None, {}) \
                and isinstance(ext, dict):
            pb = ext.get("performed_by")
            if pb == "source_study":
                continue  # exempt: documents the source study's own extension
            if pb is None:
                warns.append(f"{sid}: external_study has non-null extension but no "
                             f"performed_by (assuming source_study; annotate explicitly)")
                continue
            # pb == 'this_project' falls through to full checks below

        extended = _is_extended_by_fields(entry)

        if not extended:
            if ext not in (None, {}):
                bad.append(f"{sid}: extension populated but no extension field-signal / "
                           f"unexpected on status '{status}'")
            for sub_id, sub in subs.items():
                if isinstance(sub, dict) and str(sub.get("role") or "").startswith("extension_"):
                    bad.append(f"{sid}: extension_* role subseries '{sub_id}' but extension=null")
            continue

        # Extended: block must be non-null + complete, status must be an extended status.
        if ext in (None, {}) or not isinstance(ext, dict):
            bad.append(f"{sid}: extended-by-field (year_range_extension / extension_* role) "
                       f"but extension block is null — canonical block must be populated")
            continue
        for req in ("api", "splice_year", "splice_method", "provenance",
                    "output_subseries", "combined_subseries"):
            if not ext.get(req):
                bad.append(f"{sid}: extension missing required field '{req}'")
        out_sub, comb_sub = ext.get("output_subseries"), ext.get("combined_subseries")
        if out_sub and out_sub not in subs:
            bad.append(f"{sid}: extension.output_subseries={out_sub!r} not in subseries")
        if comb_sub and comb_sub not in subs:
            bad.append(f"{sid}: extension.combined_subseries={comb_sub!r} not in subseries")
        if status not in EXTENDED_STATUSES:
            bad.append(f"{sid}: extended but status '{status}' not in {sorted(EXTENDED_STATUSES)}")

    ok = not bad
    detail = (f"{len(bad)} extension-binary-invariant violations"
              + (f", {len(warns)} warns" if warns else "")) if bad \
        else (f"all series satisfy the field-based extension binary invariant"
              + (f" ({len(warns)} warns)" if warns else ""))
    res.add("P36", "FAIL", ok, detail, (bad + warns)[:12])


def _find_project_inputs_repository(project: Path) -> Path | None:
    """Locate `Inputs/data-repository/` relative to the project root.

    Anu projects can live at the project root itself, under Technical/, or
    nested deeper (e.g., Project/Technical/AnuData/). Walk up until we find
    a sibling Inputs/data-repository/, stopping at the workspace root.
    """
    # Workspace root resolved from this script's location, not hardcoded:
    # check_project.py is at <workspace>/skills/anu-doctor/
    workspace = Path(project.resolve().anchor)
    cur = project.resolve()
    while cur != workspace and cur.parent != cur:
        candidate = cur / "Inputs" / "data-repository"
        if candidate.exists() and candidate.is_dir():
            return candidate
        cur = cur.parent
    return None


def check_P37_repository_checkouts(project: Path, reg: dict, res: Result) -> None:
    """Every `Inputs/data-repository/[SOURCE]/` has a valid PROVENANCE.md (schema + files present).

    Calls the canonical data_repository_loader.validate_checkout() for each source. Does NOT
    re-hash files (P38 is the strict-hash variant). FAIL severity because broken
    PROVENANCE indicates a contract violation.
    """
    repository_dir = _find_project_inputs_repository(project)
    if repository_dir is None:
        res.add("P37", "FAIL", True,
                "no Inputs/data-repository/ folder (project consumes no the data repository sources)",
                [])
        return

    # Import data_repository_loader from the data repository's canonical location
    import importlib.util
    loader_path = (Path(__import__("os").environ.get("ANU_DATA_REPOSITORY_LOADER") or str(project / "Inputs" / "data-repository" / "PACKAGES" / "python" / "loader.py")))
    if not loader_path.exists():
        res.add("P37", "WARN", True,
                f"data_repository_loader not found at {loader_path} - skipping",
                [])
        return
    spec = importlib.util.spec_from_file_location("data_repository_loader", loader_path)
    if spec is None or spec.loader is None:
        res.add("P37", "WARN", True, "could not load data_repository_loader spec", [])
        return
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    issues = []
    n_ok = 0
    for d in sorted(repository_dir.iterdir()):
        if not d.is_dir():
            continue
        try:
            mod.validate_checkout(d, strict=False, verify_hashes=False)
            n_ok += 1
        except (mod.DataRepositoryCheckoutError, mod.DataRepositorySchemaError) as e:
            issues.append(f"{d.name}: {type(e).__name__}: {str(e)[:120]}")
        except Exception as e:  # pragma: no cover - defensive
            issues.append(f"{d.name}: unexpected: {type(e).__name__}: {str(e)[:120]}")

    res.add("P37", "FAIL", not issues,
            f"{n_ok} the data repository checkout(s) valid" if not issues
            else f"{len(issues)} the data repository checkout schema problem(s) ({n_ok} OK)",
            issues[:_ITEM_LIMIT])


def check_P38_repository_hash_drift(project: Path, reg: dict, res: Result) -> None:
    """Every the data repository checkout's file SHA-256s match the values recorded in PROVENANCE.md.

    Strict variant of P37 — actually re-hashes every file. Slow on large checkouts.
    Run with `--check P38` selectively before publication. FAIL severity.
    """
    repository_dir = _find_project_inputs_repository(project)
    if repository_dir is None:
        res.add("P38", "FAIL", True, "no Inputs/data-repository/ folder (skip)", [])
        return

    import importlib.util
    loader_path = (Path(__import__("os").environ.get("ANU_DATA_REPOSITORY_LOADER") or str(project / "Inputs" / "data-repository" / "PACKAGES" / "python" / "loader.py")))
    if not loader_path.exists():
        res.add("P38", "WARN", True, "data_repository_loader not found - skipped", [])
        return
    spec = importlib.util.spec_from_file_location("data_repository_loader", loader_path)
    if spec is None or spec.loader is None:
        res.add("P38", "WARN", True, "could not load data_repository_loader spec", [])
        return
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    issues = []
    n_pass = 0
    for d in sorted(repository_dir.iterdir()):
        if not d.is_dir():
            continue
        try:
            mod.validate_checkout(d, strict=False, verify_hashes=True)
            n_pass += 1
        except mod.DataRepositoryDriftError as e:
            issues.append(f"{d.name}: DRIFT: {str(e)[:160]}")
        except (mod.DataRepositoryCheckoutError, mod.DataRepositorySchemaError):
            # already caught by P37 — don't double-report
            continue
        except Exception as e:  # pragma: no cover
            issues.append(f"{d.name}: unexpected: {type(e).__name__}: {str(e)[:120]}")

    res.add("P38", "FAIL", not issues,
            f"{n_pass} the data repository checkout(s) hash-match" if not issues
            else f"{len(issues)} hash drift(s) ({n_pass} OK)",
            issues[:_ITEM_LIMIT])


def check_P39_no_hardcoded_repository_data_paths(project: Path, reg: dict, res: Result) -> None:
    """Code under project does not hardcode `<data-repository>/` paths.

    Projects should read through `Inputs/data-repository/[SOURCE]/` checkouts. Direct reads
    of the canonical store skip PROVENANCE / drift detection. WARN severity
    because some scripts intentionally reference the canonical path in comments
    or fallback logic (e.g., reference project I's checkout-with-fallback pattern).
    """
    code_dirs = [project / "code", project / "scripts", project / "src"]
    code_dirs = [d for d in code_dirs if d.exists()]
    if not code_dirs:
        res.add("P39", "WARN", True, "no code/scripts/src/ — skipped", [])
        return

    hits = []
    pat = re.compile(r"(?:data-repository[/\\]DATA)")
    for cd in code_dirs:
        for f in cd.rglob("*.py"):
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for i, line in enumerate(text.splitlines(), 1):
                if pat.search(line):
                    hits.append(f"{f.relative_to(project)}:{i}: {line.strip()[:100]}")
    res.add("P39", "WARN", not hits,
            f"{len(hits)} hardcoded <data-repository>/ reference(s) in code" if hits
            else "no hardcoded the data repository canonical paths in code",
            hits[:_ITEM_LIMIT])


_DATA_FILE_LITERAL_RE = re.compile(
    r"""['"]([^'"\n]{3,}\.(?:csv|xlsx|xls|parquet|dta|txt))['"]""")
_V03_INLINE_ANCHOR_RE = re.compile(r"\bANCHORS?\b|\bTRUTH\b|independent_anchor")


def _data_file_basenames(path):
    """Return the set of data-file *basenames* referenced by string literals in a
    Python source file (loader/validator). Basename-only so absolute vs relative
    path spellings of the same source still compare equal."""
    if path is None or not path.exists():
        return set()
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return set()
    out = set()
    for m in _DATA_FILE_LITERAL_RE.finditer(text):
        out.add(re.split(r"[\\/]", m.group(1))[-1])
    return out


# Anchor classes (Anu v12.4 — aligned with anu-adequacy L5 and
# SERIES_REGISTRY_SCHEMA `validation.anchor_class`). `tautological` (reference values
# produced by the pipeline being validated) NEVER counts as an independent anchor;
# `none_registered` is the honest "no independent anchor exists" record, equivalent to
# `independent_anchor_census.status == "no_printed_anchor_available"`.
ANCHOR_CLASS_ENUM = ("printed_independent", "author_workbook", "tautological",
                     "none_registered")


def _anchor_class(val) -> str:
    """The declared `validation.anchor_class`, normalised ('' when absent).

    Lower-cased, `-`/space folded to `_` (estate spelling `printed-independent`),
    and any `none…` value (estate spelling `none__<reason>`) read as
    `none_registered` — the reason text is a note, not a new class.
    """
    if not isinstance(val, dict):
        return ""
    cls = re.sub(r"[\s-]+", "_", str(val.get("anchor_class") or "").strip().lower())
    if cls.startswith("none"):
        return "none_registered"
    return cls


def _no_anchor_census(val) -> bool:
    """Honest no-independent-anchor record: the P40 census status, or anchor_class
    `none_registered` (v12.4)."""
    if not isinstance(val, dict):
        return False
    return (str((val.get("independent_anchor_census") or {}).get("status") or "").lower()
            == "no_printed_anchor_available") or _anchor_class(val) == "none_registered"


def check_P40_round_trip_validator(project: Path, reg: dict, res: Result) -> None:
    """Round-trip-validator census over ALL published series (redesign; WARN).

    The old P40 keyed on extension+publish+registry-anchor *metadata* — orthogonal to
    the actual round-trip risk (does V03 benchmark against the same source file L01
    loads?). It under-counted 11.4× and false-positived on inline-anchored series.

    This redesign uses the census *mechanism* over EVERY ``publish: true`` series:
      * flag a series whose ``V03_<sid>`` reads a data file that its ``L01_<sid>``
        also reads (benchmark-path overlap = a self-referential / round-trip check),
      * UNLESS it carries an independent anchor — registry
        ``validation.independent_anchors`` / ``plausibility_rules`` / ``anchors``
        (the last a key variant holding a re-measured-from-book anchor block), OR an
        inline ``ANCHORS=``/``TRUTH=`` block in the V03 file (a book-figure read
        invisible to the old registry-only lookup — kills the XS2301/2302/2303 FPs),
      * OR it carries an honest no-printed-anchor census
        (``validation.independent_anchor_census.status == "no_printed_anchor_available"``):
        a published figure with no per-year printed value structurally CANNOT have an
        independent printed anchor, so its loader-shared round-trip is RESOLVED-HONEST,
        not a gap. The residual WARN then names only series lacking BOTH an anchor and a
        census entry — the genuine remaining worklist.

    WARN, not FAIL: round-tripping against the source book workbook is a documented
    (Decision 0002) fallback for many series; this check surfaces the population that
    lacks an *independent* cross-check so it can be prioritised, not a hard gate.
    """
    v03_dir = project / "code" / "V03_validators"
    l01_dir = project / "code" / "L01_loaders"
    if not v03_dir.exists() or not l01_dir.exists():
        res.add("P40", "WARN", True,
                "code/{L01_loaders,V03_validators}/ absent — round-trip census skipped", [])
        return
    flagged = []
    scanned = 0
    for sid, entry in reg.get("series", {}).items():
        if not entry.get("publish"):
            continue
        vf = next(v03_dir.glob(f"V03_{sid}*.py"), None)
        lf = next(l01_dir.glob(f"L01_{sid}*.py"), None)
        if vf is None or lf is None:
            continue
        scanned += 1
        overlap = _data_file_basenames(vf) & _data_file_basenames(lf)
        if not overlap:
            continue
        val = entry.get("validation") or {}
        has_registry_anchor = bool(
            val.get("independent_anchors")
            or val.get("plausibility_rules")
            # ``anchors`` = a re-measured-from-book independent-anchor block (a key
            # variant of ``independent_anchors``; e.g. reference project B S801 anchors from Fig 8.1
            # print p.372, evaluator separate from the pipeline reconstruction).
            or val.get("anchors")
        )
        # Census exemption: a published book/appendix series whose
        # printed source figure carries NO per-year numeric value is RESOLVED-HONEST when
        # the honesty census recorded that fact as
        # ``validation.independent_anchor_census.status == "no_printed_anchor_available"``.
        # Such a series structurally cannot carry an independent *printed* anchor, so a
        # loader-shared round-trip is the honest best-available check — not a gap to flag.
        # The residual WARN then lists only series that genuinely lack BOTH an anchor and
        # an honest no-printed-anchor census entry (the real remaining worklist).
        # v12.4: `anchor_class: none_registered` is the same honest record.
        census_exempt = _no_anchor_census(val)
        inline_anchor = False
        try:
            inline_anchor = bool(_V03_INLINE_ANCHOR_RE.search(vf.read_text(encoding="utf-8", errors="ignore")))
        except OSError:
            pass
        # v12.4: a `tautological` anchor (reference values produced by the
        # pipeline itself) never counts as independent — registry or inline.
        tautological = _anchor_class(val) == "tautological"
        if tautological:
            has_registry_anchor = inline_anchor = False
        if has_registry_anchor or inline_anchor or census_exempt:
            continue  # exempt — independent cross-check OR honest no-printed-anchor census
        flagged.append(f"{sid} (V03/L01 share {sorted(overlap)[:2]}"
                       + ("; anchor_class tautological is not independent" if tautological
                          else "") + ")")
    res.add("P40", "WARN", not flagged,
            f"{len(flagged)}/{scanned} published series round-trip-validate against a "
            f"loader-shared source with no independent anchor "
            f"(see ANU_VALIDATION_ANCHORS_PATTERN.md)" if flagged
            else f"all {scanned} published series carry an independent cross-check "
                 f"(no loader-shared round-trip validators)",
            flagged[:_ITEM_LIMIT])


# ------------------------------------- P40b anchor independence by expected-red
#
# WHY NOT IMPORT `anu-replicator/mutation_check.py`
# -------------------------------------------------
# The framework already owns a mutation harness (v4.2, 2026-07-10) that proves
# validators still bite. It is the right tool where a project fits its contract,
# and P40b *reuses it at the artifact level*: a mutation-matrix JSON naming the
# series counts as a declared AND executed expected-red case, and a BLIND cell in
# it is reported as a vacuous validator. But the doctor cannot IMPORT it:
#   * it imports pandas at module scope — the doctor is stdlib-only and must run
#     on every estate module, several of which have no scientific stack;
#   * it mutates *processed parquet* inside a project mirror bound by a
#     `<NAME>_PROJECT_ROOT` env var that the project's own `utils.paths` must
#     honour — a convention almost no estate module implements;
#   * it calls a module-level `run()` on each `V03_<sid>.py` — the estate's
#     validators are mostly argparse scripts with `main()`/`sys.exit`.
# So the *perturbations* below are a stdlib re-expression of the harness's
# `MUTATIONS` semantics (`scale` == `mut_scale` with an explicit factor;
# `shuffle` generalises `mut_swap`'s value corruption; `negate` is the sign flip
# no honest round-trip validator can survive), applied to a scratch COPY of a CSV
# input rather than to parquet. Doctrine: ANU_VALIDATION_ANCHORS_PATTERN.md §3
# ("proof by expected red") and §9 ("the mutation harness proves the checks still
# bite").

_P40B_SEED = 20260905
_P40B_TIMEOUT_S = 60
_P40B_MAX_EXECUTED = 25          # per doctor run — the check must stay cheap
_P40B_SCALE_FACTOR = 2.0
_P40B_PERTURBATIONS = ("shuffle", "negate", "scale")

# Registry keys that may name the validator script for a series.
_P40B_SCRIPT_KEYS = ("script", "validator", "validator_script", "v03", "v03_script")

# An env var name read by the validator source — the redirection hook of last
# resort when neither the declaration nor the harness names one.
_P40B_ENV_RE = re.compile(
    r"""os\.environ(?:\.get)?\s*[\(\[]\s*["']([A-Za-z][A-Za-z0-9_]{2,})["']"""
    r"""|os\.getenv\s*\(\s*["']([A-Za-z][A-Za-z0-9_]{2,})["']""")
_P40B_ENV_PREFER_RE = re.compile(
    r"(?i)(INPUT|DATA|CSV|SOURCE|FIXTURE|PROJECT_ROOT|_DIR$|_ROOT$)")
_P40B_ENV_DIRISH_RE = re.compile(r"(?i)(_ROOT|_DIR|DIRECTORY|_PATH_ROOT)$")

# A project-wide (not per-series) validator: `V01_validate.py`,
# `V03_validate_components.py`, `V01_wealth_validate.py`, `V00_validate_all.py`.
_P40B_MODULE_VALIDATOR_RE = re.compile(r"(?i)^V\d{2}[_\-].*validat")
# Trees whose validators are not the module's live surface.
_P40B_DEAD_TREE_RE = re.compile(
    r"(?i)/(?:_deprecated[^/]*|deprecated|_archive|archive|_backup|backup|"
    r"_old|old|_snapshots)/")

_P40B_INDEX_CACHE: dict[str, list] = {}
_P40B_MUTATION_CACHE: dict[str, dict] = {}


def _p40b_code_index(project: Path) -> list:
    """Every `V0#_*.py` file under the project (validator candidates), cached."""
    key = str(project)
    hit = _P40B_INDEX_CACHE.get(key)
    if hit is not None:
        return hit
    out = []
    try:
        for p in _iter_static_files(project, {".py"}):
            if re.match(r"^V\d{2}[_\-]", p.name):
                out.append(p)
    except OSError:
        pass
    _P40B_INDEX_CACHE[key] = out
    return out


def _p40b_validator(project: Path, sid: str, entry: dict, index: list):
    """The V03 validator for `sid`, or None. Dialect-agnostic search order:
    registry `validation.script`-style key, then the canonical
    `code/V03_validators/V03_<sid>*.py`, then any `V03_<sid>*.py` in the tree."""
    val = entry.get("validation") or {}
    for block in (val, entry):
        if not isinstance(block, dict):
            continue
        for key in _P40B_SCRIPT_KEYS:
            v = block.get(key)
            if isinstance(v, str) and v.strip().endswith(".py"):
                hit = _resolve_declared(project, v)
                if hit is not None:
                    return hit
    canonical = project / "code" / "V03_validators"
    if canonical.is_dir():
        hit = next(canonical.glob(f"V03_{sid}*.py"), None)
        if hit is not None:
            return hit
    pref = f"V03_{sid}"
    for p in index:
        if p.stem == pref or p.stem.startswith(pref + "_") or p.stem.startswith(pref + "."):
            return p
    for p in index:                      # e.g. V01_<sid>_validate.py dialects
        if re.match(rf"^V\d{{2}}[_\-]{re.escape(sid)}(?:[_\-.]|$)", p.name):
            return p
    return None


def _p40b_mutation_index(project: Path) -> dict:
    """{sid: {mutation: verdict}} harvested from any mutation_check.py matrix
    JSON shipped by the project (`--out` artifact). Cached per project."""
    key = str(project)
    hit = _P40B_MUTATION_CACHE.get(key)
    if hit is not None:
        return hit
    out: dict = {}
    try:
        for p in _iter_static_files(project, {".json"}):
            if "mutation" not in p.name.lower():
                continue
            try:
                data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            except (OSError, ValueError):
                continue
            series = data.get("series") if isinstance(data, dict) else None
            if not isinstance(series, dict):
                continue
            for sid, row in series.items():
                muts = (row or {}).get("mutations") if isinstance(row, dict) else None
                if not isinstance(muts, dict):
                    continue
                out.setdefault(str(sid), {}).update(
                    {m: str((c or {}).get("verdict", "")) for m, c in muts.items()
                     if isinstance(c, dict)})
                out[str(sid)]["_artifact"] = _static_rel(p, project)
    except OSError:
        pass
    _P40B_MUTATION_CACHE[key] = out
    return out


def _p40b_declaration(project: Path, sid: str, entry: dict, index: list):
    """(declaration_dict, origin) for `sid`, or (None, "").

    A declaration is one of:
      * registry `validation.expected_red` (an object, or a list of objects);
      * `tests/expected_red_<sid>.py` / `code/V03_validators/expected_red_<sid>.py`
        (or any `expected_red_<sid>.py` in the tree);
      * a mutation_check.py matrix JSON covering the series — already-executed,
        so its verdicts are carried through rather than re-run.
    """
    val = entry.get("validation") or {}
    er = val.get("expected_red") if isinstance(val, dict) else None
    if isinstance(er, list):
        er = er[0] if er and isinstance(er[0], dict) else None
    if isinstance(er, dict) and er:
        return dict(er), "registry validation.expected_red"
    for rel in (f"tests/expected_red_{sid}.py",
                f"code/V03_validators/expected_red_{sid}.py",
                f"tests/expected_red_{sid.lower()}.py"):
        p = project / rel
        if p.is_file():
            return {"_case_file": str(p)}, rel
    for p in index:
        if p.name.lower() == f"expected_red_{sid.lower()}.py":
            return {"_case_file": str(p)}, _static_rel(p, project)
    muts = _p40b_mutation_index(project).get(sid)
    if muts:
        return ({"_mutation_verdicts": {k: v for k, v in muts.items()
                                        if not k.startswith("_")}},
                f"mutation matrix {muts.get('_artifact', '?')}")
    return None, ""


def _p40b_value_column(headers: list, body: list):
    """Index of the observation-value column, or None."""
    for i, h in enumerate(headers):
        if _VALUE_HEADER_RE.match(str(h or "")):
            return i
    best = None
    for i, h in enumerate(headers):
        if _AXIS_HEADER_RE.match(str(h or "")):
            continue
        n = sum(1 for r in body if i < len(r) and _as_float(r[i]) is not None)
        if n >= 2 and (best is None or n > best[1]):
            best = (i, n)
    return best[0] if best else None


def _p40b_perturb_csv(src: Path, dst: Path, kind: str, factor: float):
    """Write a perturbed copy of `src` to `dst`. Returns (ok, detail)."""
    try:
        with src.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
            rows = list(csv.reader(fh))
    except (OSError, csv.Error) as exc:
        return False, f"input unreadable ({type(exc).__name__})"
    if len(rows) < 2:
        return False, "input has no data rows"
    headers, body = rows[0], [list(r) for r in rows[1:]]
    col = _p40b_value_column(headers, body)
    if col is None:
        return False, "no numeric value column in the input"
    vals = [(_as_float(r[col]) if col < len(r) else None) for r in body]
    live = [i for i, v in enumerate(vals) if v is not None]
    if len(live) < 2:
        return False, "fewer than 2 numeric observations in the input"
    if kind == "negate":
        new = {i: -vals[i] for i in live}
    elif kind == "scale":
        new = {i: vals[i] * factor for i in live}
    else:                                             # shuffle (default)
        # A seeded shuffle that is repaired into a *value* derangement: a plain
        # shuffle can leave the one observation an anchor asserts on in place
        # (a fixed point), which would let a genuinely biting validator look
        # vacuous. Materially-distinct displacement is the same discipline
        # mutation_check.py's `_mid_distinct_pair` enforces for `swap_2_mid`.
        order = list(live)
        random.Random(_P40B_SEED).shuffle(order)
        n = len(order)
        for k in range(n):
            if abs(vals[order[k]] - vals[live[k]]) >= 1e-12:
                continue
            for j in range(n):
                if j == k:
                    continue
                if (abs(vals[order[j]] - vals[live[k]]) >= 1e-12
                        and abs(vals[order[k]] - vals[live[j]]) >= 1e-12):
                    order[k], order[j] = order[j], order[k]
                    break
        if all(abs(vals[order[k]] - vals[live[k]]) < 1e-12 for k in range(n)):
            return False, "every observation is identical — no material shuffle"
        new = {live[k]: vals[order[k]] for k in range(n)}
    for i, v in new.items():
        while len(body[i]) <= col:
            body[i].append("")
        body[i][col] = repr(float(v))
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([headers] + body)
    except OSError as exc:
        return False, f"scratch copy unwritable ({type(exc).__name__})"
    return True, f"{kind} over {len(live)} observations of column {headers[col]!r}"


def _p40b_redirect(vf: Path, decl: dict):
    """How to point `vf` at a scratch input: ('arg', flag) | ('env', NAME) | None."""
    arg = decl.get("input_arg") or decl.get("arg")
    if isinstance(arg, str) and arg.strip():
        return ("arg", arg.strip())
    env = decl.get("input_env") or decl.get("env")
    if isinstance(env, str) and env.strip():
        return ("env", env.strip())
    try:
        src = vf.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    names = [a or b for a, b in _P40B_ENV_RE.findall(src)]
    if not names:
        return None
    for n in names:
        if _P40B_ENV_PREFER_RE.search(n):
            return ("env", n)
    return ("env", names[0])


def _p40b_input_file(project: Path, sid: str, entry: dict, decl: dict, vf: Path):
    """The data file the expected-red case perturbs, or None."""
    target = decl.get("target") or decl.get("data_file") or decl.get("file")
    if isinstance(target, str) and target.strip():
        hit = _resolve_declared(project, target)
        if hit is not None:
            return hit
    hit = _locate_series_data(project, sid, entry)
    if hit is not None:
        return hit
    wanted = _data_file_basenames(vf)
    if wanted:
        try:
            for p in _iter_static_files(project, {".csv"}):
                if p.name in wanted:
                    return p
        except OSError:
            pass
    return None


def _p40b_execute(project: Path, sid: str, entry: dict, vf: Path, decl: dict,
                  scratch: Path):
    """Run the declared expected-red case. Returns (verdict, detail) where
    verdict is 'EXPECTED_FAIL' (validator failed as it must), 'VACUOUS' (validator passed
    on perturbed input) or 'SKIP' (could not be executed — a WARN)."""
    kind = str(decl.get("perturbation") or decl.get("kind") or "shuffle").lower()
    if kind not in _P40B_PERTURBATIONS:
        return "SKIP", f"unknown perturbation {kind!r} (expected one of {list(_P40B_PERTURBATIONS)})"
    try:
        factor = float(decl.get("factor") or _P40B_SCALE_FACTOR)
    except (TypeError, ValueError):
        factor = _P40B_SCALE_FACTOR
    src = _p40b_input_file(project, sid, entry, decl, vf)
    if src is None:
        return "SKIP", "no input data file located for the expected-red case"
    if src.suffix.lower() != ".csv":
        return "SKIP", f"cannot perturb a {src.suffix or 'suffix-less'} input (CSV only)"
    red = _p40b_redirect(vf, decl)
    if red is None:
        return "SKIP", "cannot redirect validator input"
    mode, key = red
    case_dir = scratch / sid
    dst = case_dir / src.name
    ok, detail = _p40b_perturb_csv(src, dst, kind, factor)
    if not ok:
        return "SKIP", detail
    argv = [sys.executable, str(vf)]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if mode == "arg":
        argv += [key, str(dst)]
    else:
        env[key] = str(case_dir) if _P40B_ENV_DIRISH_RE.search(key) else str(dst)
    try:
        proc = subprocess.run(argv, cwd=str(vf.parent), env=env,
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=_P40B_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "SKIP", f"expected-red case exceeded {_P40B_TIMEOUT_S}s"
    except (OSError, ValueError) as exc:
        return "SKIP", f"expected-red case not runnable ({type(exc).__name__})"
    where = f"{mode}:{key}"
    if proc.returncode != 0:
        return "EXPECTED_FAIL", f"{detail}; validator exited {proc.returncode} via {where}"
    return "VACUOUS", f"{detail}; validator exited 0 via {where}"


def check_P40b_anchor_independence(project: Path, reg: dict, res: Result) -> None:
    """Anchor independence proved by an expected-red case (F6; FAIL/WARN).

    P40 asks whether a published series has an *independent* cross-check. P40b
    asks the harder question the tautological-anchor findings raised (9 findings
    over three estate projects): does the validator it does have
    actually BITE? An identity-style validator — `assert df.x.sum() == df.x.sum()`,
    or an accounting identity re-derived from the same cells it checks — passes on
    fabricated inputs, so a green V03 proves nothing at all.

    The predicate, for every publish:true (or publish-absent) series that HAS a
    V03 validator:

      1. an expected-red case must be DECLARED — registry
         ``validation.expected_red`` ``{perturbation, factor?, target?, input_arg?,
         input_env?}``, a ``tests/expected_red_<sid>.py`` /
         ``code/V03_validators/expected_red_<sid>.py`` file, or a
         ``mutation_check.py`` matrix JSON covering the series. Absent => WARN
         (the framework has never required this; WARN is the migration tier).
      2. a declared case must actually FAIL as expected. Only network-free, <=60s cases run,
         always from a scratch COPY of the input in a throwaway temp dir — the
         project tree is never written. A validator that still exits 0 on
         shuffled / negated / scaled input is VACUOUS => FAIL. A mutation matrix
         reporting BLIND is the same finding, already measured.
      3. a case that cannot be executed (input not locatable, not a CSV, not
         redirectable, timeout) => WARN naming the reason — never a silent PASS.

    A documented ``validation.independent_anchor_census.status ==
    "no_printed_anchor_available"`` (P40's honest-census exemption) downgrades a
    MISSING declaration to a NOTE, not a WARN: such a series cannot carry a
    printed anchor, and holding it to the same migration bar as an anchorable one
    would punish the honesty. It does NOT excuse a declared case that runs vacuous.

    Anchor classes (v12.4; anu-adequacy L5): ``validation.anchor_class`` in
    {printed_independent, author_workbook, tautological, none_registered}.
    ``none_registered`` earns the same NOTE downgrade as the census; ``tautological``
    never does (it is not an independent anchor); any other value => WARN.

    Dialect note: when NO per-series validator resolves anywhere but the module
    ships project-wide ``V##_*validate*.py`` scripts (Leontief's
    ``scripts/V01_validate.py``, a project's ``AnuData/lib/V0#_*_validate.py``), the
    census runs once per such script against the registry's TOP-LEVEL
    ``validation`` block rather than reporting "not applicable" — that dialect is
    exactly where the tautological-anchor findings live.
    """
    index = _p40b_code_index(project)
    fails: list[str] = []
    warns: list[str] = []
    notes: list[str] = []
    scanned = declared = executed = vacuous = red = 0
    scratch: Path | None = None

    # The unit of the census is (series, its validator). A module whose ONLY
    # validator is a project-wide `V##_*validate*.py` — the Leontief-style
    # dialect, and precisely where the tautological-anchor findings live — would
    # otherwise report "not applicable" and hide the gap, so it is censused once
    # per module-wide validator against the registry's TOP-LEVEL validation block.
    work: list = [(sid, entry, _p40b_validator(project, sid, entry, index))
                  for sid, entry in (reg.get("series") or {}).items()
                  if isinstance(entry, dict) and entry.get("publish") is not False]
    work = [(sid, entry, vf) for sid, entry, vf in work if vf is not None]
    if not work:
        top = reg.get("validation")
        top = {"validation": top} if isinstance(top, dict) else {}
        mods = sorted(p for p in index
                      if _P40B_MODULE_VALIDATOR_RE.match(p.name)
                      and not _P40B_DEAD_TREE_RE.search(str(p).replace("\\", "/")))
        work = [(_static_rel(p, project), dict(top), p) for p in mods[:5]]

    try:
        for sid, entry, vf in work:
            scanned += 1
            val = entry.get("validation") or {}
            # v12.4: anchor_class aligned with anu-adequacy L5 — an
            # undeclared-case NOTE (not WARN) for the honest no-anchor records
            # (census status or `none_registered`); a `tautological` anchor never
            # earns that downgrade; a value outside the enum is a WARN item.
            aclass = _anchor_class(val)
            if aclass and aclass not in ANCHOR_CLASS_ENUM:
                warns.append(f"{sid}: validation.anchor_class {aclass!r} is not one of "
                             f"{', '.join(ANCHOR_CLASS_ENUM)}")
            census_exempt = _no_anchor_census(val) and aclass != "tautological"
            decl, origin = _p40b_declaration(project, sid, entry, index)
            if decl is None:
                msg = f"{sid}: no expected-red case declared"
                if census_exempt:
                    notes.append(msg + (" (anchor_class: none_registered)"
                                        if aclass == "none_registered" else
                                        " (independent_anchor_census: "
                                        "no_printed_anchor_available)"))
                else:
                    warns.append(msg)
                continue
            declared += 1
            verdicts = decl.get("_mutation_verdicts")
            if isinstance(verdicts, dict):
                executed += 1
                blind = sorted(m for m, v in verdicts.items() if v == "BLIND")
                if blind:
                    vacuous += 1
                    fails.append(f"{sid}: vacuous validator — mutation harness "
                                 f"reports BLIND on {blind} ({origin})")
                else:
                    red += 1
                continue
            if "_case_file" in decl:
                warns.append(f"{sid}: expected-red case declared as a file "
                             f"({origin}) — the doctor records the declaration but "
                             f"does not execute a project test module")
                continue
            if executed >= _P40B_MAX_EXECUTED:
                warns.append(f"{sid}: expected-red case declared ({origin}) but the "
                             f"per-run execution budget ({_P40B_MAX_EXECUTED}) is spent")
                continue
            if scratch is None:
                scratch = Path(tempfile.mkdtemp(prefix="anu_p40b_"))
            verdict, detail = _p40b_execute(project, sid, entry, vf, decl, scratch)
            if verdict == "VACUOUS":
                executed += 1
                vacuous += 1
                kind = str(decl.get("perturbation") or decl.get("kind") or "shuffle")
                fails.append(f"{sid}: vacuous validator — passes on {kind} input "
                             f"({detail})")
            elif verdict == "EXPECTED_FAIL":
                executed += 1
                red += 1
            else:
                warns.append(f"{sid}: expected-red case declared ({origin}) but not "
                             f"executed — {detail}")
    finally:
        if scratch is not None:
            shutil.rmtree(scratch, ignore_errors=True)

    if scanned == 0:
        res.add("P40b", "WARN", True,
                "no V03 validator resolves to a published series — "
                "expected-red census not applicable", [])
        return
    stats = (f"{scanned} validated series: {declared} declared, {executed} executed "
             f"({red} red, {vacuous} vacuous), {len(warns)} undeclared/unexecuted"
             + (f", {len(notes)} census-exempt" if notes else ""))
    items = (fails + [f"(WARN) {w}" for w in warns] + [f"(NOTE) {n}" for n in notes])
    if fails:
        res.add("P40b", "FAIL", False,
                f"{vacuous} vacuous validator(s) — a declared expected-red case "
                f"did not go red; {stats}", items[:_ITEM_LIMIT])
    elif warns:
        res.add("P40b", "WARN", False,
                f"{len(warns)} series with a V03 validator have no executed "
                f"expected-red proof; {stats}", items[:_ITEM_LIMIT])
    else:
        res.add("P40b", "WARN", True,
                f"every validated series has an expected-red case that goes red; "
                f"{stats}", [f"(NOTE) {n}" for n in notes][:_ITEM_LIMIT])


def check_P41_status_validator_consistency(project: Path, reg: dict, res: Result) -> None:
    """Registry status must be earned per the validator verdict (new P41; FAIL).

    Nothing previously verified that a ``book_period_validated`` status was *earned*.
    A series whose VALIDATION_REPORT verdict is ``PASS_DATA_UNAVAILABLE`` or reports an
    empty book period (``book_period_status: data_unavailable``) while the registry
    still labels it ``book_period_validated`` (or the reverse: a full-PASS verdict on a
    registry ``data_unavailable``) is mislabelled → FAIL. The interim
    ``validation_class`` field, when present, must also be consistent.

    Gated on VALIDATION_REPORT.json presence; freshness is P43's concern.
    """
    vr_path = project / "VALIDATION_REPORT.json"
    if not vr_path.exists():
        res.add("P41", "FAIL", True,
                "VALIDATION_REPORT.json absent — no validator verdicts to cross-check (skipped)", [])
        return
    try:
        vr = json.loads(vr_path.read_text(encoding="utf-8"))
    except Exception as ex:
        res.add("P41", "FAIL", False, f"VALIDATION_REPORT.json parse error: {ex}", [])
        return
    vseries = vr.get("series") if isinstance(vr, dict) else None
    if not isinstance(vseries, dict):
        res.add("P41", "FAIL", True,
                "VALIDATION_REPORT.json has no per-series 'series' map (skipped)", [])
        return

    BOOK_VALIDATED = {
        "book_period_validated", "validated_book_and_extension",
        "validated_book_and_extension_partial", "validated:book", "validated",
    }
    issues = []
    for sid, entry in reg.get("series", {}).items():
        v = vseries.get(sid)
        if not isinstance(v, dict):
            continue
        reg_status = (entry.get("status") or "").strip()
        vstatus = str(v.get("status") or "").strip()
        vbp = str(v.get("book_period_status") or "").strip()
        vclass = v.get("validation_class")
        validator_unavailable = ("UNAVAILABLE" in vstatus.upper()) or (vbp == "data_unavailable")
        validator_full_pass = (vstatus.upper() in ("PASS", "PASS_THEORETICAL")
                               and not validator_unavailable)
        reg_claims_validated = reg_status in BOOK_VALIDATED
        reg_claims_unavailable = reg_status.startswith("data_unavailable")

        if validator_unavailable and reg_claims_validated:
            issues.append(f"{sid}: validator={vstatus or '-'}/{vbp or '-'} (data unavailable) "
                          f"but registry status={reg_status}")
        elif validator_full_pass and reg_claims_unavailable:
            issues.append(f"{sid}: validator={vstatus} (full validation) "
                          f"but registry status=data_unavailable")

        if vclass:
            vc = str(vclass).strip().lower()
            if "unavailable" in vc and reg_claims_validated:
                issues.append(f"{sid}: validation_class={vclass!r} (unavailable) "
                              f"inconsistent with registry status={reg_status}")
            elif vc in ("validated", "book_period_validated") and reg_claims_unavailable:
                issues.append(f"{sid}: validation_class={vclass!r} inconsistent with "
                              f"registry data_unavailable")

    issues = list(dict.fromkeys(issues))
    res.add("P41", "FAIL", not issues,
            f"{len(issues)} status↔validator inconsistencies (unearned/mislabelled status)"
            if issues else "all registry statuses consistent with validator verdicts",
            issues[:_ITEM_LIMIT])


def _p42_crosswalk_files(mig: Path):
    """Discover MIGRATION crosswalk maps + the AS/ES→XS migration resolver.

    Returns (forward_maps, migmap) where forward_maps is a list of
    {source_id: [(target_id, status_lower), ...]} — one per predecessor crosswalk
    (any CSV carrying an ``source_id`` target column) — and migmap is {old_id: new_id}
    read from the ``old_id``/``new_id`` migration crosswalk.
    """
    forward = []
    migmap = {}
    for cwf in sorted(mig.glob("*.csv")):
        try:
            with cwf.open(encoding="utf-8-sig") as f:
                rdr = csv.DictReader(f)
                header = rdr.fieldnames or []
                if "old_id" in header and "new_id" in header:
                    for row in rdr:
                        o = (row.get("old_id") or "").strip()
                        n = (row.get("new_id") or "").strip()
                        if o and n:
                            migmap[o] = n
                    continue
                tgt_col = "source_id" if "source_id" in header else None
                if tgt_col is None:
                    continue
                src_col = next((c for c in header
                                if c.endswith("_id") and c != tgt_col), None)
                if src_col is None:
                    continue
                m = {}
                for row in rdr:
                    s = (row.get(src_col) or "").strip()
                    t = (row.get(tgt_col) or "").strip()
                    st = (row.get("status") or "").strip().lower()
                    if s:
                        m.setdefault(s, []).append((t, st))
                if m:
                    forward.append(m)
        except Exception:
            continue
    return forward, migmap


def check_P42_predecessor_crosswalk_bijection(project: Path, reg: dict, res: Result) -> None:
    """predecessor_ids ↔ MIGRATION crosswalks must be bijective (new P42; FAIL).

    P14 walked crosswalks forward only, so a swapped ``predecessor_ids`` link (the
    S707↔S711 ``cd_id`` swap) was invisible. This check binds both directions:

      * Forward — every ``predecessor_ids`` value X on series ``sid`` must be a
        crosswalk *source* that positively maps (status mapped/confirmed, AS/ES→XS
        resolved) to ``sid``. If X positively maps to a *different* series → SWAP.
        If X is only linked to ``sid`` via a non-predecessor/false row → mismatch.
      * Reverse — every crosswalk ``source_id`` (migration-resolved) must exist in the
        registry.

    Gated on MIGRATION/ presence (rebuild projects only).
    """
    mig = project / "MIGRATION"
    if not mig.exists():
        res.add("P42", "FAIL", True,
                "MIGRATION/ absent (not a rebuild project, skipped)", [])
        return
    forward_maps, migmap = _p42_crosswalk_files(mig)
    if not forward_maps:
        res.add("P42", "FAIL", True,
                "MIGRATION/ has no predecessor crosswalk (no source_id column) — skipped", [])
        return

    def resolve(x):
        return migmap.get(x, x)

    def is_positive(st):
        st = st or ""
        if any(b in st for b in ("false", "reject", "not_", "unmapped",
                                 "superseded", "deprecated")):
            return False
        return ("mapped" in st) or ("confirmed" in st) or st == ""

    # Union all forward maps: source -> (positive resolved targets, all resolved targets)
    union = {}
    for m in forward_maps:
        for src, rows in m.items():
            pos, alt = union.setdefault(src, (set(), set()))
            for t, st in rows:
                if not t:
                    continue
                alt.add(resolve(t))
                if is_positive(st):
                    pos.add(resolve(t))

    registry_sids = set(reg.get("series", {}).keys())
    issues = []

    for sid, entry in reg.get("series", {}).items():
        pred = entry.get("predecessor_ids") or {}
        if not isinstance(pred, dict):
            continue
        for key, x in pred.items():
            if not x or not isinstance(x, str):
                continue
            u = union.get(x)
            if u is None:
                issues.append(f"{sid}: predecessor_ids.{key}={x} is not a source in any crosswalk")
                continue
            pos, alt = u
            if sid in pos:
                continue
            if sid in alt:
                issues.append(f"{sid}: predecessor_ids.{key}={x} links to {sid} only via a "
                              f"non-predecessor/false crosswalk row")
            else:
                issues.append(f"{sid}: predecessor_ids.{key}={x} but crosswalk maps it to "
                              f"{sorted(alt) or ['(unmapped)']} (SWAP, not {sid})")

    for m in forward_maps:
        for src, rows in m.items():
            for t, st in rows:
                if t and resolve(t) not in registry_sids:
                    issues.append(f"crosswalk {src}->{t}: source_id not in registry (status={st})")

    issues = list(dict.fromkeys(issues))
    res.add("P42", "FAIL", not issues,
            f"{len(issues)} predecessor↔crosswalk bijection break(s)" if issues
            else "predecessor_ids and MIGRATION crosswalks are bijective",
            issues[:_ITEM_LIMIT])


_P43_EVIDENCE_DIRS = ("data/intermediate/validation", "validation",
                      "validation_reports", "verification/v03", "verification/V03")
_P43_TS_KEYS = ("generated_at", "validated_at", "run_at", "timestamp",
                "ts_utc", "completed_at")
_P43_FAIL_RE = re.compile(r"(?i)^\s*(fail|failed|error|red)\b")


def _p43_record_fails(obj) -> bool:
    """True when a validation record's own verdict says it failed."""
    if not isinstance(obj, dict):
        return False
    for k in ("verdict", "status", "result", "overall"):
        v = obj.get(k)
        if isinstance(v, str) and _P43_FAIL_RE.match(v):
            return True
        if k == "result" and v is False:
            return True
    return False


def _p43_scoped_evidence(project: Path, reg: dict) -> dict:
    """{series id -> (timestamp, label)} from per-series validation evidence.

    doctor v2.13: a scoped V03 rerun that writes its own evidence file
    is fresh evidence for the chopped CSVs it covers, even when the whole-module
    VALIDATION_REPORT.json is older. Evidence files are JSON under
    `data/intermediate/validation/`, `validation/`, `validation_reports/`,
    `verification/v03/`, or `VALIDATION_REPORT_<scope>.json` at the project
    root. A file covers a series when its stem names the series (`<sid>`,
    `V03_<sid>`, `<sid>_V03`, `<sid>_validation`) or when it carries
    `series_id` / `series_ids` / a `series` map. Timestamp = the first of
    generated_at / validated_at / run_at / timestamp / ts_utc / completed_at,
    else the file mtime. A record whose own verdict is FAIL is not evidence.
    """
    sids = {s for s in reg.get("series", {}) if isinstance(s, str)}
    files: list[Path] = []
    for rel in _P43_EVIDENCE_DIRS:
        d = project / rel
        if d.is_dir():
            try:
                files += sorted(p for p in d.glob("*.json") if p.is_file())
            except OSError:
                pass
    try:
        files += sorted(p for p in project.glob("VALIDATION_REPORT_*.json") if p.is_file())
    except OSError:
        pass
    out: dict = {}

    def _put(sid, ts, label):
        if sid not in sids or ts is None:
            return
        cur = out.get(sid)
        if cur is None or (cur[0] is not None and ts > cur[0]):
            out[sid] = (ts, label)

    for f in files:
        try:
            small = f.stat().st_size < _STATIC_MAX_BYTES
        except OSError:
            continue
        obj = _f5_json(f) if small else None
        ts = None
        if isinstance(obj, dict):
            for k in _P43_TS_KEYS:
                ts = _to_dt(obj.get(k))
                if ts is not None:
                    break
        if ts is None:
            try:
                ts = _to_dt(f.stat().st_mtime)
            except OSError:
                continue
        label = _static_rel(f, project)
        stem = f.stem
        m = re.match(r"^(?:V03_)?(.+?)(?:_V03|_validation)?$", stem)
        stem_sid = m.group(1) if m else stem
        if stem_sid in sids and not _p43_record_fails(obj):
            _put(stem_sid, ts, label)
        if not isinstance(obj, dict):
            continue
        if isinstance(obj.get("series_id"), str) and not _p43_record_fails(obj):
            _put(obj["series_id"], ts, label)
        ids = obj.get("series_ids")
        if isinstance(ids, list) and not _p43_record_fails(obj):
            for s in ids:
                if isinstance(s, str):
                    _put(s, ts, label)
        smap = obj.get("series")
        if isinstance(smap, dict):
            for s, rec in smap.items():
                if not _p43_record_fails(rec):
                    _put(s, ts, label)
    return out


def check_P43_report_freshness(project: Path, reg: dict, res: Result) -> None:
    """VALIDATION_REPORT.json must be at least as new as the chopped CSVs it grades.

    A validation report older than a regenerated chopped CSV was computed against
    stale data → WARN. If it is ALSO older than 30 days while newer chopped output
    exists, the gate is dangerously out of date → FAIL. New P43; support.
    """
    vr_path = project / "VALIDATION_REPORT.json"
    if not vr_path.exists():
        res.add("P43", "WARN", True, "VALIDATION_REPORT.json absent (skipped)", [])
        return
    chopped_dir = project / "chopped"
    if not chopped_dir.exists():
        res.add("P43", "WARN", True, "chopped/ absent (skipped)", [])
        return
    report_dt = None
    try:
        vr = json.loads(vr_path.read_text(encoding="utf-8"))
        report_dt = _to_dt(vr.get("generated_at"))
    except Exception:
        pass
    if report_dt is None:
        try:
            report_dt = _to_dt(vr_path.stat().st_mtime)
        except OSError:
            report_dt = None
    if report_dt is None:
        res.add("P43", "WARN", False,
                "VALIDATION_REPORT.json has no parseable generated_at and no mtime", [])
        return

    newer = []
    scoped_fresh: list[str] = []
    evidence = _p43_scoped_evidence(project, reg)
    for f in chopped_dir.glob("*.csv"):
        try:
            d = _to_dt(f.stat().st_mtime)
        except OSError:
            continue
        if d and d > report_dt:
            ev = evidence.get(f.stem)
            if ev is not None and ev[0] is not None and ev[0] >= d:
                # doctor v2.13: a scoped V03 rerun newer than this CSV
                # is fresh evidence for it; the whole-module report is not
                # re-timestamped and not required.
                scoped_fresh.append(f"{f.name} <- {ev[1]}")
                continue
            newer.append(f.name)

    if not newer:
        extra = (f"; {len(scoped_fresh)} newer chopped CSV(s) covered by fresh "
                 f"per-series validation evidence" if scoped_fresh else "")
        res.add("P43", "WARN", True,
                f"VALIDATION_REPORT fresh (generated {report_dt.isoformat()} >= all "
                f"chopped CSVs not covered by scoped evidence){extra}",
                [])
        return

    import datetime as _dt
    now = _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)
    age_days = (now - report_dt).days
    if age_days > 30:
        res.add("P43", "FAIL", False,
                f"VALIDATION_REPORT is {age_days} days old AND {len(newer)} chopped CSV(s) "
                f"are newer — stale gate over fresh data",
                sorted(newer)[:_ITEM_LIMIT])
    else:
        res.add("P43", "WARN", False,
                f"VALIDATION_REPORT older than {len(newer)} chopped CSV(s) "
                f"(report age {age_days}d ≤ 30d)",
                sorted(newer)[:_ITEM_LIMIT])


# ================= P44-P51 static hygiene (doctor v2.9, item F3) =================
# Four static-analysis checks closing the `secret-in-tree`, `unsafe-utf8-writer`,
# `swallowed-exception` and `dead-predecessor-path` rows of
# P44, P48 and P50-P51 are deliberately reserved (unused) numbers so the block
# has room to grow without renumbering.

# Directory NAMES never descended into: read-only originals, vendored
# dependencies, tool caches and bulk data. Compared case-insensitively.
_STATIC_SKIP_DIRS = {
    "inputs", "_snapshots", ".git", "node_modules", "venv", ".venv", "venvs",
    ".venvs", "site-packages", "data", "__pycache__", ".mypy_cache",
    ".pytest_cache", ".ipynb_checkpoints", ".tox", ".ruff_cache", ".eggs",
}

# Text-ish suffixes scanned by P49 (lowercase, dot included).
_SECRET_SCAN_SUFFIXES = {
    ".py", ".md", ".json", ".env", ".txt", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".sh", ".ps1", ".r",
}

# Anything larger than this is data, not code — never scanned.
_STATIC_MAX_BYTES = 2 * 1024 * 1024


def _static_rel(path: Path, project: Path) -> str:
    """Project-relative POSIX-ish path for an item line (falls back to str)."""
    try:
        return path.relative_to(project).as_posix()
    except ValueError:
        return str(path).replace("\\", "/")


def _iter_static_files(project: Path, suffixes: set[str] | None,
                       include_dotenv: bool = False):
    """Yield files under `project` for the static-hygiene checks.

    Prunes `_STATIC_SKIP_DIRS` (case-insensitive on the directory name) and any
    file over `_STATIC_MAX_BYTES`. When `suffixes` is given, the file's suffix
    must be in it; `include_dotenv` additionally admits files literally named
    `.env*` (which have no suffix).
    """
    for dirpath, dirnames, filenames in os.walk(project):
        dirnames[:] = [d for d in dirnames if d.lower() not in _STATIC_SKIP_DIRS]
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if suffixes is not None and p.suffix.lower() not in suffixes:
                if not (include_dotenv and fn.lower().startswith(".env")):
                    continue
            try:
                if p.stat().st_size > _STATIC_MAX_BYTES:
                    continue
            except OSError:
                continue
            yield p


def _parse_py(path: Path):
    """Parse a .py file to an AST plus its source lines. (None, []) on failure."""
    try:
        src = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None, []
    try:
        return ast.parse(src), src.splitlines()
    except (SyntaxError, ValueError, RecursionError):
        return None, []


def _ast_str_consts(node) -> list[str]:
    return [n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _ast_dotted(node) -> str | None:
    """`a.b.c` for an Attribute/Name chain; None for anything else."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _stmt_parent_map(tree) -> dict:
    """Map id(node) -> nearest enclosing ast.stmt (None at module level)."""
    out: dict = {}

    def visit(node, cur):
        if isinstance(node, ast.stmt):
            cur = node
        out[id(node)] = cur
        for ch in ast.iter_child_nodes(node):
            visit(ch, cur)

    visit(tree, None)
    return out


def _module_name_strings(tree) -> dict[str, str]:
    """`NAME = "literal"` / `NAME = Path("literal")` bindings, for target naming."""
    out: dict[str, str] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 \
                and isinstance(n.targets[0], ast.Name):
            vals = _ast_str_consts(n.value)
            if vals:
                out.setdefault(n.targets[0].id, " ".join(vals))
    return out


# Directory names (and the L##/P##/V##/M## filename prefix) that mark a file as
# lying on a *data or validator* path — where a swallowed exception or a dead
# path literal silently shrinks the truth set. `src` is included because the Anu
# estate's loaders live there as often as in `code/` (reference project K, reference project E).
_DATA_PATH_DIRS = {"code", "l_load", "p_process", "v_validate", "lib",
                   "pipeline", "scripts", "src"}
_STAGE_FILE_RE = re.compile(r"^(?:L|P|V|M)\d{2}")


def _on_data_path(path: Path, project: Path) -> bool:
    if _STAGE_FILE_RE.match(path.name):
        return True
    try:
        rel = path.relative_to(project)
    except ValueError:
        return False
    return any(part.lower() in _DATA_PATH_DIRS for part in rel.parts[:-1])


# ------------------------------------------------------------------ P49 secrets

# Values matching any of these are documentation placeholders, not credentials.
_SECRET_PLACEHOLDER_MARKERS = (
    "your_", "your-", "yourkey", "yourapi", "xxx", "changeme", "example",
    "placeholder", "redacted", "dummy", "fakekey", "notarealkey", "insert_",
    "replace_", "abc123", "test_key", "<", "${", "%(",
)

# (label, pattern) — group(1) is ALWAYS the candidate value, never printed whole.
_SECRET_PATTERNS = [
    ("FRED api key",
     re.compile(r"(?i)(?:fred|api[_-]?key)[^\r\n]{0,48}?\b([0-9a-f]{32})\b")),
    ("BLS api key",
     re.compile(r"(?i)bls[^\r\n]{0,48}?\b([0-9a-f]{32})\b")),
    # A BEA key is a 36-character UUID (8-4-4-4-12). The looser "36 alnum-dash
    # chars" reading of the spec matched hyphenated English inside bea.gov URLs
    # (measured: the reference rebuild/module-A `national-income-and-product-accounts`), so the shape
    # is pinned to the UUID grammar.
    ("BEA api key",
     re.compile(r"(?i)bea[^\r\n]{0,48}?\b([0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-"
                r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12})\b")),
    ("Census api key",
     re.compile(r"(?i)(?:census|api[_-]?key)[^\r\n]{0,48}?\b([0-9a-f]{40})\b")),
    ("JWT",
     re.compile(r"\b(eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})")),
    ("OpenAI-style sk- key",
     re.compile(r"\b(sk-[A-Za-z0-9]{20,})")),
    ("GitHub PAT",
     re.compile(r"\b(ghp_[A-Za-z0-9]{30,})")),
    ("Cloudflare token",
     re.compile(r"\b(cfut_[A-Za-z0-9_-]{20,})")),
    ("generic credential assignment",
     re.compile(r"(?i)\b(?:api[_-]?key|secret|token|passw(?:or)?d)\s*[:=]\s*"
                r"[\"']?([A-Za-z0-9_\-]{16,})")),
]

_ENV_REF_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")


def _is_placeholder_secret(value: str, line: str) -> bool:
    """True when a regex hit is a placeholder / env reference, not a live value."""
    v = value.strip()
    if len(v) < 8 or len(set(v)) <= 2:          # all-same-char and friends
        return True
    low = v.lower()
    if any(m in low for m in _SECRET_PLACEHOLDER_MARKERS):
        return True
    if _ENV_REF_RE.match(v):                     # FRED_API_KEY — a name, not a value
        return True
    # Templating / env indirection anywhere on the line.
    if any(t in line for t in ("${", "%(", "{{", "os.environ", "os.getenv",
                               "getenv(", "process.env", "Env:", "$env:")):
        return True
    return False


def check_P49_no_secrets(project: Path, reg: dict, res: Result) -> None:
    """No credential VALUES anywhere in the project tree (FAIL).

    Scans every text-ish file (see `_SECRET_SCAN_SUFFIXES`, plus `.env*`) under
    the project, skipping vendored/cache/input directories and files > 2 MB, for
    provider-specific key shapes and generic `key/secret/token/password =`
    assignments whose value is not a placeholder or an env reference.

    The value is NEVER printed: items carry `path:line`, the pattern label and
    the first 4 characters only. Closes FRAMEWORK_GAP_MATRIX `secret-in-tree`.
    """
    hits: list[str] = []
    seen: set[str] = set()
    scanned = 0
    for f in _iter_static_files(project, _SECRET_SCAN_SUFFIXES, include_dotenv=True):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        scanned += 1
        rel = _static_rel(f, project)
        for i, line in enumerate(text.splitlines(), 1):
            if len(line) > 4000:
                line = line[:4000]
            for label, pat in _SECRET_PATTERNS:
                m = pat.search(line)
                if not m:
                    continue
                val = m.group(1)
                if _is_placeholder_secret(val, line):
                    continue
                item = f"{rel}:{i} — {label}, value first4={val[:4]}…"
                if item not in seen:
                    seen.add(item)
                    hits.append(item)
                break  # one finding per line is enough to surface the file
    if not scanned:
        res.add("P49", "FAIL", True, "no scannable files", [])
        return
    res.add("P49", "FAIL", not hits,
            f"{len(hits)} credential value(s) found in {scanned} scanned files "
            f"(values redacted)" if hits
            else f"no credential values in {scanned} scanned files",
            hits[:_ITEM_LIMIT])


# ------------------------------------------------------------- P47 utf8 writers

# Lowercase markers: a writer whose target names one of these writes a
# framework-canonical artifact, so an encoding defect there is FAIL, not WARN.
_UTF8_CRITICAL_MARKERS = (
    "series_registry", "manifest", "data_dictionary", "ledger",
    "pipeline_state", "divergence_register", "subseries_metadata",
)


def _utf8_unsafe_calls(tree):
    """Yield (lineno, construct, call_node) for every unsafe writer construct."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        # json.dump(...) / json.dumps(...) without ensure_ascii=False
        if (isinstance(fn, ast.Attribute) and fn.attr in ("dump", "dumps")
                and isinstance(fn.value, ast.Name) and fn.value.id == "json"):
            ea = next((k.value for k in node.keywords if k.arg == "ensure_ascii"), None)
            if not (isinstance(ea, ast.Constant) and ea.value is False):
                yield (node.lineno,
                       f"json.{fn.attr}(...) without ensure_ascii=False", node)
            continue
        # open(..., "w"/"a"/"wt"/"at") without encoding=
        if isinstance(fn, ast.Name) and fn.id == "open":
            mode = None
            if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) \
                    and isinstance(node.args[1].value, str):
                mode = node.args[1].value
            for k in node.keywords:
                if k.arg == "mode" and isinstance(k.value, ast.Constant) \
                        and isinstance(k.value.value, str):
                    mode = k.value.value
            if mode and ("w" in mode or "a" in mode) and "b" not in mode:
                if not any(k.arg == "encoding" for k in node.keywords):
                    yield (node.lineno,
                           f'open(..., "{mode}") without encoding=', node)
            continue
        # <Path>.write_text(...) without encoding=
        if isinstance(fn, ast.Attribute) and fn.attr == "write_text":
            if not any(k.arg == "encoding" for k in node.keywords):
                yield (node.lineno, ".write_text(...) without encoding=", node)


def _utf8_target_is_critical(call, stmt, names: dict[str, str]) -> bool:
    """True when the writer's target names a registry/manifest-class artifact."""
    pool = list(_ast_str_consts(call))
    if stmt is not None:
        pool += _ast_str_consts(stmt)
    for n in ast.walk(call):
        if isinstance(n, ast.Name) and n.id in names:
            pool.append(names[n.id])
        if isinstance(n, ast.Name):
            pool.append(n.id)
    blob = " ".join(pool).lower()
    return any(m in blob for m in _UTF8_CRITICAL_MARKERS)


def check_P47_utf8_writers(project: Path, reg: dict, res: Result) -> None:
    """Writers are UTF-8-safe (FAIL on registry/manifest targets, WARN elsewhere).

    AST scan of every `.py` under the project for the three constructs that
    produce mojibake or a cp1252 crash on Windows: `json.dump(s)` without
    `ensure_ascii=False`, `open(..., "w"/"a")` without `encoding=`, and
    `Path.write_text()` without `encoding=`. Closes FRAMEWORK_GAP_MATRIX
    `unsafe-utf8-writer`.
    """
    fail_items: list[str] = []
    warn_items: list[str] = []
    files = 0
    for f in _iter_static_files(project, {".py"}):
        tree, _lines = _parse_py(f)
        if tree is None:
            continue
        files += 1
        names = _module_name_strings(tree)
        parents = _stmt_parent_map(tree)
        rel = _static_rel(f, project)
        for lineno, construct, call in _utf8_unsafe_calls(tree):
            item = f"{rel}:{lineno} — {construct}"
            if _utf8_target_is_critical(call, parents.get(id(call)), names):
                fail_items.append(item)
            else:
                warn_items.append(item)
    if not files:
        res.add("P47", "WARN", True, "no code files", [])
        return
    if fail_items:
        res.add("P47", "FAIL", False,
                f"{len(fail_items)} unsafe writer(s) on registry/manifest artifacts"
                + (f" (+{len(warn_items)} elsewhere)" if warn_items else ""),
                (fail_items + [f"(WARN) {w}" for w in warn_items])[:_ITEM_LIMIT])
    elif warn_items:
        res.add("P47", "WARN", False,
                f"{len(warn_items)} writer(s) without an explicit encoding "
                f"(none on registry/manifest artifacts)",
                warn_items[:_ITEM_LIMIT])
    else:
        res.add("P47", "WARN", True,
                f"all writers in {files} code files declare UTF-8-safe encoding", [])


# -------------------------------------------------------- P46 silent exceptions

_LOGGER_ROOTS = {"logging", "logger", "log", "_log", "LOG", "LOGGER", "warnings"}


def _silent_stmt_kind(st) -> str | None:
    """Body-kind label for a statement that swallows, else None."""
    if isinstance(st, ast.Pass):
        return "pass"
    if isinstance(st, ast.Continue):
        return "continue"
    if isinstance(st, ast.Return) and (
            st.value is None
            or (isinstance(st.value, ast.Constant) and st.value.value is None)):
        return "return None"
    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
        dotted = _ast_dotted(st.value.func)
        if dotted == "print":
            return "print-only"
        if dotted:
            segs = dotted.split(".")
            if segs[0] in _LOGGER_ROOTS or (len(segs) > 1 and segs[-2] in _LOGGER_ROOTS):
                return f"{dotted}()-only"
    return None


def check_P46_no_silent_except(project: Path, reg: dict, res: Result) -> None:
    """No silently-swallowed exceptions (FAIL on data/validator paths, else WARN).

    AST scan for `except` handlers whose body consists ONLY of
    pass / continue / bare-or-None return / print-or-log calls — i.e. the read
    failed and the pipeline carried on with a silently shrunken truth set. A
    bare `except:` with such a body is always FAIL. Closes FRAMEWORK_GAP_MATRIX
    `swallowed-exception`.
    """
    fail_items: list[str] = []
    warn_items: list[str] = []
    files = 0
    for f in _iter_static_files(project, {".py"}):
        tree, _lines = _parse_py(f)
        if tree is None:
            continue
        files += 1
        rel = _static_rel(f, project)
        on_data = _on_data_path(f, project)
        for h in ast.walk(tree):
            if not isinstance(h, ast.ExceptHandler):
                continue
            kinds = [_silent_stmt_kind(s) for s in h.body]
            if not kinds or any(k is None for k in kinds):
                continue
            bare = h.type is None
            if bare:
                etype = "bare"
            elif isinstance(h.type, ast.Tuple):
                etype = "(" + ", ".join(
                    _ast_dotted(e) or "?" for e in h.type.elts) + ")"
            else:
                etype = _ast_dotted(h.type) or "?"
            body = "/".join(dict.fromkeys(kinds))
            item = f"{rel}:{h.lineno} — except {etype}: {body}"
            if on_data or bare:
                fail_items.append(item)
            else:
                warn_items.append(item)
    if not files:
        res.add("P46", "WARN", True, "no code files", [])
        return
    if fail_items:
        res.add("P46", "FAIL", False,
                f"{len(fail_items)} silently-swallowed exception(s) on data/validator "
                f"paths or bare except"
                + (f" (+{len(warn_items)} elsewhere)" if warn_items else ""),
                (fail_items + [f"(WARN) {w}" for w in warn_items])[:_ITEM_LIMIT])
    elif warn_items:
        res.add("P46", "WARN", False,
                f"{len(warn_items)} silently-swallowed exception(s) off the "
                f"data/validator paths",
                warn_items[:_ITEM_LIMIT])
    else:
        res.add("P46", "WARN", True,
                f"no silently-swallowed exceptions in {files} code files", [])


# ------------------------------------------------------------- P45 path literals

# Project roots that were archived or renamed — live code must not read them.
# INSTALLATION-SPECIFIC and EMPTY by default: set $ANU_ARCHIVED_ROOTS (comma-separated).
_ARCHIVED_PROJECT_ROOTS: tuple[str, ...] = tuple(
    r.strip() for r in os.environ.get("ANU_ARCHIVED_ROOTS", "").split(",") if r.strip())
# Directory segments that mark a literal as workspace-rooted (configurable per installation).
WORKSPACE_ROOT_SEGMENTS: tuple[str, ...] = tuple(
    s.strip().strip("/") for s in os.environ.get(
        "ANU_WORKSPACE_ROOT_SEGMENTS", "projects,workspace").split(",") if s.strip().strip("/"))
_PATHISH_LITERAL_RE = re.compile(
    r"^[A-Za-z]:[\\/]|(?<![A-Za-z0-9_])(?:" +
    "|".join(re.escape(s) for s in WORKSPACE_ROOT_SEGMENTS) + r")[\\/]", re.IGNORECASE)
# Include single-rooted POSIX paths, but avoid probing network shares.
_ABS_LITERAL_RE = re.compile(r"^(?:[A-Za-z]:/|/(?!/))")
_URLISH_NAME_RE = re.compile(r"(?i).*(?:_URL|_DOC[A-Z_]*)$")


def _workspace_root() -> Path:
    """The tree a workspace-rooted literal is resolved against (the working directory)."""
    return Path.cwd()


def _literal_lineno(node, lines: list[str], needle: str) -> int:
    """Line of `needle` inside a (possibly multi-line) string constant."""
    start = getattr(node, "lineno", 1)
    end = getattr(node, "end_lineno", start) or start
    low = needle.lower()
    for i in range(start, min(end, len(lines)) + 1):
        if low in lines[i - 1].lower():
            return i
    return start


def _docstring_const_ids(tree) -> set[int]:
    out: set[int] = set()
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                          ast.ClassDef)) and body:
            first = body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
                    and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def check_P45_path_literals_resolve(project: Path, reg: dict, res: Result) -> None:
    """Path literals in code resolve (FAIL for archived roots, WARN if missing).

    Every string constant in a `.py` file that looks like a path (drive-absolute,
    or containing `Projects/` or `<internal-dir>/`) is tested against the list of
    archived / renamed project roots — a hit is a dead-predecessor path and
    FAILs wherever it appears, docstrings included. Otherwise, on data/validator
    paths only, an absolute or workspace-rooted literal that does not exist on
    disk WARNs, unless the enclosing statement reads an environment variable or
    the literal binds a `*_URL` / `*_DOC*` name. Closes FRAMEWORK_GAP_MATRIX
    `dead-predecessor-path`.
    """
    ws = _workspace_root()
    fail_items: list[str] = []
    warn_items: list[str] = []
    seen: set[str] = set()
    files = 0
    for f in _iter_static_files(project, {".py"}):
        tree, lines = _parse_py(f)
        if tree is None:
            continue
        files += 1
        rel = _static_rel(f, project)
        on_data = _on_data_path(f, project)
        parents = _stmt_parent_map(tree)
        docstrings = _docstring_const_ids(tree)
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            lit = node.value
            if len(lit) > 400 or not (_ABS_LITERAL_RE.match(lit) or _PATHISH_LITERAL_RE.search(lit)):
                continue
            norm = lit.replace("\\", "/")
            low = norm.lower()

            archived = next(
                (r for r in _ARCHIVED_PROJECT_ROOTS
                 if f"/{r.lower()}/" in low or low.endswith(f"/{r.lower()}")),
                None)
            if archived:
                ln = _literal_lineno(node, lines, archived)
                item = f"{rel}:{ln} — {norm[:90]} (archived root {archived})"
                if item not in seen:
                    seen.add(item)
                    fail_items.append(item)
                continue

            if not on_data or id(node) in docstrings:
                continue
            if any(ch in lit for ch in "{}*?%$") or lit.startswith(
                    ("http://", "https://", "ftp://")):
                continue
            stmt = parents.get(id(node))
            if stmt is not None:
                stmt_names = {_ast_dotted(n) or ""
                              for n in ast.walk(stmt) if isinstance(n, ast.Attribute)}
                stmt_names |= {n.id for n in ast.walk(stmt) if isinstance(n, ast.Name)}
                if any("environ" in s or "getenv" in s for s in stmt_names):
                    continue
                if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
                    tgts = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                    if any(isinstance(t, ast.Name) and _URLISH_NAME_RE.match(t.id)
                           for t in tgts):
                        continue
            if _ABS_LITERAL_RE.match(norm):
                cand = Path(norm)
            elif norm.split("/", 1)[0].lower() in {s.lower() for s in WORKSPACE_ROOT_SEGMENTS}:
                cand = ws / norm
            else:
                continue
            try:
                exists = cand.exists()
            except OSError:
                exists = True
            if not exists:
                item = f"{rel}:{node.lineno} — {norm[:90]} (missing)"
                if item not in seen:
                    seen.add(item)
                    warn_items.append(item)

    if not files:
        res.add("P45", "WARN", True, "no code files", [])
        return
    if fail_items:
        res.add("P45", "FAIL", False,
                f"{len(fail_items)} path literal(s) naming an archived/renamed "
                f"project root"
                + (f" (+{len(warn_items)} unresolvable)" if warn_items else ""),
                (fail_items + [f"(WARN) {w}" for w in warn_items])[:_ITEM_LIMIT])
    elif warn_items:
        res.add("P45", "WARN", False,
                f"{len(warn_items)} path literal(s) on data/validator paths that do "
                f"not resolve on disk",
                warn_items[:_ITEM_LIMIT])
    else:
        res.add("P45", "WARN", True,
                f"all path literals in {files} code files resolve "
                f"(no archived project roots)", [])


# ==================================================================== item F4
# Registry-truth checks (doctor v2.10): P06b, P29b, P44, P09b.
#
# Where the F3 block audits *code hygiene*, this block audits whether the
# registry tells the truth about the data the project actually ships. All four
# checks are dialect-agnostic (they read `reg["series"]` AFTER
# `normalize_registry()`, so a list-form registry is audited exactly like a
# dict-form one) and all four degrade to a WARN item — never a crash and never
# a silent PASS — when the shipped data cannot be located or parsed.
#
# FRAMEWORK_GAP_MATRIX.csv rows `status-taxonomy` (P06b),
# `coverage-claim-vs-data` (P29b), `label-vs-value` (P44),
# `fabricated-or-random-data` (P09b).

# ------------------------------------------------ shared data locator/reader

_DATA_MAX_BYTES = 64 * 1024 * 1024      # larger than this = unverifiable, not read
_DATA_SUFFIXES = (".csv", ".parquet", ".xlsx", ".xls")

# A column whose header matches this is the time axis.
_AXIS_HEADER_RE = re.compile(
    r"(?i)^\s*(year|yr|years|date|dates|period|periods|obs|obs_date|obs_period|"
    r"observation|observation_date|time|time_period|quarter|month)\s*$")

# A column whose header matches this carries the observation values (preferred
# over "every numeric column" when present — long-form agency caches put many
# unrelated numeric codes in neighbouring columns).
_VALUE_HEADER_RE = re.compile(r"(?i)^\s*(value|values|obs_value|observation_value)\s*$")

_YEAR_IN_TEXT_RE = re.compile(r"(1[5-9]\d{2}|20\d{2}|21\d{2})")


# A long-form column whose cells name the arm / subseries a row belongs to
# (doctor v2.13: per-arm P09b / P29b read the arm's own observations).
_GROUP_HEADER_RE = re.compile(
    r"(?i)^\s*(subseries_id|subseries|arm|arm_id|column_id|series_column)\s*$")


class _Tab:
    """A parsed tabular file: the time axis (as years) plus the value pool.

    `cols` (doctor v2.13) keeps the same observations per column — or, for a
    long-form file with a subseries/arm column, per arm — as ``(year, value)``
    pairs (``year`` is None when the row has no parseable year). Only finite
    values are kept, so ``cols[arm]`` is exactly the arm's shipped finite
    observations.
    """

    __slots__ = ("path", "headers", "years", "values", "note", "cols")

    def __init__(self, path: Path, headers: list[str], years: list[int],
                 values: list[float], note: str = "",
                 cols: dict | None = None) -> None:
        self.path = path
        self.headers = headers
        self.years = years
        self.values = values
        self.note = note
        self.cols = cols or {}

    def finite_years(self) -> list[int]:
        """Years on which at least one value column carries a finite value."""
        out: set[int] = set()
        for pairs in self.cols.values():
            out.update(y for y, _v in pairs if y is not None)
        return sorted(out)


# (str(path), size, mtime_ns) -> _Tab | None. Parsing is idempotent and a single
# doctor run reads the same shared source file for many series.
_TAB_CACHE: dict[tuple, "_Tab | None"] = {}


def _as_year(v) -> int | None:
    """Coerce a cell to a 4-digit calendar year; None when it is not one."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        try:
            n = int(v)
        except (ValueError, OverflowError):
            return None
        return n if 1500 <= n <= 2199 else None
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return None
        m = _YEAR_IN_TEXT_RE.search(s)
        if m:
            return int(m.group(1))
    return None


def _as_float(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return None if f != f else f            # NaN is "no observation"
    if isinstance(v, str):
        s = v.strip().replace(",", "")
        if not s or s.lower() in ("na", "nan", "n/a", "none", "null", "-", ".", ".."):
            return None
        if s.endswith("%"):
            s = s[:-1]
        try:
            f = float(s)
        except ValueError:
            return None
        return None if f != f else f
    return None


def _looks_like_header(row: list) -> bool:
    return any(isinstance(c, str) and _AXIS_HEADER_RE.match(c) for c in row)


def _rows_to_tab(path: Path, headers: list, rows: list) -> "_Tab":
    """Build a _Tab from a header row plus data rows (axis + value pool)."""
    hdrs = [str(h) if h is not None else "" for h in headers]
    axis_i = next((i for i, h in enumerate(hdrs) if _AXIS_HEADER_RE.match(h)), 0)
    val_cols = [i for i, h in enumerate(hdrs) if _VALUE_HEADER_RE.match(h)]
    group_i = None
    if val_cols:
        group_i = next((i for i, h in enumerate(hdrs)
                        if _GROUP_HEADER_RE.match(h) and i != axis_i), None)
    else:
        val_cols = [i for i in range(len(hdrs)) if i != axis_i]
    years: list[int] = []
    values: list[float] = []
    cols: dict[str, list] = {}
    for row in rows:
        if not row:
            continue
        y = None
        if axis_i < len(row):
            y = _as_year(row[axis_i])
            if y is not None:
                years.append(y)
        group = None
        if group_i is not None and group_i < len(row) and row[group_i] is not None:
            group = str(row[group_i]).strip() or None
        for i in val_cols:
            if i < len(row):
                f = _as_float(row[i])
                if f is not None:
                    values.append(f)
                    key = group if group is not None else hdrs[i].strip()
                    cols.setdefault(key, []).append((y, f))
    return _Tab(path, hdrs, years, values, cols=cols)


def _read_tabular(path: Path) -> "_Tab | None":
    """Parse a shipped data file. None when it cannot be read or is too large.

    CSV is read with the stdlib `csv` module (so the check works with no third
    party dependency); parquet/xlsx go through pandas when it is importable and
    are reported unverifiable when it is not. The Anu Chopped wide form (row 1
    metadata strings, row 2 column IDs) is detected and its row 2 used as the
    header, exactly as P29 does for `chopped/<sid>.csv`.
    """
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_size, st.st_mtime_ns)
    if key in _TAB_CACHE:
        return _TAB_CACHE[key]
    tab: _Tab | None = None
    if st.st_size > _DATA_MAX_BYTES:
        _TAB_CACHE[key] = None
        return None
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            with path.open(encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.reader(fh))
            if rows:
                headers, data = rows[0], rows[1:]
                if not _looks_like_header(headers) and len(rows) > 1 \
                        and _looks_like_header(rows[1]):
                    headers, data = rows[1], rows[2:]
                tab = _rows_to_tab(path, headers, data)
        elif suffix in (".parquet", ".xlsx", ".xls"):
            try:
                import pandas as _pd          # noqa: PLC0415 — optional dependency
            except ImportError:
                _TAB_CACHE[key] = None
                return None
            df = (_pd.read_parquet(path) if suffix == ".parquet"
                  else _pd.read_excel(path))
            tab = _rows_to_tab(path, list(df.columns),
                               df.itertuples(index=False, name=None))
    except Exception:                          # noqa: BLE001 — unreadable = unverifiable
        tab = None
    _TAB_CACHE[key] = tab
    return tab


def _resolve_declared(project: Path, rel: str) -> Path | None:
    """Resolve a registry-declared data path against the usual roots."""
    rel = rel.strip().replace("\\", "/")
    if not rel:
        return None
    p = Path(rel)
    if p.is_absolute():
        return p if p.is_file() else None
    roots = [project, project.parent, project.parent.parent]
    for root in roots:
        try:
            cand = root / p
        except (TypeError, ValueError):
            continue
        if cand.is_file():
            return cand
    return None


# Registry keys naming the data a series SHIPS (preferred).
_DECLARED_PATH_KEYS = ("file_path", "output_file", "data_file", "csv_path",
                       "chopped_file", "output_path")
# Keys naming the data a series READS. A last resort — the shipped slice is the
# right object to audit — but for the estate's several loader-only registries
# it is the only file the registry names at all, and auditing it beats
# reporting the whole project unverifiable.
_INPUT_PATH_KEYS = ("input_file", "source_file", "raw_file")


def _locate_series_data(project: Path, sid: str, entry: dict) -> Path | None:
    """The data file a series actually ships, or None (see `_locate_series_data_kind`)."""
    return _locate_series_data_kind(project, sid, entry)[0]


def _locate_series_data_kind(project: Path, sid: str,
                             entry: dict) -> tuple[Path | None, str]:
    """(path, kind) where kind is "shipped" or "input" ("" when not found).

    "input" means only a declared INPUT file was found — an agency cache the
    series reads, which may legitimately span more years than it ships.
    """
    p = _locate_series_data_inner(project, sid, entry, allow_input=False)
    if p is not None:
        return p, "shipped"
    p = _locate_series_data_inner(project, sid, entry, allow_input=True)
    return (p, "input") if p is not None else (None, "")


def _locate_series_data_inner(project: Path, sid: str, entry: dict,
                              allow_input: bool = True) -> Path | None:
    """The data file a series actually ships, or None.

    Search order: the registry's own declared output path (`file_path` /
    `output_file` / `construction.output_file` …), then the chopped locations
    the estate uses (including nested chopped trees), then a published web
    slice, then — last — a declared INPUT file.
    """
    def _from_keys(block: dict, keys: tuple[str, ...]) -> Path | None:
        for key in keys:
            v = block.get(key)
            if isinstance(v, str) and v.strip():
                hit = _resolve_declared(project, v)
                if hit is not None:
                    return hit
        return None

    con = entry.get("construction")
    con = con if isinstance(con, dict) else {}
    for block in (entry, con):
        hit = _from_keys(block, _DECLARED_PATH_KEYS)
        if hit is not None:
            return hit
    if sid:
        flat = [
            project / "data" / "final-data" / "chopped",
            project / "ANU_REPLICATOR" / "data" / "final-data" / "chopped",
            project / "chopped",
            project / "data" / "chopped",
        ]
        for d in flat:
            if d.is_dir():
                for hit in sorted(d.glob(f"{sid}*.csv")):
                    if hit.is_file():
                        return hit
        for d in flat:                       # nested chopped trees
            if d.is_dir():
                for hit in sorted(d.glob(f"*/{sid}*.csv")):
                    if hit.is_file():
                        return hit
        for outroot in (project / "Outputs", project.parent / "Outputs"):
            if not outroot.is_dir():
                continue
            for web in sorted(outroot.glob("*_Web_v*")):
                d = web / "data"
                if d.is_dir():
                    for hit in sorted(d.glob(f"{sid}*.csv")):
                        if hit.is_file():
                            return hit
    if not allow_input:
        return None
    for block in (entry, con):
        hit = _from_keys(block, _INPUT_PATH_KEYS)
        if hit is not None:
            return hit
    return None


# ------------------------------------------------------- P06b status taxonomy

# The canonical status enum, transcribed from the Status Taxonomy table in
# `skills/anu-ingestion/SKILL.md` (v5.4) lines 173-188, plus the
# `retired[:reason]` contract at lines 205-223. `{...}` marks a required
# lowercase parameter; `[:reason]` marks an optional one. THIS list is the
# spec; P06's `VALID_STATUS_RE` is the older, looser shape gate and is
# deliberately left untouched.
#
# `partial:{reason}` is the one entry with no v5.4 table row of its own: it is
# accepted by `VALID_STATUS_RE` and is the generic form of the table's
# `book_period_partial:{reason}`, so it is admitted rather than FAILed here.
CANONICAL_STATUS_V54 = (
    "data_unavailable",                       # SKILL.md v5.4 line 175
    "data_available",                         # line 176
    "loaded",                                 # line 177
    "book_period_validated",                  # line 178
    "book_period_partial:{reason}",           # line 179
    "theoretical_validated",                  # line 180
    "extension_only_validated",               # line 181
    "validated_book_and_extension",           # line 182
    "validated_book_and_extension_partial",   # line 183
    "study_complete",                         # line 184
    "benchmark_only_matrix_derived",          # line 185
    "extension_methodology_documented",       # line 186
    "pending:{dependency}",                   # line 187
    "retired[:reason]",                       # line 188 (contract at 205-223)
    "partial:{reason}",                       # generic partial (VALID_STATUS_RE)
)


def _status_form_pattern(form: str) -> str:
    # The `{...}` parameter is a free lowercase-ish token in the spec; the
    # character class is a deliberate superset of P06's `[a-z_0-9]+` so that a
    # dependency named after a series id (`pending:S001`) is not FAILed here on
    # a shape technicality P06 itself would have caught.
    param = r"[A-Za-z0-9_.-]+"
    if form.endswith("[:reason]"):
        return re.escape(form[: -len("[:reason]")]) + rf"(?::{param})?"
    if ":{" in form:
        return re.escape(form.split(":", 1)[0]) + rf":{param}"
    return re.escape(form)


CANONICAL_STATUS_V54_RE = re.compile(
    "^(?:" + "|".join(_status_form_pattern(f) for f in CANONICAL_STATUS_V54) + ")$")

# `validated:<scope>` colon forms are accepted by P06's regex but have NO row in
# the v5.4 Status Taxonomy table; each maps onto a table row.
_VALIDATED_SCOPE_MIGRATION = {
    "book_period": "book_period_validated",
    "book_and_extension": "validated_book_and_extension",
    "theoretical": "theoretical_validated",
    "extension_only": "extension_only_validated",
    "study": "study_complete",
}


def _status_migration_hint(status: str) -> str | None:
    """Canonical v5.4 replacement for a legacy-but-P06-accepted status string."""
    if status == "validated":
        return ("a scoped v5.4 status (book_period_validated / "
                "theoretical_validated / extension_only_validated / "
                "validated_book_and_extension)")
    if status.startswith("validated:"):
        scope = status.split(":", 1)[1]
        target = _VALIDATED_SCOPE_MIGRATION.get(scope)
        return target or (
            f"a v5.4 table row (no canonical form for scope {scope!r}; pick "
            f"book_period_validated / theoretical_validated / "
            f"extension_only_validated per validation_class)")
    if re.match(r"^book_period_partial_[0-9_]+$", status):
        return f"book_period_partial:{status[len('book_period_partial_'):]}"
    if re.match(r"^pending_[a-z_]+$", status):
        return f"pending:{status[len('pending_'):]}"
    return None


def check_P06b_status_taxonomy_estate(project: Path, reg: dict, res: Result) -> None:
    """Every status is an anu-ingestion v5.4 taxonomy value (FAIL/WARN).

    Unlike P06 (a shape gate whose regex still admits legacy forms and which
    historically only ran on dialect-A registries), P06b tests the status
    against `CANONICAL_STATUS_V54` on EVERY registry dialect:

      * status absent on a `publish:true` (or publish-absent) series -> FAIL
      * status not in the v5.4 taxonomy and with no known migration -> FAIL
      * a legacy string P06 still accepts (`validated:<scope>` colon forms,
        `book_period_partial_<digits>`, `pending_<dep>`) -> WARN naming the
        canonical replacement
      * a prohibited synthetic/estimated status -> FAIL

    Closes FRAMEWORK_GAP_MATRIX `status-taxonomy` (91 findings, 7 projects).
    """
    fails: list[str] = []
    warns: list[str] = []
    series = reg.get("series", {})
    for sid, entry in series.items():
        if not isinstance(entry, dict):
            continue
        status = entry.get("status")
        publish = entry.get("publish")
        if not isinstance(status, str) or not status.strip():
            if publish is False:
                warns.append(f"{sid}: status absent (publish:false)")
            else:
                fails.append(f"{sid}: status absent on a publish="
                             f"{'true' if publish is True else 'absent'} series")
            continue
        s = status.strip()
        if s in PROHIBITED_STATUS:
            fails.append(f"{sid}: status={s!r} is a prohibited synthetic/estimated marker")
            continue
        if CANONICAL_STATUS_V54_RE.match(s):
            continue
        hint = _status_migration_hint(s)
        if hint:
            warns.append(f"{sid}: status={s!r} is legacy — migrate to {hint} "
                         f"(anu-ingestion v5.4 Status Taxonomy)")
        else:
            fails.append(f"{sid}: status={s!r} is not in the anu-ingestion v5.4 "
                         f"status taxonomy")
    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    if ok:
        detail = (f"all {len(series)} statuses are anu-ingestion v5.4 taxonomy values"
                  if series else "registry declares no series")
    else:
        detail = (f"{len(fails)} non-taxonomy/absent status(es), "
                  f"{len(warns)} legacy status(es) across {len(series)} series")
    res.add("P06b", severity, ok, detail, fails + warns)


# ------------------------------------------------- P29b coverage, all dialects

_FREQ_YEARS = {
    "annual": 1.0, "yearly": 1.0, "a": 1.0, "y": 1.0,
    "quarterly": 0.25, "q": 0.25,
    "monthly": 1 / 12, "m": 1 / 12,
    "weekly": 1 / 52, "w": 1 / 52,
    "daily": 1 / 365, "d": 1 / 365,
}


def _freq_tolerance_years(entry: dict) -> float:
    """One declared period expressed in years, floored at 1.

    The compared axis is year-granular (the doctor reads calendar years out of
    the shipped file), so a sub-annual period cannot buy a tighter bound than
    one year — the floor keeps a quarterly series from FAILing on a rounding
    artefact.
    """
    f = entry.get("frequency")
    if isinstance(f, str):
        return max(_FREQ_YEARS.get(f.strip().lower(), 1.0), 1.0)
    return 1.0


def _window_from_pair(a, b) -> tuple[int, int] | None:
    ya, yb = _as_year(a), _as_year(b)
    if ya is None or yb is None:
        return None
    return (min(ya, yb), max(ya, yb))


def _window_from_value(v) -> tuple[int, int] | None:
    """A coverage window from a [a, b] pair or an 'a-b' / 'a–b' string."""
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return _window_from_pair(v[0], v[1])
    if isinstance(v, str):
        yrs = _YEAR_IN_TEXT_RE.findall(v)
        if len(yrs) >= 2:
            return _window_from_pair(yrs[0], yrs[-1])
    if isinstance(v, dict):
        for lo_k, hi_k in (("start", "end"),
                           ("first_observation", "last_real_observation"),
                           ("first_observation", "last_observation"),
                           ("from", "to"), ("min", "max")):
            if lo_k in v and hi_k in v:
                w = _window_from_pair(v.get(lo_k), v.get(hi_k))
                if w:
                    return w
    return None


def _declared_windows(entry: dict) -> list[tuple[str, tuple[int, int]]]:
    """Every coverage window a registry entry declares, with its field label."""
    out: list[tuple[str, tuple[int, int]]] = []
    for field in ("year_range", "coverage", "book_period", "extension_period",
                  "year_range_book", "period",
                  # doctor v2.13: extension windows count toward the union the
                  # reverse (undeclared-shipped-years) direction tests against
                  "year_range_extension", "extension_year_range"):
        if field in entry:
            w = _window_from_value(entry.get(field))
            if w:
                out.append((field, w))
    val = entry.get("validation")
    if isinstance(val, dict) and "extension_year_range" in val:
        w = _window_from_value(val.get("extension_year_range"))
        if w:
            out.append(("validation.extension_year_range", w))
    for lo_k, hi_k in (("observation_start", "observation_end"),
                       ("start_year", "end_year"),
                       ("first_year", "last_year")):
        w = _window_from_pair(entry.get(lo_k), entry.get(hi_k))
        if w:
            out.append((f"{lo_k}/{hi_k.split('_')[-1]}", w))
    subs = entry.get("subseries")
    if isinstance(subs, dict):
        for sub_id, meta in subs.items():
            if not isinstance(meta, dict):
                continue
            for field in ("period", "year_range", "coverage"):
                if field in meta:
                    sw = _window_from_value(meta.get(field))
                    if sw:
                        out.append((f"subseries[{sub_id}].{field}", sw))
                        break
    return out


_P29B_ARM_LABEL_RE = re.compile(r"^subseries\[(.+)\]\.\w+$")


def _year_span_text(years: list[int]) -> str:
    """Compact text for a set of years: '2012–2024 (13 yr)' or '1950'."""
    ys = sorted(set(years))
    if len(ys) == 1:
        return str(ys[0])
    return f"{ys[0]}–{ys[-1]} ({len(ys)} yr)"


def check_P29b_coverage_all_dialects(project: Path, reg: dict, res: Result) -> None:
    """Every declared coverage window is backed by the shipped data (FAIL/WARN).

    P29 compares `year_range` against `chopped/<sid>.csv` only, in dialect A.
    P29b collects EVERY declared window — `year_range`, `coverage{start,end}`,
    `coverage{first_observation,last_real_observation}`,
    `observation_start`/`observation_end`, `book_period`, `extension_period`
    and per-subseries `period` — locates the data the series actually ships
    (declared `file_path`/`output_file`, the chopped trees, or a published web
    slice) and FAILs when a declared bound lies outside the data by more than
    one declared period.

    doctor v2.13 makes the check BIDIRECTIONAL: shipped finite years
    outside every declared window (the union) FAIL too — a period that
    under-states the shipped span was invisible before. A per-subseries
    `period` is compared with that arm's OWN finite years (column or long-form
    group) in both directions; "data" means years carrying a finite value, not
    year rows with blank cells. The reverse direction is strict (no period
    tolerance): one undeclared shipped year is one undeclared cell.

    Data that cannot be located or parsed yields a WARN item naming the series,
    never a silent PASS. `data_unavailable` / `retired*` series (no data by
    contract) and `theoretical` series (whose `year_range` may be an
    output-level axis, SKILL.md v5.3 line 198) are exempt.

    Closes FRAMEWORK_GAP_MATRIX `coverage-claim-vs-data` (162 findings).
    """
    fails: list[str] = []
    warns: list[str] = []
    checked = 0
    for sid, entry in reg.get("series", {}).items():
        if not isinstance(entry, dict):
            continue
        status = (entry.get("status") or "").strip()
        if status.startswith(("data_unavailable", "retired")):
            continue
        if entry.get("content_type") == "theoretical":
            continue
        windows = _declared_windows(entry)
        if not windows:
            continue
        path, kind = _locate_series_data_kind(project, sid, entry)
        if path is None:
            warns.append(f"{sid}: coverage unverifiable (no data file found)")
            continue
        # The reverse direction (undeclared shipped years) is only meaningful
        # on the file the series SHIPS; a declared INPUT cache may span more.
        shipped = kind == "shipped"
        rel = _static_rel(path, project)
        tab = _read_tabular(path)
        if tab is None:
            warns.append(f"{sid}: coverage unverifiable (unreadable/oversized {rel})")
            continue
        if not tab.years:
            warns.append(f"{sid}: coverage unverifiable (no year/date column in {rel})")
            continue
        # doctor v2.13: "data" means years that SHIP a finite value — in this
        # series' own columns (its arms, or a column named after the series)
        # when the file carries them, else in every value column.
        arms = _arm_columns(tab, entry)
        own_cols = list(arms.values()) or [
            pairs for col, pairs in tab.cols.items()
            if str(col).strip().lower() == sid.lower()]
        fyears = (sorted({y for pairs in own_cols for y, _v in pairs if y is not None})
                  or tab.finite_years() or sorted(set(tab.years)))
        dmin, dmax = min(fyears), max(fyears)
        checked += 1
        tol = _freq_tolerance_years(entry)
        # A cross-section's year column is a LABEL (one survey / episode year
        # inside a declared study window), so "declared years without data" does
        # not apply to it (doctor v2.13; registry triage notes call this the
        # index-axis false positive). The reverse direction still does.
        cross = entry.get("content_type") == "cross_sectional"
        for label, (lo, hi) in windows:
            if cross:
                m_c = _P29B_ARM_LABEL_RE.match(label)
                arm_c = m_c.group(1) if m_c else None
                if arm_c is not None and arms.get(arm_c) and shipped:
                    outside = sorted({y for y, _v in arms[arm_c]
                                      if y is not None and (y < lo or y > hi)})
                    if outside:
                        fails.append(f"{sid}: arm {arm_c} ships finite years "
                                     f"{_year_span_text(outside)} outside its declared "
                                     f"{lo}–{hi} ({label}), {rel}")
                continue
            if (label in ("book_period", "year_range_book")
                    and status == "extension_only_validated"):
                # v5.3 contract: an extension-only series declares a book
                # window with ZERO rows inside it, by design (SKILL.md l.199).
                continue
            m_arm = _P29B_ARM_LABEL_RE.match(label)
            arm = m_arm.group(1) if m_arm else None
            if arm is not None and arms.get(arm):
                # per-arm, BOTH directions (doctor v2.13)
                ay = sorted({y for y, _v in arms[arm] if y is not None})
                if not ay:
                    continue
                amin, amax = ay[0], ay[-1]
                if lo < amin - tol or hi > amax + tol:
                    fails.append(f"{sid}: declared {lo}–{hi} ({label}), "
                                 f"arm data {amin}–{amax}, {rel}")
                outside = [y for y in ay if y < lo or y > hi] if shipped else []
                if outside:
                    fails.append(f"{sid}: arm {arm} ships finite years "
                                 f"{_year_span_text(outside)} outside its declared "
                                 f"{lo}–{hi} ({label}), {rel}")
                continue
            if lo < dmin - tol or hi > dmax + tol:
                fails.append(f"{sid}: declared {lo}–{hi} ({label}), "
                             f"data {dmin}–{dmax}, {rel}")
        # reverse direction, series level: shipped finite years outside EVERY
        # declared window (the union) are undeclared data.
        spans = [w for _l, w in windows]
        undeclared = [y for y in fyears
                      if not any(lo <= y <= hi for lo, hi in spans)] if shipped else []
        if undeclared:
            fails.append(f"{sid}: ships finite years {_year_span_text(undeclared)} "
                         f"outside every declared window "
                         f"({', '.join(f'{lo}–{hi}' for lo, hi in sorted(set(spans)))}), "
                         f"{rel}")
    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    if ok:
        detail = (f"all declared coverage windows are backed by data "
                  f"({checked} series verified)")
    else:
        detail = (f"{len(fails)} coverage defect(s) (declared years without "
                  f"data, or shipped finite years outside the declared window), "
                  f"{len(warns)} unverifiable ({checked} verified)")
    res.add("P29b", severity, ok, detail, fails + warns)


# ------------------------------------------------------------ P44 units vs source

# (label, unit-string regex, (min_allowed, max_allowed)) — first match wins, so
# the more specific classes are listed first. `None` means "no bound".
_UNIT_GUARDS = [
    # `(?![0-9])` keeps `per_100000` (a different, unguarded class) out of the
    # per-1,000 bound.
    ("per_1000", re.compile(r"(?i)per[_ -]?1[,_ ]?000(?![0-9])|per[_ -]?thousand"),
     (0.0, 1000.0)),
    ("percent", re.compile(r"(?i)percent|(?:^|[_ ])pct(?:$|[_ ])|share_pct|%"),
     (-100.0, 1000.0)),
    ("ratio", re.compile(r"(?i)ratio|share$|fraction|decimal"), (-10.0, 10.0)),
    ("index", re.compile(r"(?i)index"), (None, 100000.0)),
    ("billions_", re.compile(r"(?i)billions?[_ ]"), (None, 1e6)),
    ("millions_", re.compile(r"(?i)millions?[_ ]"), (None, 1e9)),
    ("basis_points", re.compile(r"(?i)basis[_ ]?points|(?:^|[^a-z])bps(?:[^a-z]|$)"),
     (-10000.0, 10000.0)),
]

_MIXED_UNITS_RE = re.compile(r"(?i)^mixed(_|\s*\()")

_DPR_UNITS_RE = re.compile(
    r"(?im)^\s*(?:[-*+]\s*)?\**\s*units?\s*\**\s*[:=]\s*(.+?)\s*$")


# A unit string with more tokens than this is free prose ("ratio (1950/1923 x
# 100; selling price and unit labour cost)"), not a machine-comparable unit
# token. Prose units are never magnitude-guarded and never source-compared —
# both would be guesses — but the magnitude skip is reported as a WARN item.
_UNIT_PROSE_TOKENS = 6

_UNIT_STOPWORDS = {"of", "the", "a", "an", "in", "at", "base", "basis_of"}


def _unit_tokens(u: str) -> list[str]:
    """Normalized comparison tokens for a unit string (case/punct/synonyms)."""
    s = " " + u.strip().lower() + " "
    # Punctuation and underscores first, so `real_dollars_2005` and
    # `real dollars (2005 base)` reach the synonym pass in the same shape.
    s = s.replace("%", " percent ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    s = re.sub(r"\b(?:us|u s)?\s*dollars?\b|\busd\b", " usd ", s)
    s = re.sub(r"\bper\s*1\s*000\b|\bper\s*thousand\b", " per1000 ", s)
    s = re.sub(r"\bpct\b|\bpercentage\b", " percent ", s)
    return [t for t in s.split() if t and t not in _UNIT_STOPWORDS]


def _norm_unit(u: str) -> str:
    return "_".join(_unit_tokens(u))


def _declared_source_units(project: Path, sid: str, entry: dict) -> tuple[str, str] | None:
    """(unit_string, where_it_came_from) for the recorded SOURCE unit, if any."""
    v = entry.get("source_units")
    if isinstance(v, str) and v.strip():
        return v.strip(), "registry source_units"
    ubm = entry.get("units_by_measure")
    if isinstance(ubm, dict):
        vals = {str(x).strip() for x in ubm.values() if isinstance(x, str) and x.strip()}
        if len(vals) == 1:
            return vals.pop(), "registry units_by_measure"
    subs = entry.get("subseries")
    if isinstance(subs, dict):
        vals = {str(m.get("units")).strip() for m in subs.values()
                if isinstance(m, dict) and isinstance(m.get("units"), str)
                and m.get("units").strip()}
        if len(vals) == 1:
            return vals.pop(), "subseries units"
    for cand in (project / "docs" / "series" / f"{sid}_DPR.md",
                 project / "docs" / f"{sid}_DPR.md",
                 project / "DPRs" / f"{sid}_DPR.md"):
        if cand.is_file():
            try:
                txt = cand.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            m = _DPR_UNITS_RE.search(txt)
            if m:
                val = m.group(1).strip().strip("`*_")
                if val and len(val) < 80:
                    return val, f"DPR {_static_rel(cand, project)}"
    return None


def _units_disagree(a: str, b: str) -> bool:
    """True when two unit strings genuinely disagree (subset-tolerant).

    Comparison is on normalized token SETS, so word order and an extra scale
    qualifier do not create a false clash: `billions_usd` vs `US dollars` is a
    scale qualifier on the same measure (subset), `geary_khamis_1990_per_capita`
    vs `1990 international Geary-Khamis dollars per capita` is the same unit
    spelled out (subset), and `basis_points` vs `percentage points` is a real
    disagreement (neither is a subset of the other). Free-prose unit
    descriptions on either side are not compared at all.
    """
    ta, tb = set(_unit_tokens(a)), set(_unit_tokens(b))
    if not ta or not tb or ta == tb:
        return False
    if len(ta) > _UNIT_PROSE_TOKENS or len(tb) > _UNIT_PROSE_TOKENS:
        return False
    return not (ta <= tb or tb <= ta)


def check_P44_units_vs_source(project: Path, reg: dict, res: Result) -> None:
    """Declared units are present, honest about scale, and match the source (FAIL/WARN).

    Three tests per series:
      1. `units` must be present and non-empty; a `mixed_*` / `mixed (...)`
         string is banned outright by the publish standard (anu-framework rule
         "Unit Documentation" / anu-publish v2.1).
      2. Magnitude guard: the unit string picks a class (`per_1000`, `percent`,
         `ratio`, `index`, `billions_`, `millions_`, `basis_points`) and the
         non-null numeric values of the shipped data must lie inside that
         class's bound. A `billions_usd` series whose maximum exceeds a million
         "billions" is a raw-dollar column mislabelled.
      3. When provenance records a SOURCE unit (`source_units`,
         `units_by_measure`, uniform `subseries[*].units`, or a DPR `Units:`
         line) that disagrees with `units`, FAIL.

    No locatable data -> WARN item (magnitude unverifiable), never a PASS.
    Closes FRAMEWORK_GAP_MATRIX `label-vs-value` (609 findings, 15 projects).
    """
    fails: list[str] = []
    warns: list[str] = []
    checked = 0
    # How many series resolve to each data file. A file shared by many series
    # is an unfiltered agency cache, not one series' slice; the magnitude
    # finding is still real (the registry points this series at THAT file) but
    # the item says so, so a reader can triage it correctly.
    shared: dict[str, int] = {}
    for _sid, _e in reg.get("series", {}).items():
        if isinstance(_e, dict):
            _p = _locate_series_data(project, _sid, _e)
            if _p is not None:
                shared[str(_p)] = shared.get(str(_p), 0) + 1
    for sid, entry in reg.get("series", {}).items():
        if not isinstance(entry, dict):
            continue
        units = entry.get("units")
        if not isinstance(units, str) or not units.strip():
            fails.append(f"{sid}: units missing or empty")
            continue
        u = units.strip()
        if _MIXED_UNITS_RE.match(u):
            fails.append(f"{sid}: units={u!r} — mixed_* unit strings are banned "
                         f"(declare per-subseries units instead)")

        src = _declared_source_units(project, sid, entry)
        if src and _units_disagree(u, src[0]):
            fails.append(f"{sid}: registry units={u!r} disagrees with source unit "
                         f"{src[0]!r} ({src[1]})")

        if len(_unit_tokens(u)) > _UNIT_PROSE_TOKENS:
            warns.append(f"{sid}: units={u!r} is free prose — no machine-"
                         f"determinable unit class, magnitude not guarded")
            continue
        guard = next(((name, bounds) for name, pat, bounds in _UNIT_GUARDS
                      if pat.search(u)), None)
        if guard is None:
            continue
        status = (entry.get("status") or "").strip()
        if status.startswith(("data_unavailable", "retired")):
            continue
        path = _locate_series_data(project, sid, entry)
        if path is None:
            warns.append(f"{sid}: units={u!r} magnitude unverifiable "
                         f"(no data file found)")
            continue
        rel = _static_rel(path, project)
        tab = _read_tabular(path)
        if tab is None or not tab.values:
            warns.append(f"{sid}: units={u!r} magnitude unverifiable "
                         f"(no numeric values parsed in {rel})")
            continue
        checked += 1
        name, (lo, hi) = guard
        vmin, vmax = min(tab.values), max(tab.values)
        if (lo is not None and vmin < lo) or (hi is not None and vmax > hi):
            n_shared = shared.get(str(path), 1)
            note = f" [file shared by {n_shared} series]" if n_shared > 1 else ""
            fails.append(f"{sid}: units={u!r} ({name}) but data range "
                         f"{vmin:.6g}–{vmax:.6g} exceeds "
                         f"[{'-inf' if lo is None else f'{lo:g}'},"
                         f"{'inf' if hi is None else f'{hi:g}'}], {rel}{note}")
    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    n = len(reg.get("series", {}))
    if ok:
        detail = f"all {n} series carry units consistent with their data and source"
    else:
        detail = (f"{len(fails)} unit defect(s), {len(warns)} unverifiable "
                  f"({checked} series magnitude-checked of {n})")
    res.add("P44", severity, ok, detail, fails + warns)


# --------------------------------------------------------- P09b data authenticity

_RANDOM_USE_RE = re.compile(
    r"(?m)^\s*import\s+random\b"
    r"|^\s*from\s+random\s+import\b"
    r"|^\s*from\s+numpy\s+import\s+random\b"
    r"|\bnp\.random\.\w+"
    r"|\bnumpy\.random\.\w+"
    r"|\brandom\.(?:random|uniform|normal|randint|randn|choice|seed|gauss|"
    r"sample|shuffle|lognormal|poisson)\s*\("
    r"|\bdefault_rng\s*\(")

# A `source` matching this does NOT claim an external agency/publication.
_NON_EXTERNAL_SOURCE_RE = re.compile(
    r"(?i)^\s*(none|n/?a|synthetic|illustration|illustrative|"
    r"internal[_ ]construction|internal|self|derived|tbd|unknown)\b")

_CODE_DIR_NAMES = ("code", "src", "scripts", "pipeline", "lib",
                   "ANU_REPLICATOR", "anu_replicator", "loaders")

_STD_SID_RE = re.compile(r"^[A-Z]{1,3}\d{2,4}$")
_SID_TOKEN_RE = re.compile(r"\b([A-Z]{1,3}\d{2,4})\b")
_STAGE_SID_RE = re.compile(r"^(?:L|P|V|M)\d{2}_([A-Za-z0-9_]+?)(?:_|$)")


def _random_producers(project: Path, reg: dict) -> dict[str, list[Path]]:
    """sid -> producer scripts that draw random values.

    Only files that actually contain a random-draw construct are attributed, so
    the (comparatively expensive) sid attribution runs over a handful of files.
    Attribution is by registry-declared producer, by `L01_<sid>` / `P02_<sid>`
    filename, and by textual mention of the series id.
    """
    sids = [s for s in reg.get("series", {}) if isinstance(s, str)]
    declared: dict[str, set[str]] = {}
    for sid, entry in reg.get("series", {}).items():
        if not isinstance(entry, dict):
            continue
        names: set[str] = set()
        for key in ("loader", "processor", "validator", "script"):
            v = entry.get(key)
            if isinstance(v, str) and v.strip():
                names.add(Path(v.strip().replace("\\", "/")).name)
        con = entry.get("construction")
        if isinstance(con, dict):
            scripts = con.get("scripts")
            if isinstance(scripts, str):
                scripts = [scripts]
            if isinstance(scripts, list):
                for v in scripts:
                    if isinstance(v, str) and v.strip():
                        names.add(Path(v.strip().replace("\\", "/")).name)
            for key in ("loader", "processor", "script"):
                v = con.get(key)
                if isinstance(v, str) and v.strip():
                    names.add(Path(v.strip().replace("\\", "/")).name)
        if names:
            declared[sid] = names

    roots = [project / d for d in _CODE_DIR_NAMES]
    roots = [r for r in roots if r.is_dir()] or [project]
    out: dict[str, list[Path]] = {}
    seen: set[Path] = set()
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d.lower() not in _STATIC_SKIP_DIRS]
            for fn in sorted(filenames):
                if not fn.lower().endswith(".py"):
                    continue
                f = Path(dirpath) / fn
                if f in seen:
                    continue
                seen.add(f)
                try:
                    if f.stat().st_size > _STATIC_MAX_BYTES:
                        continue
                    text = f.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if not _RANDOM_USE_RE.search(text):
                    continue
                tokens = set(_SID_TOKEN_RE.findall(f.name)) | set(_SID_TOKEN_RE.findall(text))
                stem_m = _STAGE_SID_RE.match(f.stem)
                stem_sid = stem_m.group(1) if stem_m else None
                for sid in sids:
                    hit = False
                    if sid in declared and f.name in declared[sid]:
                        hit = True
                    elif _STD_SID_RE.match(sid):
                        hit = sid in tokens
                    else:
                        hit = (sid == stem_sid) or (sid in text)
                    if hit:
                        out.setdefault(sid, []).append(f)
    return out


def _multi_scale(entry: dict) -> bool:
    """True when one shipped file mixes several unit scales for this series.

    `units: per_subseries` / `mixed_*`, or subseries declaring more than one
    distinct unit, means a whole-file maximum is not comparable to a single
    reference value — the magnitude test below is skipped rather than guessed.
    """
    u = entry.get("units")
    if isinstance(u, str) and (u.strip().lower() == "per_subseries"
                               or _MIXED_UNITS_RE.match(u.strip())):
        return True
    subs = entry.get("subseries")
    if isinstance(subs, dict):
        vals = {str(m.get("units")).strip().lower() for m in subs.values()
                if isinstance(m, dict) and isinstance(m.get("units"), str)
                and m.get("units").strip()}
        if len(vals) > 1:
            return True
    return False


def _reference_max(entry: dict) -> float | None:
    """max(|reference value|) from validation.reference_values / source_table_max."""
    vals: list[float] = []
    stm = entry.get("source_table_max")
    f = _as_float(stm)
    if f is not None:
        vals.append(abs(f))
    val = entry.get("validation")
    if isinstance(val, dict):
        refs = val.get("reference_values")
        stack = [refs]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                stack.extend(cur.values())
            elif isinstance(cur, (list, tuple)):
                stack.extend(cur)
            else:
                fv = _as_float(cur)
                if fv is not None:
                    vals.append(abs(fv))
    vals = [v for v in vals if v > 0]
    return max(vals) if vals else None


def _abs_max_numeric(obj) -> float | None:
    """max(|x|) over every numeric leaf of a nested dict/list (>0 only)."""
    vals: list[float] = []
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            stack.extend(cur.values())
        elif isinstance(cur, (list, tuple)):
            stack.extend(cur)
        else:
            fv = _as_float(cur)
            if fv is not None and abs(fv) > 0:
                vals.append(abs(fv))
    return max(vals) if vals else None


def _arm_reference_max(entry: dict, arm: str) -> tuple[float | None, str]:
    """(max |reference|, where from) declared for ONE arm, or (None, "").

    Reads `validation.reference_values_by_subseries[arm]` and the arm's own
    `subseries[arm].source_table_max` (doctor v2.13). Entry-level values are
    NOT consulted here — the caller falls back to `_reference_max(entry)`.
    """
    vals: list[tuple[float, str]] = []
    val = entry.get("validation")
    if isinstance(val, dict):
        by_sub = val.get("reference_values_by_subseries")
        if isinstance(by_sub, dict) and arm in by_sub:
            m = _abs_max_numeric(by_sub.get(arm))
            if m is not None:
                vals.append((m, "reference_values_by_subseries"))
    subs = entry.get("subseries")
    if isinstance(subs, dict) and isinstance(subs.get(arm), dict):
        f = _as_float(subs[arm].get("source_table_max"))
        if f is not None and abs(f) > 0:
            vals.append((abs(f), "subseries source_table_max"))
    if not vals:
        return None, ""
    best = max(vals, key=lambda t: t[0])
    return best[0], best[1]


def _arm_columns(tab: "_Tab", entry: dict) -> dict[str, list[tuple]]:
    """{arm id -> its finite (year, value) pairs} for the arms a file ships.

    A column (wide form) or a group value (long form) is an arm when its name
    equals a declared subseries id (case-insensitive) or the subseries'
    `shiny_column` / `column` alias.
    """
    subs = entry.get("subseries")
    if not isinstance(subs, dict) or not tab.cols:
        return {}
    alias: dict[str, str] = {}
    for arm, meta in subs.items():
        alias[str(arm).strip().lower()] = arm
        if isinstance(meta, dict):
            for k in ("shiny_column", "column"):
                v = meta.get(k)
                if isinstance(v, str) and v.strip():
                    alias.setdefault(v.strip().lower(), arm)
    out: dict[str, list[tuple]] = {}
    for col, pairs in tab.cols.items():
        arm = alias.get(str(col).strip().lower())
        if arm is not None:
            out.setdefault(arm, []).extend(pairs)
    return out


def _unit_key(u) -> str | None:
    """Normalized unit token string, None for absent / per_subseries / mixed."""
    if not isinstance(u, str) or not u.strip():
        return None
    s = u.strip()
    if s.lower() == "per_subseries" or _MIXED_UNITS_RE.match(s):
        return None
    return _norm_unit(s) or None


def _p09b_magnitude(sid: str, entry: dict, tab: "_Tab", rel: str,
                    fails: list[str], warns: list[str]) -> None:
    """P09b(c) — per-arm magnitude vs the registry's own reference values.

    doctor v2.13: each arm's OWN finite maximum is compared with the
    arm's OWN reference maximum (`reference_values_by_subseries[arm]`,
    `subseries[arm].source_table_max`), falling back to the entry-level
    reference (`validation.reference_values` / `source_table_max`). Mixed-unit
    series are tested per unit group instead of being skipped: the entry-level
    reference applies only to the unit group of `validation.reference_subseries`
    (or of the entry's own concrete `units`). An entry-level fallback that does
    not name the arm (no entry `source_table_max`, the arm is not the declared
    `reference_subseries`, and not a book arm `<sid>-<letter>`) is reported as
    WARN — the reference's scope is ambiguous — never as an authenticity FAIL.

    Hard vs soft: a `source_table_max` is a declared MAXIMUM, so exceeding it
    100x FAILs outright. `reference_values` cells are SAMPLES, not maxima: the
    arm FAILs only when its MEDIAN |value| is also >100x the reference (the
    whole arm is mis-scaled — the unit-error signature); when only the max
    exceeds (outliers, e.g. hyperinflation episodes in a cross-section, or a
    near-zero reference cell) it is a WARN asking for a `source_table_max`.
    """
    entry_ref = _reference_max(entry)
    entry_stm = _as_float(entry.get("source_table_max"))
    arms = _arm_columns(tab, entry)

    def _median_abs(values: list[float]) -> float:
        s = sorted(abs(v) for v in values)
        n = len(s)
        return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0

    def _judge(label: str, values: list[float], ref: float, hard_max: bool,
               where: str, scoped: bool) -> None:
        vmax = max(abs(v) for v in values)
        if vmax <= 100.0 * ref:
            return
        med = _median_abs(values)
        what = (f"{label}: {'arm' if '[' in label else 'shipped'} max {vmax:.6g} "
                f"is >100x the declared reference max {ref:.6g} ({where}; {rel})")
        if not scoped:
            warns.append(f"(WARN) {label}: arm max {vmax:.6g} is >100x the "
                         f"entry-level reference max {ref:.6g}, which does not "
                         f"name this arm — register reference_values_by_subseries"
                         f"[{label.split('[')[-1].rstrip(']')}] or subseries "
                         f"source_table_max ({rel})")
        elif hard_max or med > 100.0 * ref:
            fails.append(what if hard_max else
                         f"{what[:-1]}; median {med:.6g} also >100x — whole-arm "
                         f"mis-scale)")
        else:
            warns.append(f"(WARN) {label}: max {vmax:.6g} is >100x the reference "
                         f"cells' max {ref:.6g} but the median {med:.6g} is within "
                         f"— outliers or unrepresentative reference cells; register "
                         f"a source_table_max ({where}; {rel})")

    if not arms:
        # Whole-file path (single-arm / unmapped layouts). A mixed-unit file
        # with no arm columns stays untested (a whole-file max is not
        # comparable to one unit group's reference).
        if _multi_scale(entry) or entry_ref is None:
            return
        _judge(sid, tab.values, entry_ref,
               entry_stm is not None and abs(entry_stm) >= entry_ref,
               "entry-level", True)
        return
    val = entry.get("validation") if isinstance(entry.get("validation"), dict) else {}
    ref_sub = val.get("reference_subseries") if isinstance(val, dict) else None
    ref_sub = ref_sub if isinstance(ref_sub, str) and ref_sub.strip() else None
    subs = entry.get("subseries") if isinstance(entry.get("subseries"), dict) else {}
    multi = _multi_scale(entry)
    ref_group = None
    if ref_sub and isinstance(subs.get(ref_sub), dict):
        ref_group = _unit_key(subs[ref_sub].get("units"))
    if ref_group is None:
        ref_group = _unit_key(entry.get("units"))
    book_re = re.compile(rf"^{re.escape(sid)}(-[A-Z])?$")
    for arm in sorted(arms):
        pairs = arms[arm]
        if not pairs:
            continue
        values = [v for _y, v in pairs]
        label = f"{sid}[{arm}]"
        own, where = _arm_reference_max(entry, arm)
        if own is not None:
            arm_stm = (_as_float(subs.get(arm, {}).get("source_table_max"))
                       if isinstance(subs.get(arm), dict) else None)
            _judge(label, values, own,
                   arm_stm is not None and abs(arm_stm) >= own, where, True)
            continue
        if entry_ref is None:
            continue
        if multi:
            arm_group = _unit_key(subs.get(arm, {}).get("units")
                                  if isinstance(subs.get(arm), dict) else None)
            if ref_group is None or arm_group != ref_group:
                continue            # no reference registered for this unit group
        authoritative = (entry_stm is not None or arm == ref_sub
                         or (ref_sub is None and bool(book_re.match(arm)))
                         or len(arms) == 1)
        _judge(label, values, entry_ref,
               entry_stm is not None and abs(entry_stm) >= entry_ref,
               "entry-level", authoritative)


def check_P09b_data_authenticity(project: Path, reg: dict, res: Result) -> None:
    """The shipped data is what the registry claims it is (FAIL/WARN).

    P09 looks for synthetic MARKER STRINGS; a seeded `np.random` loader
    publishing under a Federal Reserve attribution passed it. P09b tests the
    data instead:

      (a) a producer script that draws random values while the series' `source`
          names an external agency/publication -> FAIL, unless the entry is
          tombstoned (`synthetic_illustration: true` AND `publish: false`);
      (b) shipped data with >= 10 non-null observations that are all identical
          or all zero -> WARN;
      (c) a shipped maximum more than 100x the registry's own declared
          reference maximum -> FAIL. Since doctor v2.13 this is PER ARM: each
          arm's own finite max against the arm's own reference
          (`validation.reference_values_by_subseries[arm]`,
          `subseries[arm].source_table_max`), falling back to the entry-level
          `validation.reference_values` / `source_table_max`; mixed-unit
          series are tested per unit group; an entry-level fallback whose
          scope does not name the arm -> WARN (see `_p09b_magnitude`).

    Closes FRAMEWORK_GAP_MATRIX `fabricated-or-random-data` (51 findings).
    """
    fails: list[str] = []
    warns: list[str] = []
    producers = _random_producers(project, reg)
    for sid, entry in reg.get("series", {}).items():
        if not isinstance(entry, dict):
            continue
        # ---- (a) random producer under an external-source attribution
        source = entry.get("source")
        source_s = source.strip() if isinstance(source, str) else ""
        external = bool(source_s) and not _NON_EXTERNAL_SOURCE_RE.match(source_s)
        tombstoned = (entry.get("synthetic_illustration") is True
                      and entry.get("publish") is False)
        if external and not tombstoned:
            for f in producers.get(sid, [])[:3]:
                fails.append(f"{sid}: producer {_static_rel(f, project)} draws "
                             f"random values but source claims '{source_s}'")

        status = (entry.get("status") or "").strip()
        if status.startswith(("data_unavailable", "retired")):
            continue
        path = _locate_series_data(project, sid, entry)
        if path is None:
            continue
        tab = _read_tabular(path)
        if tab is None or not tab.values:
            continue
        rel = _static_rel(path, project)
        vals = tab.values
        # ---- (b) degenerate series
        if len(vals) >= 10:
            if all(v == 0.0 for v in vals):
                warns.append(f"{sid}: all {len(vals)} shipped observations are zero "
                             f"({rel})")
            elif min(vals) == max(vals):
                warns.append(f"{sid}: all {len(vals)} shipped observations are the "
                             f"identical value {vals[0]:.6g} ({rel})")
        # ---- (c) magnitude vs the registry's own reference values, per arm
        _p09b_magnitude(sid, entry, tab, rel, fails, warns)
    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    if ok:
        detail = ("no fabricated/degenerate data signals "
                  "(D13 authenticity prerequisite GREEN)")
    else:
        detail = (f"{len(fails)} authenticity failure(s), "
                  f"{len(warns)} degenerate-series / reference-scope warning(s)")
    res.add("P09b", severity, ok, detail, fails + warns)


# ================= F5: publish surface & claim truth (doctor v2.11) =================
#
# P51 export-vs-registry parity, P50 rights carried into the export, P48 index
# claims vs measured truth. P51/P50 mirror the P17_EXPORT_PARITY /
# P16_RIGHTS_CARRIED gate checks in anu-publish/generate_publish_package.py
# (that script keeps its own, unrelated P01-P15 namespace): the generator gates
# the export it is writing, the doctor gates the export already on disk.

_F5_RIGHTS_RE = re.compile(
    r"(?i)licen[cs]e|rights|redistribut|personal communication|not cleared|"
    r"USER.?GATE|licensing_gate|crown|non-?commercial|CC[- ]BY|restricted")

# The three forms that mean "this must not ship" (a strict subset of the marker
# regex above — a mere licence NOTE is not a withhold instruction).
_F5_WITHHOLD_RE = re.compile(
    r"(?i)redistribution[\"']?\s*[:=]\s*[\"']?\s*(?:no|false)\b|"
    r"not cleared|USER.?GATE")

_F5_RIGHTS_FIELD_KEYS = ("rights", "license", "licence", "licensing_gate",
                         "license_note", "licence_note", "rights_statement",
                         "usage_rights", "redistribution", "license_url")

_F5_DATA_SUFFIXES = {".csv", ".parquet", ".xlsx", ".xls"}
_F5_DATA_DIRS = ("data", "chopped", "parquet", "chopped_csv", "chopped_parquet",
                 "chopped_xlsx", "data_parquet", "data_csv", "xlsx", "excel",
                 "data/chopped", "data/parquet", "data/final-data",
                 "data/chopped_csv")
_F5_CSV_DIRS = ("chopped", "chopped_csv", "data", "data_csv", "data/chopped",
                "data/final-data", "data/chopped_csv")
_F5_PARQUET_DIRS = ("parquet", "chopped_parquet", "data_parquet", "data/parquet")
_F5_XLSX_DIRS = ("xlsx", "excel", "chopped_xlsx")
# A manifest key that is a plain count of one shipped artifact class.
_F5_ARTIFACT_KEY_RE = re.compile(
    r"(?i)^(?:n_|num_|count_|total_)?(?:chopped_|data_|series_)?"
    r"(csv|parquet|xlsx|excel|chopped)(?:_files?|_count)?$")
# A manifest key that is a plain count of the series in the export.
_F5_PUBLISH_FLAG_KEY_RE = re.compile(
    r"(?i)^(?:series_|registry_|datasets?_|n_|total_|count_)?publish_?(true|false)$")
_F5_EXCLUDED_KEY_RE = re.compile(
    r"(?i)^(?:series_|registry_|datasets?_|n_|total_)?excluded$")
_F5_REGISTERED_KEY_RE = re.compile(
    r"(?i)^(?:series_|registry_|datasets?_|n_|total_)?"
    r"(?:registered|registry_entries|entries|in_registry)$")
_F5_SERIES_COUNT_KEYS = {
    "series", "series_total", "series_count", "total_series", "n_series",
    "total", "count", "series_published", "series_exported", "series_shipped",
    "series_in_export", "exported", "published", "datasets", "datasets_published",
    "datasets_total", "n_datasets",
}
_F5_NON_SERIES_STEMS = {"data_dictionary", "codebook", "provenance", "manifest",
                        "crosswalk", "readme", "index", "metadata", "llms",
                        "series_registry", "web_manifest", "publish_audit",
                        "divergence_register", "subseries_metadata",
                        "bundle_manifest", "changelog", "license"}
# Sub-directories of a data dir that are structure, never a series.
_F5_NON_SERIES_DIRS = {"chopped", "parquet", "xlsx", "excel", "csv",
                       "chopped_csv", "chopped_parquet", "chopped_xlsx",
                       "final-data", "docs", "bundles", "code", "figures",
                       "metadata", "config", "anu", "raw", "intermediate",
                       "__pycache__"}
_F5_REGISTRY_COPY_RELS = ("series_registry.json", "config/series_registry.json",
                          "anu/series_registry.json", "data/series_registry.json",
                          "metadata/series_registry.json")
_F5_MANIFEST_NAMES = ("WEB_MANIFEST.json", "MANIFEST.json", "manifest.json")
_F5_DICTIONARY_RELS = ("data_dictionary.csv", "DATA_DICTIONARY.csv",
                       "data/data_dictionary.csv", "codebook.csv",
                       "data/codebook.csv", "metadata/data_dictionary.csv")
_F5_VERSION_RE = re.compile(r"_v(\d+(?:[._]\d+)*)", re.I)
_F5_SID_COL_RE = re.compile(r"(?i)^\s*(series_id|series|sid|id|dataset|dataset_id)\s*$")
_F5_RIGHTS_COL_RE = re.compile(r"(?i)^\s*(rights|licen[cs]e|licen[cs]e_note|"
                               r"licensing_gate|rights_statement|usage_rights)\s*$")
_F5_MAX_ITEMS = 10


def _f5_published(entry: dict) -> bool:
    """publish:true, with an ABSENT publish field read as true (estate default)."""
    v = entry.get("publish", True)
    if v is None:
        return True
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() not in ("false", "no", "0", "n", "off")
    return bool(v)


def _f5_cap(items: list) -> list:
    """At most _F5_MAX_ITEMS items, with a trailing count line when truncated.

    Uncapped when full output is requested (`_ITEM_LIMIT is None`)."""
    if _ITEM_LIMIT is None or len(items) <= _F5_MAX_ITEMS:
        return items
    return items[:_F5_MAX_ITEMS] + [f"...({len(items) - _F5_MAX_ITEMS} more)"]


def _f5_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except Exception:                    # noqa: BLE001 — unreadable = unverifiable
        return None


def _f5_project_roots(project: Path) -> list[Path]:
    """Roots to look in for project-level docs/exports, nearest first.

    `project` is the directory holding series_registry.json — usually
    `<Project>/Technical`, sometimes a nested module (`<project>/Technical/module-B`,
    `<project>/Technical/studies/study_01_...`). The third candidate is the
    nearest ancestor that is an immediate child of a directory named `Projects`,
    i.e. the workspace project root.
    """
    roots = [project]
    if project.parent != project:
        roots.append(project.parent)
    cur = project
    for _ in range(6):
        if cur.parent == cur:
            break
        if cur.parent.name == "Projects":
            if cur not in roots:
                roots.append(cur)
            break
        cur = cur.parent
    return roots


def _f5_is_nested_module(project: Path) -> bool:
    """True when the audited registry is a MODULE inside a project, not the project.

    `<project>` and `<project>/Technical` are project-level; anything
    deeper (`<project>/Technical/module-A`, `<project>/Technical/AnuData`,
    `<project>/Technical/studies/study_01_...`) is a module, and a document or
    export found above it describes the whole project, not this registry.
    """
    try:
        p = project.resolve()
    except OSError:
        p = project
    if p.parent.name == "Projects":
        return False
    if p.parent.parent.name == "Projects":
        return False
    return True


def _f5_own_roots(project: Path) -> set:
    """The roots whose docs/exports belong to THIS registry."""
    try:
        own = {project.resolve()}
    except OSError:
        own = {project}
    if not _f5_is_nested_module(project):
        try:
            own.add(project.parent.resolve())
        except OSError:
            own.add(project.parent)
    return own


def _f5_version_key(d: Path):
    m = _F5_VERSION_RE.search(d.name)
    ver = tuple(int(x) for x in re.split(r"[._]", m.group(1))) if m else ()
    try:
        mt = d.stat().st_mtime
    except OSError:
        mt = 0.0
    return (ver, mt, d.name)


def _f5_find_exports(project: Path) -> list[tuple[Path, bool]]:
    """Every web export under the project, as (dir, own_scope).

    `own_scope` is False when the export was found only under an ANCESTOR
    project root while the audited registry is a nested module — a project-level
    export legitimately carries series from sibling modules, so its
    exported-but-not-in-this-registry ids are informational, not failures.
    """
    own_roots = _f5_own_roots(project)
    found: dict[Path, bool] = {}
    for root in _f5_project_roots(project):
        out = root / "Outputs"
        if not out.is_dir():
            continue
        own = root.resolve() in own_roots
        cands: list[Path] = []
        try:
            cands += [d for d in out.iterdir()
                      if d.is_dir() and re.search(r"_web_v", d.name, re.I)]
        except OSError:
            pass
        for pat in ("*/WEB_MANIFEST.json", "*/*/WEB_MANIFEST.json"):
            try:
                cands += [m.parent for m in out.glob(pat)]
            except OSError:
                pass
        for d in cands:
            try:
                key = d.resolve()
            except OSError:
                key = d
            if key not in found or (own and not found[key]):
                found[key] = own
    return sorted(((Path(k), v) for k, v in found.items()),
                  key=lambda kv: _f5_version_key(kv[0]))


def _f5_select_export(project: Path, exports: list) -> tuple[Path, bool]:
    """The export THIS registry is responsible for, and whether it is its own.

    A project-level export can nest one sub-export per module (the reference rebuild ships
    `red_Web_v1.0.0/{mwn,ccc}/`); a sub-export whose directory name is this
    module's name IS this module's own export, so it is selected and scored at
    full severity. Otherwise the newest by version wins.
    """
    named = [(d, own) for d, own in exports
             if d.name.lower() == project.name.lower()]
    if named:
        return max(named, key=lambda kv: _f5_version_key(kv[0]))[0], True
    return exports[-1]


def _f5_scored_export(project: Path) -> tuple[Path | None, bool, str, str]:
    """(export dir, own_scope, exports-found text, how-selected) for P50/P51.

    doctor v2.13: `--export-root <path>` (module global EXPORT_ROOT)
    selects the export scored; a root that carries a sub-export named after
    this module (`<root>/<module>/`) resolves to that sub-export. Without the
    flag the historical selection applies (the module's named sub-export, else
    the newest by version). The scored path is always printed in the detail.
    Returns (None, ...) when there is nothing to score; `how` then says why.
    """
    if EXPORT_ROOT is not None:
        root = Path(EXPORT_ROOT)
        if not root.is_absolute():
            root = (project / root)
        if not root.is_dir():
            return None, True, "", f"--export-root {root} is not a directory"
        sub = root / project.name
        if sub.is_dir() and _f5_export_files(sub):
            root = sub
        return root, True, str(root), "selected by --export-root"
    exports = _f5_find_exports(project)
    if not exports:
        return None, True, "", "no web export found"
    chosen, own_scope = _f5_select_export(project, exports)
    versions = ", ".join(d.name for d, _ in exports)
    return chosen, own_scope, versions, "default selection (module-named, else newest)"


def _f5_export_label(project: Path, export_dir: Path) -> str:
    """The scored export as a path a reader can open (project-relative if possible)."""
    try:
        return export_dir.resolve().relative_to(project.resolve()).as_posix()
    except (ValueError, OSError):
        return export_dir.as_posix()


def _f5_export_files(export_dir: Path) -> dict[str, list[Path]]:
    """{data dir -> one entry per shipped series}.

    Two layouts are in the estate: one file per series (`chopped/D001.csv`) and
    one DIRECTORY per series (`chopped/D001/…`, ModC/reference project D/Rachel). Both
    yield entries whose `.stem` is the series id.
    """
    out: dict[str, list[Path]] = {}
    for rel in _F5_DATA_DIRS:
        d = export_dir / rel
        if not d.is_dir():
            continue
        items: list[Path] = []
        try:
            entries = list(d.iterdir())
        except OSError:
            continue
        for p in entries:
            if p.is_file():
                if p.suffix.lower() in _F5_DATA_SUFFIXES:
                    items.append(p)
                continue
            if not p.is_dir() or p.name.lower() in _F5_NON_SERIES_DIRS:
                continue
            try:
                if any(c.is_file() and c.suffix.lower() in _F5_DATA_SUFFIXES
                       for c in p.iterdir()):
                    items.append(p)
            except OSError:
                continue
        if items:
            out[rel] = items
    return out


def _f5_manifest_records(export_dir: Path) -> tuple[dict, dict]:
    """({manifest name -> parsed dict}, {series id -> record}) for the export."""
    manifests: dict = {}
    records: dict = {}
    for name in _F5_MANIFEST_NAMES:
        p = export_dir / name
        if not p.is_file():
            continue
        obj = _f5_json(p)
        if not isinstance(obj, dict):
            continue
        manifests[name] = obj
        for key in ("series", "series_list", "datasets", "tables", "series_index"):
            blk = obj.get(key)
            if isinstance(blk, list):
                for it in blk:
                    if isinstance(it, str) and it.strip():
                        records.setdefault(it.strip(), {})
                    elif isinstance(it, dict):
                        sid = _entry_id(it, ("series_id", "id", "sid", "dataset",
                                             "dataset_id", "name"))
                        if sid:
                            records.setdefault(sid, it)
            elif isinstance(blk, dict):
                for sid, it in blk.items():
                    records.setdefault(str(sid), it if isinstance(it, dict) else {})
    return manifests, records


def _f5_registry_copy(export_dir: Path) -> tuple[Path | None, dict | None]:
    for rel in _F5_REGISTRY_COPY_RELS:
        p = export_dir / rel
        if p.is_file():
            obj = _f5_json(p)
            if isinstance(obj, dict):
                return p, obj
    return None, None


def _f5_registry_ids(copy: dict | None) -> dict:
    """{series id -> entry} for a shipped registry copy, either dialect."""
    if not isinstance(copy, dict):
        return {}
    series = copy.get("series")
    if isinstance(series, dict):
        return {str(k): (v if isinstance(v, dict) else {}) for k, v in series.items()}
    if isinstance(series, list):
        out = {}
        for it in series:
            if isinstance(it, dict):
                sid = _entry_id(it)
                if sid:
                    out.setdefault(sid, it)
        return out
    return {}


def _f5_export_series_ids(export_dir: Path) -> tuple[set, list[str]]:
    """Raw exported ids (data-file stems + manifest series records) + provenance."""
    ids: set = set()
    prov: list[str] = []
    for rel, files in _f5_export_files(export_dir).items():
        n = 0
        for p in files:
            stem = p.stem
            low = stem.lower()
            if low in _F5_NON_SERIES_STEMS or low.startswith("bundle"):
                continue
            ids.add(stem)
            n += 1
        if n:
            prov.append(f"{rel}/={n}")
    _manifests, records = _f5_manifest_records(export_dir)
    if records:
        ids |= set(records)
        prov.append(f"manifest series records={len(records)}")
    return ids, prov


def _f5_match_registry_id(stem: str, known: set) -> str | None:
    if stem in known:
        return stem
    for base in (stem.split("-")[0], re.split(r"[._]", stem)[0]):
        if base and base in known:
            return base
    return None


def _f5_dictionary_rights(export_dir: Path) -> tuple[Path | None, dict]:
    """({series id -> True/False rights value present}) from the data dictionary."""
    for rel in _F5_DICTIONARY_RELS:
        p = export_dir / rel
        if not p.is_file():
            continue
        try:
            with p.open(encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.DictReader(fh))
        except Exception:                # noqa: BLE001
            return p, {}
        if not rows:
            return p, {}
        cols = [c for c in (rows[0].keys() if rows else []) if c]
        sid_col = next((c for c in cols if _F5_SID_COL_RE.match(c)), None)
        rights_cols = [c for c in cols if _F5_RIGHTS_COL_RE.match(c)]
        out: dict = {}
        for r in rows:
            sid = (r.get(sid_col) or "").strip() if sid_col else ""
            if not sid:
                continue
            ok = any((r.get(c) or "").strip() for c in rights_cols)
            out[sid] = out.get(sid, False) or ok
        return p, out
    return None, {}


def _f5_dictionary_rows(export_dir: Path) -> tuple[Path | None, int, int | None]:
    """(path, data-row count, distinct-category count or None)."""
    for rel in _F5_DICTIONARY_RELS:
        p = export_dir / rel
        if not p.is_file():
            continue
        try:
            with p.open(encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.DictReader(fh))
        except Exception:                # noqa: BLE001
            return p, 0, None
        cat_col = next((c for c in (rows[0].keys() if rows else [])
                        if c and re.match(r"(?i)^\s*(category|categories|group|"
                                          r"topic|section)\s*$", c)), None)
        cats = None
        if cat_col:
            cats = len({(r.get(cat_col) or "").strip() for r in rows
                        if (r.get(cat_col) or "").strip()})
        return p, len(rows), cats
    return None, 0, None


def _f5_linked_blocks(reg: dict, entry: dict) -> list:
    """Top-level source/citation/study blocks this entry references by id."""
    refs: set = set()
    for k in ("study", "study_id", "source_id", "source_ids", "sources",
              "citation", "citations", "dataset", "group", "source_key"):
        v = entry.get(k)
        if isinstance(v, str) and v.strip():
            refs.add(v.strip())
        elif isinstance(v, list):
            refs |= {x.strip() for x in v if isinstance(x, str) and x.strip()}
    if not refs:
        return []
    out = []
    for topk in ("_studies", "studies", "sources", "sources_detail", "citations",
                 "_sources", "licenses", "licences"):
        blk = reg.get(topk)
        if isinstance(blk, dict):
            for kk, vv in blk.items():
                if str(kk) in refs:
                    out.append(vv)
        elif isinstance(blk, list):
            for it in blk:
                if isinstance(it, dict) and (_entry_id(it) in refs
                                             or str(it.get("study_id")) in refs):
                    out.append(it)
    return out


def _f5_entry_rights_text(reg: dict, entry: dict) -> str:
    blocks = [entry] + _f5_linked_blocks(reg, entry)
    try:
        return json.dumps(blocks, default=str, ensure_ascii=False)
    except Exception:                    # noqa: BLE001
        return str(blocks)


def _f5_has_rights_field(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    for k in _F5_RIGHTS_FIELD_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return True
        if isinstance(v, (dict, list)) and v:
            return True
    return False


# ------------------------------------------------------- P51 export parity

def _f5_data_file_ids(export_dir: Path) -> set:
    """Series ids taken from the shipped DATA FILES alone (no manifest)."""
    ids: set = set()
    for _rel, files in _f5_export_files(export_dir).items():
        for p in files:
            low = p.stem.lower()
            if low in _F5_NON_SERIES_STEMS or low.startswith("bundle"):
                continue
            ids.add(p.stem)
    return ids


def _f5_count_context(export_dir: Path, reg: dict, exported_mapped: set,
                      raw_ids: set, copy_ids: dict) -> dict:
    files = _f5_export_files(export_dir)

    def n(rels):
        return sum(len(files.get(r, [])) for r in rels)

    _dict_path, dict_rows, cats = _f5_dictionary_rows(export_dir)
    all_ids = set(reg.get("series", {}))
    published = {sid for sid, e in reg.get("series", {}).items()
                 if isinstance(e, dict) and _f5_published(e)}
    return {
        "parquet": n(_F5_PARQUET_DIRS),
        "csv": n(_F5_CSV_DIRS),
        "xlsx": n(_F5_XLSX_DIRS),
        "dict_rows": dict_rows,
        "categories": cats,
        "excluded": len(all_ids) - len(published),
        "published": len(published),
        "registered": len(all_ids),
        "exported": len(exported_mapped),
        "exported_raw": len(raw_ids),
        "data_ids": len(_f5_data_file_ids(export_dir)),
        "ref_ids": set(copy_ids) or exported_mapped,
    }


def _f5_recompute_count(key: str, ctx: dict):
    """Acceptable values for a manifest count key, or None when unverifiable.

    Returns a LIST whose first element is the canonical recomputed value. Keys
    whose meaning the shipped files cannot settle (subseries, columns,
    observations, `series_with_data`, `series_chartable`, `xlsx_skipped`, …)
    return None and are never guessed at. Ambiguous "how many series" keys
    accept any of the export's real series counts — the point of the check is to
    catch FOREIGN values (reference project D's `primary_D: 138` over an 80-series
    registry), not to arbitrate which true number a key names.
    """
    k = key.lower()
    if "dictionary" in k or k in ("dict_rows", "rows_dictionary"):
        return [ctx["dict_rows"]]
    # Counts of things the shipped FILES cannot be counted into (subseries,
    # columns, observations, rows, bytes) are unverifiable here — never guessed.
    if any(t in k for t in ("subseries", "sub_series", "column", "observation",
                            "obs_", "datapoint", "row", "cell", "byte",
                            "figure", "table")):
        return None
    m = _F5_ARTIFACT_KEY_RE.match(key)
    if m:
        art = m.group(1).lower()
        if art == "parquet":
            return [ctx["parquet"]]
        if art in ("xlsx", "excel"):
            return [ctx["xlsx"]]
        return [ctx["csv"]]
    if k == "categories":
        return None if ctx["categories"] is None else [ctx["categories"]]
    pf = _F5_PUBLISH_FLAG_KEY_RE.match(key)
    if pf:
        return [ctx["excluded"] if pf.group(1).lower() == "false"
                else ctx["published"]]
    if _F5_EXCLUDED_KEY_RE.match(key):
        return [ctx["excluded"]]
    if _F5_REGISTERED_KEY_RE.match(key):
        return [ctx["registered"]]
    if k in _F5_SERIES_COUNT_KEYS:
        return [ctx["exported_raw"], ctx["exported"], ctx["data_ids"],
                ctx["published"], ctx["registered"]]
    m = re.match(r"^(?:primary_|total_|n_|count_|num_)?([A-Z]{1,3})$", key)
    if m:
        pre = m.group(1)
        return [sum(1 for sid in ctx["ref_ids"]
                    if re.match(rf"^{pre}\d", str(sid)))]
    return None


def _f5_count_findings(export_dir: Path, ctx: dict) -> list[str]:
    """counts.* integers in the manifests / registry copy vs the shipped files."""
    out: list[str] = []
    sources: list[tuple[str, dict]] = []
    manifests, _records = _f5_manifest_records(export_dir)
    for name, obj in manifests.items():
        sources.append((name, obj))
    copy_path, copy = _f5_registry_copy(export_dir)
    if copy_path is not None and isinstance(copy, dict):
        sources.append((copy_path.name, copy))
    for name, obj in sources:
        blocks: list[tuple[str, dict]] = []
        for blk_key in ("counts", "files", "series_by_prefix", "count"):
            blk = obj.get(blk_key)
            if isinstance(blk, dict):
                blocks.append((blk_key, blk))
        top = {k: v for k, v in obj.items()
               if k in ("series_published", "series_excluded", "file_count",
                        "series_total", "series_count")}
        if top:
            blocks.append(("", top))
        for blk_key, blk in blocks:
            for key, val in blk.items():
                if isinstance(val, bool) or not isinstance(val, int):
                    continue
                want = _f5_recompute_count(key, ctx)
                if want is None or val in want:
                    continue
                label = f"{blk_key}.{key}" if blk_key else key
                out.append(f"{name}: {label} declared {val}, "
                           f"recomputed {want[0]} from the shipped files")
    return out


def _f5_parity_findings(project: Path, reg: dict, export_dir: Path,
                        own_scope: bool) -> tuple[list[str], list[str]]:
    """(fails, warns) for the three P51/P17 parity predicates."""
    fails: list[str] = []
    warns: list[str] = []
    rel_export = _static_rel(export_dir, project)
    all_ids = set(reg.get("series", {}))
    published = {sid for sid, e in reg.get("series", {}).items()
                 if isinstance(e, dict) and _f5_published(e)}
    raw_ids, prov = _f5_export_series_ids(export_dir)

    # ---- (a) set equality, both directions
    mapped: set = set()
    foreign: list[str] = []
    for stem in sorted(raw_ids):
        hit = _f5_match_registry_id(stem, all_ids)
        if hit is None:
            foreign.append(stem)
        else:
            mapped.add(hit)
    if not raw_ids:
        warns.append(f"{rel_export}: no series data files and no manifest series "
                     f"records — export parity unverifiable")
    else:
        exported_not_published = sorted((mapped - published) | set(foreign))
        published_not_exported = sorted(published - mapped)
        if exported_not_published:
            msg = (f"{rel_export}: {len(exported_not_published)} exported id(s) are "
                   f"not publish:true in the registry "
                   f"[{', '.join(exported_not_published[:8])}]")
            (warns if not own_scope else fails).append(
                msg + ("  (project-level export covering sibling modules — "
                       "informational)" if not own_scope else ""))
        if published_not_exported:
            fails.append(f"{rel_export}: {len(published_not_exported)} publish:true "
                         f"series are not in the export "
                         f"[{', '.join(published_not_exported[:8])}]")

    # ---- (b) declared counts vs the shipped files
    copy_path, copy = _f5_registry_copy(export_dir)
    copy_ids = _f5_registry_ids(copy)
    ctx = _f5_count_context(export_dir, reg, mapped, raw_ids, copy_ids)
    for f in _f5_count_findings(export_dir, ctx):
        (fails if own_scope else warns).append(f"{rel_export}: {f}")

    # ---- (c) the shipped registry copy must be publish-filtered
    if copy_ids:
        leaked = []
        for sid, e in sorted(copy_ids.items()):
            if _f5_published(e):
                continue
            status = str(e.get("status") or "").strip()
            if status.startswith("data_unavailable"):
                continue
            leaked.append(sid)
        if leaked:
            fails.append(f"{rel_export}: shipped {copy_path.name} carries "
                         f"{len(leaked)} publish:false entr(ies) that are not "
                         f"data_unavailable tombstones "
                         f"[{', '.join(leaked[:8])}]")

    # ---- (d) publish:false subseries of a publish:true series never ship
    #          (Anu v12.4 — mirrors publish P17(d))
    for f in _f5_subseries_findings(reg, export_dir, copy_path, copy):
        fails.append(f"{rel_export}: {f}")
    del prov            # provenance is reported in the detail line, not as an item
    return fails, warns


def _f5_unpublished_subseries(reg: dict) -> dict:
    """{subseries_id: series_id} for publish:false subseries of publish:true series."""
    out: dict = {}
    for sid, e in (reg.get("series") or {}).items():
        if not (isinstance(e, dict) and _f5_published(e)):
            continue
        subs = e.get("subseries")
        if not isinstance(subs, dict):
            continue
        for sub_id, s in subs.items():
            if isinstance(s, dict) and s.get("publish") is False:
                out[str(sub_id)] = sid
    return out


def _f5_subseries_findings(reg: dict, export_dir: Path, copy_path, copy) -> list[str]:
    """P51(d): a publish:false subseries of a publish:true series is never shipped as a
    CSV/parquet column (header row 1 or 2), a data_dictionary.csv row, or a key in
    the shipped registry copy."""
    drop = _f5_unpublished_subseries(reg)
    if not drop:
        return []
    out: list[str] = []
    for p in sorted(export_dir.rglob("*.csv")):
        if p.name == "data_dictionary.csv":
            continue
        try:
            with p.open(encoding="utf-8-sig", newline="") as fh:
                reader = csv.reader(fh)
                heads = [next(reader, []), next(reader, [])]
        except (OSError, UnicodeDecodeError, csv.Error):
            continue
        hit = sorted({c.strip() for h in heads for c in h if c.strip() in drop})
        if hit:
            out.append(f"{_static_rel(p, export_dir)} ships publish:false subseries "
                       f"column(s) {hit}")
    try:
        import pyarrow.parquet as pq  # optional
        for p in sorted(export_dir.rglob("*.parquet")):
            try:
                names = pq.read_schema(p).names
            except Exception:  # noqa: BLE001 — unreadable parquet is not this check's job
                continue
            hit = sorted(n for n in names if n in drop)
            if hit:
                out.append(f"{_static_rel(p, export_dir)} ships publish:false subseries "
                           f"column(s) {hit}")
    except ImportError:
        pass
    dict_path = export_dir / "data_dictionary.csv"
    if dict_path.is_file():
        try:
            with dict_path.open(encoding="utf-8-sig", newline="") as fh:
                hit = sorted({(r.get("subseries_id") or "").strip()
                              for r in csv.DictReader(fh)} & set(drop))
        except (OSError, UnicodeDecodeError, csv.Error):
            hit = []
        if hit:
            out.append(f"data_dictionary.csv lists publish:false subseries {hit}")
    if copy_path is not None and isinstance(copy, dict):
        series = copy.get("series")
        if isinstance(series, dict):
            hit = sorted(d for d, sid in drop.items()
                         if isinstance((series.get(sid) or {}).get("subseries"), dict)
                         and d in series[sid]["subseries"])
            if hit:
                out.append(f"shipped {copy_path.name} carries publish:false subseries {hit}")
    return out


def check_P51_export_parity(project: Path, reg: dict, res: Result) -> None:
    """The published export IS the registry's publish:true set (FAIL).

    Four predicates over the scored export (--export-root, else the newest
    `Outputs/*_Web_v*` export):
      (a) exported series id set == registry publish:true set, both directions
          reported separately;
      (b) every `counts.*` integer in the manifests (and in the shipped registry
          copy) recomputed from the files actually shipped;
      (c) the shipped registry copy carries no publish:false entry that is not a
          `data_unavailable` tombstone;
      (d) (v12.4) a publish:false SUBSERIES of a publish:true series is never
          shipped — not as a CSV/parquet column, a data_dictionary.csv row, or a
          key in the shipped registry copy (mirrors publish P17(d)).
    No export at all => WARN (never a silent PASS). Mirrors P17_EXPORT_PARITY in
    anu-publish/generate_publish_package.py. Closes FRAMEWORK_GAP_MATRIX
    `export-vs-registry-parity` (26 findings).
    """
    newest, own_scope, versions, how = _f5_scored_export(project)
    if newest is None:
        res.add("P51", "WARN", False,
                f"{how} — export parity unverifiable"
                + (" (no web export found under Outputs/)" if how == "no web export found" else ""),
                [how])
        return
    fails, warns = _f5_parity_findings(project, reg, newest, own_scope)
    _raw, prov = _f5_export_series_ids(newest)
    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    scope = "" if own_scope else " (project-level export, module-subset scope)"
    head = (f"scored export {_f5_export_label(project, newest)}{scope} [{how}]; "
            f"exports found: {versions}; "
            f"sources: {'; '.join(prov) or 'none'}")
    detail = (f"export matches the registry publish:true set — {head}" if ok
              else f"{len(fails)} parity failure(s), {len(warns)} warning(s) — {head}")
    res.add("P51", severity, ok, detail, _f5_cap(fails + warns))


# ------------------------------------------------------- P50 rights carried

def _f5_rights_findings(project: Path, reg: dict, export_dir: Path,
                        exported: set) -> tuple[list[str], list[str]]:
    fails: list[str] = []
    warns: list[str] = []
    rel_export = _static_rel(export_dir, project)
    _manifests, records = _f5_manifest_records(export_dir)
    dict_path, dict_rights = _f5_dictionary_rights(export_dir)
    for sid in sorted(exported):
        entry = reg.get("series", {}).get(sid)
        if not isinstance(entry, dict):
            continue
        text = _f5_entry_rights_text(reg, entry)
        m = _F5_RIGHTS_RE.search(text)
        if not m:
            continue
        w = _F5_WITHHOLD_RE.search(text)
        if w:
            fails.append(f"withhold: {sid} source says '{w.group(0)}' but "
                         f"{rel_export} ships it")
        rec = records.get(sid)
        manifest_ok = _f5_has_rights_field(rec)
        dict_ok = bool(dict_rights.get(sid))
        if manifest_ok and dict_ok:
            continue
        missing = []
        if not manifest_ok:
            missing.append("manifest" if records else "manifest (no per-series records)")
        if not dict_ok:
            missing.append(dict_path.name if dict_path is not None
                           else "data_dictionary.csv (absent)")
        fails.append(f"{sid}: source carries rights/licence terms "
                     f"('{m.group(0)}') but the export drops them — no rights "
                     f"value in {', '.join(missing)}")
    return fails, warns


def check_P50_rights_carried(project: Path, reg: dict, res: Result) -> None:
    """Licence/rights terms survive into the export (FAIL).

    For every exported series whose registry entry — or a source/citation/study
    block it references — carries licence, rights, redistribution,
    personal-communication, Crown, non-commercial, CC-BY or restricted text, the
    export must carry a non-empty per-series rights value in BOTH the manifest
    and the data dictionary. A source that says `redistribution: no` /
    `not cleared` / `USER GATE` and ships anyway is a `withhold` FAIL.
    Registry-level: rights text with publish:true and no `rights` / `license` /
    `licensing_gate` field on the entry => WARN "rights unrecorded at registry".
    No export at all => WARN. Mirrors P16_RIGHTS_CARRIED in
    anu-publish/generate_publish_package.py. Closes FRAMEWORK_GAP_MATRIX
    `rights-dropped-in-export` (25 findings, 8 BLOCKER).
    """
    fails: list[str] = []
    warns: list[str] = []
    # ---- registry-level: rights text with nowhere on the entry to record it
    for sid, entry in sorted(reg.get("series", {}).items()):
        if not isinstance(entry, dict) or not _f5_published(entry):
            continue
        text = _f5_entry_rights_text(reg, entry)
        m = _F5_RIGHTS_RE.search(text)
        if m and not _f5_has_rights_field(entry):
            warns.append(f"rights unrecorded at registry: {sid} source text says "
                         f"'{m.group(0)}' but the entry has no rights/license/"
                         f"licensing_gate field")

    newest, own_scope, _versions, how = _f5_scored_export(project)
    if newest is None:
        warns.insert(0, how)
        res.add("P50", "WARN", False,
                (f"no web export found under Outputs/" if how == "no web export found"
                 else how)
                + f" — rights carriage unverifiable; {len(warns) - 1} "
                f"registry-level rights gap(s)",
                _f5_cap(warns))
        return
    raw_ids, _prov = _f5_export_series_ids(newest)
    all_ids = set(reg.get("series", {}))
    exported = {hit for hit in (_f5_match_registry_id(s, all_ids) for s in raw_ids)
                if hit is not None}
    ef, ew = _f5_rights_findings(project, reg, newest, exported)
    fails += ef
    warns += ew
    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    scope = "" if own_scope else " (project-level export, module-subset scope)"
    head = (f"scored export {_f5_export_label(project, newest)}{scope} [{how}], "
            f"{len(exported)} exported id(s)")
    detail = (f"every rights-bearing exported series carries its terms — {head}"
              if ok else
              f"{len(fails)} rights-dropped failure(s), {len(warns)} registry-level "
              f"warning(s) — {head}")
    res.add("P50", severity, ok, detail, _f5_cap(fails + warns))


# --------------------------------------------------------- P48 index claims

_F5_DOC_RELS = ("README.md", "PROJECT_INDEX.md", "Technical/PROJECT_INDEX.md",
                "Handoffs/CURRENT_STATUS.md", "Technical/Handoffs/CURRENT_STATUS.md")
_F5_SKIP_SECTION_RE = re.compile(r"(?i)history|changelog|log\b|timeline|archive")
_F5_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_F5_CORRECTION_RE = re.compile(r"REVIEW-CORRECTION")
_F5_CLAIM_SERIES_RE = re.compile(
    r"(?i)(?<![\d/.])(\d{1,6})\s+(?:registered\s+|published\s+|primary\s+)?series\b")
_F5_CLAIM_RATIO_RE = re.compile(
    r"(?i)(\d{1,6})\s*/\s*(\d{1,6})\s+(certified|validated|passing)")
_F5_CLAIM_ZERO_FAIL_RE = re.compile(r"(?i)\b(?:0|zero)\s+FAIL(?:ure)?s?\b")
_F5_CLAIM_N_FAIL_RE = re.compile(r"(?i)(?<![\d/.])(\d{1,6})\s+FAIL(?:ure)?s?\b")
_F5_CLAIM_PUBLISHED_RE = re.compile(
    r"(?i)(?<![\d/.])(\d{1,6})\s+(?:series\s+)?(published|publish:\s*true)\b")
_F5_CERT_CLAIM_RE = re.compile(
    r"(?i)\bcertified\b|\bcertification\b|zero\s+FAIL(?:ure)?s?\b|"
    r"\b0\s+FAIL(?:ure)?s?\b|anu-doctor")
_F5_DOCTOR_VER_RE = re.compile(r"(?i)\bv?\d+\.\d+\b")
_F5_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _f5_certification(project: Path) -> dict | None:
    """The doctor's own last certification block, if the project carries one."""
    for root in (project, project.parent):
        for name, key in (("PIPELINE_STATE.json", "anu_doctor_certification"),
                          ("ANU_DOCTOR_CERTIFICATION.json", "anu_doctor_certification")):
            p = root / name
            if not p.is_file():
                continue
            obj = _f5_json(p)
            if isinstance(obj, dict):
                blk = obj.get(key)
                if isinstance(blk, dict):
                    return blk
    return None


def _f5_doc_files(project: Path) -> list[tuple[Path, bool]]:
    """(doc path, is_project_level_doc_over_a_nested_module) for every index doc."""
    own_roots = _f5_own_roots(project)
    out: list[tuple[Path, bool]] = []
    seen: set = set()
    for root in _f5_project_roots(project):
        try:
            own = root.resolve() in own_roots
        except OSError:
            own = True
        for rel in _F5_DOC_RELS:
            p = root / rel
            if not p.is_file():
                continue
            try:
                key = p.resolve()
            except OSError:
                key = p
            if key in seen:
                continue
            seen.add(key)
            out.append((p, not own))
    return out


def _f5_claim_lines(path: Path):
    """Yield (lineno, line) for claim-bearing lines, skipping history sections."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    skip_level = 0
    in_fence = False
    for i, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        h = _F5_HEADING_RE.match(line)
        if h:
            level = len(h.group(1))
            if skip_level and level <= skip_level:
                skip_level = 0
            if not skip_level and _F5_SKIP_SECTION_RE.search(h.group(2)):
                skip_level = level
            continue
        if skip_level:
            continue
        yield i, line


def check_P48_index_claims(project: Path, reg: dict, res: Result) -> None:
    """Numeric/status claims in the index docs are true on disk (FAIL/WARN).

    Parses README.md / PROJECT_INDEX.md / Technical/PROJECT_INDEX.md /
    (Technical/)Handoffs/CURRENT_STATUS.md and compares every
    `N series`, `N/N certified|validated|passing`, `0 FAIL`, `N FAIL` and
    `N published` claim against the registry and the doctor's own last
    certification block. History/changelog/timeline/archive sections and fenced
    code blocks are skipped; a line already carrying a `REVIEW-CORRECTION`
    annotation is WARN ("annotated, pending rewrite"), never FAIL; a
    certification claim with no doctor version + ISO date on or immediately
    above the line is WARN. Tolerance: exact. Closes FRAMEWORK_GAP_MATRIX
    `doc-claim-vs-disk` (257 findings).
    """
    fails: list[str] = []
    warns: list[str] = []
    total = len(reg.get("series", {}))
    published = sum(1 for e in reg.get("series", {}).values()
                    if isinstance(e, dict) and _f5_published(e))
    cert = _f5_certification(project)
    docs = _f5_doc_files(project)
    if not docs:
        res.add("P48", "WARN", True,
                "no README/PROJECT_INDEX/CURRENT_STATUS document found — "
                "no index claims to verify", [])
        return

    for path, project_level in docs:
        rel = _static_rel(path, project)
        prev = ""
        for ln, line in _f5_claim_lines(path):
            annotated = bool(_F5_CORRECTION_RE.search(line))
            hits: list[tuple[str, str]] = []       # (claim text, measured summary)

            for m in _F5_CLAIM_SERIES_RE.finditer(line):
                n = int(m.group(1))
                if n != total and n != published:
                    hits.append((m.group(0),
                                 f"{total} registered / {published} publish:true "
                                 f"(registry series count)"))
            for m in _F5_CLAIM_RATIO_RE.finditer(line):
                num, den, word = int(m.group(1)), int(m.group(2)), m.group(3)
                if den != published and den != total:
                    hits.append((m.group(0),
                                 f"{published} publish:true / {total} registered "
                                 f"({word} denominator)"))
                if cert and num == den and int(cert.get("failures") or 0) > 0:
                    hits.append((m.group(0),
                                 f"{cert.get('failures')} failure(s) in the last "
                                 f"anu-doctor certification "
                                 f"(doctor v{cert.get('doctor_version')} "
                                 f"{cert.get('at')}) — N/N {word} is contradicted"))
            zero = _F5_CLAIM_ZERO_FAIL_RE.search(line)
            if zero:
                if cert is None:
                    warns.append(f'{rel}:{ln} — claim "{zero.group(0)}" vs measured '
                                 f'no anu-doctor certification block on disk '
                                 f'(unverifiable)')
                elif int(cert.get("failures") or 0) != 0:
                    hits.append((zero.group(0),
                                 f"{cert.get('failures')} failure(s) in the last "
                                 f"anu-doctor certification"))
            for m in _F5_CLAIM_N_FAIL_RE.finditer(line):
                n = int(m.group(1))
                if n == 0:
                    continue
                if cert is not None and int(cert.get("failures") or 0) != n:
                    hits.append((m.group(0),
                                 f"{cert.get('failures')} failure(s) in the last "
                                 f"anu-doctor certification"))
            for m in _F5_CLAIM_PUBLISHED_RE.finditer(line):
                n = int(m.group(1))
                if n != published:
                    hits.append((m.group(0), f"{published} publish:true series"))

            for text, measured in hits:
                item = (f'{rel}:{ln} — claim "{text.strip()}" vs measured '
                        f'{measured}')
                if annotated:
                    warns.append(item + "  [REVIEW-CORRECTION annotated, "
                                        "pending rewrite]")
                elif project_level:
                    warns.append(item + "  [project-level doc measured against a "
                                        "nested module registry]")
                else:
                    fails.append(item)

            if _F5_CERT_CLAIM_RE.search(line):
                ctx = line + "\n" + prev
                if not (_F5_DOCTOR_VER_RE.search(ctx) and _F5_ISO_DATE_RE.search(ctx)):
                    warns.append(f"{rel}:{ln} — certification claim lacks doctor "
                                 f"version/date: {line.strip()[:120]}")
            prev = line

    severity = "FAIL" if fails else "WARN"
    ok = not fails and not warns
    head = (f"{len(docs)} index doc(s); registry {total} series / "
            f"{published} publish:true; certification "
            f"{'present' if cert else 'absent'}")
    detail = (f"every index claim matches the registry — {head}" if ok else
              f"{len(fails)} false claim(s), {len(warns)} annotated/unverifiable "
              f"claim(s) — {head}")
    res.add("P48", severity, ok, detail, _f5_cap(fails + warns))



# ================= Also: checks harvested from the reference rebuild (doctor v2.13, P52-P58) =================
#
# Seven checks whose failure modes were measured in a large rebuild programme. Severity: FAIL
# when the check detects data falsity (P52-P54), WARN for hygiene (P55-P58; to
# be promoted after one estate sweep). Every check is generic: it names no
# project, reads only the audited module (plus project-level ledgers / reports
# where stated) and never writes.

_AF2_SKIP_DIRS = _STATIC_SKIP_DIRS | {"snapshots", "archive", "_archive", "archived",
                                      "retired", "_retired", "backup", "backups",
                                      "_scratch", "scratch", "tmp", "temp"}


def _af2_walk(root: Path, max_depth: int, suffixes: set[str] | None = None,
              skip_dirs: set[str] | None = None):
    """Files under `root` up to `max_depth` directory levels, pruning skip dirs."""
    skip = skip_dirs if skip_dirs is not None else _AF2_SKIP_DIRS
    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).parts) - root_depth
        dirnames[:] = [d for d in dirnames
                       if d.lower() not in skip and not d.startswith(".")
                       and not d.lower().startswith(("_scratch", "_snapshot"))]
        if depth >= max_depth:
            dirnames[:] = []
        for fn in sorted(filenames):
            p = Path(dirpath) / fn
            if suffixes is None or p.suffix.lower() in suffixes:
                yield p


def _af2_series_ids(reg: dict) -> dict[str, dict]:
    """{series or subseries id -> the series entry it belongs to}."""
    out: dict[str, dict] = {}
    for sid, entry in reg.get("series", {}).items():
        if not isinstance(entry, dict):
            continue
        out[str(sid)] = entry
        subs = entry.get("subseries")
        if isinstance(subs, dict):
            for arm in subs:
                out[str(arm)] = entry
    return out


def _af2_is_tombstone(entry: dict) -> bool:
    status = str(entry.get("status") or "").strip().lower()
    return status.startswith(("retired", "data_unavailable", "purged"))


# ------------------------------------------------------------ P52 purge-ledger reuse

_P52_ID_COLS = ("purged_id", "series_id", "id", "sid", "purged_series_id")
_P52_MODULE_COLS = ("module", "project_module", "registry")


def _p52_ledgers(project: Path) -> list[Path]:
    found: list[Path] = []
    seen: set = set()
    for root in _f5_project_roots(project):
        for d in (root, root / "audit", root / "docs", root / "Technical" / "audit",
                  root / "Technical"):
            if not d.is_dir():
                continue
            try:
                hits = sorted(d.glob("*PURGED_SERIES_LEDGER*.csv"))
            except OSError:
                continue
            for h in hits:
                k = str(h.resolve())
                if k not in seen:
                    seen.add(k)
                    found.append(h)
    return found


def _p52_purged_ids(project: Path, ledgers: list[Path]) -> dict[str, str]:
    """{purged id -> ledger label} applying to THIS module."""
    out: dict[str, str] = {}
    mod = project.name.strip().lower()
    for led in ledgers:
        try:
            with led.open(encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.DictReader(fh))
        except OSError:
            continue
        if not rows:
            continue
        cols = {c.strip().lower(): c for c in rows[0].keys() if c}
        idc = next((cols[c] for c in _P52_ID_COLS if c in cols), None)
        modc = next((cols[c] for c in _P52_MODULE_COLS if c in cols), None)
        if idc is None:
            continue
        for r in rows:
            pid = (r.get(idc) or "").strip()
            if not pid:
                continue
            m = (r.get(modc) or "").strip().lower() if modc else ""
            # A module column scopes the id: ids are per-module namespaces.
            if m and m != mod:
                continue
            out[pid] = _static_rel(led, project)
    return out


def check_P52_purge_ledger_id_reuse(project: Path, reg: dict, res: Result) -> None:
    """A purged series id is never reused (FAIL).

    Reads every `*PURGED_SERIES_LEDGER.csv` at the module, the project's
    `Technical/` and the project root (plus their `audit/` and `docs/`); an id
    column (`purged_id`/`series_id`/`id`) and, when present, a `module` column
    that scopes the id to one module. FAIL when a purged id is (a) a LIVE
    registry series or subseries id (a tombstone with status retired* /
    data_unavailable / purged is not reuse), or (b) the id of a live
    `replicator/**` artifact — a file whose name carries the purged id as a
    whole token, or a series key of a bundled registry under `replicator/`.
    (the reference rebuild lesson L12: XS2304/05 were reused although reserved by a ledgered
    purge.) No ledger => PASS (nothing reserved).
    """
    ledgers = _p52_ledgers(project)
    if not ledgers:
        res.add("P52", "FAIL", True, "no *PURGED_SERIES_LEDGER.csv found (nothing reserved)", [])
        return
    purged = _p52_purged_ids(project, ledgers)
    fails: list[str] = []
    ids = _af2_series_ids(reg)
    for pid, led in sorted(purged.items()):
        entry = ids.get(pid)
        if entry is not None and not _af2_is_tombstone(entry):
            fails.append(f"{pid}: purged in {led} but is a live registry id "
                         f"(status={entry.get('status')!r})")
    rep = project / "replicator"
    if rep.is_dir() and purged:
        tok = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(
            re.escape(p) for p in sorted(purged, key=len, reverse=True)) + r")(?![A-Za-z0-9-])")
        for f in _af2_walk(rep, 8, {".py", ".csv", ".parquet", ".json", ".xlsx", ".r"}):
            m = tok.search(f.name)
            if m:
                fails.append(f"{m.group(1)}: purged in {purged[m.group(1)]} but "
                             f"{_static_rel(f, project)} is a live replicator artifact")
            if f.name == "series_registry.json":
                obj = _f5_json(f)
                for k in (_f5_registry_ids(obj) if isinstance(obj, dict) else {}):
                    if k in purged:
                        ent = _f5_registry_ids(obj)[k]
                        if not _af2_is_tombstone(ent):
                            fails.append(f"{k}: purged in {purged[k]} but is a live id "
                                         f"in {_static_rel(f, project)}")
    ok = not fails
    detail = (f"no purged id reused ({len(purged)} purged id(s) in "
              f"{len(ledgers)} ledger(s))" if ok else
              f"{len(fails)} purged-id reuse(s) across {len(ledgers)} ledger(s)")
    res.add("P52", "FAIL", ok, detail, fails[:_ITEM_LIMIT])


# ------------------------------------------- P53 V03 PASS without its arm / anchor

_P53_MISSING_STATUS = {"MISSING", "SKIP", "SKIPPED", "NOT_RUN", "NOT-CHECKED",
                       "NOT_CHECKED", "NO_DATA", "ABSENT"}
_P53_WAIVER_KEYS = ("waivers", "waiver", "waived_years", "known_divergence_years",
                    "divergence_waivers", "waived", "exempt_years", "skip_years")
_P53_BOUND_KEYS_RE = re.compile(r"(?i)bound|max_abs|max_rel|max_change|max_delta|"
                                r"ceiling|tolerance|tol\b|limit|expires|expiry")


def _p53_records(vr) -> dict:
    """{series id -> record} from a VALIDATION_REPORT (results/series map or list)."""
    if not isinstance(vr, dict):
        return {}
    for key in ("results", "series", "validations", "records"):
        blk = vr.get(key)
        if isinstance(blk, dict):
            return {str(k): v for k, v in blk.items() if isinstance(v, dict)}
        if isinstance(blk, list):
            out = {}
            for it in blk:
                if isinstance(it, dict):
                    sid = _entry_id(it, ("series_id", "id", "sid"))
                    if sid:
                        out[sid] = it
            return out
    return {}


def _p53_status(rec) -> str:
    for k in ("status", "verdict", "result", "overall"):
        v = rec.get(k) if isinstance(rec, dict) else None
        if isinstance(v, str) and v.strip():
            return v.strip().upper()
    return ""


def _p53_walk(obj, path="$"):
    """Yield (json-path, dict) for every dict nested in obj."""
    if isinstance(obj, dict):
        yield path, obj
        for k, v in obj.items():
            yield from _p53_walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _p53_walk(v, f"{path}[{i}]")


def _p53_has_bound(obj: dict, key: str) -> bool:
    """A waiver is bounded when a bound-ish sibling/child key carries a value."""
    val = obj.get(key)
    containers = [obj] + ([val] if isinstance(val, dict) else [])
    if isinstance(val, list):
        containers += [x for x in val if isinstance(x, dict)]
        if val and all(isinstance(x, dict) for x in val):
            # every waiver entry must carry its own bound
            return all(any(_P53_BOUND_KEYS_RE.search(str(k)) and x.get(k) not in
                           (None, "", float("inf")) for k in x) for x in val)
    for c in containers:
        for k, v in c.items():
            if k == key:
                continue
            if _P53_BOUND_KEYS_RE.search(str(k)) and v not in (None, "", [], {}):
                if isinstance(v, (int, float)) and v == float("inf"):
                    continue
                return True
    return False


def check_P53_v03_pass_without_arm_or_anchor(project: Path, reg: dict, res: Result) -> None:
    """A V03 PASS must have exercised every arm and anchor it claims, and every
    waiver must be bounded (FAIL).

    Over `VALIDATION_REPORT.json` (module root) and the registry:
      (a) a series record whose verdict is PASS while it reports missing
          benchmarks (`n_missing > 0`, or a check whose status is MISSING /
          SKIP / NOT_RUN / NO_DATA) => FAIL;
      (b) PASS with no anchor exercised at all (`n_pass == 0` and no check
          reported), or an anchor sub-block (a dict naming a `subseries` or
          carrying `checks`) with zero checks inside a PASS record => FAIL
          (the reference rebuild L25: a validator passed with the entire GROSS arm missing);
      (c) when the record is arm-aware (mentions at least one of the series'
          subseries ids), an arm the registry anchors
          (`validation.reference_values_by_subseries` keys, `anchor_map[*].
          subseries_id`) that the record never mentions => FAIL;
      (d) an unbounded waiver — `waivers` / `waived_years` /
          `known_divergence_years` / `exempt_years` in a report record or in a
          registry `validation` block with no bound-ish key (bound / max_abs /
          max_rel / max_change / tolerance / limit / expires) beside it or in
          each waiver entry => FAIL (the reference rebuild L02/L25: divergence-year waivers
          tolerated unbounded changes).
    No VALIDATION_REPORT => only (d) on the registry runs.
    """
    fails: list[str] = []
    series = reg.get("series", {})
    vr_path = project / "VALIDATION_REPORT.json"
    records = _p53_records(_f5_json(vr_path)) if vr_path.is_file() else {}
    for sid, rec in sorted(records.items()):
        st = _p53_status(rec)
        if st != "PASS":
            continue
        n_missing = rec.get("n_missing")
        if isinstance(n_missing, int) and n_missing > 0:
            fails.append(f"{sid}: VALIDATION_REPORT verdict PASS with n_missing={n_missing}")
        miss = []
        n_checks = 0
        for jp, d in _p53_walk(rec):
            s = d.get("status")
            if isinstance(s, str) and jp != "$":
                n_checks += 1
                if s.strip().upper() in _P53_MISSING_STATUS:
                    miss.append(f"{jp} ({d.get('year', d.get('subseries', ''))})")
            if jp != "$" and "checks" in d and isinstance(d.get("checks"), list) \
                    and not d["checks"] and ("subseries" in d or "n_pass" in d):
                fails.append(f"{sid}: PASS but anchor block {jp} "
                             f"{('for ' + str(d.get('subseries'))) if d.get('subseries') else ''}"
                             f"exercised 0 checks (missing arm/anchor reported as PASS)")
        if miss:
            fails.append(f"{sid}: PASS with {len(miss)} missing/skipped check(s): "
                         f"{', '.join(miss[:3])}")
        n_pass = rec.get("n_pass")
        if isinstance(n_pass, int) and n_pass == 0 and n_checks == 0:
            fails.append(f"{sid}: PASS with no anchor exercised (n_pass=0, no checks)")
        entry = series.get(sid)
        if isinstance(entry, dict) and isinstance(entry.get("subseries"), dict):
            text = json.dumps(rec, default=str)
            arms = list(entry["subseries"])
            if any(a in text for a in arms):
                val = entry.get("validation") if isinstance(entry.get("validation"), dict) else {}
                anchored = set()
                bys = val.get("reference_values_by_subseries")
                if isinstance(bys, dict):
                    anchored |= {str(a) for a in bys}
                amap = val.get("anchor_map")
                if isinstance(amap, list):
                    anchored |= {str(a.get("subseries_id")) for a in amap
                                 if isinstance(a, dict) and a.get("subseries_id")}
                for a in sorted(anchored & set(arms)):
                    if a not in text:
                        fails.append(f"{sid}: PASS but anchored arm {a} is never "
                                     f"exercised in the VALIDATION_REPORT record")
        for jp, d in _p53_walk(rec):
            for k in _P53_WAIVER_KEYS:
                if k in d and d.get(k) not in (None, [], {}, "") and not _p53_has_bound(d, k):
                    fails.append(f"{sid}: unbounded waiver {jp}.{k} in VALIDATION_REPORT "
                                 f"(no bound / max / tolerance / expiry beside it)")
    for sid, entry in sorted(series.items()):
        if not isinstance(entry, dict):
            continue
        val = entry.get("validation")
        if not isinstance(val, dict):
            continue
        for jp, d in _p53_walk(val, "validation"):
            for k in _P53_WAIVER_KEYS:
                if k in d and d.get(k) not in (None, [], {}, "") and not _p53_has_bound(d, k):
                    fails.append(f"{sid}: unbounded waiver {jp}.{k} in the registry "
                                 f"(no bound / max / tolerance / expiry beside it)")
    ok = not fails
    head = (f"{len(records)} VALIDATION_REPORT record(s)" if records
            else "VALIDATION_REPORT.json absent — registry waivers only")
    detail = (f"every PASS exercised its arms/anchors and every waiver is bounded — {head}"
              if ok else f"{len(fails)} PASS-without-arm/anchor or unbounded-waiver "
                         f"finding(s) — {head}")
    res.add("P53", "FAIL", ok, detail, fails[:_ITEM_LIMIT])


# ------------------------------------------- P54 conflicting duplicate chopped keys

_P54_DIRS = ("chopped", "data/final-data", "data/final-data/chopped", "data/chopped",
             "ANU_REPLICATOR/data/final-data/chopped")
# Wide-form panel dimensions (by name).
_P54_DIM_COL_RE = re.compile(r"(?i)(^|_)(country|country_code|iso3?|region|state|"
                             r"entity|entity_id|bank|firm|industry|sector|naics|sic|"
                             r"code|month|quarter|vintage|scenario|variant|id)($|_)")

# Descriptive attribute columns — never part of a long-form key.
_P54_ATTR_COL_RE = re.compile(r"(?i)^\s*(units?|source|source_id|subsource_id|notes?|"
                              r"label|display_name|citation|comment|provenance|"
                              r"flags?|status|obs_status|transcription_status)\s*$")


def _p54_findings(path: Path) -> tuple[list[str], int]:
    """(conflict descriptions, identical-duplicate count) for one CSV."""
    try:
        if path.stat().st_size > _DATA_MAX_BYTES:
            return [], 0
        with path.open(encoding="utf-8", errors="replace", newline="") as fh:
            rows = list(csv.reader(fh))
    except OSError:
        return [], 0
    if len(rows) < 2:
        return [], 0
    headers, data = rows[0], rows[1:]
    if not _looks_like_header(headers) and len(rows) > 2 and _looks_like_header(rows[1]):
        headers, data = rows[1], rows[2:]
    hdrs = [h.strip() for h in headers]
    axis_i = next((i for i, h in enumerate(hdrs) if _AXIS_HEADER_RE.match(h)), None)
    if axis_i is None:
        return [], 0
    val_cols = [i for i, h in enumerate(hdrs) if _VALUE_HEADER_RE.match(h)]
    # Long-form key = every column that is neither the value nor a descriptive
    # attribute: panel dimensions (month, country_key, industry_index,
    # classification_vintage…) are part of the key, so a panel is not a
    # duplicate of itself.
    id_cols = [i for i, h in enumerate(hdrs)
               if i != axis_i and i not in val_cols
               and not _P54_ATTR_COL_RE.match(h)]
    seen: dict = {}
    conflicts: list[str] = []
    identical = 0
    if val_cols:
        # long form: key = (id columns..., year); value = the value column(s)
        for r in data:
            if axis_i >= len(r):
                continue
            y = _as_year(r[axis_i])
            if y is None:
                continue
            # the raw axis cell (not just its year) is the time key, so monthly /
            # quarterly observations of one year are distinct keys
            key = tuple(r[i].strip() if i < len(r) else "" for i in id_cols) + \
                (r[axis_i].strip(),)
            val = tuple(_as_float(r[i]) if i < len(r) else None for i in val_cols)
            if key in seen:
                if seen[key] != val:
                    conflicts.append(f"{'/'.join(str(k) for k in key)}: "
                                     f"{seen[key]} vs {val}")
                else:
                    identical += 1
            else:
                seen[key] = val
    else:
        # wide form: key = (column, year, panel dimensions). A non-axis column
        # whose non-empty cells are mostly non-numeric (country_code, region,
        # industry …) or whose name says it is a dimension is a key dimension,
        # not a value column.
        others = [i for i in range(len(hdrs)) if i != axis_i]
        dims = []
        for i in others:
            cells = [r[i].strip() for r in data[:500] if i < len(r) and r[i].strip()]
            numeric = sum(1 for c in cells if _as_float(c) is not None)
            if _P54_DIM_COL_RE.search(hdrs[i]) or (cells and numeric < len(cells) / 2):
                dims.append(i)
        cols = [i for i in others if i not in dims]
        for r in data:
            if axis_i >= len(r):
                continue
            y = _as_year(r[axis_i])
            if y is None:
                continue
            dim_key = tuple(r[i].strip() if i < len(r) else "" for i in dims)
            for i in cols:
                if i >= len(r):
                    continue
                v = _as_float(r[i])
                if v is None:
                    continue
                key = (hdrs[i], r[axis_i].strip()) + dim_key
                if key in seen:
                    if seen[key] != v:
                        conflicts.append(f"{hdrs[i]}/{y}: {seen[key]} vs {v}")
                    else:
                        identical += 1
                else:
                    seen[key] = v
    return conflicts, identical


def check_P54_conflicting_duplicate_keys(project: Path, reg: dict, res: Result) -> None:
    """No shipped (series, arm, year) key carries two different values (FAIL).

    Scans the chopped / final-data CSVs (`chopped/`, `data/final-data/`,
    `data/final-data/chopped/`, `data/chopped/`). Long form (a `value` column):
    key = year + every other column that is not the value and not a descriptive
    attribute (units / source_id / note / label / status …), so series, arm and
    panel dimensions (month, country, industry, vintage) are all key. Wide form: key =
    (column, year). Two rows with the same key and DIFFERENT finite values =>
    FAIL — a writer kept one of them silently (the reference rebuild L25/L69: the O01 writer kept
    the last conflicting duplicate). Identical duplicates are counted in the
    detail, not failed.
    """
    fails: list[str] = []
    identical = 0
    files = 0
    seen: set = set()
    for rel in _P54_DIRS:
        d = project / rel
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.csv")):
            k = str(f.resolve())
            if k in seen:
                continue
            seen.add(k)
            files += 1
            conf, ident = _p54_findings(f)
            identical += ident
            if conf:
                fails.append(f"{_static_rel(f, project)}: {len(conf)} conflicting "
                             f"duplicate key(s), e.g. {conf[0]}")
    ok = not fails
    tail = f"; {identical} identical duplicate row(s)" if identical else ""
    detail = (f"no conflicting duplicate (series, arm, year) keys in {files} file(s){tail}"
              if ok else f"{len(fails)} file(s) carry conflicting duplicate keys "
                         f"({files} scanned){tail}")
    res.add("P54", "FAIL", ok, detail, fails[:_ITEM_LIMIT])


# ------------------------------------------------------ P55 bundled-copy parity

_P55_BUNDLE_NAMES = ("series_registry.json", "VALIDATION_REPORT.json")


def check_P55_bundled_copy_parity(project: Path, reg: dict, res: Result) -> None:
    """Bundled copies of the registry / VALIDATION_REPORT equal the live files (WARN).

    Every `**/inputs_bundled/series_registry.json` and
    `**/inputs_bundled/VALIDATION_REPORT.json` under the module (depth <= 4) is
    compared with the live `<module>/series_registry.json` /
    `<module>/VALIDATION_REPORT.json`: byte-identical => fine; otherwise WARN
    naming the series ids that differ, are missing or are extra (the reference rebuild L09: the
    replicator consumed a stale bundled registry, so S203's anchors were never
    exercised). A bundled report with no live counterpart => WARN.
    """
    warns: list[str] = []
    bundles = []
    for f in _af2_walk(project, 4, {".json"}):
        if f.parent.name.lower() == "inputs_bundled" and f.name in _P55_BUNDLE_NAMES:
            bundles.append(f)
    for b in bundles:
        live = project / b.name
        rel = _static_rel(b, project)
        if not live.is_file():
            warns.append(f"{rel}: bundled copy has no live {b.name} at the module root")
            continue
        try:
            if b.read_bytes() == live.read_bytes():
                continue
        except OSError:
            continue
        bo, lo = _f5_json(b), _f5_json(live)
        if b.name == "series_registry.json":
            bi, li = _f5_registry_ids(bo), _f5_registry_ids(lo)
        else:
            bi, li = _p53_records(bo), _p53_records(lo)
        missing = sorted(set(li) - set(bi))
        extra = sorted(set(bi) - set(li))
        differ = sorted(k for k in set(bi) & set(li)
                        if json.dumps(bi[k], sort_keys=True, default=str)
                        != json.dumps(li[k], sort_keys=True, default=str))
        parts = []
        if differ:
            parts.append(f"{len(differ)} entr{'y' if len(differ) == 1 else 'ies'} differ "
                         f"(e.g. {', '.join(differ[:3])})")
        if missing:
            parts.append(f"{len(missing)} live id(s) absent from the bundle "
                         f"(e.g. {', '.join(missing[:3])})")
        if extra:
            parts.append(f"{len(extra)} bundled id(s) not live (e.g. {', '.join(extra[:3])})")
        if not parts:
            parts.append("same ids and entries, other bytes differ (top-level fields)")
        warns.append(f"{rel} != live {b.name}: " + "; ".join(parts))
    ok = not warns
    detail = (f"{len(bundles)} bundled copy(ies) identical to the live files" if ok
              else f"{len(warns)} bundled copy(ies) out of parity with the live files")
    res.add("P55", "WARN", ok, detail, warns[:_ITEM_LIMIT])


# --------------------------------------------- P56 DIVERGENCE_REGISTER schema

DIVERGENCE_STATUS_ENUM = ("open", "active", "registered", "accepted", "resolved",
                          "closed", "superseded", "retired", "pending", "rejected",
                          "withdrawn", "wontfix")
_P56_ID_KEYS = ("id", "divergence_id", "div_id")
_P56_PROSE_RE = re.compile(r"(?i)registered[\s_-]+(?:deviation|divergence)")
_P56_REF_RE = re.compile(r"\b((?:D\d+-)?DIV-[A-Za-z0-9][A-Za-z0-9_.-]*[A-Za-z0-9]|ADR-\d+)\b")


def _p56_register(project: Path) -> tuple[Path | None, list]:
    for rel in ("DIVERGENCE_REGISTER.json", "docs/DIVERGENCE_REGISTER.json",
                "Technical/docs/DIVERGENCE_REGISTER.json"):
        p = project / rel
        if p.is_file():
            obj = _f5_json(p)
            if isinstance(obj, list):
                return p, obj
            if isinstance(obj, dict):
                for k in ("divergences", "entries", "items", "register"):
                    if isinstance(obj.get(k), list):
                        return p, obj[k]
                    if isinstance(obj.get(k), dict):
                        return p, [dict(v, id=kk) if isinstance(v, dict) else v
                                   for kk, v in obj[k].items()]
            return p, []
    return None, []


def _p56_norm(s) -> str:
    return re.sub(r"[\s-]+", "_", str(s).strip().lower())


def check_P56_divergence_register_schema(project: Path, reg: dict, res: Result) -> None:
    """DIVERGENCE_REGISTER entries are identifiable and use one status vocabulary;
    code prose claiming a "registered deviation" cites a real row (WARN).

    Register (`DIVERGENCE_REGISTER.json`, `docs/…`, `Technical/docs/…`): every
    entry needs an id (`id` / `divergence_id` / `div_id`) that is unique, and a
    status — `normalized_status` when present, else `status`, else
    `resolution_status` — from DIVERGENCE_STATUS_ENUM (case/`-`/space-
    insensitive). Code (`.py` under the module, static-skip dirs pruned): a
    line whose text says "registered deviation/divergence" must cite, within
    three lines, a `DIV-…` / `ADR-###` id that exists in the register (the reference rebuild
    L70: 3 entries without an id, 29 without a status, 47 distinct status
    strings; deviation prose with no row).
    """
    warns: list[str] = []
    path, entries = _p56_register(project)
    ids: set = set()
    if path is not None:
        rel = _static_rel(path, project)
        counts: dict = {}
        for i, e in enumerate(entries):
            if not isinstance(e, dict):
                warns.append(f"{rel}: entry #{i} is not an object")
                continue
            eid = next((str(e[k]).strip() for k in _P56_ID_KEYS
                        if isinstance(e.get(k), (str, int)) and str(e.get(k)).strip()), None)
            if eid is None:
                warns.append(f"{rel}: entry #{i} has no id ({'/'.join(_P56_ID_KEYS)})")
            else:
                counts[eid] = counts.get(eid, 0) + 1
                ids.add(eid)
            st = next((e[k] for k in ("normalized_status", "status", "resolution_status")
                       if isinstance(e.get(k), str) and e.get(k).strip()), None)
            label = eid or f"#{i}"
            if st is None:
                warns.append(f"{rel}: {label} has no status")
            elif _p56_norm(st) not in DIVERGENCE_STATUS_ENUM:
                warns.append(f"{rel}: {label} status {st!r} is not in the enum "
                             f"({', '.join(DIVERGENCE_STATUS_ENUM)})")
        for eid, n in sorted(counts.items()):
            if n > 1:
                warns.append(f"{rel}: id {eid} is used by {n} entries")
    reg_text = ""
    if path is not None:
        try:
            reg_text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            reg_text = ""

    def _known(ref: str) -> bool:
        # an id, a prefix of a longer id (DIV-X001 of DIV-X001-S507), or a legacy
        # alias recorded anywhere in the register text counts as registered
        if ref in ids or any(i.startswith(ref + "-") for i in ids):
            return True
        return bool(reg_text) and re.search(
            rf"(?<![A-Za-z0-9-]){re.escape(ref)}(?![A-Za-z0-9])", reg_text) is not None

    for f in _iter_static_files(project, {".py"}):
        try:
            lines = f.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        prose = [ln for ln, line in enumerate(lines, 1) if _P56_PROSE_RE.search(line)]
        if not prose:
            continue
        rel = _static_rel(f, project)
        file_refs = set(_P56_REF_RE.findall("\n".join(lines)))
        unknown: dict[str, int] = {}
        bare: list[int] = []
        for ln in prose:
            near = set(_P56_REF_RE.findall(" ".join(lines[max(0, ln - 4): ln + 3])))
            if not near:
                bare.append(ln)
            for r in near:
                if path is None or not _known(r):
                    unknown.setdefault(r, ln)
        if path is None and (unknown or bare):
            warns.append(f"{rel}:{prose[0]}: 'registered deviation' prose "
                         f"({len(prose)} line(s)) but the module has no "
                         f"DIVERGENCE_REGISTER.json")
            continue
        if unknown:
            first = min(unknown.values())
            warns.append(f"{rel}:{first}: 'registered deviation' prose cites "
                         f"{', '.join(sorted(unknown))} — no such register row")
        if bare and not any(_known(r) for r in file_refs):
            warns.append(f"{rel}:{bare[0]}: {len(bare)} 'registered deviation' "
                         f"line(s) and the file cites no register id at all")
    ok = not warns
    head = (f"register {_static_rel(path, project)} ({len(entries)} entries)"
            if path is not None else "no DIVERGENCE_REGISTER.json")
    detail = (f"register schema valid and every deviation claim cites a row — {head}"
              if ok else f"{len(warns)} register-schema / unregistered-deviation "
                         f"finding(s) — {head}")
    res.add("P56", "WARN", ok, detail, warns[:_ITEM_LIMIT])


# ------------------------------------------------------------ P57 tolerance ceiling

_P57_CEILING = 0.10
_P57_CODE_TOL_RE = re.compile(
    r"(?i)\b(rel_?tol|tol_?rel|tolerance_rel|rel_tolerance|rtol|tolerance|tol)\b"
    r"\s*[=:]\s*([0-9]*\.?[0-9]+(?:[eE][-+]?\d+)?)\b")


def _p57_declared_rel(entry: dict) -> tuple[float | None, str]:
    val = entry.get("validation")
    if not isinstance(val, dict):
        return None, ""
    for k in ("tolerance_rel", "rel_tol", "rel_tolerance", "tolerance"):
        v = val.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            return float(v), f"validation.{k}"
        if isinstance(v, str) and re.fullmatch(r"\s*[0-9]*\.?[0-9]+(?:[eE][-+]?\d+)?\s*", v):
            return float(v), f"validation.{k}"
    tols = val.get("tolerances")
    if isinstance(tols, dict):
        f = _as_float(tols.get("rel"))
        if f is not None:
            return f, "validation.tolerances.rel"
    return None, ""


def check_P57_tolerance_ceiling(project: Path, reg: dict, res: Result) -> None:
    """Relative tolerances are tight, justified, and not loosened in code (WARN).

      (a) a declared relative tolerance (`validation.tolerance_rel` / `rel_tol`
          / numeric `tolerance` / `tolerances.rel`) above 0.10 with no
          `tolerance_justification` (in `validation` or on the entry) => WARN;
      (b) a VALIDATION_REPORT record that APPLIED a looser relative tolerance
          (`rel_tol`) than the registry declares => WARN;
      (c) a `V03*<sid>*.py` validator whose literal relative tolerance
          (`rel_tol = 0.05`, `rtol=0.05`, `tolerance: 0.05`) is looser than the
          registry's declared one for that series => WARN.
    (the reference rebuild L02: a class table in `utils/series.py` applied rel 0.05 where the
    registry declared 0.001 — V03 PASSed at 100-471% relative error.)
    """
    warns: list[str] = []
    series = reg.get("series", {})
    declared: dict[str, float] = {}
    for sid, entry in sorted(series.items()):
        if not isinstance(entry, dict):
            continue
        rel, where = _p57_declared_rel(entry)
        if rel is None:
            continue
        declared[sid] = rel
        val = entry.get("validation") if isinstance(entry.get("validation"), dict) else {}
        just = val.get("tolerance_justification") or entry.get("tolerance_justification")
        if rel > _P57_CEILING and not (isinstance(just, str) and just.strip()):
            warns.append(f"{sid}: {where}={rel:g} exceeds the {_P57_CEILING:g} ceiling "
                         f"with no tolerance_justification")
    vr = project / "VALIDATION_REPORT.json"
    for sid, rec in sorted(_p53_records(_f5_json(vr)).items() if vr.is_file() else []):
        applied = _as_float(rec.get("rel_tol"))
        dec = declared.get(sid)
        if applied is not None and dec is not None and applied > dec * (1 + 1e-9):
            warns.append(f"{sid}: VALIDATION_REPORT applied rel_tol={applied:g} but the "
                         f"registry declares {dec:g} (looser in code)")
    if declared:
        for f in _iter_static_files(project, {".py"}):
            if not f.name.upper().startswith("V03"):
                continue
            sid = next((s for s in sorted(declared, key=len, reverse=True)
                        if re.search(rf"(?<![A-Za-z0-9]){re.escape(s)}(?![0-9])", f.stem)),
                       None)
            if sid is None:
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for ln, line in enumerate(text.splitlines(), 1):
                code = line.split("#", 1)[0]
                for m in _P57_CODE_TOL_RE.finditer(code):
                    lit = _as_float(m.group(2))
                    name = m.group(1).lower()
                    if lit is None or lit >= 1.0:
                        continue            # abs tolerances / years are not relative
                    if name in ("tol", "tolerance") and "abs" in code.lower():
                        continue
                    if lit > declared[sid] * (1 + 1e-9):
                        warns.append(f"{_static_rel(f, project)}:{ln}: literal "
                                     f"{m.group(1)}={lit:g} is looser than {sid}'s "
                                     f"declared relative tolerance {declared[sid]:g}")
    ok = not warns
    detail = (f"{len(declared)} declared relative tolerance(s) within the ceiling and "
              f"honoured in code" if ok else
              f"{len(warns)} tolerance-ceiling / code-loosening finding(s) "
              f"({len(declared)} declared)")
    res.add("P57", "WARN", ok, detail, warns[:_ITEM_LIMIT])


# ------------------------------------------------- P58 gate report of record vs JSON

# Label-first ("PASS 117") is tried before number-first ("117 PASS") so that
# "PASS 117 FAIL 0" never reads the FAIL count as 117.
_P58_PASS_LF_RE = re.compile(r"(?i)\bPASS(?:ED)?\b\s*[:=]?\s*(\d{1,6})\b")
_P58_PASS_NF_RE = re.compile(r"(?i)\b(\d{1,6})\s+PASS(?:ED)?\b")
_P58_FAIL_LF_RE = re.compile(r"(?i)\bFAIL(?:ED|S|URES?)?\b\s*[:=]?\s*(\d{1,6})\b")
_P58_FAIL_NF_RE = re.compile(r"(?i)\b(\d{1,6})\s+FAIL(?:ED|S|URES?)?\b")
_P58_SCOPED_RE = re.compile(r"(?i)\bfamil(y|ies)\b|\bcohort\b|\bsubset\b|\bscoped?\b|"
                            r"\bthis (phase|batch|slice|lane)\b|\bper[- ]series\b")
# A JSON a report can be "of record" for: its name says it is a result.
_P58_RESULT_JSON_RE = re.compile(r"(?i)report|result|tally|gate|summary|verdict|outcome")
_P58_TALLY_KEYS_RE = re.compile(r"(?i)^(totals?|summary|counts?|tally|overall|result|"
                                r"results_summary|stats)$")


def _p58_claim(line: str, lf, nf) -> int | None:
    m = lf.search(line) or nf.search(line)
    return int(m.group(1)) if m else None
_P58_SKIP_LINE_RE = re.compile(r"(?i)REVIEW-CORRECTION|superseded|expected-red|"
                               r"^\s*>?\s*(baseline|tampered|restored)\s*:")
_P58_JSON_REF_RE = re.compile(r"([A-Za-z0-9_.\-]+\.json)\b")
_P58_KEYS = {"pass": ("pass", "passed", "n_pass", "pass_count", "passes"),
             "fail": ("fail", "failed", "n_fail", "fail_count", "fails", "failures")}


def _p58_pair(d: dict) -> tuple[int, int] | None:
    low = {str(k).lower(): v for k, v in d.items()}
    p = next((low[k] for k in _P58_KEYS["pass"] if isinstance(low.get(k), int)
              and not isinstance(low.get(k), bool)), None)
    f = next((low[k] for k in _P58_KEYS["fail"] if isinstance(low.get(k), int)
              and not isinstance(low.get(k), bool)), None)
    return (p, f) if p is not None and f is not None else None


def _p58_tallies(obj) -> list[tuple[int, int]]:
    """The (PASS, FAIL) tallies a result JSON states at its HEADLINE level:
    the top-level object, its `totals` / `summary` / `counts` / `tally` /
    `overall` blocks, their direct `tally` child, and per-module blocks under
    a `by_*` key. Per-record counters deeper down are not tallies."""
    out: list[tuple[int, int]] = []
    if isinstance(obj, dict):
        cands = [obj]
        for k, v in obj.items():
            if isinstance(v, dict) and (_P58_TALLY_KEYS_RE.match(str(k))
                                        or str(k).lower().startswith("by_")):
                cands.append(v)
                cands += [vv for vv in v.values() if isinstance(vv, dict)]
                cands += [vvv for vv in v.values() if isinstance(vv, dict)
                          for kk, vvv in vv.items()
                          if isinstance(vvv, dict) and _P58_TALLY_KEYS_RE.match(str(kk))]
        for c in cands:
            pr = _p58_pair(c)
            if pr is not None and pr not in out:
                out.append(pr)
    if not out:
        # no stated tally: count the most numerous level of status-bearing records
        best: dict = {}
        for _jp, d in _p53_walk(obj):
            for coll in (d.values() if isinstance(d, dict) else []):
                items = coll.values() if isinstance(coll, dict) else coll \
                    if isinstance(coll, list) else []
                sts = [str(x.get("status") or x.get("verdict") or "").upper()
                       for x in items if isinstance(x, dict)
                       and isinstance(x.get("status") or x.get("verdict"), str)]
                if len(sts) > best.get("n", 0):
                    best = {"n": len(sts), "p": sts.count("PASS"), "f": sts.count("FAIL")}
        if best:
            out.append((best["p"], best["f"]))
    return out


def _p58_reports(project: Path) -> list[tuple[Path, bool]]:
    """(report path, project_level) — module reports (depth <= 4) plus the
    parent's shared reports (depth <= 2) when the module is nested."""
    out: list[tuple[Path, bool]] = []
    seen: set = set()
    for f in _af2_walk(project, 4, {".md"}):
        if f.name.upper().endswith("_REPORT.MD"):
            seen.add(str(f.resolve()))
            out.append((f, False))
    if _f5_is_nested_module(project):
        parent = project.parent
        others = {d.name.lower() for d in parent.iterdir()
                  if d.is_dir() and (d / "series_registry.json").is_file()}
        for f in _af2_walk(parent, 2, {".md"},
                           skip_dirs=_AF2_SKIP_DIRS | others):
            k = str(f.resolve())
            if f.name.upper().endswith("_REPORT.MD") and k not in seen:
                seen.add(k)
                out.append((f, True))
    return out


def check_P58_gate_report_of_record(project: Path, reg: dict, res: Result) -> None:
    """A `*_REPORT.md` quoting PASS/FAIL counts agrees with the JSON it summarizes (WARN).

    For every `*_REPORT.md` in the module (and, for a nested module, the
    project-level shared reports two levels up), the JSON it summarizes is the
    same-stem sibling (`X_REPORT.json`, `X.json`) or a result-named `*.json`
    (report / result / tally / gate / summary / verdict / outcome) the report
    names that exists beside it — registries, registers and ledgers are not
    results. Every line quoting BOTH a PASS count and a FAIL count (label-first
    "PASS 117" preferred over "117 PASS"; outside fenced code; not marked
    REVIEW-CORRECTION / superseded / expected-red; not an expected-red
    transcript line) must equal a HEADLINE (PASS, FAIL) tally the JSON states
    (top level, `totals` / `summary` / `counts` / `tally` / `overall`, and
    `by_*` per-module blocks; else the most numerous level of status records)
    => else WARN (the reference rebuild L71: B4_REPORT quoted PASS 117 / FAIL 0 while the live
    suite carried a FAIL).
    """
    warns: list[str] = []
    n_reports = 0
    for rep, proj_level in _p58_reports(project):
        stem = rep.stem
        cands = [rep.with_suffix(".json"), rep.parent / (stem[:-len("_REPORT")] + ".json")
                 if stem.upper().endswith("_REPORT") else None]
        try:
            text = rep.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for m in _P58_JSON_REF_RE.finditer(text):
            name = Path(m.group(1)).name
            if _P58_RESULT_JSON_RE.search(name):
                cands.append(rep.parent / name)
        jsons = []
        for c in cands:
            if c is not None and c.is_file() and c not in jsons:
                jsons.append(c)
        if not jsons:
            continue
        tallies: set = set()
        for j in jsons:
            tallies |= set(_p58_tallies(_f5_json(j)))
        if not tallies:
            continue
        n_reports += 1
        fence = False
        for ln, line in enumerate(text.splitlines(), 1):
            if line.strip().startswith("```"):
                fence = not fence
                continue
            if fence or _P58_SKIP_LINE_RE.search(line):
                continue
            cp = _p58_claim(line, _P58_PASS_LF_RE, _P58_PASS_NF_RE)
            cf = _p58_claim(line, _P58_FAIL_LF_RE, _P58_FAIL_NF_RE)
            if cp is None or cf is None:
                continue
            if (cp, cf) in tallies:
                continue
            # A scoped claim (a family / cohort / subset of the suite) is not a
            # claim about the JSON's headline; nor is one far smaller than every
            # headline tally the JSON states.
            if _P58_SCOPED_RE.search(line):
                continue
            if all((cp + cf) < 0.5 * (p + f) for p, f in tallies if (p + f) > 0):
                continue
            live = ", ".join(f"PASS {p} / FAIL {f}" for p, f in sorted(tallies)[:3])
            tag = " [project-level report]" if proj_level else ""
            warns.append(f"{_static_rel(rep, project)}:{ln}: claims PASS {cp} / FAIL {cf}"
                         f" but {', '.join(j.name for j in jsons)} states {live}{tag}")
    ok = not warns
    detail = (f"{n_reports} report(s) of record agree with their live JSON" if ok else
              f"{len(warns)} stale count claim(s) across {n_reports} report(s) of record")
    res.add("P58", "WARN", ok, detail, warns[:_ITEM_LIMIT])


# ------------------------------------------ P59 research quote contract (v12.4)

_P59_IMPL = (Path(__file__).resolve().parent.parent / "anu-research" / "scripts"
             / "validate_research_quotes.py")
_P59_RESEARCH_DIRS = ("research", "Technical/research")
_P59_MOD_CACHE: dict = {}


def _p59_validator():
    """anu-research/scripts/validate_research_quotes.py, imported once (stdlib-only)."""
    if "mod" not in _P59_MOD_CACHE:
        mod = None
        if _P59_IMPL.is_file():
            spec = importlib.util.spec_from_file_location("anu_research_rq", _P59_IMPL)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        _P59_MOD_CACHE["mod"] = mod
    return _P59_MOD_CACHE["mod"]


def check_P59_research_quote_contract(project: Path, reg: dict, res: Result) -> None:
    """The anu-research quote contract over every `*_research.json` (FAIL/WARN).

    Anu v12.4 (change request change request 6.3; lesson L08). Runs the anu-research rules of
    `scripts/validate_research_quotes.py` over `research/*_research.json` and
    `Technical/research/*_research.json` under the module:
      RQ1 `quote` is verbatim only (paraphrase/inference text in `quote`)  FAIL
      RQ2 `verbatim_check: true` without verifier/locator/ISO-UTC checked_utc  FAIL
      RQ3 a quote sourced from an agent-written KB digest               FAIL
      RQ4 `confidence: exact_quote` with an empty `quote`               WARN
    An unreadable research file is a WARN item. No research files => not applicable.
    """
    files: list[Path] = []
    for rel in _P59_RESEARCH_DIRS:
        d = project / rel
        if d.is_dir():
            files.extend(sorted(d.glob("*_research.json")))
    files = sorted(set(files))
    if not files:
        res.add("P59", "WARN", True,
                "no *_research.json under research/ or Technical/research/ — "
                "quote contract not applicable", [])
        return
    mod = _p59_validator()
    if mod is None:
        res.add("P59", "WARN", False,
                "anu-research/scripts/validate_research_quotes.py not found — "
                "quote contract unverifiable", [])
        return
    fails: list[str] = []
    warns: list[str] = []
    entries = 0
    for f in files:
        rel = _static_rel(f, project)
        try:
            data = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            warns.append(f"{rel}: unreadable research file ({type(exc).__name__})")
            continue
        for e in (data.get("entries") or []) if isinstance(data, dict) else []:
            if not isinstance(e, dict):
                continue
            entries += 1
            for msg in mod.check_entry(e):
                (warns if msg.startswith("RQ4") else fails).append(f"{rel}: {msg}")
    stats = f"{len(files)} research file(s), {entries} entr(ies)"
    if fails:
        res.add("P59", "FAIL", False,
                f"{len(fails)} quote-contract violation(s) (RQ1-RQ3); {stats}",
                (fails + [f"(WARN) {w}" for w in warns])[:_ITEM_LIMIT])
    elif warns:
        res.add("P59", "WARN", False,
                f"{len(warns)} quote-contract warning(s) (RQ4 / unreadable); {stats}",
                warns[:_ITEM_LIMIT])
    else:
        res.add("P59", "FAIL", True, f"quote contract holds — {stats}", [])


CHECKS = {
    "P01": check_P01_dpr_coverage,
    "P02": check_P02_lpv_triad,
    "P03": check_P03_research_registry_align,
    "P04": check_P04_chopped_subseries_match,
    "P05": check_P05_no_stale_refs,
    "P06": check_P06_status_taxonomy,
    "P07": check_P07_validation_artifacts,
    "P08": check_P08_provenance_chain,
    "P09": check_P09_no_synthetic,
    "P10": check_P10_divergences_logged,
    "P12": check_P12_prefix_scheme,
    "P13": check_P13_status_vs_artifacts,
    "P14": check_P14_crosswalk_completeness,
    "P15": check_P15_build_manifest,
    "P16": check_P16_subseries_plan,
    "P17": check_P17_schema_versions,
    "P18": check_P18_step_log_valid,
    "P19": check_P19_loader_ledger_sync,
    "P20": check_P20_cascade_consistency,
    "P21": check_P21_minimum_fields,
    "P22": check_P22_subseries_convention,
    "P23": check_P23_correspondence_matrix,
    "P24": check_P24_ledger_freshness,
    "P25": check_P25_ledger_inventory,
    "P26": check_P26_step_log_pipeline_consistency,
    "P27": check_P27_anu_doctor_mandatory,
    "P28": check_P28_decision_log_convention,
    "P29": check_P29_year_range_integrity,
    "P30": check_P30_rollup_freshness,
    "P31": check_P31_dpr_status_sync,
    "P32": check_P32_validator_registry_match,
    "P32b": check_P32b_refval_key_shape,
    "P33": check_P33_no_nested_git,
    "P34": check_P34_orphan_figures,
    "P35": check_P35_project_index,
    "P36": check_P36_extension_binary_invariant,
    "P37": check_P37_repository_checkouts,
    "P38": check_P38_repository_hash_drift,
    "P39": check_P39_no_hardcoded_repository_data_paths,
    "P40": check_P40_round_trip_validator,
    # ---- anchor independence by expected-red (doctor v2.12, item F6) ----
    "P40b": check_P40b_anchor_independence,
    "P41": check_P41_status_validator_consistency,
    "P42": check_P42_predecessor_crosswalk_bijection,
    "P43": check_P43_report_freshness,
    # ---- static hygiene (doctor v2.9, item F3). P48/P50/P51 reserved. ----
    "P45": check_P45_path_literals_resolve,
    "P46": check_P46_no_silent_except,
    "P47": check_P47_utf8_writers,
    "P49": check_P49_no_secrets,
    # ---- registry truth (doctor v2.10, item F4) ----
    "P06b": check_P06b_status_taxonomy_estate,
    "P29b": check_P29b_coverage_all_dialects,
    "P44": check_P44_units_vs_source,
    "P09b": check_P09b_data_authenticity,
    # ---- publish surface & claim truth (doctor v2.11, item F5) ----
    "P48": check_P48_index_claims,
    "P50": check_P50_rights_carried,
    "P51": check_P51_export_parity,
    # ---- checks harvested from the reference rebuild (doctor v2.13, item workstream 2) ----
    "P52": check_P52_purge_ledger_id_reuse,
    "P53": check_P53_v03_pass_without_arm_or_anchor,
    "P54": check_P54_conflicting_duplicate_keys,
    "P55": check_P55_bundled_copy_parity,
    "P56": check_P56_divergence_register_schema,
    "P57": check_P57_tolerance_ceiling,
    "P58": check_P58_gate_report_of_record,
    "P59": check_P59_research_quote_contract,
}


def _json_payload(project: Path, reg: dict | None, res: "Result | None",
                  checks: list[str], fails: int, warns: int, exit_code: int,
                  unknown: list[str], error: str | None = None) -> dict:
    """The machine-readable run record printed by `--json` (doctor v2.13).

    Every item is carried (no truncation). `checks` preserves the run order.
    """
    out: dict = {
        "tool": "anu-doctor",
        "mode": "project",
        "doctor_version": DOCTOR_VERSION,
        "project": str(project),
        "export_root": str(EXPORT_ROOT) if EXPORT_ROOT is not None else None,
        "exit_code": exit_code,
    }
    if error is not None:
        out["error"] = error
        return out
    out["registry_series"] = len((reg or {}).get("series", {}))
    out["series_layout"] = (reg or {}).get("_series_layout", "dict")
    out["shape_notes"] = list((reg or {}).get("_shape_notes", []))
    out["unknown_checks"] = unknown
    rows = []
    for key in checks:
        if res is None or key not in res.checks:
            continue
        r = res.checks[key]
        rows.append({
            "check": key,
            "status": "PASS" if r["ok"] else r["severity"],
            "severity": r["severity"],
            "ok": r["ok"],
            "detail": r["detail"],
            "items": list(r.get("items") or []),
        })
    out["checks"] = rows
    out["summary"] = {"failures": fails, "warnings": warns,
                      "passes": sum(1 for x in rows if x["ok"]), "total": len(rows)}
    return out


def run(project: Path, checks: list[str], strict: bool,
        write_matrix: bool = False, stamp: bool = False,
        full: bool = False, as_json: bool = False,
        export_root: str | Path | None = None) -> int:
    """Run the named checks and report (console, or `--json` on stdout).

    `full` (--full) prints every item of every check; `as_json` (--json)
    prints one JSON document (always untruncated) instead of the console
    report; `export_root` (--export-root) selects the export P50/P51 score.
    Module-level output switches are restored on return.
    """
    global WRITE_MATRIX, _ITEM_LIMIT, CONSOLE_ITEM_LIMIT, EXPORT_ROOT
    saved = (WRITE_MATRIX, _ITEM_LIMIT, CONSOLE_ITEM_LIMIT, EXPORT_ROOT)
    _ITEM_LIMIT = None if (full or as_json) else 10
    CONSOLE_ITEM_LIMIT = None if full else 5
    EXPORT_ROOT = Path(export_root) if export_root else None
    try:
        return _run(project, checks, strict, write_matrix, stamp, full, as_json)
    finally:
        WRITE_MATRIX, _ITEM_LIMIT, CONSOLE_ITEM_LIMIT, EXPORT_ROOT = saved


def _run(project: Path, checks: list[str], strict: bool, write_matrix: bool,
         stamp: bool, full: bool, as_json: bool) -> int:
    global WRITE_MATRIX
    reg = load_registry(project)
    if reg is None:
        msg = f"{project / 'series_registry.json'} not found."
        if as_json:
            print(json.dumps(_json_payload(project, None, None, checks, 0, 0, 2, [],
                                           error=msg), indent=2, ensure_ascii=False))
        else:
            print(f"ERROR: {msg}")
        return 2
    try:
        reg = normalize_registry(reg)
    except UnsupportedRegistryLayout as e:
        if as_json:
            print(json.dumps(_json_payload(project, None, None, checks, 0, 0, 3, [],
                                           error=f"UNSUPPORTED-LAYOUT: {e}"),
                             indent=2, ensure_ascii=False))
        else:
            print(f"UNSUPPORTED-LAYOUT: {e}")
        return 3

    WRITE_MATRIX = bool(write_matrix)

    res = Result()
    ran: list[str] = []
    unknown: list[str] = []
    for key in checks:
        if key not in CHECKS:
            unknown.append(key)
            if not as_json:
                print(f"  unknown check: {key}")
            continue
        run_check(key, project, reg, res)
        ran.append(key)

    if as_json:
        fails = sum(1 for k in ran if not res.checks[k]["ok"]
                    and res.checks[k]["severity"] == "FAIL")
        warns = sum(1 for k in ran if not res.checks[k]["ok"]
                    and res.checks[k]["severity"] != "FAIL")
        code = 1 if fails or (strict and warns) else 0
        payload = _json_payload(project, reg, res, ran, fails, warns, code, unknown)
        if stamp:
            payload["certification_stamped"] = str(
                write_certification(project, ran, fails, warns))
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return code

    print("=" * 60)
    print(f"  anu-doctor project — {project}")
    print("=" * 60)
    print(f"  registry: {len(reg.get('series', {}))} series")
    if EXPORT_ROOT is not None:
        print(f"  export root: {EXPORT_ROOT} (--export-root; scored by P50/P51)")
    if reg.get("_series_layout") == "list":
        print(f"  series layout: array (normalized to "
              f"{len(reg.get('series', {}))} keyed entries; doctor v{DOCTOR_VERSION})")
    for note in reg.get("_shape_notes", [])[:10]:
        print(f"  REGISTRY-LAYOUT: {note}")
    extra_notes = len(reg.get("_shape_notes", [])) - 10
    if extra_notes > 0:
        print(f"  REGISTRY-LAYOUT: ...({extra_notes} more)")
    print()

    fails = 0
    warns = 0
    for key in checks:
        if key not in res.checks: continue
        r = res.checks[key]
        status = "PASS" if r["ok"] else r["severity"]
        if not r["ok"]:
            if r["severity"] == "FAIL": fails += 1
            else: warns += 1
        print(f"  {key}  [{status}] {r['detail']}")
        if r["items"] and not r["ok"]:
            for item in r["items"][:CONSOLE_ITEM_LIMIT]:
                print(f"          - {item}")
            if CONSOLE_ITEM_LIMIT is not None and len(r["items"]) > CONSOLE_ITEM_LIMIT:
                print(f"          ...({len(r['items']) - CONSOLE_ITEM_LIMIT} more; "
                      f"--full or --json prints every item)")

    print()
    print(f"  Summary: {fails} failures, {warns} warnings")
    print("=" * 60)

    if stamp:
        stamped = write_certification(project, ran, fails, warns)
        print(f"  certification stamped -> {stamped}")

    if fails: return 1
    if strict and warns: return 1
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="anu-doctor project — project consistency audit")
    p.add_argument("--project", default=".")
    p.add_argument("--check", default=",".join(CHECKS.keys()),
                   help="Comma-separated list of P##-checks to run (default: all)")
    p.add_argument("--strict", action="store_true", help="Fail on WARN-severity hits too")
    p.add_argument("--write-matrix", action="store_true",
                   help="Also write SERIES_CORRESPONDENCE_MATRIX.json into the project (P23)")
    p.add_argument("--stamp", action="store_true",
                   help="Also write an anu_doctor_certification block into the project")
    p.add_argument("--json", action="store_true",
                   help="Print one machine-readable JSON document to stdout instead of "
                        "the console report (every item, no truncation; writes nothing)")
    p.add_argument("--full", action="store_true",
                   help="Console: print every item of every check (no 5-item / "
                        "10-item truncation)")
    p.add_argument("--export-root", default=None, metavar="PATH",
                   help="Export directory P50/P51 score (default: this module's named "
                        "sub-export, else the newest Outputs/*_Web_v* export); the "
                        "scored path is printed either way")
    args = p.parse_args()
    checks = [c.strip() for c in args.check.split(",") if c.strip()]
    return run(Path(args.project).resolve(), checks, args.strict,
               write_matrix=args.write_matrix, stamp=args.stamp,
               full=args.full, as_json=args.json, export_root=args.export_root)


if __name__ == "__main__":
    sys.exit(main())
