"""Anu Framework mutation-testing harness — a permanent regression tool for the
two-layer validation architecture (round-trip V03 + independent anchor suite).

This is the FRAMEWORK-GENERALIZED copy (anu-replicator skill). It is a
project-root-parameterized, registry-driven port of the reference project B reference tool
(`<archived-project-path>`, archived, kept as-is). Point it at any Anu
project laid out per the anu-replicator standard and it exercises that project's
validators without edits to the project. See
`docs/ANU_VALIDATION_ANCHORS_PATTERN.md` §9 for the doctrine.

WHAT IT DOES
------------
For each selected series it applies three orthogonal corruptions to the *processed*
long-form parquet the validators consume, then runs BOTH validation layers against the
mutated data and asserts they FAIL (catch the corruption):

  * scale_+1pct    — every ``value`` x 1.01 (uniform +1% level bias)
  * shift_year_+1  — every ``year`` + 1 (temporal misalignment)
  * swap_2_mid     — swap ``value`` of two mid-region rows chosen to differ by >1%

Coverage is the UNION of the two layers, matching the production validators:
  * the series' round-trip ``V03_<sid>.py`` ``run()`` (FAIL / ERROR = caught), AND
  * the Decision-0011 independent-anchor suite (anchors / splice / plausibility FAIL = caught).
A mutation is CAUGHT if either layer fires, BLIND if both stay green. A BLIND cell is a
validation blind spot and fails the run (nonzero exit) UNLESS it is a documented
structural exemption (``mutation_exemptions.json``). Projects with no anchor lib degrade
gracefully to Layer-A-only coverage (the anchor layer reports caught=False).

REGISTRY-DRIVEN SELECTION
-------------------------
``--anchored`` selects every series whose ``series_registry.json`` entry carries a
``validation.independent_anchors`` / ``.plausibility_rules`` / ``.anchors`` block.
``--sample N --seed K`` draws a seeded stratified sample across validation strata.
``--series SID…`` runs an explicit list. Selection reads the registry, never a hard list.

CANONICAL SAFETY
----------------
The canonical tree is NEVER touched. A throwaway ``<PROJECT>/`` mirror is built under a
``tempfile`` dir; ``<PROJECT>_PROJECT_ROOT`` is pointed at it so the project's
``utils.paths`` (or equivalent) resolves every data read/write into the mirror. Validator
*code* is imported from the canonical code tree; only *data* is redirected. All mutations
and all report writes land in the mirror, which is removed on exit
(``--keep-workdir`` to retain for inspection).

PROJECT LAYOUT (defaults, overridable)
--------------------------------------
Resolved relative to ``--project-root`` (autodetected by walking up from CWD for a dir
containing ``Technical/series_registry.json`` when omitted):

  code       Technical/code                     (holds V03_validators/, utils/)
  processed  Technical/data/processed           (the *.parquet the validators read)
  registry   Technical/series_registry.json
  salvaged   SalvagedInputs                     (read-surface subdirs, --salvaged-subdir)
  env var    <DIRNAME_UPPER>_PROJECT_ROOT       (e.g. EXAMPLE_PROJECT_ROOT)

Override any of these with the matching CLI flag if a project deviates from the standard.

USAGE
-----
    python mutation_check.py --project-root <workspace>/<Project>/Technical/<module> --anchored
    python mutation_check.py --project-root <workspace>/<Project>/Technical/<module> --series S201
    python mutation_check.py --project-root <ROOT> --sample 20 --seed 7 --out matrix.json

Exit code 0 = every mutation caught (or documented-exempt) and every baseline runnable.
Exit code 1 = at least one non-exempt BLIND cell or a NOT-RUNNABLE baseline (see report).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import shutil
import sys
import tempfile
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

os.environ.setdefault("PYTHONIOENCODING", "utf-8")


# ---------------------------------------------------------------------------
# Project configuration (paths only — NO data reads/writes into canonical)
# ---------------------------------------------------------------------------
@dataclass
class Cfg:
    """Resolved, project-parameterized locations + conventions for one run."""
    root: Path                                   # project root (e.g. .../reference project B)
    name: str                                    # mirror dir name + env-var base
    code: Path                                   # canonical code tree (holds V03_validators/)
    proc: Path                                   # canonical processed parquet dir
    registry: Path                               # canonical series_registry.json
    salvaged: Path                               # read-surface root (may not exist)
    env_var: str                                 # env var the project's paths.py reads
    salvaged_subdirs: tuple = ()                 # small read-surface subdirs to mirror
    extra_read_subdirs: tuple = ()               # extra <root>/<sub> trees to mirror (round-trip truth)
    exemptions: Path = None                      # exemptions JSON


# reference project B reference defaults (the canonical layout every Anu project should follow).
# SalvagedInputs is large in reference project B (9.4 GB), but validators read only these small subdirs;
# methodology_library/ is deliberately NOT mirrored.
DEFAULT_SALVAGED_SUBDIRS = ("book_data", "extension_benchmarks",
                            "figures_reference", "methodology_decisions")
# Round-trip truth living under Technical/ (not SalvagedInputs): digitized-figure
# consensus CSVs some V03 validators compare against.
DEFAULT_EXTRA_READ_SUBDIRS = ("Technical/remediation",)


def resolve_cfg(args) -> Cfg:
    root = Path(args.project_root).resolve() if args.project_root else _autodetect_root()
    name = args.project_name or root.name
    code = (root / args.code_subdir).resolve()
    proc = (root / args.processed_subdir).resolve()
    registry = (root / args.registry_subpath).resolve()
    salvaged = (root / args.salvaged_subdir).resolve()
    env_var = args.env_var or f"{name.upper()}_PROJECT_ROOT"
    exemptions = (Path(args.exemptions).resolve() if args.exemptions
                  else (root / "Technical" / "tools" / "mutation_exemptions.json"))
    if not registry.exists():
        sys.exit(f"ERROR: registry not found at {registry} (bad --project-root/--registry-subpath?)")
    if not code.exists():
        sys.exit(f"ERROR: code tree not found at {code}")
    return Cfg(root=root, name=name, code=code, proc=proc, registry=registry,
               salvaged=salvaged, env_var=env_var,
               salvaged_subdirs=tuple(args.salvaged_subdirs or DEFAULT_SALVAGED_SUBDIRS),
               extra_read_subdirs=tuple(args.extra_read_subdirs or DEFAULT_EXTRA_READ_SUBDIRS),
               exemptions=exemptions)


def _autodetect_root() -> Path:
    """Walk up from CWD for a dir containing Technical/series_registry.json."""
    for cand in (Path.cwd(), *Path.cwd().parents):
        if (cand / "Technical" / "series_registry.json").exists():
            return cand.resolve()
    sys.exit("ERROR: could not autodetect --project-root (no Technical/series_registry.json "
             "found from CWD upward). Pass --project-root explicitly.")


# ---------------------------------------------------------------------------
# Mutations (swap logic is the review's corrected, materially-distinct version)
# ---------------------------------------------------------------------------
def mut_scale(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    df = df.copy()
    df["value"] = pd.to_numeric(df["value"], errors="coerce") * 1.01
    return df, "all values x1.01 (+1%)"


def mut_shift(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    df = df.copy()
    if "year" in df.columns:
        df["year"] = pd.to_numeric(df["year"], errors="coerce") + 1
    return df, "all years +1"


def _mid_distinct_pair(idx, df):
    """Pick two rows (by position in ``idx``) whose values differ by >1%, preferring
    the mid-region (1/3 & 2/3 anchors). Guarantees a *material* swap a real validator
    must catch (an equal-valued pick would be a vacuous no-op)."""
    if len(idx) < 2:
        return None
    vals = pd.to_numeric(df.loc[idx, "value"], errors="coerce")
    n = len(idx)
    a0, b0 = n // 3, 2 * n // 3
    best = None
    for a in range(n):
        for b in range(n):
            if a == b:
                continue
            vi, vj = vals.iloc[a], vals.iloc[b]
            if pd.isna(vi) or pd.isna(vj):
                continue
            denom = max(abs(vi), abs(vj), 1e-9)
            rel = abs(vi - vj) / denom
            if rel <= 0.01:
                continue
            cost = abs(a - a0) + abs(b - b0)
            if best is None or cost < best[0]:
                best = (cost, idx[a], idx[b], vi, vj)
    return best


def mut_swap(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    df = df.copy()
    subs = ([s for s in df["subseries_id"].dropna().unique()]
            if "subseries_id" in df.columns else [None])
    order = (sorted(subs, key=lambda s: -int((df["subseries_id"] == s).sum()))
             if subs != [None] else [None])
    pick = None
    for s in order:
        idx = (df.index[df["subseries_id"] == s].tolist() if s is not None else df.index.tolist())
        idx = sorted(idx, key=lambda k: pd.to_numeric(df.at[k, "year"], errors="coerce")
                     if "year" in df.columns else k)
        pick = _mid_distinct_pair(idx, df)
        if pick:
            break
    if pick is None:
        pick = _mid_distinct_pair(df.index.tolist(), df)
    if pick is None:
        return df, "swap SKIPPED (no pair of rows with >1% distinct values)"
    _, i, j, vi, vj = pick
    df.at[i, "value"], df.at[j, "value"] = vj, vi
    rel = abs(vi - vj) / max(abs(vi), abs(vj), 1e-9)
    return df, f"swap value rows {i}<->{j} (val {vi} <-> {vj}, rel {rel:.1%})"


MUTATIONS = {"scale_+1pct": mut_scale, "shift_year_+1": mut_shift, "swap_2_mid": mut_swap}


# ---------------------------------------------------------------------------
# Registry helpers (series selection + stratification)
# ---------------------------------------------------------------------------
def load_registry(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _validation(entry: dict) -> dict:
    return entry.get("validation") or {}


def has_independent_anchors(entry: dict) -> bool:
    return bool(_validation(entry).get("independent_anchors"))


def has_plausibility(entry: dict) -> bool:
    return bool(_validation(entry).get("plausibility_rules"))


def has_legacy_anchors(entry: dict) -> bool:
    """S801-style ``validation.anchors`` block (variance guard lives in its own V03)."""
    return bool(_validation(entry).get("anchors"))


def carries_anchor_or_plausibility(entry: dict) -> bool:
    return has_independent_anchors(entry) or has_plausibility(entry) or has_legacy_anchors(entry)


def anchored_series(registry: dict) -> list[str]:
    series = registry.get("series") or {}
    return sorted(sid for sid, e in series.items() if carries_anchor_or_plausibility(e))


def stratum_of(entry: dict) -> str:
    """Assign a series to a validation stratum for stratified sampling."""
    status = str(entry.get("status") or "")
    if has_independent_anchors(entry):
        return "independent_anchors"
    if has_legacy_anchors(entry):
        return "legacy_anchors"
    if has_plausibility(entry):
        return "plausibility_only"
    if status.startswith("data_unavailable"):
        return "data_unavailable"
    if status.startswith("study") or str(entry.get("xs_class") or "") == "external_study":
        return "study_replication"
    return "round_trip_only"


def stratified_sample(registry: dict, n: int, seed: int, cfg: Cfg) -> list[str]:
    """Seeded stratified sample: bucket validatable series by stratum, then draw
    round-robin across strata so every validation class is represented."""
    series = registry.get("series") or {}
    buckets: dict[str, list[str]] = {}
    for sid, e in series.items():
        if not (cfg.code / "V03_validators" / f"V03_{sid}.py").exists():
            continue
        buckets.setdefault(stratum_of(e), []).append(sid)
    rng = random.Random(seed)
    for b in buckets.values():
        rng.shuffle(b)
    order = sorted(buckets)
    picked: list[str] = []
    while len(picked) < n and any(buckets[s] for s in order):
        for s in order:
            if buckets[s]:
                picked.append(buckets[s].pop())
                if len(picked) >= n:
                    break
    return sorted(picked)


# ---------------------------------------------------------------------------
# Temp workdir (throwaway project mirror; canonical is never opened for write)
# ---------------------------------------------------------------------------
class WorkDir:
    """Builds ``<tmp>/<PROJECT>`` with a mutable processed/ + registry and read-only
    read-surface subdirs; keeps a pristine copy of every processed parquet for
    restore-between-mutations."""

    def __init__(self, cfg: Cfg, keep: bool = False):
        self.cfg = cfg
        self.keep = keep
        self.root = Path(tempfile.mkdtemp(prefix=f"{cfg.name.lower()}_mut_"))
        self.proj = self.root / cfg.name
        # mirror the canonical processed/ and registry into the same relative sub-paths
        self.proc = self.proj / cfg.proc.relative_to(cfg.root)
        self.registry = self.proj / cfg.registry.relative_to(cfg.root)
        self.pristine = self.root / "_pristine_processed"

    def build(self) -> "WorkDir":
        cfg = self.cfg
        self.proc.mkdir(parents=True, exist_ok=True)
        self.pristine.mkdir(parents=True, exist_ok=True)
        self.registry.parent.mkdir(parents=True, exist_ok=True)
        for p in cfg.proc.glob("*.parquet"):
            shutil.copy2(p, self.proc / p.name)
            shutil.copy2(p, self.pristine / p.name)
        shutil.copy2(cfg.registry, self.registry)
        # small read-surface subdirs
        for sub in cfg.salvaged_subdirs:
            src = cfg.salvaged / sub
            if src.exists():
                shutil.copytree(src, self.proj / cfg.salvaged.relative_to(cfg.root) / sub)
        for sub in cfg.extra_read_subdirs:
            src = cfg.root / sub
            if src.exists():
                shutil.copytree(src, self.proj / sub)
        # honour paths.assert_paths_exist-style expectations
        (self.proj / "Inputs").mkdir(exist_ok=True)
        (self.proj / "Outputs").mkdir(exist_ok=True)
        os.environ[cfg.env_var] = str(self.proj)
        return self

    def restore(self, sid: str) -> None:
        src = self.pristine / f"{sid}.parquet"
        if src.exists():
            shutil.copy2(src, self.proc / f"{sid}.parquet")

    def write_mutated(self, sid: str, df: pd.DataFrame) -> None:
        df.to_parquet(self.proc / f"{sid}.parquet", index=False)

    def read_processed(self, sid: str) -> pd.DataFrame:
        return pd.read_parquet(self.proc / f"{sid}.parquet")

    def cleanup(self) -> None:
        if self.keep:
            return
        shutil.rmtree(self.root, ignore_errors=True)


# ---------------------------------------------------------------------------
# Validation layers (imported from CANONICAL code; bound to temp data via env)
# ---------------------------------------------------------------------------
def _ensure_code_on_path(cfg: Cfg) -> None:
    for p in (str(cfg.code), str(cfg.code / "V03_validators")):
        if p not in sys.path:
            sys.path.insert(0, p)


def load_v03(sid: str, tag: str, cfg: Cfg):
    """Fresh-import ``V03_<sid>.py`` so its module-level state recomputes against the
    (env-redirected) temp processed dir."""
    path = cfg.code / "V03_validators" / f"V03_{sid}.py"
    modname = f"v03_{sid}_{tag}"
    for m in [m for m in sys.modules if m.startswith(f"v03_{sid}_")]:
        del sys.modules[m]
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ANCHOR_LIB = "__unset__"


def _anchor_lib(cfg: Cfg):
    """Return the project's ``_v03_anchor_lib`` module, or None if the project has no
    anchor lib (Layer-B-less projects degrade to round-trip-only coverage)."""
    global _ANCHOR_LIB
    if _ANCHOR_LIB == "__unset__":
        _ensure_code_on_path(cfg)
        try:
            from V03_validators import _v03_anchor_lib as lib  # noqa: PLC0415
            _ANCHOR_LIB = lib
        except Exception:
            _ANCHOR_LIB = None
    return _ANCHOR_LIB


def run_v03(sid: str, tag: str, cfg: Cfg) -> dict:
    """Return {caught, status, error?}. caught = validator reported FAIL/ERROR or raised."""
    try:
        res = load_v03(sid, tag, cfg).run()
        st = str(res.get("status", "?"))
        return {"caught": st in ("FAIL", "ERROR"), "status": st}
    except Exception as exc:
        return {"caught": True, "status": "RAISED",
                "error": f"{type(exc).__name__}: {exc}",
                "tb": traceback.format_exc().splitlines()[-1]}


def run_anchor_layer(sid: str, workdir: "WorkDir", registry_temp: dict, cfg: Cfg) -> dict:
    """Return {caught, red_checks, statuses}. caught = any anchor/splice/plausibility FAIL.
    If the project has no anchor lib, returns caught=False (Layer-A-only coverage)."""
    lib = _anchor_lib(cfg)
    if lib is None:
        return {"caught": False, "red_checks": [], "statuses": {}, "no_anchor_lib": True}
    df = workdir.read_processed(sid)
    df = df.copy()
    if "year" in df.columns:
        df["year"] = pd.to_numeric(df["year"], errors="coerce")
    if "value" in df.columns:
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
    a = lib.check_independent_anchor(sid, df, registry_temp)
    s = lib.check_splice_continuity(sid, df, registry_temp)
    p = lib.check_level_plausibility(sid, df, registry_temp)
    red = [name for name, r in (("anchors", a), ("splice", s), ("plausibility", p))
           if r.get("status") == lib.STATUS_FAIL]
    return {"caught": bool(red), "red_checks": red,
            "statuses": {"anchors": a.get("status"), "splice": s.get("status"),
                         "plausibility": p.get("status")}}


def evaluate(sid: str, tag: str, workdir: "WorkDir", registry_temp: dict, cfg: Cfg) -> dict:
    """Union coverage of the two layers against whatever is currently in temp for ``sid``."""
    v03 = run_v03(sid, tag, cfg)
    anc = run_anchor_layer(sid, workdir, registry_temp, cfg)
    return {"caught": bool(v03["caught"] or anc["caught"]), "v03": v03, "anchor": anc}


# ---------------------------------------------------------------------------
# Exemptions
# ---------------------------------------------------------------------------
def load_exemptions(path: Path) -> dict:
    """Return {(series, mutation): reason_dict}. Missing file = no exemptions."""
    if not path or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for e in data.get("exemptions", []):
        out[(e["series"], e["mutation"])] = e
    return out


# ---------------------------------------------------------------------------
# Core run
# ---------------------------------------------------------------------------
def run_matrix(series_ids: list[str], exemptions: dict, keep_workdir: bool, cfg: Cfg) -> dict:
    wd = WorkDir(cfg, keep=keep_workdir).build()
    _ensure_code_on_path(cfg)
    registry_temp = load_registry(wd.registry)
    results: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": cfg.name,
        "project_root": str(cfg.root),
        "workdir": str(wd.proj),
        "series": {},
    }
    try:
        for sid in series_ids:
            entry = (registry_temp.get("series") or {}).get(sid, {})
            row: dict = {"stratum": stratum_of(entry), "baseline": None, "mutations": {}}
            wd.restore(sid)
            base = evaluate(sid, "base", wd, registry_temp, cfg)
            base_runnable = not base["caught"]
            row["baseline"] = {
                "runnable": base_runnable,
                "v03_status": base["v03"]["status"],
                "anchor_statuses": base["anchor"]["statuses"],
                "note": ("baseline clean (validators green on pristine)" if base_runnable
                         else "NOT-RUNNABLE: validators fire on UNMUTATED data — cannot "
                              "distinguish a caught mutation from a pre-existing failure"),
            }
            for mname, mfn in MUTATIONS.items():
                wd.restore(sid)
                try:
                    df0 = wd.read_processed(sid)
                    mdf, detail = mfn(df0)
                    wd.write_mutated(sid, mdf)
                    ev = evaluate(sid, mname, wd, registry_temp, cfg)
                    if not base_runnable:
                        verdict = "NOT-RUNNABLE"
                    elif ev["caught"]:
                        verdict = "CAUGHT"
                    elif (sid, mname) in exemptions:
                        verdict = "EXEMPT"
                    else:
                        verdict = "BLIND"
                    cell = {
                        "verdict": verdict,
                        "mutation": detail,
                        "caught_by": ([("v03:" + ev["v03"]["status"])] if ev["v03"]["caught"] else [])
                                     + (["anchor:" + ",".join(ev["anchor"]["red_checks"])]
                                        if ev["anchor"]["caught"] else []),
                        "v03_status": ev["v03"]["status"],
                        "anchor_red": ev["anchor"]["red_checks"],
                    }
                    if verdict == "EXEMPT":
                        cell["exemption"] = exemptions[(sid, mname)]
                    row["mutations"][mname] = cell
                except Exception as exc:
                    row["mutations"][mname] = {
                        "verdict": "NOT-RUNNABLE", "mutation": mname,
                        "error": f"{type(exc).__name__}: {exc}",
                        "tb": traceback.format_exc().splitlines()[-1]}
                finally:
                    wd.restore(sid)
            results["series"][sid] = row
    finally:
        wd.cleanup()

    tally = {"CAUGHT": 0, "BLIND": 0, "EXEMPT": 0, "NOT-RUNNABLE": 0}
    blind_cells, not_runnable = [], []
    for sid, row in results["series"].items():
        if not row["baseline"]["runnable"]:
            not_runnable.append(sid)
        for mname, cell in row["mutations"].items():
            tally[cell["verdict"]] = tally.get(cell["verdict"], 0) + 1
            if cell["verdict"] == "BLIND":
                blind_cells.append(f"{sid}/{mname}")
    results["summary"] = {
        "n_series": len(series_ids),
        "n_cells": sum(tally.values()),
        "tally": tally,
        "blind_cells": blind_cells,
        "not_runnable_baselines": not_runnable,
        "pass": not blind_cells and not not_runnable,
    }
    return results


def print_matrix(results: dict) -> None:
    muts = list(MUTATIONS)
    print(f"=== MUTATION CHECK ({results.get('project','?')}) ===")
    print(f"generated_at: {results['generated_at']}")
    hdr = f"  {'series':8} {'stratum':22} " + " ".join(f"{m:14}" for m in muts) + "  baseline"
    print(hdr)
    print("  " + "-" * (len(hdr) - 2))
    for sid, row in results["series"].items():
        cells = []
        for m in muts:
            c = row["mutations"].get(m, {})
            cells.append(f"{c.get('verdict','?'):14}")
        base = "OK" if row["baseline"]["runnable"] else "NOT-RUNNABLE"
        print(f"  {sid:8} {row['stratum']:22} " + " ".join(cells) + f"  {base}")
    s = results["summary"]
    print("\n=== TALLY ===")
    for k, v in s["tally"].items():
        print(f"  {k:14} {v}")
    print(f"\n  cells={s['n_cells']} series={s['n_series']}")
    if s["blind_cells"]:
        print(f"  BLIND SPOTS (non-exempt): {s['blind_cells']}")
    if s["not_runnable_baselines"]:
        print(f"  NOT-RUNNABLE baselines: {s['not_runnable_baselines']}")
    print(f"\n  RESULT: {'PASS (all mutations caught or exempt)' if s['pass'] else 'FAIL (blind spot / not-runnable)'}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        prog="mutation_check.py",
        description="Anu mutation-testing regression harness (two-layer: V03 round-trip + anchor suite).")
    ap.add_argument("--project-root", default=None,
                    help="project root (autodetected from CWD if omitted)")
    ap.add_argument("--project-name", default=None,
                    help="mirror dir + env-var base (default = project-root dir name)")
    ap.add_argument("--code-subdir", default="Technical/code",
                    help="canonical code tree relative to root (default Technical/code)")
    ap.add_argument("--processed-subdir", default="Technical/data/processed",
                    help="processed parquet dir relative to root")
    ap.add_argument("--registry-subpath", default="Technical/series_registry.json",
                    help="series_registry.json relative to root")
    ap.add_argument("--salvaged-subdir", default="SalvagedInputs",
                    help="read-surface root relative to root")
    ap.add_argument("--salvaged-subdirs", nargs="*", default=None,
                    help=f"read-surface subdirs to mirror (default {DEFAULT_SALVAGED_SUBDIRS})")
    ap.add_argument("--extra-read-subdirs", nargs="*", default=None,
                    help=f"extra <root>/<sub> trees to mirror (default {DEFAULT_EXTRA_READ_SUBDIRS})")
    ap.add_argument("--env-var", default=None,
                    help="env var the project's paths.py reads (default <NAME>_PROJECT_ROOT)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--series", nargs="+", metavar="SID",
                   help="explicit series id(s), e.g. --series S1006 S214 S801")
    g.add_argument("--anchored", action="store_true",
                   help="every series carrying registry anchors / plausibility rules")
    g.add_argument("--sample", type=int, metavar="N",
                   help="stratified sample of N series (requires --seed)")
    ap.add_argument("--seed", type=int, default=0, help="RNG seed for --sample (default 0)")
    ap.add_argument("--exemptions", type=Path, default=None,
                    help="exemptions JSON (default <root>/Technical/tools/mutation_exemptions.json)")
    ap.add_argument("--out", type=Path, default=None, help="write the full matrix JSON here")
    ap.add_argument("--keep-workdir", action="store_true",
                    help="retain the temp project mirror for inspection")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    cfg = resolve_cfg(args)
    registry = load_registry(cfg.registry)
    if args.series:
        series_ids = args.series
    elif args.anchored:
        series_ids = anchored_series(registry)
    else:
        if args.sample <= 0:
            print("--sample must be > 0", file=sys.stderr)
            return 2
        series_ids = stratified_sample(registry, args.sample, args.seed, cfg)

    missing = [s for s in series_ids
               if not (cfg.code / "V03_validators" / f"V03_{s}.py").exists()]
    if missing:
        print(f"WARNING: no V03 validator for {missing} — skipping", file=sys.stderr)
        series_ids = [s for s in series_ids if s not in missing]
    if not series_ids:
        print("no runnable series selected", file=sys.stderr)
        return 2

    exemptions = load_exemptions(cfg.exemptions)
    results = run_matrix(series_ids, exemptions, args.keep_workdir, cfg)
    print_matrix(results)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
        print(f"\nmatrix -> {args.out}")
    return 0 if results["summary"]["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
