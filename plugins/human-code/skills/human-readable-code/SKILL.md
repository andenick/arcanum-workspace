---
name: human-readable-code
description: Write, refactor or review code so a colleague can follow, run and edit it. Use when writing analysis or data-pipeline code someone else will inherit, refactoring for readability, or reviewing code, READMEs or commit messages for clarity. Covers function boundaries, comments, data decisions, repository documentation and commit wording.
metadata:
  framework_version: "1.0"
---

# Write for the person who inherits the code

Picture a colleague on another team who understands the problem and uses the language occasionally. They open the entrypoint to find out where the data comes from, what happens to it and what they can safely change. Make the order on the page answer those questions.

## Decide what belongs together

- Put the steps in the order they happen. Separate the input, the decision and its consequence with a blank line when that helps the eye. Prefer names from the data, such as `reported_balance`. A short name works when the reader can see exactly what it means.
- Keep a simple rule where it acts, even when two callers use it. A reader following either path should be able to see why zero survives or how the units change. Test both paths against the same cases.
- Give a separate function a job the reader can understand from its name and contract. Extract a complicated parser, an external read or write, or a calculation whose details would obscure the next step. Preserve public interfaces. Before adding a helper, read the caller in order and see what the reader would have to open to understand it.
- For a long pipeline, first write its stages as a short list in everyday language. Use those names where the stages actually run. Number stages when order carries meaning, such as calibration followed by reconciliation.
- For new R transformations use **dplyr with `%>%`**. Diagnose errors in the actual environment. Explain any hard project constraint that requires a different implementation.
- Respect measured performance constraints. A simple pass can be the right choice for a job that runs once.

## Make decisions visible

A comment belongs beside an operation when a reader could make a plausible, wrong change. Explain why a missing observation stays missing, what the reported unit is, why a join uses two keys, or why a constant belongs to a published formula. For data drops, fills, filters, coalesces and unit conversions in analytical pipelines, expose the affected count with a meaningful denominator. Reuse the project's structured audit or logging convention. Keep silent library functions composable by returning a count to the caller.

Use a docstring for the contract a caller needs, including units, allowed missing values, output and meaningful failures. Give a runnable stage a short header explaining its purpose, inputs and outputs. In a woven document introduce the section and its rationale in prose. Inside the code, explain the next decision a reader might get wrong. Let the length and complexity of the passage determine how much to say.

## Let a colleague run and check it

Use the repository's existing configuration surface for values a user can change. Explain unfamiliar settings in terms of their effect. Validate required columns and inputs early with an error that names the source and the next corrective action. Keep invalid data distinguishable from an optional dependency that can safely be absent.

On a behavior-preserving refactor, freeze representative inputs and existing outputs. Compare keyed rows, values, units, missingness and the error path. Reopen the written result where serialization matters. Give the count compared and any differences. A change in records with an unchanged total is still a change. In an advisory review, separate a readability finding from a demonstrated correctness issue and honor the requested review scope.

Each separately shareable project should carry the code it needs. Use short topic names and a `scripts` subfolder. Keep inputs and outputs flat where practical. Check the existing entrypoints, packaging rules and full path lengths before changing a layout.

See [two worked Python examples](references/examples.md) and the [language and repository writing guide](references/repository-writing.md) for R, Stata, self-contained projects, README files and commits.

**Reader check.** Start at the normal entrypoint and ask someone to locate the input, explain one consequential decision, predict the result for an unusual input, and identify the output. Record the definitions they actually needed to open. Use this as a diagnosis. The right number of functions depends on what those functions buy the reader.
