# Paper Target Ledger Protocol

**Version**: 1.0
**Date**: 2026-05-27
**Status**: ACTIVE — adopted by Anu Framework v12.1 (additive, contract-gate phase)
**Author**: framework maintainers (from a worked empirical-paper replication)
**Steward**: the framework maintainers
**Scope**: Empirical-paper replication projects under the Anu Framework where Python output must agree with a published paper's tables/figures and/or a canonical Stata log.

---

## 1. The Rule

> **First 10 minutes on the target, not the code.**

When a Python replication produces a number that disagrees with a reference value (a Stata log entry, a paper table cell, a published bar-chart estimate, a hand-typed gold value carried forward from a predecessor wave), the **first hypothesis** must be that the **reference itself is wrong/misread/mistranscribed**, not that the Python pipeline is buggy. Spend the first 10 minutes verifying the target against its canonical source before touching any model code.

This rule applies specifically to **selective disagreement** — one or two cells/rows/headlines disagree while everything else in the same Python run matches. If every metric in the run disagrees simultaneously, the bug is more likely in the pipeline. The rule is not a license to disregard real Python defects; it is a discipline against burning hours on the wrong hypothesis.

---

## 2. Why This Protocol Exists

The rule is not theoretical. A worked empirical-paper replication (a bank-failure study replicated from a published journal article and its Stata code) accumulated **five distinct documented instances**, over several working sessions, where what looked like a Python bug turned out to be a target-side defect. The aggregate cost was an estimated 25–40 agent-hours that would have been collapsed to 10–60 minutes apiece if the rule had been operationalized from the first session.

The five instances span five qualitatively different failure modes, enumerated in §3. Each was recorded in a written remediation note inside the study's validation folder. The protocol enumerates the modes so that a future agent, given a target/Python mismatch, can mechanically check whether each known mode applies before formulating a Python-side hypothesis. The examples below are generic illustrations of each mode; the numbers are invented.

---

## 3. The Five Documented Failure Modes

### Mode 1 — Hand-typed Transcription Error

**Generic statement**: A "gold" or "canonical" target value was hand-keyed into a markdown/csv/code constant by a human (or by an agent transcribing from a screenshot or paper PDF). Subsequent comparisons against that hand-typed value diverge from the Python computation. The Python computation is in fact Stata-faithful; the hand-typed value carries one or more keying errors — most commonly a sign flip, also seen as a digit transposition or decimal-point shift.

**Illustration**: a hand-typed targets file lists a coefficient as `-0.00126` while the Stata log prints `+0.0010055`; another is typed `+0.02052` where the log prints `-0.0412162`. Several of the hand-typed signs were flipped. An earlier session spent a whole round hunting a "macro drift" hypothesis; the next session verified that the macro panel matches Stata to machine epsilon and that the targets — not the data, not the model — carried the sign-flipped values.

**Counter-test**: Re-extract the target programmatically from the canonical source (here: the Stata log). If the programmatic extraction disagrees with the hand-typed file, the hand-typed file is wrong.

### Mode 2 — Wrong Log Block (rolling-window vs full-sample; IS vs OOS)

**Generic statement**: A Stata `.ado` or `.do` file fits the same regression multiple times in one call — typically a full-sample in-sample (IS) fit followed by a sequence of rolling-window or expanding-window training fits used internally for out-of-sample (OOS) prediction. The Stata log contains all of these blocks in sequence; the row count (`N =`) is the disambiguator. A target-extraction script that walks the log file for the first/last match, or that anchors on a regex that fires multiple times, will pick the wrong block.

**Illustration**: the targets for one logit model had been transcribed from a *rolling-window training fit* used to predict a single year (N = 285,367) instead of the **full-sample IS regression** that the `.ado` returns to its caller (N = 290,068, 9 iterations to convergence). The working assumption was an IRLS convergence bug. The Python GLM was already converging to the right point; the comparison target was the wrong block of the Stata output. Resolution required identifying the full-sample block by its N value, not by the regex match offset.

**Counter-test**: For every Stata target, record the **log file path + log line number + N value + iteration count + deviance** in a target ledger. If two candidate log blocks have different N values, both should be ingested as separate target rows and the consumer chooses by Stata's `RunModel*.ado` return contract — not by "first one I found".

### Mode 3 — Wrong Table Row (same table, sibling rows)

**Generic statement**: A paper's appendix table contains multiple sibling rows for the same metric — e.g., a Baseline row and a Richer Model row, a Default and a Robustness row, a By-Era and a Pooled row. The paper's body text quotes a single number ("more than 48% of failures have...") that refers to one specific row. A replication that implements the wrong sibling — usually the Baseline because it's the obvious default — produces a number that's correct for *its* row but disagrees with the body-text quote.

**Illustration**: an appendix panel contains two rows.

| Model | [20,30%) | [30,40%) | >=40% | >20% sum | >40% |
|---|---:|---:|---:|---:|---:|
| Baseline      | 0.07 | 0.05 | 0.12 | **24%** | **12%** |
| Richer Model  | 0.08 | 0.07 | 0.35 | **50%** | **35%** |

The body text's "more than 48%" rounds the Richer Model 50% downward. The replication had implemented the Baseline correctly (matching Stata at 24%/12% exactly) but compared it against the body-text 48%/34%, which refers to the Richer Model. Resolution required implementing the second sibling, not modifying the Baseline implementation.

**Counter-test**: For every paper-derived target, the target ledger must capture (a) the table id, (b) the row label *as printed in the table*, (c) the column header, and (d) a verbatim quote of the surrounding body-text paragraph that motivates the target. If the body-text quote and the table row label are inconsistent, the ambiguity is surfaced before any code change.

### Mode 4 — Misread-Prior-Conclusion (remediation-note citation inversion)

**Generic statement**: A predecessor session produces a remediation note (or similar) that **falsifies** a hypothesis. A later session (often a closeout/handoff document drafted by an agent who skim-read the note rather than reading its conclusion verbatim) cites the note as **supporting** the same hypothesis. The next session then operates as if the hypothesis is established, and burns time investigating a phenomenon that the prior session already ruled out.

**Illustration**: a closeout document recommended extending a model on the grounds that a remediation note had "traced the gap to upstream macro covariate drift". The note's own title was "Macro Drift Hypothesis FALSIFIED", and its body showed a machine-epsilon match on that exact variable. The handoff had inverted the note's conclusion. A later session built a new macro loader on the inverted premise; swapping it in regressed a validation tier from 47.6% to 38.1% on the affected row. The honest deliverable was negative: confirming that the handoff inverted the note.

**Counter-test**: When citing a prior remediation note (or any prior internal document) as evidence for a current hypothesis, paste the **conclusion section** of that doc *verbatim* into the new doc and check by reading that the cited conclusion *supports*, not *refutes*, the current claim. A `target_ledger.lint_citation()` API surface (see §5) automates the textual contradiction check.

### Mode 5 — Bar-Chart Visual-Read at Sub-Resolution Precision

**Generic statement**: A paper presents a result in a bar chart with no numerical labels on the bars. A replication's target ledger records a target value read off the bar height — a visual estimate at roughly 1pp (or coarser) resolution. The Python computation produces a value within the bar-read's resolution but outside an arbitrary ≤2pp gate that the validation framework applies as if the bar-read were precise. The "outlier" is a phantom — both numbers are consistent with the bar chart at its actual resolution.

**Illustration**: a figure is a bar chart with **no explicit numerical labels**. Two "paper targets" (18% and 8%) were read off the bar heights at roughly 1pp resolution, below the precision of visual estimation; a read error of ±2–4pp on the smaller bars is within the noise. The paper also published the exact breakdown in an appendix table, and the replication's 21.4%/5.2% split was consistent with that table verbatim. The targets came from the figure, not the table, and the figure-read was outside the figure's own resolution.

**Counter-test**: Figure-derived targets must be tagged in the ledger with `tolerance_floor_pp >= 1.0` (or whatever the figure's bar-height resolution is). If a Table is also published in the same paper for the same quantity, the table is the canonical target; the figure is illustrative. The target ledger's `from_paper_figure()` factory enforces a minimum tolerance floor; user-supplied tighter tolerances are silently clipped to the floor and a `WARNING:figure_tolerance_clipped` row is emitted to the audit log.

---

## 4. Operational Checklist

A future agent reading this protocol should be able to apply it mechanically. The bar is concrete enough to be auditable.

### 4.1 Before any Python comparison against a target

1. **Programmatic Stata-log extraction.** If the target is sourced from a Stata log, write (or reuse) a regex-based extractor that walks the canonical log file and emits `(model_id, variable, coefficient, se, n_obs, log_line, log_block_signature)`. Never hand-type Stata log values into markdown or CSV. The extractor's output is the canonical target. Use `TargetLedger.from_stata_log(path, regex_map)` (see §5).
2. **Extract the paper table and the surrounding 2 paragraphs.** When the target is sourced from a paper, extract into the knowledge base not only the table itself but also the two paragraphs immediately preceding and following the table reference in the body text. Many "wrong table row" errors are visible only in the surrounding prose (which disambiguates which row the body-text quote points to). Use `TargetLedger.from_paper_table(doc_id, table_id, row_disambiguator=<verbatim_row_label>)`.
3. **Distinguish Figure-derived vs Table-derived targets.** A target ledger row must have a `source_kind` field: `"stata_log" | "paper_table" | "paper_figure" | "hand_typed_legacy"`. Figure-derived targets carry a `tolerance_floor_pp >= 1.0`. Hand-typed-legacy targets are flagged for programmatic re-derivation before being trusted. Use `TargetLedger.from_paper_figure(doc_id, figure_id, tolerance_floor_pp=1.0)`.

### 4.2 When Python disagrees with a target

Apply the failure-mode ladder, in order, before formulating a Python-side hypothesis:

1. **(Mode 1) Is the target hand-typed?** If yes, re-derive it programmatically from the canonical source. Discard the hand-typed value if it disagrees.
2. **(Mode 2) If the target is from a Stata log, is the log block unique?** Re-run the regex extractor and confirm the block matched is the full-sample IS fit, not a rolling-window training fit. Cross-check by N (row count) — full-sample regressions in call-report-style panels always have the largest N for a given era.
3. **(Mode 3) If the target is from a paper table, does the table have sibling rows?** Re-read the table verbatim and the surrounding body text. Confirm the row label being targeted matches the body-text quote's referent.
4. **(Mode 4) Is the hypothesis cited from a prior remediation note?** Paste the note's conclusion section verbatim into the new doc. Confirm the cited conclusion supports, not refutes, the current claim. Run `TargetLedger.lint_citation()` for textual contradiction detection.
5. **(Mode 5) If the target is from a paper figure, what is the figure's resolution?** Tag the target with the figure's bar-height resolution as a `tolerance_floor_pp`. If the Python value is within the figure's resolution of the target, the "disagreement" is a phantom.
6. **Only after all five modes are ruled out** is the appropriate hypothesis "Python pipeline bug". By construction, the first 10 minutes have been spent on the target.

### 4.3 Target ledger persistence

The target ledger is a CSV (or parquet) emitted via `TargetLedger.to_csv()` with mandatory columns:

| Column | Type | Meaning |
|---|---|---|
| `target_id` | str | unique key (e.g., `hist_logit_m4_log_age_is`) |
| `source_kind` | enum | `stata_log` \| `paper_table` \| `paper_figure` \| `hand_typed_legacy` |
| `source_ref` | str | log line, table id + row id, figure id |
| `value` | float | numeric target |
| `tolerance_pp` | float | comparison tolerance (clipped up to `tolerance_floor_pp` if figure-derived) |
| `tolerance_floor_pp` | float | minimum tolerance enforced by ledger (1.0 for figures, 0.0 otherwise) |
| `n_obs` | int? | row count if Stata-log-derived (disambiguates log blocks) |
| `row_disambiguator` | str? | verbatim row label if paper-table-derived |
| `body_text_quote` | str? | verbatim surrounding-prose quote if paper-derived |
| `extraction_provenance` | str | script path + commit hash of the extractor |

A target ledger CSV is committed to `validation/TARGET_LEDGER.csv` (or equivalent) in every replication project that uses this protocol. The CSV is the contract; Python comparison code reads from it, not from hand-typed constants.

---

## 5. Library API

The protocol is documented here; a study-local Python library implements it in the reference project (it may later be promoted to a shared Anu Framework module).

```python
from pathlib import Path
from <study>.code.lib.target_ledger import TargetLedger

ledger = TargetLedger(study_root=Path("<project>/.../<study>"))

# Mode 1 + 2: programmatic Stata-log extraction
ledger.from_stata_log(
    path=study_root / "Inputs/.../<source-log>.txt",
    regex_map={
        "hist_logit_m4": r"Generalized linear models.*?Iteration \d+.*?Deviance =\s+(\d+\.\d+)",
        "n_obs_anchor":  r"No\. of obs\s+=\s+(\d+)",
    },
)

# Mode 3: paper-table extraction with row disambiguation
ledger.from_paper_table(
    doc_id="<paper-doc-id>",
    table_id="B.14_Panel_A2",
    row_disambiguator="Richer Model",   # not "Baseline"
)

# Mode 5: paper-figure extraction with tolerance floor
ledger.from_paper_figure(
    doc_id="<paper-doc-id>",
    figure_id="IX",
    tolerance_floor_pp=1.0,
)

# Persist
ledger.to_csv(study_root / "validation/TARGET_LEDGER.csv")

# Compare
diff_df = ledger.compare(actual_df=python_results, tolerance=0.01)
# `diff_df` returns one row per target with: actual, target, abs_diff, tol, within_tol, mode_hint
```

### Mode 4 — remediation-note citation hygiene

`TargetLedger.lint_citation(citation_text, cited_doc_text)` returns a `CitationLint` namedtuple:

```python
result = ledger.lint_citation(
    citation_text="the remediation note traced the gap to upstream macro covariate drift",
    cited_doc_text=Path("validation/<remediation-note>.md").read_text(),
)
# result.contradiction_detected -> True (cited doc title is "Macro Drift Hypothesis FALSIFIED")
# result.evidence -> [("citation asserts: macro covariate drift", "cited doc title: FALSIFIED")]
```

The linter is heuristic — it looks for the citation's hypothesis substring and the cited doc's headline verdict keywords (`FALSIFIED`, `CONFIRMED`, `REJECTED`, `RESOLVED`, `OPEN`). When the verdicts contradict the citation framing, it flags the inversion. It is not infallible; it surfaces candidate inversions for human review.

---

## 6. Remediation-note Citation Hygiene (Mode 4 in detail)

This section operationalizes Mode 4 specifically because it is the failure mode most likely to cascade across sessions.

**Rule**: When citing an earlier internal document (remediation note, handoff, audit, etc.) as evidence for a current hypothesis or recommendation, the citing document must:

1. **Quote the conclusion verbatim.** Not "summary as I remember it" — the actual concluding paragraph or status line of the cited doc, in a blockquote.
2. **State whether the quoted conclusion supports or refutes the current claim.** Use one of three explicit verdicts:
   - `CITED_DOC_SUPPORTS_CURRENT_CLAIM`
   - `CITED_DOC_REFUTES_CURRENT_CLAIM` — if this, the current claim must be revised or the citation removed
   - `CITED_DOC_IS_NEUTRAL` — appropriate only if the cited doc is being used for methodology or context, not evidence
3. **Run `TargetLedger.lint_citation()`** (or equivalent textual check) and attach the result to the session's audit log.

A session that violates this rule is subject to a mode-4 retroactive audit by the next session. If the next session finds a Mode 4 inversion, the offending session's deliverables are presumed to operate on an inverted premise and must be re-validated.

---

## 7. When This Protocol Does Not Apply

The protocol is engineered for replication projects with **published numerical references**. It does not apply to:

1. **Projects where the full canonical source code is unavailable.** If there is no Stata `.do`/`.ado`/`.log` artifact and no published table/figure to read from, there is no target to ledger.
2. **First-of-its-kind extraction.** A state-level robustness extension that is *additive over the paper* and has no Stata or paper target by construction. The "report honestly regardless of significance" gate applies instead; the target ledger is empty by design.
3. **Mechanical sanity-checks on the pipeline itself.** Contract gates (row counts, schema invariants, byte-identical reproductions) are not targets in the paper sense; they are internal invariants and live in `code/tests/test_contract.py` (or equivalent), not in the target ledger.
4. **Speculative model variants.** When a session is exploring a model variant that the paper does not report (e.g., a different functional form, a different covariate set), the comparison reference is the paper's *closest* spec, and the deviation is documented as a `KNOWN_DEVIATIONS.md` entry — not as a target ledger row.

If a project starts in the "does not apply" category and later acquires a published reference (e.g., the paper goes from working-paper to journal version with revised tables), the project must retroactively ledger the targets at that point.

---

## 8. Adoption Status

| Project | Status | Notes |
|---|---|---|
| Worked bank-failure replication | ADOPTED 2026-05-27 | Reference implementation; `code/lib/target_ledger.py` + `code/tests/test_target_ledger.py` |
| Further regulatory-data replication | candidate | Replication of a Stata pipeline; would benefit from Mode 1+2 ledger |
| Book-based replication | candidate | Paper figures + tables; would benefit from Mode 3+5 ledger |

The protocol is **additive**. Projects that have not adopted it remain valid; adoption is opt-in until the next framework review.

---

## 9. References

- `docs/ANU_FRAMEWORK_OVERVIEW.md` (framework integration point)

---

**End of protocol.**
