# Dependencies

Everything the original skill mentioned, and what became of it. "Works without it" says whether the staged skill can still do its job.

| Item | Status | What it was / why | Works without it |
|---|---|---|---|
| `SKILL.md` | bundled | the instructions | n/a |
| Agent file tools (read, write, glob) | user-supplied | reads title pages, writes plan and audit CSV | needed |
| A shell able to move files and compute MD5 | user-supplied | the apply and verify steps are done with it | needed for apply and verify; without it the skill stops after the dry-run plan |
| Ability to read PDF page images or text | user-supplied | replaces the private title-page reader | needed |
| Text-extraction probe script (PyMuPDF text vs scan check) | removed | private script that decided text or image route | yes: the agent reads text if there is a text layer, otherwise page images |
| Title-page reader model for scanned PDFs, run on a local GPU | removed | private vision model | yes: the agent's own vision reading replaces it; quality depends on the agent's model |
| Three composer language models on a local inference server, with port pool and restart rules | removed | private composition panel | yes: the agent composes the name; the multi-model agreement becomes an optional rule over several readings |
| Consensus voting script | removed | scored year, author, title agreement | yes: the rule and weights are written into SKILL.md and applied by hand |
| Local GPU, CUDA environment, model files | removed | hardware for the private panel | yes: nothing in the staged skill needs a GPU |
| Apply script (atomic rename, symlink repoint, ledger append) | removed | already retired in the source | partly: the agent performs the same steps one file at a time; there is no tool-enforced atomicity across the batch, and reversal relies on the audit CSV |
| Tie-out verification script | removed | already retired in the source | partly: replaced by the written independent checks; the agent runs them with its own tools and has no bundled checker |
| Private unified rename history ledger and its rebuild script | removed | cross-corpus log of all naming actions | yes: the per-run audit CSV replaces it; there is no cross-folder history |
| Private rename ledger and file registry (canonical and flat names) | removed | production transaction log and name registry | yes if the folder has no registry; if the user keeps one, the agent updates it by hand (SKILL.md step 4) |
| Content-type symlink tree | removed | private library layout | yes: link repointing is a conditional step for any symbolic links that exist |
| Per-run audit CSV path in a private audit folder | removed | where the old run wrote its CSV | yes: the CSV is written beside the folder being renamed |
| Plan and progress documents for the private pipeline | removed | design spec and iteration log | yes: the lessons that matter (independent verification, never trust the run's own count) are in SKILL.md |
| Work queue document | removed | private coordination note | yes |
| Upstream and downstream skills (wishlist, acquisition, sync, extraction) | removed | private neighbouring workflow | yes: only the tracking-id exclusion rule is kept, in general form |
| Navigation link to the private skills guide | removed | navigation only | yes |
| Benchmarks (93% on 30 PDFs, 86% strong consensus, and similar) | removed | measured on the private panel | yes: they do not describe the staged procedure, so no accuracy figure is claimed |
