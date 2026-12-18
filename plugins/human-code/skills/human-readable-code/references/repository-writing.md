# Repository writing

## R, Python and data stages

Use dplyr with `%>%` for new R data transformations. Load the package explicitly and put a meaningful verb on each line. If a pipeline fails, inspect the column names, types, grouping, masked functions and installed package versions before changing idioms. Preserve a required environment or measured performance constraint and explain the exception. Keep an explicit loop when the order of a replication matters.

This example sums reported dollars. The count distinguishes a group with no reports from one with a reported zero. A missing group key stays in its own group.

```r
library(dplyr)

data <- data.frame(
  group = c("B", "A", "B", "A", "A"),
  amount = c(4, 0, NA, 2, NA)
)

totals <- data %>%
  group_by(group) %>%
  summarise(
    total = sum(amount, na.rm = TRUE),
    reported = sum(!is.na(amount)),
    .groups = "drop"
  ) %>%
  arrange(group)
```

In Python use the existing repository idiom. Keep argument parsing, paths and the normal run path easy to find. Name complex parsing or external I/O boundaries when they help the reader follow the caller. Protect executable entrypoints with a main guard when the module also needs to be imported. Document a renamed source column once at the input boundary and preserve published identifiers and their case.

In a multi-stage project, make it apparent which stage reaches external data and which stages use the saved snapshot. Give operators a useful completion line and an actionable failure. For a single small function, the contract and its caller may be enough. Check claims against what was written to disk. Where a final check legitimately needs private inputs, record its unavailable status.

In R Markdown or another woven document, use a descriptive heading and give the reason for the calculation before its chunk. Put a new detail inside a long chunk where it first matters. In a plain R script use a section comment and local comments. For example, a section might explain how survey responses are counted. The filter can then carry the reminder `# A reported zero still counts as a response.` Keep a simple rule visible when it recurs and check that the results agree.

In a Stata do-file with several analyses, give each new question a short heading. Keep the sample restriction, model and output for that question together when the workflow permits. Put a consequential unit conversion or exclusion beside the command that implements it. A reader should be able to start at the heading and trace what went into the result. Use comments as often as that particular file requires.

## Project layout

A colleague should be able to copy a project by itself and run it with its documented inputs and packages. Keep project code inside that project. Avoid imports from a neighboring project or a private machine path. Document external data requirements, package versions and the command to run from the project root.

For a single topic, `Technical/scripts/run.py` can suffice. When topics branch, keep the names short. For example, `python Technical/amounts/scripts/run.py` reads `Inputs/amounts.csv` and writes `Outputs/chart.json`. Each separate project contains its own implementation. Keep input and output folders flat where practical. Check the longest resulting path and the existing package layout before proposing moves.

## README and code review

When a convention explains an action, give the reason first in the README. For example, “A blank means the balance went unreported. Keep reported zeros in the CSV and count the blanks separately.” Give the shortest working path to a result. For a multi-stage tool, follow with the entrypoint, tunable settings, inputs, outputs and a suggested reading order. Link long specifications. Preserve dates that define a data vintage, provenance or a contractual scope.

In a review comment, give enough context to understand the requested change. Point to the line, explain the consequence and suggest a concrete edit when useful. Distinguish a readability concern from a behavior change. After checking a change, report the comparison and denominator, for example, “All 18 keyed records matched, including two reported zeros.”

## Commit subjects and handoffs

For a routine commit subject, start with a plain verb, usually lowercase, and keep identifiers in their actual case. Join changes that belong together. A natural past tense is fine. A subject alone generally suffices. Keep shorthand such as `+` or `->` when it genuinely clarifies a technical subject. Use the project's conventions and preserve wording the author has already supplied. A breaking change, structural port or release can warrant a short body. Handoffs can be warm and first person when the recipient and purpose support that tone.

Synthetic subject: `keep zero balances in the CSV, count unreported rows`.

These are practices supplied for code, reviews and repository prose. A lowercase commit subject says little about how to address a professor or how to open a journal article.
