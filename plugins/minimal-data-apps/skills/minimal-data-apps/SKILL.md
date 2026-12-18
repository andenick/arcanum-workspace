---
name: minimal-data-apps
description: "Keeps an AI coding agent from over-building small data apps. It steers the agent to semantic HTML with Pico CSS v2 and Tufte-style typography, HTMX or FastHTML for interactivity, Observable Framework build-time data loaders, and Observable Plot charts. It also covers writing the project constraint file (CLAUDE.md or AGENTS.md) so the rules fit the agent's instruction budget and are enforced by hooks. Use when asked to build a simple data app, dashboard, internal tool or report site with a clean, document-like look, when an agent keeps generating React or utility-CSS bloat for a small web build, or when writing or auditing the constraint file for a minimal stack."
metadata:
  when-to-use: '"build a simple data app/dashboard", "make it look like R Markdown", "no React, no Tailwind", "minimal web app", "static data dashboard", "Pico CSS", "HTMX app", "FastHTML", "Observable Framework data loaders", "Observable Plot", "agent keeps generating SPA bloat", "CLAUDE.md instruction budget"'
  version: "1.0"
  framework_version: "1.0"
allowed-tools: Read, Write, Edit, Glob, Grep, Bash, WebSearch
---

# minimal-data-apps: minimalist AI-built data applications

The method comes from a research report on constraining coding agents. The report is kept in
`references/SOURCE_RESEARCH.md`. This file is the distilled, usable form.

## When to Use

- Building a **new data app, dashboard, internal tool or dynamic report** where the target feel is
  "thoughtful, clean, document-driven": an R Markdown or scientific-paper look, not a product SPA.
- An agent (any harness) keeps defaulting to React component trees, utility-CSS or client-side state
  management for something that should be a document with charts.
- Writing or auditing the **project constraint file** (CLAUDE.md or AGENTS.md) for such a build.
- Choosing the data layer for a mostly-static analytical artifact (build-time loaders vs runtime queries).

## When NOT to Use

- The project already has its own design system or house style for its sites. Follow that; do not
  impose the Pico and Tufte look on it.
- Full product web apps that genuinely need SPA semantics (auth flows, offline use, complex client state).
- Projects whose visualization stack is fixed by another standard or tool.
- Problems with the agent's **prose** register (jargon, hedging). This skill covers app architecture only.

## 1. Doctrine: the instruction budget

Empirical rules of thumb from the source research (treat as heuristics, not physics):

- Models reliably follow only **about 150-200 distinct instructions** before compliance degrades. The
  harness's own system prompt uses about 50 slots, so your project file gets a **budget of about 100-150 rules**.
- A fresh session can use about 20k tokens on system prompt and tool definitions before any work starts.
- Even a well-built constraint file is followed only **about 70% of the time**. Style rules are
  preferences; architectural bans and safety rules need **deterministic hooks** (section 3).

Curation test for every line: **"Would removing this line cause the agent to make mistakes?"** If not,
delete it. "Write clean code" and "prefer TypeScript" are ignored; precise, verifiable rules are
followed.

### WHAT / WHY / HOW constraint-file structure

| Component | Contains | Example |
|---|---|---|
| WHAT | Project identity, exact stack and versions, optimization goal | "Semantic HTML + Pico CSS v2. Zero build step for CSS." |
| WHY | Design philosophy and explicit anti-patterns (blocks rationalization) | "Do NOT use React or Tailwind. Aesthetic = R Markdown scientific report." |
| HOW | Verifiable commands and file-placement rules | `npm test`, lint command, deploy command, "data scripts live in src/data/" |

### Intention-based to rule-based (rewrite every vague instruction)

| Ignored intention | Enforced rule |
|---|---|
| "Write clean, minimalist code." | "Components <= 200 lines. Semantic HTML only. No div wrappers unless structurally necessary." |
| "Make it look like a scientific paper." | "Tufte conventions. System serif fonts only. Maximize data-to-ink ratio in every chart." |
| "Be careful with git." | "New branch per task. NEVER commit to main." |
| "Test the UI after building." | "Run the test command. Screenshot the UI. Compare against palette. Fix discrepancies." |

Supporting practices from the source: a gitignored `CLAUDE.local.md` for personal
shortcuts and sensitive paths; **compound engineering**, meaning every recurring agent mistake becomes
one new precise rule appended to the file (the file is a living document, not a one-shot).

## 2. Progressive disclosure

To get past the instruction limit, keep the root file to global priorities and put domain rules in
subdirectory files (for example `src/data/CLAUDE.md` for loader conventions) that the agent reads only
when working in that directory. Large monorepos structure their configuration this way, with token
budgets per section.

## 3. Deterministic hooks (enforce the bans)

Prompt-level rules drift; hooks do not. Configure, where the harness supports it:

- **PreToolUse**: route destructive commands to authorization or block them outright.
- **PostToolUse**: auto-format after every file edit (removes stylistic drift).
- **Stop hook (the critical one)**: run lint, tests and HTML checks, and **block turn completion until
  there are zero errors**. Example gate for this skill's aesthetic: parse the emitted HTML and fail if
  non-semantic element soup or unauthorized CSS classes are found.

## 4. The stack: three recipes

### Recipe A: interactive minimal app, semantic HTML + Pico + HTMX/FastHTML

- **Semantic HTML only**: `<article> <section> <aside> <details> <summary> <nav> <figure>` used for
  structure, not as styling hooks. The DOM stays shallow and the markup reads like Markdown.
- **Pico CSS v2** as the sole styling engine: about 10 KB, styles native elements with **zero required
  classes** (grids do use its grid classes; "classless" means no class *requirements*, not a class
  ban). Dark mode, typography and forms are handled automatically. Customize once through its **130+ CSS
  variables** in a single root stylesheet; the goal is **zero custom CSS**.
- **Tufte principles** layered on: high data-to-ink ratio, sidenotes over footnotes (margin notes on
  wide screens), system serif fonts, and contrast and whitespace instead of boxes, shadows and gradients.
- **HTMX** for all interactivity: `hx-get`, `hx-post` and `hx-swap` attributes fetch rendered HTML
  fragments from the server. No client-side state management and no JSON API layer.
- **FastHTML** when the backend is Python: Python functions return HTML components. It supports
  cascading dropdowns, click-to-edit, lazy table rows and WebSocket patterns, and renders
  Plotly, Matplotlib and Altair output into the hypermedia stream.

### Recipe B: data dashboard or report, Observable Framework

This solves the "last mile" problem by **inverting execution: queries resolve at build time, not at runtime**.

- **Data loaders** are standalone scripts (any language: Python, R, Julia, Rust, Go, shell) that fetch,
  clean and aggregate data and write the result to **stdout**. The output is cached as CSV, JSON,
  Parquet or ZIP. Because they run at build time, slow scripts cost nothing at view time.
- **DuckDB** pairs naturally: query remote CSV or Parquet over HTTP, aggregate, and emit compressed
  output, all from one shell line in the loader.
- Loader language guide: Python (ML, pandas, NLP); R (statistics, clustering); Julia (heavy numerics);
  shell plus DuckDB (remote fetch, big aggregations).
- **Presentation** is extended Markdown (reactive JS blocks, HTML interpolation, CSS grid, imported
  components). Pages load data with `FileAttachment("file.csv")`. The argument must be a **static string
  literal** (static analysis decides which loaders run; unreferenced files never ship).
- The cache lives at `src/.observablehq/cache`. Delete it (`rm -rf`) to force loader re-runs in development.
- Output is static: no database latency, indexable, hostable anywhere. Apply the custom palette
  through YAML front-matter (`style: custom-style.css`) and the native grid and card classes.

### Recipe C: charts, Observable Plot (grammar of graphics)

- A declarative, D3-backed library with a concise object API. It suits AI authoring well: no DOM
  lifecycle and no mutable state, whereas Vega-Lite's JSON specs bloat output budgets.
- Composition model: **marks** (line, bar, dot, area, rule, text) x **channels** (field-to-axis or
  color mappings) x **scales** x **layers** (marks stacked in declaration order, no data reshaping) x
  **transforms** (bin, group, reduce at render time).
- Composite marks do the statistics: `boxX` and `boxY` for box plots, and `Plot.linearRegressionY()` as
  a regression overlay appended as one more mark. `tip: true` gives built-in tooltips.

## 5. Copyable CLAUDE.md constraint template

```markdown
# CLAUDE.md
## WHAT
- Stack: semantic HTML + Pico CSS v2 (+ Tufte variables in style.css) + HTMX.
  Data layer: Observable Framework loaders (Python/DuckDB) OR FastHTML server.
- Goal rank: simplicity > speed > polish. No SPA.

## WHY
- Aesthetic: R Markdown scientific report. Data-to-ink high, chrome low.
- BANNED: React, Vue, Tailwind, CSS modules, client-side state managers, JSON API layers
  where an HTML fragment would do, component libraries, custom design systems.

## HOW
- Write semantic HTML only (article/section/aside/details/summary/figure/nav).
  A <div> requires a one-line comment saying why no semantic tag fits.
- Zero custom CSS except the root :root { --pico-... } variable overrides file.
- Use `hx-get` only for reads. Submit state changes through `hx-post` or another supported write method, with authorization and request validation. `hx-swap` controls replacement of the response in the page.
  No other client-side JavaScript except what a library ships.
- Components/pages <= 200 lines. Data scripts live in src/data/ (see src/data/CLAUDE.md).
- Verify: run the build/test command; check emitted HTML: no utility-class soup;
  grep -E 'class="(bg-|text-|flex|grid-cols)' must return 0 lines.
- Git: new branch per task; never commit to main.
```

## 6. Enforcement checklist (copy into the build)

1. [ ] Constraint file exists, WHAT/WHY/HOW, fewer than 150 rules, every line passes the removal test
2. [ ] Subdirectory rule files for domain detail (progressive disclosure)
3. [ ] Emitted HTML: semantic-tag ratio check; utility-class grep returns 0
4. [ ] Custom CSS budget: only the root variables file (diff it)
5. [ ] Page weight: Pico about 10 KB; total CSS budget stated and measured
6. [ ] Interactivity audit: GET requests cannot change state. Validate every write and keep application state on the server.
7. [ ] Loaders: stdout-only contract, run at build, cache location known and clearable
8. [ ] `FileAttachment` arguments are static string literals (framework requirement)
9. [ ] Charts are Plot declarations; no imperative chart DOM code
10. [ ] Stop hook (or equivalent gate) wired to the greps above before "done"

## 7. Pitfalls

- **Teaching Pico as "no classes ever"** is false; grids and layout use its classes. The rule is "no
  utility-class frameworks, no bespoke class taxonomies".
- **Over-tight rules everywhere**: over-constraining produces choppy output; keep bans architectural.
- **Forgetting the cache**: Observable loader changes that "don't appear" are usually
  `src/.observablehq/cache` staleness.
- **Fighting the model's priors with intentions**: the training corpus is full of SPA tutorials;
  only explicit bans and hooks win (sections 1 and 3).
- **Trusting about 70% compliance for load-bearing rules**: anything that must never break goes in a
  hook, not the prompt.
- **Harnesses that cannot view images**: verify visual claims by construction (greps, budgets) or with a
  separate reviewer that can see images, rather than a "take a screenshot and compare" step the
  agent cannot perform.

## References

- `references/SOURCE_RESEARCH.md`: the source research report, with a note on the claims left out of this
  skill (a third-party harness package and model-version claims from the report's own timeline).
