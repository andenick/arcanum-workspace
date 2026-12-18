# Dependencies

Status values: `bundled` (inside this folder), `user-supplied` (you install or provide it in your own project),
`removed` (named in the private source and taken out of the package).

| Item | Status | Note |
|---|---|---|
| `SKILL.md` | bundled | The instructions the agent loads |
| `references/SOURCE_RESEARCH.md` | bundled | The research report the skill was distilled from |
| Claude Code, Codex CLI or another agent harness | user-supplied | Runs the skill; the method is harness-neutral |
| CLAUDE.md / AGENTS.md / `CLAUDE.local.md` | user-supplied | Constraint files the skill tells you to write in your own project |
| Harness hooks (PreToolUse, PostToolUse, Stop) | user-supplied | Used where the harness supports them; configure in your own settings |
| Pico CSS v2 | user-supplied | Classless CSS framework, about 10 KB |
| Tufte CSS conventions | user-supplied | Design principles; apply through Pico CSS variables |
| HTMX | user-supplied | Hypermedia attributes for interactivity |
| FastHTML | user-supplied | Python framework; needs Python |
| Plotly, Matplotlib, Altair | user-supplied | Optional chart libraries rendered through FastHTML |
| Observable Framework | user-supplied | Static-site generator with data loaders; needs Node.js |
| `FileAttachment`, `src/.observablehq/cache`, `style: custom-style.css` | user-supplied | Observable Framework features and paths inside your own project |
| Observable Plot (and D3) | user-supplied | Declarative chart library |
| DuckDB | user-supplied | Optional, used inside data loaders |
| Python, R, Julia, shell | user-supplied | Languages for data loaders |
| `src/data/CLAUDE.md`, `custom-style.css`, `style.css` | user-supplied | Example file names in your own project |
| `npm test`, lint and build commands | user-supplied | Your project's own commands |
| `references/SOURCE_RESEARCH.md` citations (web pages) | user-supplied | Public sources listed in the report; not fetched by the skill |
| Third-party "pi-harness" npm packages named in the report | removed | Unverified claims; kept in the report for provenance only, not used by the skill |
| Private plan document and private guide link | removed | Internal files of the source workspace |
| Private sibling skills (prose-register skill, site-design skills, code-quality skills) | removed | Routing to them was taken out; no replacement is needed |
| Local harness documentation path in the report banner | removed | Replaced with a neutral note |
