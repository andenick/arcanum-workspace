# Dependencies

Everything the skill mentions that is not plain text in the folder. Status: `bundled` (in this
folder), `user-supplied` (you install or provide it if you want that rung), `removed` (named in the
private source and taken out).

| Item | Status | Note |
|---|---|---|
| `SKILL.md`, `references/SOURCE_RESEARCH.md` | bundled | The whole working skill |
| ASD-STE100 specification | user-supplied | Published standard. The skill carries only an illustrative verb map, not the full dictionary |
| ISO 24495-1 standard | user-supplied | Published standard. The skill summarizes its outcome idea only |
| Claude Code output styles (`~/.claude/output-styles/`, `keep-coding-instructions`) | user-supplied | A feature of the client, if you use it; other agents have their own settings |
| `/config`, `.claude/settings.local.json` | user-supplied | Client settings used to pick an output style |
| Agent SDK `systemPrompt` / `system_prompt`, `claude_code` preset | user-supplied | Only for people building their own agents |
| Concise output style or terse mode | user-supplied | A built-in setting in some clients |
| ISO 24495 plugin (five sub-skills, advisory hook) | user-supplied | Optional third-party plugin named in the research; the skill describes the idea and does not need it |
| Persona styles (Ousterhout and others) | user-supplied | Optional third-party style files; the skill describes the pattern |
| Diataxis framework | user-supplied | A published documentation model |
| Google and Microsoft developer documentation style guides | user-supplied | Public guides used for the house-style scrub |
| Vale (prose linter) | user-supplied | Optional lint gate for rung 6 |
| llms.txt convention | user-supplied | Named in the research for the AI-readability pass |
| A secondary grading model | user-supplied | Needed only for LLM-based rubric grading (Section 5) |
| Model API access (temperature setting, translator model) | user-supplied | Needed only for the last-resort rungs |
| WebSearch tool in `allowed-tools` | user-supplied | Listed in the frontmatter; the method does not depend on it |
| Private plan of record for the skill family | removed | A private planning document; no method content was in it |
| Private skills guide (navigation link) | removed | Navigation only |
| Sibling skill on application architecture | removed | A different subject; not needed |
| Private website-copy review skill and visual-design ban list | removed | Replaced by "a dedicated copy review, if you have one" |
| Private author-voice skill and writing profile (scholarly routing, old Section 7) | removed | Replaced by a general "Voice and register" section with the same precedence rule |
| Private agent launcher and its instruction files | removed | Replaced by "the agent's own instruction files" |
| Superseded profile copies and style-analysis notes in private project folders | removed | Private files; not needed for the method |
| Private code-style skill (in the surface table) | removed | Replaced by "the project's own documentation style" |
