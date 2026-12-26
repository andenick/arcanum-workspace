# arcanum-workspace · Kaizen cycle 2026-12-26

Keep the multi-plugin workspace installable from a clean checkout. Work from `kaizen/2026-12-26` on `master` at `4ff2cd9bf00b460590ddc2ed951111c5a39c3acd`. Keep all cycle records under `.kaizen/20261226`. Read the native project instructions before changing inputs.

## Measured scope

**Checkout PASS** on 457 tracked inputs, including 437 inspected blobs. Ten corruption controls, four malformed measurements and one clean control passed. Remaining flags by class — syntaxErrors 1. Flags can include intentional fixtures or templates. Inspect them before drawing conclusions.

**Project check STATIC**. Entry check exited 0 in a disposable candidate tree. This only tests the syntax, manifest or file presence named in the command.

No failing original product test established for this check.

## Reproduce

Run at the Git root on a disposable copy with the project dependencies. Use Python 3.12 for a matching checkout audit. Stage only reviewed product edits. The script checks the index, refuses unstaged tracked edits and leaves untracked inputs outside the count.

```sh
python3 .kaizen/20261226/verify.py --self-test
python3 .kaizen/20261226/verify.py --snapshot 4ff2cd9bf00b460590ddc2ed951111c5a39c3acd --measure-only
python3 .kaizen/20261226/verify.py --details
```

Project entry check in its own environment

```sh
python -m json.tool RELEASE_MANIFEST.json >/dev/null && python -m compileall -q plugins/anu-framework/skills/anu-build/lib >/dev/null
```

The entry check alone cannot close the acceptance gate. Treat generated archives as immutable evidence. Compare the release tree before modifying provenance.

## First decision

Local line ending changes can break otherwise consistent release trees. Run the release assembler against an unpacked copy on Linux and on a Windows checkout with explicit line endings.

**Acceptance** — All recorded plugin digests match an independently staged release, zero duplicate plugin IDs. Start with `.gitattributes` · `.gitignore` · `plugins/anu-framework/skills/anu-build/lib/__init__.py`. Read [ADR-001](ADR-001.md), [the metric changes](kaizen_delta.md) and [the paired briefs](briefs.md). The machine-readable work queue and result are in [evidence.json](evidence.json).

## Continuous improvement register

| ID | Domain | Current Gap / Defect | Systematized Specification | Rail | ADR / Track | Wave | Quantitative Pass Gate |
|---|---|---|---|---|---|---|---|
| CIR-001 | Reproduction | Local line ending changes can break otherwise consistent release trees. | Record the original behavior with the smallest discriminating input. | RAIL-11 | ADR-001 / T1 | W2 | 1 expected failure and 1 unaffected control, or document the unavailable prerequisite. |
| CIR-002 | Contract | A green checkout cannot establish domain correctness. | Run the release assembler against an unpacked copy on Linux and on a Windows checkout with explicit line endings. | RAIL-11 | ADR-001 / T1 | W2 | All recorded plugin digests match an independently staged release, zero duplicate plugin IDs |
| CIR-003 | Negative control | A test can ignore the wrong output. | Mutate the specific value or condition under test. Check its reason for rejection. | RAIL-12 | ADR-001 / T1 | W2 | 1 targeted rejection, 0 changed protected files. |
| CIR-004 | Preservation | Source or state drift could mask a regression. | Treat generated archives as immutable evidence. Compare the release tree before modifying provenance. | RAIL-13 | ADR-001 / T1 | W2 | 0 unauthorized changes against pinned inputs. |
| CIR-005 | Repeatability | A cached run may hide a missing dependency. | Repeat the entry check in two fresh roots and compare output identity and counts. | RAIL-14 | ADR-001 / T2 | W3 | 2 equal semantic results, 0 unexplained differences. |
| CIR-006 | Performance | Runtime and working set need a reference. | Record cold cost, then five identical warm runs on one host. Log elapsed time, peak RSS, workload and versions. | RAIL-15 | ADR-001 / T2 | W3 | 5 samples per candidate. Triage median time or memory growth over 10% before accepting. |
| CIR-007 | Independent review | Shared implementation can reproduce the same error twice. | Have a second reviewer derive the expected result from source or a scalar oracle. | RAIL-16 | ADR-001 / T2 | W3 | 2 independent results, 0 unresolved disagreements. |
| CIR-008 | Recovery | A failed rebuild could replace the last accepted result. | Interrupt one run on a copy and rerun from the recorded parent. | RAIL-17 | ADR-001 / T2 | W3 | 1 forced failure, 0 changed accepted outputs, 1 clean recovery. |
| CIR-009 | Handoff | A report can omit a skip, a build or its revision. | Record exact SHA, commands, dependency versions, input digests, counts and exceptions. | RAIL-18 | ADR-001 / T2 | W4 | 100% of claimed checks traceable, 0 unreported skips. |

## Iteration policy

W0 anchors the parent in `before.json` and `baseline.json`. W1 records the candidate in `live.json` and ratchets checkout counts only. W2–W4 are queued. The nine product rails are specifications until supported by executable checks and passing evidence. Never count an unrun or skipped test as a pass.

Choose one item, demonstrate the defect on a disposable base and test an unaffected case. Make the smallest reversible change, then run the full native suite and the checkout gate. Record failed attempts and skips. Tighten a floor only after a repeat pass. Use a new checkpoint and retain prior results. On failure keep the prior limit and record the next discriminating test. Do not merge or publish a release from this workflow.

## Product paths in this candidate

- `.gitattributes`
- `.gitignore`
- `plugins/anu-framework/skills/anu-build/lib/__init__.py`
- `plugins/anu-framework/skills/anu-build/lib/cascade.py`
- `plugins/anu-framework/skills/anu-build/lib/construction_graph.py`
- `plugins/anu-framework/skills/anu-build/lib/stage_runner.py`
- `plugins/anu-framework/tests/fixtures/v12_4/af5/publish_project/Technical/ANU_REPLICATOR/data/final-data/chopped/S001.csv`
- `plugins/anu-framework/tests/fixtures/v12_4/af5/publish_project/Technical/ANU_REPLICATOR/data/final-data/chopped/S002.csv`
- `plugins/anu-framework/tests/fixtures/v12_4/af5/publish_project/Technical/ANU_REPLICATOR/data/final-data/chopped/S003.csv`
- `plugins/anu-framework/tests/fixtures/v12_4/af5/publish_project/Technical/series_registry.json`
- `plugins/robert-db/skills/robert-db/tests/fixtures/cp1251_plain.csv`
