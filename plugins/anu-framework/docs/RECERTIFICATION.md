# Re-certification semantics (Anu Framework v12.4, anu-doctor ≥ 2.8)

**Created**: 2026-09-05 · **Enforced by**: `anu-doctor` project check **P48**.

**Why this document exists.** A set of studies was documented as "45/45 certified" while 44 of the 45 failed the doctor on the day someone re-ran it. Nothing was falsified: the certification had been true months earlier, under an older checker. Three checks added in the interim changed the verdict, and nothing on disk recorded *which* checker had issued the original claim — so the claim outlived the thing it was a claim about.

A certification is a statement about **a checker version and a date**. It is not a property a project acquires and keeps.

## 1. Rule

A claim of the form "certified", "0 FAIL", "N/N validated" or "doctor clean" about an Anu project is **valid only for the doctor version that issued it and the date it ran**, and only while the project's registry, chopped outputs and validators have not changed since.

It MUST be written with both:

```
certified 2026-09-23 by anu-doctor 2.13 (P01–P59)
```

Without a version and a date the claim is unverifiable, and `check_project.py` P48 reports it as a WARN — *certification claim lacks doctor version/date*. A numeric mismatch against the current registry, or against the recorded certification block, is a FAIL.

## 2. What a certification is on disk

`python check_project.py --project <root> --stamp` writes, after a run:

```json
"anu_doctor_certification": {
  "doctor_version": "2.13",
  "checks": ["P01", "P02", "..."],
  "failures": 0,
  "warnings": 3,
  "at": "2026-09-05T18:00:00Z"
}
```

into `<root>/PIPELINE_STATE.json` (merged — every other key is preserved) or, where that file does not exist, into `<root>/ANU_DOCTOR_CERTIFICATION.json`.

Without `--stamp` nothing is written. The doctor has been read-only by default since v2.8; `SERIES_CORRESPONDENCE_MATRIX.json` likewise needs `--write-matrix`.

## 3. When re-certification is required

| Trigger | Why | Command |
|---|---|---|
| anu-doctor's `DOCTOR_VERSION` changes (any new or changed check) | the predicate set changed, so the old verdict measures a different thing | re-run with `--stamp` on every project that carries a certification block or a README claim |
| `series_registry.json` changes | the object of the claim changed | re-run with `--stamp` |
| any chopped CSV, web export or package registry is regenerated | P24 / P29 / P29b / P43 / P51 compare against them | re-run with `--stamp` |
| a validator (V##) or its reference values change | P32 / P32b / P40 / P40b depend on them | re-run with `--stamp` |

P48 makes a stale claim visible: a README "0 FAIL" sitting over a certification block that records `failures > 0` is a FAIL, and a block whose `doctor_version` is below the current `DOCTOR_VERSION` is a WARN.

## 4. Doctor version history relevant to certification

| `DOCTOR_VERSION` | Date | Checks added | Effect on existing certifications |
|---|---|---|---|
| 2.4 | 2026-07-02 | P40 | — |
| 2.5 | 2026-07-10 | P32b, P41, P42, P43; P24 promoted to FAIL | certifications issued under ≤ 2.4 can flip here; a repaired P24 alone changes many verdicts |
| 2.6 / 2.7 | 2026-07-10 / 2026-08-15 | none (P28 and P40 widened; `retired[:reason]` accepted) | — |
| 2.8 | 2026-09-05 | D21 shape gate, `--write-matrix`, `--stamp`, D22 | no new project FAILs; modules that previously crashed the doctor now get verdicts |
| 2.9 | 2026-09-05 | P45, P46, P47, P49 | new FAILs wherever code carries dead path literals, swallowed exceptions or unsafe writers |
| 2.10 | 2026-09-05 | P06b, P29b, P44, P09b | new FAILs wherever the registry's claims about status, coverage or units disagree with the shipped data |
| 2.11 | 2026-09-05 | P48, P50, P51 (with anu-publish P16/P17) | index claims, rights carried into exports, export parity |
| 2.12 | 2026-09-05 | P40b | validators that pass on perturbed input |
| 2.13 | 2026-09-23 | P52–P59; scope changes to P09b (per arm), P22 (v12.4 subseries grammar, `role_class`), P29/P29b (bidirectional, finite years), P43 (per-series evidence), P40/P40b (`anchor_class`; tautological anchors never independent), P51(d) (unpublished subseries never shipped), P07/P08 (unpublished tombstones exempt) | purge-ledger id reuse, V03 PASS without its arm or anchor, conflicting duplicate keys, bundled-copy drift, unregistered deviation prose, tolerance looser than the registry, stale gate report, research-quote contract. **A "certified / 0 FAIL" claim issued under 2.12 is not a 2.13 claim.** |

**The consequence is deliberate.** A project that was clean under an older doctor and now carries FAILs has not been failed by a stricter checker for the sake of strictness: each new check corresponds to a defect class that was present all along and unmeasured. The fix is the project, not the tolerance. No check should ever be softened to keep a previously-green project green.

## 5. Writing the claim

Template for a README or PROJECT_INDEX:

```
Anu doctor: 0 failures / 3 warnings — certified 2026-09-23 by anu-doctor 2.13
(P01–P59, `--stamp` block in PIPELINE_STATE.json).
```

Both numbers, the date, the doctor version, the check range, and where the machine-readable block lives. Anything less is a claim a reader cannot check.
