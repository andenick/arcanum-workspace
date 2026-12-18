#!/usr/bin/env python3
"""anu-publish audit — Pre-publication scrub auditor.

Walks the project tree, applies any `.publish_ignore` exclusion rules, then
greps every remaining text file for internal references that must NOT leak into
the public release. Reports findings per-file with line numbers; exit non-zero
on findings (zero on clean).

This is the canonical implementation of `/anu-publish audit`. It runs BEFORE
`anu-publish package` so agents can identify and remediate leaks early
(catching them during package would require a re-run after fixes).

Where the deny-list comes from
------------------------------
Two halves, deliberately:

1. **Data patterns** — `scrub_patterns.json` next to this script, in the shape
   `{"fail": [{"pattern", "label"}, ...], "warn": [...]}`. These match the
   *classes* of reference that leak by their shape alone — absolute drive
   paths, POSIX home directories, UNC shares, email addresses, decision-log
   codes.
2. **Built-in detector groups** (below) — three classes that need more than a
   line-shaped regex: relative workspace paths, internal process jargon, and
   HTML comments in shipped markdown. Each has a tunable severity and a
   configurable token list, because which directory names and which jargon
   count as internal differs per installation.

Neither half enumerates any organization's private tool names, project
codenames or usernames: a published deny-list of private names is itself a
disclosure of those names. Add your own in a private overlay you do not commit.
Resolution order (each step wins over the next):

  1. --patterns <file>
  2. $ANU_SCRUB_PATTERNS
  3. <project>/.anu_scrub_patterns.json
  4. scrub_patterns.json shipped beside this script

Steps 1-3 are ADDITIVE overlays: they extend the neutral defaults rather than
replacing them, so a malformed overlay can never silently disarm the gate.

Because a scrubber that matches nothing reports CLEAN, the empty deny-list is
treated as a hard error, and `--self-test` runs the effective patterns against
built-in positive and negative fixtures. Run it in CI alongside the audit —
per docs/GATE_DESIGN.md §6(c), a gate that cannot fail is not a gate.

An optional `.publish_ignore` at the project root uses fnmatch glob syntax, one
pattern per line; a trailing '/' marks a directory subtree. THIS REPOSITORY
SHIPS NONE, deliberately — exempting the files that actually carry leaks turns
the gate into decoration. Per docs/GATE_DESIGN.md §6(a), any exemption you do add should
record a reason, an owner and a review-by date.

Self-exemptions (hard-coded, narrow — docs/GATE_DESIGN.md §6(b)):
  - this audit script, which carries the detector definitions and fixtures;
  - the deny-list files, which carry the patterns.

Usage:
  python audit.py                       # report findings (exit non-zero if any)
  python audit.py --strict              # additionally fail on WARN-severity hits
  python audit.py --report json         # machine-readable JSON output
  python audit.py --project <path>      # audit a different project root
  python audit.py --patterns <file>     # additional deny-list overlay
  python audit.py --detector-config <f> # retune the built-in detector groups
  python audit.py --path-severity fail  # relative-workspace-path severity
  python audit.py --jargon-severity warn
  python audit.py --comment-severity warn
  python audit.py --self-test           # prove the deny-list is armed

Part of the Anu Framework — see anu-publish/SKILL.md.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import re
import sys
from datetime import date
from pathlib import Path


DEFAULT_PATTERN_FILE = Path(__file__).resolve().parent / "scrub_patterns.json"
OVERLAY_FILENAME = ".anu_scrub_patterns.json"
OVERLAY_ENV_VAR = "ANU_SCRUB_PATTERNS"
DETECTOR_CONFIG_FILENAME = ".anu_detector_config.json"
LAYOUT_EXEMPTIONS_FILE = Path(__file__).resolve().parent / "layout_exemptions.json"

# ---------------------------------------------------------------------------
# Built-in detector group 1 — relative workspace paths.
#
# A drive-letter regex only catches absolute paths. Real exports leak RELATIVE
# ones too: a shipped document that points at a path under an internal directory names a
# tree the reader does not have and cannot get.
#
# WorkspacePaths checks both separator styles and arbitrary descendants.
# Bare root names in prose are not paths to artifacts. Only documented,
# complete tokens in this framework's own source can be public schema.
# All project exports, other files and explicit severity overrides retain
# the general path check. JSON preserves recognized tokens for review.
#
# Two default tiers, because the roots are not equally private:
#   * PATH_ROOTS_FAIL  — trees that exist only inside an authoring workspace.
#   * PATH_ROOTS_WARN  — the framework's OWN documented project-layout names.
#     The framework's docs legitimately spell these, so they are surfaced for
#     review rather than failed outright. Promote them with --path-severity or
#     move them between tiers in a detector config.
# ---------------------------------------------------------------------------
PATH_ROOTS_FAIL = ("Council", "Projects", "SalvagedInputs")
PATH_ROOTS_WARN = ("Technical", "Inputs", "Outputs")


def path_leak_regex(roots: tuple[str, ...] | list[str]) -> re.Pattern:
    """Legacy pattern retained for compatibility. Unsuitable for replacement."""
    alts = "|".join(re.escape(r) for r in roots if r)
    return re.compile(
        r"(?<![\w./\\-])(?:" + alts + r")/"
        r"(?:[\w.\-]+/[\w.\-/]*|[\w\-]+\.[A-Za-z0-9]+)")


# ---------------------------------------------------------------------------

# The framework's public path language. Match complete tokens, with closed
# segments for each kind of artifact. An actual project name, an extra segment,
# a different extension or a private file under a public directory must fail.
# Never infer this language from the tree or a list of audit findings.
_SERIES = r"(?:S(?:[0-9]{3}|\#{3}|\{NNN\})|\{sid\}|\*)"
_FIGURE = r"(?:Fig(?:[0-9]+\.[0-9]+|\#\.\#|N\.M|\{N\.M\})|\*)"
_PREDECESSOR = r"<(?:pred|predecessor(?:-name)?)>"
_REPLICATOR = rf"""
    ANU_REPLICATOR(?:/(?:
        config/(?:api_keys\.env|series_registry\.json)
        |docs/DECISION_LOG\.md
        |scripts/(?:loading/|processing/P\#\#_\*\.py|utils/(?:ledger_generator\.py)?)
        |data/(?:raw-data/api/|final-data/(?:
            chopped/|extenbooks/(?:{_SERIES}_extenbook\.xlsx)?
            |series/(?:{_SERIES}_final\.csv)?|figures/{_FIGURE}\.csv
            |logs/(?:VALIDATION|EXTENSION)_LOG\.json|reports/ANU_LEDGER\.json
            |shiny/chapter_NN\.csv|[A-Z]{{2}}[0-9]{{2}}_variant_comparison\.csv
        )?)
    )?)?
"""
_PROJECT_LAYOUT = re.compile(rf"""
    Technical/(?:
        (?:series_registry|ANU_LEDGER|PIPELINE_STATE|VARIANT_REGISTRY)\.json
        |PROJECT_INDEX\.md|(?:AnuArchitecture|AnuData)(?:/(?:series_registry\.json)?)?
        |(?:ShinyApp|AnuShinyApp)/?|ANU_VIZ/|reference-replicator/
        |Build/(?:(?:ANU_BUILD_MANIFEST|SUBSERIES_PLAN)\.json|BUILD_NARRATIVE\.md|STEP_LOG\.jsonl)?
        |Handoffs/(?:CURRENT_STATUS|HANDOFF_(?:YYYYMMDD_HHMMSS|\*))\.md
        |Reviews/(?:\*\*)?|Knowledge_Base/(?:tables/|equations/|text/(?:page_NNN_\*\.md)?)
        |docs/(?:
            DIVERGENCE_REGISTER\.json
            |series/(?:{_SERIES}_(?:DPR|EPR|DECOMPOSITION)\.md)?
            |figures/(?:{_FIGURE}_FPR\.md)?
            |chapters/(?:CH(?:[0-9]+|\{{N\}})_ADEQUACY_REPORT\.json)?
            |variants/(?:V(?:\#{{3}}|-[A-Z]{{2}}[0-9]{{2}}-[A-Z]{{3}})_VPR\.md)?
        )
        |research/(?:(?:{_SERIES}|<new_id>)_research\.json)?
        |absorbed/(?:ABSORPTION_REPORT\.md|chapter_\#\#_absorbed(?:\.csv|_REPORT\.md))
        |chopped/(?:<old_id>\.csv)?|extenbooks/(?:<old_id>\.xlsx)?
        |code/L[0-9]{{2}}_<old_id>\.py|data/vintages/
        |<module>|studies/<study>
        |{_REPLICATOR}
    )
    |Inputs/(?:
        <chopped-tables-dir>/\$\{{CHOPPED_FILE\}}
        |ExternalSources/|API/(?:(?:FRED|BEA)/|\[SOURCE\]/(?:\[file\]\.csv)?)?
        |Salvaged(?:/(?:\.read_only|{_PREDECESSOR}/(?:
            series_registry\.json|research/(?:(?:\*|<old_id>_research)\.json)?
            |docs/series/|data/final/|MIGRATION/
        )?)?)?
        |{_PREDECESSOR}/|(?:<Repository>|<data-repository>|data-repository)/(?:\[SOURCE\]/(?:PROVENANCE\.md)?)?
        |data-repository/PACKAGES/python/loader\.py|\{{DATA_REPOSITORY_DIRNAME\}}/
        |\[ChoppedSource\]/ch\#\#/(?:\*\.csv)?
    )
    |outputs/(?:analysis/|deliverables/|validation/(?:(?:V[0-9]{{2}}_S[0-9]{{3}}|\*)\.json)?)
    |code/outputs/O[0-9]{{2}}_chopped_csv\.py
    |Outputs/(?:
        (?:Publish|Drive|Archive|\{{channel\}}|<bundle>)/
        |<viz-app>/data/<absorbed-source>/(?:chapter_\$\{{CHAPTER\}}_data|extended/\$\{{SERIES_ID\}}_extended)\.csv
        |YYYY\.MM\.DD[ ]Description/
        |\*_Web_v\*
        |(?:<project>|\{{(?:Project|PROJECT|project_name|ProjectName)\}})
         _(?:Web|Archive|Drive|Publish)_v(?:X\.Y\.Z|\{{VERSION\}}|\{{version\}}|1\.0|\*)(?:/|\.zip)?
    )
""", re.VERBOSE)

# Bash brace lists are checked one leaf at a time. No arbitrary command
# expansion, variable substitution or traversal is permitted.
_BRACE_DIRS = {
    "Technical/": {"code", "data", "docs", "schemas"},
    "Technical/code/": {"S00_setup", "L01_loaders", "P02_processors", "V03_validators",
                        "M04_manual", "O06_output", "E_exploration"},
    "Technical/code/lib/": {"data", "transforms", "validation", "io"},
    "Technical/data/": {"raw", "intermediate", "final", "user-inputs", "source"},
}


def is_layout_token(token: str) -> bool:
    """Recognize a complete project-relative reference in framework source."""
    if _PROJECT_LAYOUT.fullmatch(token):
        return True
    brace = re.fullmatch(r"(Technical/(?:[a-z]+/)*)\{([A-Za-z0-9_,-]+)\}/?", token)
    return bool(brace and set(brace[2].split(",")) <= _BRACE_DIRS.get(brace[1], set()))


# Start at the detected root. An optional placeholder must itself begin at
# a boundary. Never shorten a token at a punctuation mark inside a filename.
_PREFIX = re.compile(r"(?:<project>|<P>|\{(?:project|Project|name)\}|code)/$")
_QUOTE = {"`": "`", '"': '"', "'": "'", "(": ")"}
_END = re.compile(r"""(?:[)\]}]*[.,;:]?|\*\*|\.\\n",)(?=\s|$)""")


def exempt_token(line: str, start: int, exempt: frozenset) -> str | None:
    """The reviewed exemption (layout_exemptions.json) spelled at `start`, if any.

    A token matches only as a whole path: the next character must not continue it.
    """
    for tok in exempt:
        end = start + len(tok)
        if line.startswith(tok, start) and not re.match(r"[\w/\\]", line[end:end + 1] or " "):
            return tok
    return None


def raw_token(line: str, start: int) -> str:
    """Whitespace/quote-delimited text from `start`: how an exemption is spelled."""
    m = re.compile(r"(?:\{[^}]*\}|[^\s\"'`);\]}])+").match(line, start)
    return m.group(0).rstrip(".,:") if m else ""


def _layout_reference(line: str, start: int, exempt: frozenset = frozenset()) -> str | None:
    """Return a complete, delimited schema reference or reject it."""
    before = line[:start]
    prefix = _PREFIX.search(before)
    token_start = prefix.start() if prefix else start
    left = line[:token_start]
    opening = left[-1:]
    if opening in _QUOTE:
        outer = left[:-1]
        # A quote can open an argument, list item or Markdown code span.
        # A name abutting the opener or placeholder is a private prefix.
        if outer.endswith('f') and opening == '"':
            outer = outer[:-1]
        if outer and not outer[-1].isspace() and outer[-1] not in "([":
            return None
        end = line.find(_QUOTE[opening], start)
        if end < 0 or not _END.match(line, end + 1):
            return None
    else:
        if left and not left[-1].isspace():
            return None
        # For unquoted shell arguments and prose, whitespace separates
        # tokens. The date template is the single layout with a space.
        tail = start + len("Outputs/YYYY.MM.DD Description/") if line.startswith(
            "Outputs/YYYY.MM.DD Description/", start) else start
        sep = re.search(r"\s", line[tail:])
        end = tail + sep.start() if sep else len(line)
        if line[end - 1] in ".,;":
            end -= 1
    token = line[token_start if prefix and prefix[0] == "code/" else start:end]
    return token if is_layout_token(token) or token in exempt else None


class WorkspacePaths:
    """Scan each occurrence. Unknown paths are findings in every context."""

    def __init__(self, roots: list[str], framework: bool) -> None:
        self.allow_layout = framework
        self.root = re.compile(
            r"(?<![\w-])(?:" + "|".join(map(re.escape, roots)) +
            r""")[/\\](?!$|\s|[`"'(),;](?:[\])},.;:]*)(?:\s|$))""",
            re.IGNORECASE,
        )

    def search(self, line: str, recognized: list[str] | None = None,
               fixture: bool = False, exempt: frozenset = frozenset()) -> re.Match | None:
        """Return the first private occurrence, recording public tokens separately.

        `fixture` marks a framework test file: it builds synthetic project trees, so
        every layout-root path in it is recorded as fixture layout instead of being
        checked against the closed grammar (roots that exist only in an authoring
        workspace are never layout, so they are not WARN-tier and stay findings).
        """
        for hit in self.root.finditer(line):
            if recognized is None or not self.allow_layout:
                return hit
            if fixture:
                recognized.append(line[hit.start():].split()[0])
                continue
            if exempt:
                tok = exempt_token(line, hit.start(), exempt)
                if tok:
                    recognized.append(tok)
                    continue
            token = _layout_reference(line, hit.start(), exempt)
            if token is None:
                return hit
            recognized.append(token)
        return None




def framework_source(root: Path, rel: str) -> bool:
    """Restrict public schema semantics to this checkout's own source roles."""
    if root != Path(__file__).resolve().parents[2] or not (root / "tools/audit_publish.py").is_file():
        return False
    return bool(re.fullmatch(
        r"docs/(?:[^/]+/)*[^/]+\.(?:md|json)"
        r"|examples/[^/]+/(?:README\.md|code/[^/]+/[^/]+\.py)"
        r"|skills/anu-[a-z-]+/(?:[^/]+/)*[^/]+\.(?:md|py|json|csv|tmpl|txt|tex|R|j2)"
        r"|(?:tests|tools|schemas)/(?:[^/]+/)*[^/]+\.(?:py|json|md|csv|txt)",
        rel,
    ))


# The framework's own vocabulary. In files that framework_source() recognises these
# describe the framework itself (its stage names, the reading protocol its research
# stage consumes) and are reported separately, like public project-layout tokens.
# In every other file, including project exports, they stay findings.
FRAMEWORK_VOCABULARY = ("internal process jargon (", "pipeline-stage jargon",
                        "pipeline phase marker", "phase/adequacy jargon",
                        "stage-name jargon", "HTML comment in shipped markdown")


# Built-in detector group 2 — internal process jargon.
#
# Process names and authoring-agent identifiers are meaningless outside the
# organization that coined them and identify internal tooling. The literal
# tokens below are DETECTION PATTERNS, not references: this file is the one
# place a scrub gate is allowed to name what it looks for.
#
# JARGON_TOKENS is a plain token list so an installation can retune it without
# editing code (see --detector-config). AGENT_ID_RE catches the shapes that
# authoring-agent identifiers take rather than any specific agent's name.
# ---------------------------------------------------------------------------
DEFAULT_JARGON_TOKENS = ["HDARP", "SPHDARP"]
AGENT_ID_RE = re.compile(r"\b(?:opus|sonnet|haiku)-subagent[\w\-]*"
                         r"|\b[\w\-]*-?fanout\b"
                         r"|\bsubagent[_\-]?id\b")
PIPELINE_STAGE = r"Pipeline[ \t]+stage"
PIPELINE_JARGON_RES = [
    (re.compile(r"\*\*Phase\*\*:\s*\d"), "pipeline phase marker"),
    (re.compile(rf"\b{PIPELINE_STAGE}\b"), "pipeline-stage jargon"),
    (re.compile(r"\bPhase \d+\s+adequacy\b"), "phase/adequacy jargon"),
    (re.compile(r"\((?:Ingestion|Research|Adequacy|Extension|Replication)\)"), "stage-name jargon"),
]

# ---------------------------------------------------------------------------
# Built-in detector group 3 — HTML comments in shipped markdown. Authoring
# markers (`<!-- kb:… -->`) survive rendering invisibly and routinely carry
# internal notes.
# ---------------------------------------------------------------------------
HTML_COMMENT_RE = re.compile(r"<!--")

DEFAULT_CFG = {
    "path_sev": "auto",     # 'auto' = FAIL for PATH_ROOTS_FAIL, WARN for the rest
    "jargon_sev": "warn",
    "comment_sev": "warn",
    "path_roots_fail": list(PATH_ROOTS_FAIL),
    "path_roots_warn": list(PATH_ROOTS_WARN),
    "jargon_tokens": list(DEFAULT_JARGON_TOKENS),
}

# Fixtures for --self-test. They live here, in the one file the audit exempts
# from itself, so that no fixture line can be mistaken for a real finding.
SELF_TEST_MUST_FLAG = [
    'OUTPUT = "D' ':/Workspace/Project/Outputs"',
    r'path = "C' r':\Us' r'ers\someone\Documents"',
    "cache = /home/someone/.cache/anu",
    r"share = \\fileserver\team\data",
    "maintainer: someone@example.org",
    "see Coun" "cil/shared/handover.md for the rest",
    "Technical/series_registry.json",
    "Technical/series_registry.json and Proj" "ects/hidden/file.txt",
    "Technical/example.json",
    "coUN" "Cil/hidden/notes.txt",
    "PROj" "ects/private/data.csv",
    "Inputs/private/readme.txt",
    "Outputs/personal/report.csv",
    "extracted with the HDARP reading protocol",
    "authored by opus-subagent-07",
    "<!-- kb: internal note -->",
]
SELF_TEST_MUST_NOT_FLAG = [
    "See https://fred.stlouisfed.org/docs/api/api_key.html",
    "from pathlib import Path",
    'registry = json.load(open("series_registry.json"))',
    "| S001 | Industrial production | index_2017=100 |",
    "    except Exception as e:",
    "the Inputs/ folder is read-only",
]


# Adversarial paths for the scrubber tests, kept with the other detector fixtures.
SCRUB_REGISTRY = "Technical/series_registry.json"
SCRUB_MUST_REFUSE = (
    'Technical/Build/(private).json',
    'Technical/series_registry.json(secret).bak',
    'Inputs/API/FRED/(new).csv',
    "Outputs/Drive/'private'.csv",
    'Secret{project}/Technical/series_registry.json',
    '`Technical/docs/series/S001_DPR.md (copy).txt`',
    '"Technical/Build/ hidden.txt"',
    'Technical/Build/`private`.csv',
    '(Technical/Build/ hidden.txt)',
    'teCHnical/series_registry.json',
    'INpUtS\\API\\private.csv',
    'Outputs/Drive/secret.json',
    'cOun' 'Cil/private/draft.md',
    'sALvagedinputs/private.txt',
    'proj' 'ects/private/draft.md',
    'Technical/(private).json',
    'Inputs/`private`.json',
    'Technical/"private".json',
    '`Technical/series_registry.json`(secret).bak',
    'Technical/series_registry.json`',
    '`Technical/series_registry.json',
    '"Technical/series_registry.json`',
    'secret`Technical/series_registry.json`',
    'Secret<project>/Technical/series_registry.json',
    'secret/{project}/Technical/series_registry.json',
    '{project}/Technical/docs/series/../private.md',
    'Technical/Build/!hidden',
    'Technical/Build/?v=private',
    'Technical/Build/;private',
    'Outputs/Drive/`private`.csv',
    'Technical/docs/series/S001_DPR.md/temp.dat',
)


class PatternConfigError(RuntimeError):
    """The effective deny-list is missing, malformed, or empty."""


def _compile_entries(entries: object, source: Path, key: str
                     ) -> list[tuple[re.Pattern, str]]:
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise PatternConfigError(f"{source}: '{key}' must be a list")
    out = []
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or "pattern" not in entry:
            raise PatternConfigError(
                f"{source}: {key}[{i}] must be an object with a 'pattern' key")
        if not isinstance(entry["pattern"], str) or not isinstance(entry.get("label", ""), str):
            raise PatternConfigError(f"{source}: {key}[{i}] needs a string regex and label")
        label = entry.get("label") or entry["pattern"]
        try:
            out.append((re.compile(entry["pattern"]), label))
        except re.error as exc:
            raise PatternConfigError(
                f"{source}: {key}[{i}] is not a valid regex — {exc}") from exc
    return out


def _read_pattern_file(path: Path) -> tuple[list, list]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise PatternConfigError(f"{path}: not valid JSON — {exc}") from exc
    if not isinstance(data, dict):
        raise PatternConfigError(f"{path}: top level must be an object")
    return (_compile_entries(data.get("fail"), path, "fail"),
            _compile_entries(data.get("warn"), path, "warn"))


def load_scrub_patterns(project_root: Path, overlay: Path | None = None
                        ) -> tuple[list, list, list[str]]:
    """Return (fail_patterns, warn_patterns, sources).

    Shipped defaults always apply. Overlays are additive. An explicitly
    configured file must exist, including an environment override.
    A missing implicit project overlay is normal. An empty effective
    deny-list is an error.
    """
    if not DEFAULT_PATTERN_FILE.exists():
        raise PatternConfigError(
            f"deny-list not found at {DEFAULT_PATTERN_FILE} — refusing to run "
            "an unarmed scrub audit")
    fail, warn = _read_pattern_file(DEFAULT_PATTERN_FILE)
    sources = [str(DEFAULT_PATTERN_FILE)]

    candidates: list[Path] = []
    if overlay is not None:
        candidates.append(overlay)
    env_overlay = os.environ.get(OVERLAY_ENV_VAR)
    if env_overlay:
        if not Path(env_overlay).is_file():
            raise PatternConfigError("configured scrub overlay unavailable")
        candidates.append(Path(env_overlay))
    candidates.append(project_root / OVERLAY_FILENAME)

    for cand in candidates:
        if not cand.exists():
            if overlay is not None and cand == overlay:
                raise PatternConfigError(f"--patterns file not found: {cand}")
            continue
        extra_fail, extra_warn = _read_pattern_file(cand)
        fail.extend(extra_fail)
        warn.extend(extra_warn)
        sources.append(str(cand))

    if not fail and not warn:
        raise PatternConfigError(
            "effective deny-list is empty — a scrub audit that matches nothing "
            "would report CLEAN for every project. Fix the pattern file(s): "
            + ", ".join(sources))
    return fail, warn, sources


def load_detector_config(project_root: Path, path: str | None) -> dict:
    """Merge a detector-config JSON over the shipped detector defaults."""
    cfg = dict(DEFAULT_CFG)
    candidates: list[Path] = []
    if path:
        cand = Path(path)
        if not cand.exists():
            raise PatternConfigError(f"--detector-config file not found: {cand}")
        candidates.append(cand)
    candidates.append(project_root / DETECTOR_CONFIG_FILENAME)
    for cand in candidates:
        if not cand.exists():
            continue
        try:
            data = json.loads(cand.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise PatternConfigError(f"{cand}: not valid JSON — {exc}") from exc
        if not isinstance(data, dict):
            raise PatternConfigError(f"{cand}: top level must be an object")
        for key in ("path_roots_fail", "path_roots_warn", "jargon_tokens"):
            if isinstance(data.get(key), list):
                cfg[key] = [str(x) for x in data[key]]
        break
    return cfg


def build_active_groups(fail_patterns: list, warn_patterns: list,
                        cfg: dict) -> list[tuple]:
    """Return an ordered [(matcher, name, severity, md_only), ...] scan list.

    FAIL groups are ordered before WARN so the higher severity is reported
    first for a line matched by both. `md_only` restricts a detector to .md
    files.
    """
    sev_map = {"fail": "FAIL", "warn": "WARN"}
    groups: list[tuple] = []
    for pat, name in fail_patterns:
        groups.append((pat, name, "FAIL", False))

    # --- relative workspace paths -------------------------------------------
    if cfg["path_sev"] != "off":
        if cfg["path_sev"] == "auto":
            tiers = [(cfg["path_roots_fail"], "FAIL"),
                     (cfg["path_roots_warn"], "WARN")]
        else:
            tiers = [(list(cfg["path_roots_fail"]) + list(cfg["path_roots_warn"]),
                      sev_map[cfg["path_sev"]])]
        for roots, sev in tiers:
            roots = [r for r in roots if r]
            if roots:
                groups.append((WorkspacePaths(roots, sev == "WARN" and cfg["path_sev"] == "auto"),
                               "relative workspace path", sev, False))

    # --- internal process jargon --------------------------------------------
    if cfg["jargon_sev"] != "off":
        jsev = sev_map[cfg["jargon_sev"]]
        for tok in cfg["jargon_tokens"]:
            if not tok:
                continue
            groups.append((re.compile(r"\b" + re.escape(tok) + r"\b"),
                           f"internal process jargon ({tok})", jsev, False))
        groups.append((AGENT_ID_RE, "authoring agent id", jsev, False))
        for pat, name in PIPELINE_JARGON_RES:
            groups.append((pat, name, jsev, False))

    for pat, name in warn_patterns:
        groups.append((pat, name, "WARN", False))

    # --- HTML comments in shipped markdown ----------------------------------
    if cfg["comment_sev"] != "off":
        groups.append((HTML_COMMENT_RE, "HTML comment in shipped markdown",
                       sev_map[cfg["comment_sev"]], True))

    order = {"FAIL": 0, "WARN": 1}
    groups.sort(key=lambda g: order.get(g[2], 2))
    return groups


def self_test(groups: list[tuple]) -> int:
    """Prove the deny-list can actually fail. Returns a process exit code."""
    problems: list[str] = []
    for line in SELF_TEST_MUST_FLAG:
        if not any(pat.search(line) for pat, _n, _s, _m in groups):
            problems.append(f"NOT FLAGGED (should be): {line!r}")
    for line in SELF_TEST_MUST_NOT_FLAG:
        hit = next((name for pat, name, _s, _m in groups if pat.search(line)), None)
        if hit:
            problems.append(f"FALSE POSITIVE [{hit}]: {line!r}")
    # These probes exercise both contexts and the complete-token boundary.
    public = "Technical/docs/series/S982_DPR.md"
    layout = WorkspacePaths(list(PATH_ROOTS_WARN), True)
    if layout.search(public, []) or not layout.search(public):
        problems.append("framework layout and published project must differ")
    private = [
        "Technical/example.json", "Inputs/Salvaged/private/research/x.json",
        "Technical/docs/series/S999_DPR.md.bak", "Technical/docs/series/private.md",
        "Technical/docs/series/../private.csv", "Technical/code/{L01_loaders,secret}",
        r"Technical\local\private.txt", "Outputs/Archive/secret.csv",
        "private/Technical/series_registry.json", "Technical/Build/pending/",
        "Technical/docs/series/S900_DPR.md#secret",
        "Technical/Build/(private).json", "Technical/series_registry.json(secret).bak",
        "Inputs/API/FRED/(new).csv", "Outputs/Drive/'private'.csv",
        "Technical/Build/`private`.csv", "Secret{project}/Technical/series_registry.json",
        "`Technical/docs/series/S001_DPR.md (copy).txt`", '"Technical/Build/ hidden.txt"',
        "`Technical/Build/`.bak", "`Technical/Build/", "Technical/Build/`",
        "technical/private/notes.md", "InPUTs/API/secret.csv", r"oUtPuTs\Drive\notes.txt",
    ]
    for bad in private:
        for line in (bad, f"{public} {bad}", f"{bad} {public}"):
            if not layout.search(line, []):
                problems.append(f"Unrecognized path accepted: {line!r}")
    if problems:
        print("    [anu-publish audit] SELF-TEST FAILED — the deny-list is not "
              "behaving as specified:")
        for p in problems:
            print(f"      {p}")
        return 1
    print(f"    [anu-publish audit] SELF-TEST PASSED — {len(groups)} "
          f"detector(s) armed; {len(SELF_TEST_MUST_FLAG)} positive and "
          f"{len(SELF_TEST_MUST_NOT_FLAG)} negative fixtures plus layout checks behave correctly.")
    return 0


def load_layout_exemptions(project_root: Path) -> dict[str, frozenset]:
    """Reviewed exemptions for framework-source files (docs/GATE_DESIGN.md 6(a)).

    `layout_exemptions.json` beside this script: a list of
    {path, tokens, reason, owner, review_by}. An entry names ONE file and the exact
    project-relative tokens that file may spell beyond the closed layout grammar.
    It applies only to files framework_source() recognises, and lapses the day after
    `review_by`: an expired entry is ignored, so its findings return. A malformed
    register is an error, never a silent skip.
    """
    if project_root != Path(__file__).resolve().parents[2] or not LAYOUT_EXEMPTIONS_FILE.is_file():
        return {}
    try:
        data = json.loads(LAYOUT_EXEMPTIONS_FILE.read_text(encoding="utf-8"))
        entries = data["exemptions"]
        today = date.today().isoformat()
        out: dict[str, frozenset] = {}
        for e in entries:
            for key in ("path", "tokens", "reason", "owner", "review_by"):
                if not e.get(key):
                    raise PatternConfigError(f"{LAYOUT_EXEMPTIONS_FILE}: entry for {e.get('path')!r} lacks '{key}'")
            if str(e["review_by"]) < today:
                continue
            out[e["path"]] = out.get(e["path"], frozenset()) | frozenset(e["tokens"])
        return out
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise PatternConfigError(f"{LAYOUT_EXEMPTIONS_FILE}: unreadable exemption register - {exc}") from exc


def load_ignore_patterns(project_root: Path) -> list[str]:
    path = project_root / ".publish_ignore"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


ALWAYS_SKIP = (
    ".git/", "__pycache__/", ".venv/", "venv/", "data/raw/",
)


def is_ignored(rel_path: str, patterns: list[str]) -> bool:
    if any(rel_path.startswith(s) for s in ALWAYS_SKIP):
        return True
    # The ONE narrow self-exemption (docs/GATE_DESIGN.md §6(b)): the gate itself and the
    # deny-list it is defined by necessarily contain matching lines (this script
    # carries the detector definitions and self-test fixtures; the pattern files
    # carry the patterns).
    # Nothing else is exempt — a file that carries a real leak must fail.
    if (rel_path.endswith("anu-publish/audit.py")
            or rel_path.endswith("anu-publish/scrub_patterns.json")
            or rel_path.endswith("anu-publish/layout_exemptions.json")
            or rel_path == "PROVENANCE.json"
            or rel_path.endswith(OVERLAY_FILENAME)
            or rel_path.endswith(DETECTOR_CONFIG_FILENAME)):
        return True
    # Apply .publish_ignore patterns
    for pat in patterns:
        if pat.endswith("/"):
            if rel_path.startswith(pat) or f"/{pat}" in rel_path:
                return True
        else:
            if fnmatch.fnmatch(rel_path, pat) or rel_path == pat:
                return True
    return False


def scan_file(path: Path, groups: list[tuple], layout: list | None = None,
              fixture: bool = False, exempt: frozenset = frozenset()) -> list[tuple[int, str, str, str]]:
    """Return [(line_no, severity, pattern_name, line_content_trimmed), ...].

    Every DISTINCT detector that matches a line is reported, not just the
    first: one line can carry two different leak classes, and reporting only
    the first hides the second from whoever has to remediate it. Detectors are
    ordered FAIL-first, so the higher severity leads.
    """
    findings = []
    is_md = path.suffix.lower() == ".md"
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return findings
    for lineno, line in enumerate(text.splitlines(), 1):
        seen_names: set[str] = set()
        for pat, name, sev, md_only in groups:
            if md_only and not is_md:
                continue
            if name in seen_names:
                continue
            if layout is not None and name.startswith(FRAMEWORK_VOCABULARY):
                continue
            if isinstance(pat, WorkspacePaths):
                tokens: list[str] = []
                match = pat.search(line, tokens if layout is not None else None, fixture, exempt)
                if layout is not None:
                    layout.extend({"line": lineno, "token": t} for t in tokens)
            else:
                match = pat.search(line)
            if match:
                findings.append((lineno, sev, name, line.strip()[:120]))
                seen_names.add(name)
    return findings


TEXT_EXTENSIONS = {
    ".md", ".py", ".json", ".csv", ".tex", ".yaml", ".yml", ".cff",
    ".toml", ".txt", ".cfg", ".ini", ".html", ".rst",
    # v2.2 gate fix: run/build outputs are text and DID carry real leaks
    ".out", ".log", ".tmpl", ".template", ".j2", ".example",
}


# Codename-shaped folder names. Distribution bundles should use descriptive
# slugs (e.g. `measuring-wealth-of-nations-replication_Drive_v1.0`), not opaque
# internal project codenames (e.g. `XY2_Drive_v2.0`).
# WARN-severity — historical bundles get flagged for renaming.
CODENAME_FOLDER_RE = re.compile(r"(?:^|/)[A-Z]{2,4}\d*_(?:Drive|Publish|Archive)_v")


def scan_folder_names(project_root: Path, patterns: list[str]) -> list[tuple[str, str]]:
    """Return [(rel_path, pattern_name), ...] for codename-shaped folder names.

    Walks directories under the project root; flags ones whose path matches
    the codename pattern. Each finding is a WARN.
    """
    findings = []
    for path in project_root.rglob("*"):
        if not path.is_dir():
            continue
        rel = path.relative_to(project_root).as_posix()
        if is_ignored(rel + "/", patterns):
            continue
        if CODENAME_FOLDER_RE.search("/" + rel):
            findings.append((rel, "codename-shaped folder name"))
    return findings


def run(project_root: Path, strict: bool, report_format: str,
        groups: list[tuple], sources: list[str]) -> int:
    patterns = load_ignore_patterns(project_root)
    total_scanned = 0
    layout_by_file = {}
    try:
        exemptions = load_layout_exemptions(project_root)
    except PatternConfigError as exc:
        print(f"    [anu-publish audit] DENY-LIST ERROR: {exc}", file=sys.stderr)
        return 2
    findings_by_file: dict[str, list] = {}

    for path in project_root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(project_root).as_posix()
        if is_ignored(rel, patterns):
            continue
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        total_scanned += 1
        layout = [] if framework_source(project_root, rel) else None
        f = scan_file(path, groups, layout, fixture=rel.startswith("tests/"),
                      exempt=exemptions.get(rel, frozenset()))
        if layout:
            layout_by_file[rel] = layout
        if f:
            findings_by_file[rel] = f

    # Folder-name scan (WARN-severity)
    folder_findings = scan_folder_names(project_root, patterns)

    n_fail = sum(1 for hits in findings_by_file.values() for h in hits if h[1] == "FAIL")
    n_warn = sum(1 for hits in findings_by_file.values() for h in hits if h[1] == "WARN")
    n_warn += len(folder_findings)
    n_fail_detectors = sum(1 for g in groups if g[2] == "FAIL")
    n_warn_detectors = len(groups) - n_fail_detectors

    if report_format == "json":
        out = {
            "pattern_sources": sources,
            "patterns_armed": len(groups),
            "files_scanned": total_scanned,
            "public_layout": layout_by_file,
            "files_with_findings": len(findings_by_file),
            "fail_count": n_fail,
            "warn_count": n_warn,
            "findings": {rel: [
                {"line": ln, "severity": sev, "pattern": pat, "content": c}
                for (ln, sev, pat, c) in hits
            ] for rel, hits in findings_by_file.items()},
            "folder_findings": [
                {"path": rel, "pattern": pat} for rel, pat in folder_findings
            ],
        }
        print(json.dumps(out, indent=2))
    else:
        print(f"    [anu-publish audit] Deny-list: "
              f"{n_fail_detectors} FAIL + {n_warn_detectors} WARN detector(s) "
              f"from {len(sources)} source(s): {', '.join(sources)}")
        print(f"    [anu-publish audit] Scanned {total_scanned} text files (excluding .publish_ignore)")
        if layout_by_file:
            count = sum(map(len, layout_by_file.values()))
            print(f"    [anu-publish audit] {count} public project-layout references "
                  "(see --report json for tokens and line numbers).")
        if not findings_by_file and not folder_findings:
            print(f"    [anu-publish audit] CLEAN — zero internal references in public-eligible files.")
        else:
            total_files = len(findings_by_file) + (1 if folder_findings else 0)
            print(f"    [anu-publish audit] {n_fail} FAIL + {n_warn} WARN findings across "
                  f"{total_files} item(s):")
            for rel, hits in findings_by_file.items():
                fails = [h for h in hits if h[1] == "FAIL"]
                shown = fails[:5] if fails else hits[:5]
                print(f"      {rel}:")
                for lineno, sev, pat, line in shown:
                    print(f"        L{lineno} [{sev}] [{pat}] {line}")
                if len(hits) > len(shown):
                    print(f"        ...({len(hits) - len(shown)} more)")
            if folder_findings:
                print(f"      folder-name findings:")
                for rel, pat in folder_findings[:10]:
                    print(f"        [WARN] [{pat}] {rel}")
                if len(folder_findings) > 10:
                    print(f"        ...({len(folder_findings) - 10} more)")

    if n_fail:
        return 1
    if strict and n_warn:
        return 1
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="anu-publish audit — pre-publication scrub")
    p.add_argument("--project", default=".", help="Project root (default: cwd)")
    p.add_argument("--strict", action="store_true", help="Fail on WARN-severity hits too")
    p.add_argument("--report", default="text", choices=["text", "json"])
    p.add_argument("--patterns", default=None,
                   help="Additional deny-list overlay (JSON); merged ON TOP of "
                        "the shipped neutral defaults")
    p.add_argument("--detector-config", default=None,
                   help="JSON with {path_roots_fail, path_roots_warn, "
                        "jargon_tokens} to retune the built-in detector groups")
    p.add_argument("--jargon-config", default=None,
                   help="Alias kept from anu-publish 2.x: JSON {'phase_tokens': [...]} "
                        "adds jargon tokens (same effect as 'jargon_tokens' in "
                        "--detector-config)")
    p.add_argument("--path-severity", default="auto",
                   choices=["auto", "fail", "warn", "off"],
                   help="Severity for relative workspace-path leaks (default: "
                        "auto — FAIL for workspace-only roots, WARN for the "
                        "framework's own project-layout roots)")
    p.add_argument("--jargon-severity", default="warn",
                   choices=["fail", "warn", "off"],
                   help="Severity for internal process jargon and agent ids "
                        "(default: warn)")
    p.add_argument("--comment-severity", default="warn",
                   choices=["fail", "warn", "off"],
                   help="Severity for HTML comments in shipped .md (default: warn)")
    p.add_argument("--self-test", action="store_true",
                   help="Prove the effective deny-list matches its fixtures, "
                        "then exit (run this in CI beside the audit)")
    args = p.parse_args()

    project_root = Path(args.project).resolve()
    try:
        fail_patterns, warn_patterns, sources = load_scrub_patterns(
            project_root, Path(args.patterns) if args.patterns else None)
        cfg = load_detector_config(project_root, args.detector_config)
    except PatternConfigError as exc:
        print(f"    [anu-publish audit] DENY-LIST ERROR: {exc}", file=sys.stderr)
        return 2

    if args.jargon_config:
        try:
            extra = json.loads(Path(args.jargon_config).read_text(encoding="utf-8"))
            cfg["jargon_tokens"] = list(cfg["jargon_tokens"]) + [
                str(t) for t in extra.get("phase_tokens", [])]
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            print(f"    [anu-publish audit] DENY-LIST ERROR: --jargon-config: {exc}",
                  file=sys.stderr)
            return 2
    cfg["path_sev"] = args.path_severity
    cfg["jargon_sev"] = args.jargon_severity
    cfg["comment_sev"] = args.comment_severity
    groups = build_active_groups(fail_patterns, warn_patterns, cfg)

    if args.self_test:
        return self_test(groups)

    return run(project_root, args.strict, args.report, groups, sources)


if __name__ == "__main__":
    sys.exit(main())
