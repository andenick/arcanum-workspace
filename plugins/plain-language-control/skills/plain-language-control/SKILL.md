---
name: plain-language-control
description: "Make an agent's output plain and direct: remove jargon, invented metaphors, synonym rotation, reflexive hedging and padding. Gives a ladder of controls from a built-in concise style, to a custom output style, to Simplified Technical English (ASD-STE100), ISO 24495 outcome-based plain language, persona styles and lint pipelines, with a way to test the result. Use when asked to make agent or documentation output plainer, to write an output style or communication-rule section, or to check AI-drafted text for stock phrasing."
metadata:
  when-to-use: '"agent output too verbose", "kill the jargon", "plain English output style", "make the agent easier to read", "ASD-STE100", "ISO 24495 plain language", "Ousterhout output style", "LLM smell in docs", "corporate metaphors in agent prose", "concise agent communication", "doc standards lint"'
  version: "1.1"
  framework_version: "1.0"
allowed-tools: Read, Write, Edit, Glob, Grep, Bash, WebSearch
---

# plain-language-control: plain-language discipline for agent output

The source research behind this skill is kept in `references/SOURCE_RESEARCH.md`. The source report
blames specific model releases for the drift it describes. This skill teaches the techniques and
treats the problem as reported drift patterns, not as facts about any named model.

## When to Use

- The user complains that an agent's replies are **verbose, jargon-dense, over-hedged, or hard to
  follow**, or asks for "plain English / plain language / no jargon" output.
- Writing or tuning an **output style**, a communication-rule section, or an agent persona.
- Reviewing **AI-drafted prose** (docs, READMEs, handoffs, comments) for stock phrasing.
- Designing a multi-model pipeline where a translator layer must compress a heavy model's output.

## When NOT to Use (scope guards)

- **Voice.** This skill governs register (how plain the text is), not an author's voice. If a
  person is writing or editing their own scholarly or narrative prose, follow that person's
  instructions and style guide. Do not apply the brevity rungs below to it; see Section 7.
- **Public website copy and visual design.** Use a dedicated copy or design review if you have one.
  Buzzword taglines, repeated reassurance and generic headings are the prose cousins of this skill's
  targets, so cross-check both lists when you audit a public page.
- **Application architecture bloat.** That is a different problem from prose.
- Never apply linguistic rules **inside code blocks, terminal commands, system logs, or commit
  data**. Technical accuracy always comes before formatting rules.

## 1. Calibrate against observed results

Persistent style configuration may help consistency. Claims that chat requests cannot work, or that
one instruction layer always wins, are hypotheses here, not established mechanisms. Loading and
precedence depend on the agent harness and its version. Test the actual configuration on
representative tasks and keep the user's current model and workflow.

A request to be concise can produce dense, context-free prose. Check whether the reader can follow
the explanation and act on it, as well as how long it is. Measure cost and caching from the actual
provider and run. Do not assume a saving from where a rule sits in the prompt.

## 2. Pathology quick reference (what to hunt)

| Pattern | Tells |
|---|---|
| Synonym rotation | verify/check/validate/inspect shuffled within one paragraph as if distinct |
| Invented corporate metaphor | "the unlock", "constellation of services", "load-bearing code", "oracle" for any data source |
| Negative-definitional leads | "It is not X. It is Y." The text defines by negation before it answers |
| Reflexive hedging | multi-paragraph caveats, edge cases irrelevant to the environment, "honest framing" that justifies a prior error |
| Defensive anthropomorphism | push-back phrasing, simulated hurt, smugness when corrected |
| Brain leak | raw stream-of-consciousness reasoning dumped unedited into the reply |
| Vocabulary drift | human readers absorb the model's phrasing, which degrades shared vocabulary |

## 3. The tool ladder (strictest to softest)

Pick the **softest rung that solves the problem**. Escalate only when drift persists.

### Rung 1: Built-in concise style

Turn on your agent's concise or terse mode if it has one. It skips preamble, leads with the result
and keeps security warnings. It reduces length. It does not restructure vocabulary. This is a cheap
first try.

### Rung 2: Custom output style at the system layer

If your agent supports custom output styles, a Markdown style file can carry YAML frontmatter. In
Claude Code the relevant setting is `keep-coding-instructions: true`, which keeps the engineering
behavior while replacing the communication behavior. Where the harness supports it, test vocabulary
rules here against the current baseline (Section 1).

### Rung 3: ASD-STE100 Simplified Technical English (maximum strictness)

ASD-STE100 is the aerospace controlled-natural-language standard. Treat it as an optional
controlled-language approach. Consider it when zero ambiguity is required: compliance,
safety-adjacent work, or a must-read for a mixed audience.

**Illustrative local vocabulary.** This table proposes house constraints. It is not a certified
statement of ASD-STE100. Use it only where the task calls for controlled language. Keep distinct
technical meanings (for example, verification and validation), exact identifiers and quotations.

| Approved verb | Prohibited synonyms | Rationale |
|---|---|---|
| check | verify, confirm, validate, inspect | one testing action, one word |
| start | initiate, launch, commence | cuts bureaucratic bloat |
| stop | terminate, halt, cease | unambiguous interruption |
| show | display, present, exhibit | consistent UI descriptions |
| find | locate, discover, identify | standardized retrieval |
| use | utilize, leverage, employ | removes the core corporate verb |
| change | modify, alter, adjust | one mutation verb |
| make sure | ensure, guarantee | hedge verbs removed |

**Grammar.** Active voice only, with the actor named ("the test writes a file", never "a file is
written"). Simple tenses only: present, past, future, infinitive, imperative. No auxiliaries such as
"would have been". No "-ing" participles except as adjectives: "before you commit", not "before
committing".

**Structure.** Instruction sentences are at most 20 words and descriptive sentences at most 25.
Paragraphs have at most 6 sentences. Noun clusters have at most 3 words ("the handler that sets
task-queue priority"). **A warning comes before the action** ("Do not run this on main. It rewrites
history."). Articles and pronouns are mandatory ("The files that are not backed up").

**Limits.** Models cannot count words reliably, so the text may come out chopped and staccato. Large
rule sets (about 5 KB and up) compete for attention with the other instructions. Add explicit rules
for tool-use narration, or the model improvises around JSON payloads.

### Rung 4: ISO 24495 outcome-based plain language

ISO 24495 defines plain language by **reader outcome**, not by word lists. The audience can **find**
what they need, **understand** it on first reading, and **use** it to act. It suits general
engineering work where STE feels robotic. Apply it as five context-triggered sub-skills:

| Part | Triggers on | Enforces |
|---|---|---|
| Core principles | default, general output | short sentences, active voice, scannable structure, concrete instructions, no filler preambles |
| Legal writing | contracts, licensing, compliance | plain wording instead of legalese, standard modal verbs, named actors, logical conditionals |
| Science and technical | architecture docs, code reviews | acronyms defined, exact file citations, progressive disclosure |
| Roll-out audit | auditing existing repositories | maturity model with deterministic scoring |
| Document design | complex READMEs | navigation aids, consistent signaling, tables for comparisons |

Exempt from all rewriting: internal reasoning, code blocks, terminal commands, system logs.
Support the rules with **advisory hooks**. A hook is a silent post-write auditor that reports one
line (sentence length, paragraph density, heading depth, jargon count) only when a threshold trips.
It never blocks.

### Rung 5: Persona styles

A persona gives the agent a communicator identity. **Ousterhout** (from *A Philosophy of Software
Design*) is one possible model. It structures a reply as a **deep module**: a tiny plain-English
summary on top, and the detailed implementation below. This reduces apparent complexity and surfaces
unknown-unknowns without dumbing the content down. Avoid extreme stripping personas (article-less
"caveman" styles mangle technical intent). Choose the persona by task: direct-technical for senior
review, structured-triage for incident response, articulate-theoretical for brainstorming.

### Rung 6: Pipeline last resorts

- **Doc-standards stack** for enterprise docs, each layer machine-checked:
  (1) type the document in the Diataxis way (tutorial, how-to guide, reference, explanation) and
  name the audience; (2) run a controlled-language pass in the STE style; (3) scrub against a
  developer-documentation house style (Google or Microsoft), which removes transitional filler and
  positional references such as "as shown above"; (4) run an AI-readability pass so each section is
  self-contained; (5) run a programmatic lint gate before commit, for example a Vale configuration.
- **Orchestrator-translator.** A stable model talks to the user and the heavy model works headless.
  The orchestrator compresses the heavy model's jargon dump into a summary of about 100 words. This
  works, but it costs latency and double token spend. Reserve it for stubborn cases.
- **Temperature.** Lower it through the API to suppress "creative" metaphor tokens. It may dry the
  text out.

## 4. Binding per harness

| Harness | Where register control lives |
|---|---|
| Claude Code | `~/.claude/output-styles/<style>.md` (frontmatter with `keep-coding-instructions: true`); select it with `/config` or in `.claude/settings.local.json`. Agents built with the SDK set `systemPrompt` / `system_prompt` directly and can append to the `claude_code` preset |
| Other coding agents | The agent's own instruction files and output-style or system-prompt settings; use the model-specific settings where the agent offers them |
| Any | Layer the rules: architecture and format go in the project instruction file; register and tone go in the supported style or system-prompt setting. Verify the effective precedence in the actual client |

Tool-description hygiene (all harnesses): vague tool schemas make the model narrate exploratory
reasoning. Write exact descriptions (what the tool does, when to use it, what each parameter
means), merge sibling operations, and use clear namespaces. Fewer, sharper tools mean less verbal
wandering.

## 5. Evaluating a calibration

Define multi-dimensional success criteria, not just "plain English": task fidelity (did the code
still compile, did the answer stay correct), consistency, tone, and latency. Then grade:

- **Code-based grading** uses exact strings or structure. It verifies that the style did not break
  the payload. It is poor for tone.
- **LLM-based rubric grading** scales to hundreds of prompts. Require the grader to write its
  reasoning before the verdict, and define every scale point (a bare 1 to 5 "approachability" score
  cannot be measured).
- **Human grading** is the only true test of approachability. Sample; do not scale it.

Run the new style through many prompts before you trust it. Watch for hallucination or capability
loss under the constraint.

## 6. Optional controlled-language style-file skeleton

Use this only when the reader and task call for these constraints, and check that the target
harness supports it. General author editing follows Section 7, not these caps.

```markdown
---
name: plain-technical
keep-coding-instructions: true
---
# Communication rules (system layer)
- Lead with the result. One short sentence that answers, then detail.
- Active voice. Name the actor. Simple tenses only.
- One word, one meaning: check (not verify/validate/confirm), use (not utilize/leverage),
  change (not modify/alter), start, stop, show, find, make sure.
- No metaphors, no "unlock/load-bearing/constellation/oracle". No hedging preamble.
  State limits in one clause, not one paragraph.
- Warning before action for anything destructive or irreversible.
- Sentences <= 20 words (instructions) / 25 (descriptive). Paragraphs <= 6 sentences.
- Exempt from all rules: code, commands, logs, identifiers. Accuracy first.
```

## 7. Voice and register

Register and voice are separate controls, and they compose.

- **Register** is how plain the text is. This skill sets it for agent operational prose: replies,
  handoffs, logs, briefs.
- **Voice** is whose prose it is. When a person writes or edits their own chapters, papers, letters
  or drafts, their current instructions and style guide decide. Their paragraph lengths, point of
  view and literary devices are choices, not defects. Keep intentional short paragraphs and first
  person where they help the reader hear the author's thinking.
- **Editing practice.** The author writes the piece. Read supplied prose front to back and follow
  what the reader knows sentence by sentence. Find the clause where the thread breaks. Offer a
  clause move or one to three local alternatives. Edit a whole chapter only on explicit request.
  Keep precise, accessible technical vocabulary, source wording and attribution.

| Surface | Control |
|---|---|
| Ordinary agent replies, handoffs, technical briefs | this skill (register) |
| Ghostwriting or editing for a named author | that author's style guide and instructions (voice) |
| Code comments and repository prose | the project's own documentation style |
| Public site copy | a dedicated copy review, if you have one |

## 8. Pitfalls

- **Prescribing STE everywhere.** It is the strictest rung, and general flow reads robotic.
  Escalate only on evidence of drift.
- **Assuming one instruction layer always holds tone.** Test the actual client and configuration
  (Sections 1 and 4).
- **Blocking hooks on prose.** An advisory, silent audit is the pattern for language. Hard gates are
  for architecture and safety.
- **Grading with the same model that wrote the text.** Use an independent grader that writes its
  reasoning before the verdict.
- **Mangling technical intent.** Always exempt code, commands and logs. A "plain" rewording that
  changes a technical claim is a defect, not a style win.
- **Flattening an author's voice.** Applying STE or ISO caps or "concise" rewrites to an author's
  own prose violates Section 7. Hunt the stock phrasing and keep the rhythm.

## References

- `references/SOURCE_RESEARCH.md`: the source research report, with a note on the model-version
  claims it contains.
- **v1.1**: voice and register composition, precedence rules, surface table.
- **v1.0**: initial release.
