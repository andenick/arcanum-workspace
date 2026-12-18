# Standing brief — cold read (FIX-FIRST)

**Template**: anu-review cold-read stage (Anu v12.4). Copy it into the reader's brief, expand every `<…>` to an absolute path, and add nothing that tells the reader what to find.
**Gate this brief closes**: the verdict is recorded; if FIX-FIRST, every fix is applied and the render and report gate are re-run before a re-read; the reader names at least 3 claims checked against sources.
**Vehicle**: one independent-reviewer subagent in the foreground (Sol in Codex or Opus in Claude; other providers require a declared eligible profile under the agent role policy) that **authored nothing** in the unit under review: not the report, the facts pack, the figures or the decision inventory. A reader who wrote any of these is doing a self-check, and it is recorded as a self-check, never as a cold read.

---

## 0. Tooling lines (carry verbatim into the reader's brief)

1. Built-in tools for every read, search and edit (`Read`, `Grep`, `Glob`). Never read or search through a shell. **PNGs and PDFs go through `Read` too.**
2. Shell only to run programs that must run, with the working directory and every path inside the workspace.
3. Never set `dangerouslyDisableSandbox`. Never retry a blocked command outside the sandbox. Record a blocked step as **unverified** and keep going.
4. Keep running. A denied call is information, not a stop signal.

## 1. Inputs (all of them, expanded, absolute)

| Input | What it is | How the reader uses it |
|---|---|---|
| `<unit>/rendered/page_NNN.png` | **every** page of the report and the brief, rendered | **Read each PNG.** This is the primary evidence, because layout defects exist only in the render |
| `<report.pdf>`, `<brief.pdf>` | the delivered artifacts | record their hashes in the verdict |
| `<facts pack>` + `<numbers source map>` | the facts and where each came from | look up any number a page shows |
| `<GATE_REPORT.json>` | the mechanical report gate (anu-docs `report_gate.py`) and quote gate (`check_quotes.py`) | tells the reader what is already checked mechanically, so the read is spent elsewhere |
| `<decision inventory / decision log / accepted arms>` | the frozen decisions | check that the prose describes the decision actually taken |
| `<named source loci>` | book page images, KB tables, workbook reconciliation rows, independent verification reports | the at-least-3 source checks of §4 |
| `<QUOTE_LEDGER.csv>`, `<citation registry>` | quotes and citations | check attribution, not arithmetic |

The reader reads the **rendered pages**, not the source files and not the generator. A reader who reviews the `.tex` has reviewed the draft, not the artifact.

## 2. What a cold read is and is not

It **is** two questions: does a reader who was not in the campaign come away with correct beliefs, and does every page render legibly? It **is not** an independent numerical reconstruction, an arithmetic tracer, a bibliography authentication or a project-wide clean certificate. Say so in the verdict, so a zero-failure count does not read wider than it is.

## 3. FIX-FIRST protocol (not optional)

1. A finding is **factual** or **structural**:
   - Factual: a number, label, unit, definition, date, attribution or claim that disagrees with a source or with the facts pack.
   - Structural: a clipped table, an off-page label, a missing or duplicated page, an unreadable equation, a figure without units, a broken cross-reference, a heading that misstates its section, or figure numbering that does not follow the document.

   Both kinds are **fixed now**. Then **render and gate are re-run** over the corrected artifact, and the reader re-reads the re-rendered pages the fix touched. A fix can break the artifact it fixes; after any figure-label change the page image must be read again.
2. A finding is **editorial preference** (tone, ordering, a shorter sentence) when nothing in it is wrong. Preferences are **recorded, not applied**, in a `PREFERENCES` section. They never block the verdict.
3. A finding the reader cannot resolve against a source is recorded as **unresolved**, with the exact locus it would need. It is never resolved by assumption and never dropped.
4. The reader edits nothing in the delivered tree. Fixes go back to the producer, who fixes, stages the iteration row, regenerates, compiles, renders and gates. The reader verifies.
5. A fix round changes the facts. Any section in which the report describes its own review is regenerated **after** the round.

## 4. At least 3 source checks (hard requirement)

Name at least three specific claims checked against a source, each in this form: *claim as printed (page N) → source opened (exact path and locator) → what the source says → agrees / disagrees / unresolved.* Checks that only compare the report to the facts pack do not count, because the report gate already reconciles those. At least three checks must reach an **original**: a page image, a KB table, an author-workbook reconciliation row, a published source table or an independent verification report. Every published ratio must name its denominator, so check at least one ratio's denominator against its source.

## 5. Reader-recovery checklist (fill every row)

For each question, give the answer a cold reader can actually recover and the **page and element** where it can be found. "Not recoverable" is a finding.

| # | Reader question | Recoverable answer | Page / element |
|---|---|---|---|
| 1 | What exactly is the headline measure (numerator over denominator, in words)? | | |
| 2 | Which distinct concepts are not the same thing, and does the report keep them apart? | | |
| 3 | What did the previously published or inherited version use instead? | | |
| 4 | Are different authors' series pooled anywhere, and are their definitions stated as distinct? | | |
| 5 | What is in the numerator, and what is counted only once? | | |
| 6 | What denominator or base is used, and which alternatives are conditional? | | |
| 7 | How are timing and adjustments (deflation, lags, utilisation) handled? | | |
| 8 | What happens at the seams, and are breaks shown rather than smoothed? | | |
| 9 | How far do the series run, and why do they stop there? | | |
| 10 | What does the trend mean, and what is explicitly **not** inferred from it? | | |
| 11 | What remains uncertain? | | |
| 12 | Which evidence is weakest, and is it labelled as provisional? | | |
| 13 | Where are the reproducibility and rights limits stated? | | |

## 6. Planted-discrepancy awareness test (mandatory)

A read that finds nothing must still prove that it could have found something.

1. The producer, not the reader, plants **one** discrepancy in a **disposable copy** of the extracted text or of one re-rendered page: a changed definition label, a swapped unit or a single digit. The delivered files are never touched.
2. The reader gets the copy without being told where the fault is, and must name it.
3. Record *control PASS / planted fault REJECTED*, or **NOT DETECTED**. NOT DETECTED is a finding against the read, not against the report. Record it with the hashes of the control text, the copy and any checker.
4. An automated variant, a guard that asserts the principal definition in the compiled text and rejects a one-label mutation, satisfies step 2 when a second reader is unavailable. Record which variant was used.

A reader who was told in advance where the fault is has taken no test. Record that instead of a pass.

## 7. Output: `COLD_READ.md`

```
# <unit> cold read
## Verdict: PASS | FIX-FIRST                 <- exactly one of these two
## Reader: <actual provider/model identity or unknown>; required role: independent-reviewer; mapping authority: <profile/path>; requested model/effort: <values>; observed identity source: <tool or unknown>; authored nothing in this unit; prior exposure: <none | what>
## Artifacts reviewed: <pdf paths + sha256>, <N> report pages + <M> brief pages, all read as PNGs
## Method actually used (what was opened, at what size, and what was NOT done)
## Reader-recovery checklist (all rows of §5 filled)
## Source checks (at least 3, in the §4 form)
## Findings
| id | severity | page | claim as printed | source_locus | fix |
   severity: BLOCKER | MAJOR | MINOR | PREFERENCE
   factual or structural BLOCKER/MAJOR/MINOR -> fixed now; render + gate re-run
   PREFERENCE -> recorded, not applied
## Planted-discrepancy test (control result, planted result, hashes)
## Re-render recheck (what was re-read after the fixes, new hashes, re-gate identity line)
## Limits of this acceptance
## Unresolved (with the locus each would need)
```

**PASS** requires all of the following:

- every page renders legibly;
- every checklist row is recoverable;
- no factual or structural finding is open;
- the planted discrepancy was detected;
- the latest report gate's artifact identity matches the artifacts that were read.

Anything else is **FIX-FIRST**, and the unit does not close until the fixes are applied, the render and gate pass again, and the touched pages are re-read.

No appraisal of the research, no praise and no pre-filled conclusion. The read describes what the page says, what the source says and where they differ.
