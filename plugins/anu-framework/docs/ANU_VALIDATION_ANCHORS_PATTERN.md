# Anu Validation Anchors Pattern — Independent Anchors, Splice-Continuity, Level-Plausibility, and Vintage Pinning

**Version:** 1.1
**Authored:** 2026-07-02 · **Updated:** 2026-07-10 (v1.6 proof points — §§7–9: anchor-before-fix / STOP-ON-the reference rebuild, the two-layer model, honest-census, the S1603 catch, mutation harness)
**Steward:** the framework maintainers
**Status:** Canonical. Distilled from the reference project B v1.5 Skeptical Review & Remediation campaign and the ALFRED vintage-pinning block (FU-3); hardened by the reference project B v1.6 Post-Review Remediation (anchor-before-fix doctrine, mutation harness, `validation_class` census — §§7–9).
**Reference implementation:** `<archived-project-path>` (+ `code/utils/vintage_manifest.py`, `config/VINTAGE_MANIFEST.json`). Registry schema is documented verbatim in the anchor lib's module docstring. **Regression tool:** `anu-replicator/mutation_check.py` (framework copy; reference project B reference at `<archived-project-path>`). **Companion project doc:** `<archived-project-path>`.

This is the reusable playbook for making an Anu project's validation layer *actually adversarial*. It is
downstream of the V## validation phase (`anu-replicator`) and the extension phase (`anu-extension`); it
does not replace them. Every project that ships published series should adopt it; reference project A is the next
consumer.

---

## 1. Why round-trip validation is structurally blind

An Anu V03 validator is supposed to prove the processed data is correct. The failure mode this pattern
fixes is the **tautological validator**: a V03 that re-reads the *same* source workbook the L01 loader
read, clips it to the same book years, and asserts `MAE ≈ 0`. That comparison is a round trip — source →
loader → processor → validator → *same source*. It proves the melt/reshape plumbing preserved the numbers,
and nothing else. It is **blind by construction** to the two defect classes that actually matter:

- **wrong-source** — the loader read the wrong column, table, or file (the numbers are internally
  consistent but not the numbers the book published), and
- **corrupt-source** — the source cell itself is wrong or stale (a bad vintage, a transcription error,
  a spliced-in artifact), which the round trip faithfully carries through to a green check.

A round-trip validator cannot see either, because both sides of its comparison move together. The only
cure is a comparison against a value the round trip **cannot** influence.

### Exhibit A — S1401 (splice break the round trip could not see)

reference project B's `S1401` (US general profit rate, book period spliced to a live-FRED extension) round-trip-validated
green: its V03 re-read the book XLSX for the book years and matched to machine precision. But at the
book→extension splice year the level jumped **−22.2%** — a discontinuity that made the extended series
economically meaningless. The round-trip check never looked across the splice (both sides were book-only),
so the break shipped silently until the splice-continuity check (below) was written specifically to fire on
it.

### Exhibit B — S203 (corrupt source the round trip endorsed)

reference project B's `S203` (real GDP per capita, 1929–1934 window) had a corrupted source workbook: the Depression-era
values *rose* where every economic account says output collapsed. The round-trip V03 read that corrupt
workbook and asserted the processed data matched it — a green check on a wrong number. The corruption was
only caught by a **level-plausibility rule** ("this subseries must be strictly falling across 1929–1933,
grounded in MHR §5"), i.e. an economic fact the source could not launder.

---

## 2. The three independent check types (and their registry schema)

The pattern adds **three** structural checks, implemented once in a project-local anchor library
(`code/V03_validators/_v03_anchor_lib.py` in reference project B) and driven entirely by new `validation` blocks in
`series_registry.json`. Each check runs against the *processed* long-form parquet (`year, value,
subseries_id, source_id, units`), never against the source the loader read.

Status vocabulary is three-valued: **GREEN** (ran and passed), **the reference rebuild** (ran and found a genuine defect),
**NA** (not applicable / insufficient data to assert). NA is a first-class outcome — a series with no
anchors is not a failure, it is simply un-anchored.

### 2a. Independent anchors — `validation.independent_anchors[]`

Assert a book-**published** value that is independent of the round trip: a printed table cell, a printed
figure point, or a statistic the book reports (a mean, an OLS slope/intercept/R², a coefficient of
variation). Because the value comes from the *printed artifact* rather than the source workbook the loader
consumed, matching it proves wrong-source and corrupt-source are both absent for that anchor point.

Two anchor types:

- `anchor_type: "point"` — one processed value selected by `(subseries_id, year)` (time series) or by
  `(subseries_id, key_column == key_value)` (cross-sectional panels), asserted against `expected_value`.
- `anchor_type: "derived_statistic"` — a statistic computed over a window (`mean`, `std`, `cov`, `count`,
  or `ols_a`/`ols_c`/`r2` from a `y_subseries` on an `x_subseries`, with an optional `transform`
  log-form and a `linear` or `power_b1` NLLS model), asserted against `expected_value`.

Each anchor carries `anchor_id`, `source_description`, `source_file`/`source_sheet`/`source_cell`
(the printed-book locator), `subseries_id`, and `tolerance_pct` (default **1.0** — the registry-canonical
1% tolerance; do not let a stray 0.5% policy compete with it). The full field-by-field schema is in the
anchor lib's module docstring.

> **Independent means independent.** An anchor read from the same workbook the loader reads is not an
> anchor — it re-creates the tautology. Anchor values come from the printed book (a page/table/figure
> citation), transcribed into `reference_values` for auditability (per Decision 0002) and asserted here.

### 2b. Splice-continuity — driven by the `extension` block

For any book→extension series, flag a level break at the splice year. the reference rebuild when

```
|Δ across splice| > max( 3 × σ(trailing 5 within-book YoY % changes), 5% )
```

The `max(3σ, 5%)` threshold is the load-bearing choice: `3σ` adapts to how volatile the series already was
inside the book period (a naturally jumpy series is allowed a bigger step), and the **5% absolute floor**
stops a near-flat series from setting a hair-trigger threshold that fires on noise. The splice year comes
from `extension.splice_year` (or is inferred from `year_range_book` / `year_range_extension`); no separate
registry block is needed — an extension block *is* the trigger. This is the check that would have caught
S1401 on day one.

### 2c. Level-plausibility — `validation.plausibility_rules[]`

Assert an economic-sanity fact the data must obey regardless of source: `strictly_falling`,
`strictly_rising`, `range` (`min`/`max`), or `sign` (`positive`/`negative`/`nonnegative`/`nonpositive`)
over a window, on a named `subseries`. Every rule **requires** a `grounding` field citing the MHR §5/§6
economic fact or the review-report finding that justifies it — a plausibility rule with no grounding is a
guess, not a check. This is the check that caught S203.

A suite runner (`run_anchor_suite`) executes all three across every series that carries anchors,
plausibility rules, or a book→extension splice, and writes a machine-readable report
(`ANCHOR_SUITE_REPORT.json`). In reference project B it checks 84 series; the close-out gate is all-GREEN.

---

## 3. The proof-by-expected-red discipline

A validator you have never seen fail is a validator you cannot trust — silent green is indistinguishable
from a check that does nothing. So the pattern mandates **proof by expected red**: when you author the new
checks, you must first run them against the *known-bad* current data and confirm they go **the reference rebuild** on the
defects you already know about, *before* fixing anything.

In reference project B this was explicit: the splice-continuity check MUST fail on S1401 (−22.2% break) and the
level-plausibility check MUST fail on S203 (Depression rise). Those two documented `known_reds` were the
*proof the tautology was broken* — evidence that the new layer sees what the round trip could not. Only
after the checks were shown to fire were the underlying data defects fixed (S1401, S203 flip red→green),
and the `known_reds` retired. A check that cannot be shown to fail on a real defect is not yet a check.

---

## 4. Adversarial verification of review findings (1-of-3 refuted)

Skeptical-review HIGH findings are hypotheses, not facts. Before spending a fix on a HIGH, **reproduce it
adversarially** — re-run the exact claim through the real entry point and confirm the defect is real and
its magnitude is what the review said. In the reference project B campaign this step **refuted 1 of 3** review HIGHs: one
"HIGH" was a wrong-entrypoint artifact (the reviewer had exercised a path the pipeline does not use), and
verifying it cost far less than the fix + re-validation + re-publish it would otherwise have triggered.
The discipline: every HIGH gets an independent reproduction before it earns a fix; a finding that does not
reproduce is closed as refuted with a one-line note, not silently actioned.

---

## 5. The ALFRED vintage-pin pattern (and its hard-won semantics)

Any series with a live-API (FRED/BEA/BLS) extension is **not reproducible** unless the vintage it was
fetched at is pinned. Latest-vintage fetches drift every time an agency revises, so a byte-stable re-run is
impossible and the round-trip repro hash becomes meaningless (see the reference project B close-out S207 stale-hash
anomaly). The fix is a **vintage manifest** (`config/VINTAGE_MANIFEST.json`) recording, per
`series × api_id`, the retrieval date of the data currently shipped and the ALFRED realtime date to pin,
plus a helper (`code/utils/vintage_manifest.py`) whose `realtime_window(series_id, api_id)` is the single
pin-resolution point every loader routes through. A loader that forgets to register a pin gets a loud
`RuntimeWarning` and falls back to latest (explicitly non-reproducible) rather than silently shipping
unpinned.

**The hard-won semantics — read this before you set a pin:**

- **A pin is a per-`(series, id)` SHIPPED retrieval date, NOT a blanket campaign date.** reference project B's first pass
  pinned every id to one anchor date (`2026-07-02`); that was *wrong for reproducibility*. The correct pin
  is each id's own shipped `retrieval_date`, which may be weeks earlier and differs across ids in the same
  series.
- **`realtime_end` also gates which observation *months* exist**, not just which revision you get. ALFRED's
  `realtime_start == realtime_end == <date>` returns the data as it existed on that date — including *how
  many partial-year months had been published by then*. Pinning to a date *later* than the shipped fetch
  therefore pulls **extra partial-year months**, which changes partial-year averages (and picks up
  post-pull revisions) — the series stops reproducing byte-for-byte even though "the pin looks newer and
  therefore safer". Pin = shipped retrieval date reproduces the shipped chopped exactly; pin = a later
  blanket date does not.
- **A deliberate refresh is a separate, logged decision (VREF).** Advancing a pin to a newer vintage is
  legitimate but must be an explicit ruling with a numeric-change record (which rows moved and by how
  much), never an accident of picking the wrong pin date. Keep the pre-refresh pins recoverable.

Coverage is gated: a check (`check_vintage_manifest.py` in reference project B) asserts every live-API loader has a
manifest entry. This is the pattern that `anu-extension` references as "Vintage pinning (vintage-pin)".

---

## 6. Adoption checklist (for the next project — e.g. reference project A)

1. Copy the anchor-lib design to `code/V03_validators/_v03_anchor_lib.py` (or the project's
   `lib/validation/` per `anu-replicator` v3.1+); keep it underscore-prefixed so `run.py` does not
   auto-discover it, and add a standalone `run_anchor_suite` + `ANCHOR_SUITE_REPORT.json`.
2. Add at least one **independent anchor** per *published* series — a printed table/figure value the round
   trip cannot reach.
3. Register **splice-continuity** for every extension-block series (free — the extension block is the
   trigger) and **plausibility rules** for every series with a known economic-sanity fact (each grounded).
4. **Prove by expected red**: confirm the checks fire on the known defects before fixing them.
5. **Adversarially verify** every review HIGH before spending a fix on it.
6. Pin every live-API extension in a `VINTAGE_MANIFEST.json` — pin = shipped retrieval date, per id; gate
   coverage; log any deliberate refresh.

`anu-doctor` project mode adds an opt-in WARN (P40) that nudges adoption: when the anchor lib is present, a
published extension-block series with no independent check of any kind is flagged. When the anchor lib is
absent the check is silent — adoption is opt-in, not imposed.

---

## 7. The two-layer model (v1.6) — post-construction integrity vs. construction correctness

The reference project B v1.6 campaign crystallized the pattern into a **two-layer** validation model. Every published
series is validated by two structurally different mechanisms; neither alone is sufficient, and their
**coverage is the union**.

- **Layer A — round-trip V03 (protects *post-construction integrity*).** The per-series `V03_<sid>.py`
  re-reads the *same* authoritative source the `L01` loader read, re-derives the expected values, and
  compares them cell-by-cell to the processed parquet. A green round-trip proves the pipeline
  `L01 → P02 → chopped/parquet is lossless` — it catches a transposed melt, a dropped column, a units
  rescale, a bad join. Its blind spot is structural: because it reads the same source the loader read,
  `MAE ≈ 0` proves *melt-fidelity only* and is constitutionally blind to **wrong-source**,
  **corrupt-source**, and **silent-subset** defects (the tautological-V03 pattern of §1).
- **Layer B — independent anchor suite (protects *construction correctness*).** The anchors, plausibility
  rules, and splice-continuity guard of §2 assert facts *independent of the round trip* — a value recomputed
  by hand from the raw source, or an economic invariant. Layer B fires precisely when the loader loaded the
  wrong thing.

A series is validated iff Layer A **or** Layer B would catch a defect. For a series whose Layer A is
`PASS_DATA_UNAVAILABLE` (asserts nothing about values — e.g. reference project B S214/S215), Layer B is the *only*
load-bearing check; for a series with no independent anchor, Layer A is. State this partition honestly at
certification time (see §9).

### The variance-guard sub-pattern (for series with no external anchor table)

When a series has no printed table/figure to anchor against but has an **economic structural invariant**,
add that invariant as an independent check *inside* the round-trip validator. reference project B S801 (Eichner
competitive vs. oligopolistic price indices) shipped with the two columns **transposed** in the frozen
digitized source; an `MAE = 0.0` round-trip happily certified the transposition. The fix adds
`variance(Competitive) > variance(Oligopolistic)` to `V03_S801` (Author p.372: concentrated/oligopolistic
prices are the *smoother* line). A cheap, source-independent invariant now makes an MAE-0 round-trip unable
to mask a transposition. "Add one independent invariant to a round-trip validator" is the reusable move for
any series that cannot carry an external anchor.

---

## 8. Anchor-before-fix and STOP-ON-the reference rebuild (v1.6 doctrine)

§3 established *proof-by-expected-red* as a design test for new checks. The v1.6 campaign promoted it to a
**standing operating doctrine** for every data-touching change:

> **ANCHOR-BEFORE-FIX.** Before any data fix is committed, register the hand-derived reference value
> (computed from the primary source, *not via the loader*) as an `independent_anchor` in the registry.
> Show it **the reference rebuild against the defective data**, apply the fix, then show it **GREEN**. The change is not
> accepted until the reference rebuild→fix→GREEN cycle is recorded in an evidence bundle. This builds a regression surface
> independent of the loader and the round-trip validator — the defect cannot recur silently.

> **STOP-ON-the reference rebuild.** A red anchor is a **finding, never a nuisance**. You do not tune the tolerance, relax
> the rule, or route around a the reference rebuild to make the suite green — you stop and adjudicate the underlying data or
> loader. (A red that turns out to be an *anchor misread* — e.g. reference project B S504-B, where the hand-recomputed
> ratio was itself wrong — is corrected on the anchor side with a documented adjudication and **no datapoint
> altered**; that is the only legitimate red→green that does not touch data. Everything else is a real
> defect.)

### Case study — S214/S215 (a defect Layer A was blind to by construction)

`L01_S214`/`L01_S215` matched a hard-coded industry-name list against the Appendix-7 workbook; six of the
twelve manufacturing columns are spelled differently in the file (`Machinery`→`Mach.`,
`Petroleum`→`Petr.&Coal`, …), and the guard fired only when *all* columns were absent — so a
`have = [c for c in NAMES if c in df.columns]` **silently kept 6 of 12 industries** and shipped the mean of
the wrong six. The round-trip V03 was **perfectly green** (it faithfully round-tripped the 6-column mean).
Only three hand-recomputed 12-industry `independent_anchors` per series turned it the reference rebuild (abs_pct_diff up to
**42%**, and **sign-flips** in S215 for 1990/1996/1998/2002). Fix: an explicit intent→header map plus a hard
`assert len(matched) == 12` that fails loudly on any single drift; anchors the reference rebuild on the bug → GREEN at 0.0% on
the fix.

### Case study — S1603-A (the reference rebuild→fix→GREEN on a wrong-source column)

`S1603` (Fig 16.7 US short-term interest rate) was loading the OECD real-exchange-rate column
(`RXRRULCOECD['US']`) instead of the book's 3-month T-Bill. The book prints the truth explicitly
("…14.03% in 1981"). Anchors `S1603_A_tbill_1981` (0.14029) / `_2011` (0.0006) were registered the reference rebuild against
the old pipeline (1981 **+13.4%**, 2011 **+400%**), the loader was repointed to
`ProfitRates['Interest Rate (3-mo. T-Bill)']`, and both anchors went GREEN at 0.0%. This is the canonical
anchor-before-fix trail.

---

## 9. The honest-census mechanism + the S1603 motivating example (why every published series gets swept)

### The S1603 catch — an anchor found a defect nobody was hunting

S1603 was **not** on the skeptical review's defect list. It surfaced only because the v1.6 campaign ran a
**chapter-wide anchor sweep** — authoring at least one independent anchor for *every* published series, not
just the series under suspicion. The newly-written S1603-A T-Bill anchor turned the reference rebuild against shipped data on
first evaluation, exposing the wrong-source column. **The discipline, not the hunt, caught it.** This is the
whole argument for sweeping every published series rather than only reacting to review findings: an anchor
you wrote to be a routine regression guard is exactly the thing that catches the defect no one suspected.

### The honest census (`independent_anchor_census.status = "no_printed_anchor_available"`)

Sweeping every series forces an honest confrontation: **some published series genuinely cannot carry a
printed anchor.** A log-scale time-series *plot* with no per-year numbers printed (reference project B Fig 2.3 US real GDP
per capita), or a percent-deviation-from-trend cycle chart with only decade labels (Fig 2.4A/B), offers no
book-published numeric value and no summary statistic to anchor against. The pattern makes this a
**first-class, recorded outcome** rather than a silent gap: each such series carries a
`validation.independent_anchor_census` block:

```json
"independent_anchor_census": {
  "status": "no_printed_anchor_available",
  "reason": "Fig 2.3 US Real GDP per Capita 1889-2010 is a log-scale time-series plot; the book prints no per-year numeric value and no summary statistic. KB ch02_turbulent_trends.md:L65-75.",
  "source": "P2.1 chapter sweep 2026-07-10 (KB Body_Text, batch ch2)"
}
```

This is the mechanism behind the anu-doctor **P40** WARN census: reference project B honestly reports "44/113 published
series lack an independent anchor versus a loader-shared source," each traceable to a book-appendix or
figure series where a printed per-year anchor is *structurally impossible*. The shortfall is a documented
census, **not** a hidden tautology — and P40 is a WARN precisely because `no_printed_anchor_available` is a
legitimate terminal state, not a bug to be fixed by fabricating an anchor.

### Certify by partition, never a blanket count (`validation_class`)

The honest census flows into certification language. **Never certify a flat "N series PASS"** — a round-trip
PASS and a book-verified PASS are different claims, and conflating them re-introduces exactly the false
confidence the tautology lives inside. Every series carries a `validation_class` recording the honest scope:

| `validation_class` | what a green check actually proves |
|---|---|
| **book_verified** | processed values match an **independent** book anchor/table beyond the round-trip (Layer B bites). |
| **pipeline_consistent** | round-trip lossless (Layer A) but **no** independent external check — melt-fidelity only. |
| **theoretical** | analytical/illustrative series; no empirical target to anchor against. |
| **extension_only** | book window genuinely unavailable; only the post-book extension is checked. |
| **study_replication** | reproduces an external study's figures within that study's read tolerance. |

Report as *"N book-verified, M pipeline-consistent, K extension-only, …"* — never a single blanket count.
reference project B v1.6 ships 12 book_verified · 88 pipeline_consistent · 8 study_replication · 2 extension_only ·
8 theoretical.

### The mutation harness proves the checks still bite

Anchors and validators decay silently — a validator that no longer fires is worse than none. The
**mutation harness** (`anu-replicator/mutation_check.py`) operationalizes "do the validators actually bite?"
It injects three orthogonal corruptions into each series' *processed* parquet — `scale_+1pct` (uniform level
bias at the tolerance boundary), `shift_year_+1` (temporal misalignment), `swap_2_mid` (internal value
corruption) — then runs the **union** of the round-trip V03 and the anchor suite and asserts each mutation
is **CAUGHT** (either layer fires). A mutation both layers miss is **BLIND** (a validation blind spot → the
run fails) unless it is a documented **structural exemption** (`mutation_exemptions.json` — e.g. a
functional-curve series whose `year` is a point index, or a cross-sectional series whose `year` is a
constant stamp; each entry cites a finding and a structural reason, never silences a real gap). The canonical
tree is never written: a throwaway project mirror is built under `tempfile`, `<PROJECT>_PROJECT_ROOT`
redirects data reads/writes into it, and validator *code* is imported from the canonical tree. Run it after
**any** change to a loader, processor, validator, or the anchor lib, and in every release gate — `--anchored`
must be green (all CAUGHT or documented EXEMPT). reference project B v1.6 gate: 33 series × 3 = 99 cells, **96 CAUGHT /
3 EXEMPT / 0 BLIND**.

---

## 10. Anchor classes, workbook anchors and two-reader reconciliation (v12.4)

Anu v12.4 (change request change request 6.6) makes anchor *independence* a declared, scored property. This section is
the cross-skill summary; the operative rules live in the skill sections cited.

**Anchor class** (`validation.anchor_class`, `SERIES_REGISTRY_SCHEMA.md` Validation Object):

| Class | What it is | anu-adequacy L5 | anu-doctor |
|---|---|---|---|
| `printed_independent` | cells read from the printed page image or text layer, keyed by table, row and column label | full, once two-reader reconciled | counts as an anchor (P40) |
| `author_workbook` | author-supplied workbook cells keyed `workbook!sheet!column!year` | full, once two-reader reconciled | counts as an anchor (P40) |
| `tautological` | reference values copied from or produced by the pipeline being validated | **0** | P40: cancels the anchor exemption; P40b: never the NOTE downgrade |
| `none_registered` | no independent anchor exists (recorded honestly, never back-filled) | 0 | P40/P40b: treated like the honest census of §9 |

**Name-keyed, case-sensitive workbook anchors** (anu-research "Workbook Anchors",
`anu-research/scripts/workbook_anchor.py`): the variable column is found by exact header text only (a
missing name FAILs and lists the sheet's headers — never a fall-back to the column whose values fit);
keys are case-sensitive, only whitespace is normalised; the governing year column is chosen by **row
alignment** with the variable's numeric rows, never "the first numeric column"; an ambiguous header needs a
pinned header cell; duplicate years that disagree are excluded, never averaged. Registry field:
`validation.anchor_keys`.

**Two-legs-one-column guard** (`assert_distinct_columns`): exact-name matching cannot refuse a swap onto
another real header, so when two legs of one series (e.g. numerator and denominator, or two arms) resolve
to the same author column the build FAILs — one author column cannot be two legs. Every anchor is also
compared against the shipped value of the same leg in a separate checks file, and that file is read, not
only the generator's exit code.

**Two-reader reconciliation** (anu-adequacy L5): two blind reads by different readers, reconciled cell by
cell; the criterion is **0 unexplained disagreements**, reported as a count
(`anchors_reconciled=<n>/<cells>, unexplained=0`; registry `validation.anchor_reconciliation`
`{cells, reconciled, unexplained}`). An anchor set with unexplained disagreements scores as if absent; one
read, or two reads by the same reader, is not reconciled.

**Offset-paste detector** (anu-review "Review Check: Offset-Paste Detector"): anchor-year agreement is not
proof of alignment for a salvaged extract. Slide the extract ±1…±N years against an independent copy of
the same line (a leading/trailing block of empty years is the cue), and test the base-year row of an index
or nominal/real pair; a shift that makes almost every overlapping cell byte-exact is an offset paste — a
value-changing defect fixed in the loader, never a relabel, and a trigger to sweep the rest of the batch.

---

## References

- **Reference implementation:** `<archived-project-path>`
  (registry schema in the module docstring), `code/utils/vintage_manifest.py`,
  `config/VINTAGE_MANIFEST.json`.
- **Decision:** `<archived-project-path>`
  (the six authoritative anchors, 1% canonical tolerance, two new check types).
- **Campaign evidence:** `<archived-project-path>{CLOSEOUT_GATES.md, evidence_FU3.md}`
  (all-GREEN anchor suite; the ALFRED pin-semantics diagnosis and the S207 stale-hash lesson).
- **v1.6 proof points (§§7–9):** `<archived-project-path>`
  (two-layer model, mutation harness), `<archived-project-path>`
  (S1603-A / S504-B the reference rebuild adjudication), `<archived-project-path>` (S214/S215/S801/S1603
  case studies, `validation_class` census), `mutation_check.py` + `mutation_exemptions.json`.
- **Framework skills:** `anu-extension/SKILL.md` (§ Vintage pinning (vintage-pin pattern), § Splice-continuity),
  `anu-replicator/SKILL.md` (§ Independent validation anchors, § Mutation harness), `anu-doctor/SKILL.md`
  (P40 round-trip census).
