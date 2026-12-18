#!/usr/bin/env python3
"""anu-publish scrub_dprs — prepare draft copies of per-series DPRs.

A DPR (Data Provenance Record) is the Anu Framework's *internal / agent-context*
artifact. Raw DPRs carry exactly the classes of internal reference that must
never reach a public surface: relative workspace paths, internal process
jargon, authoring agent ids, pipeline-stage markers and HTML comments.

The canonical remediation is to ship the **Anu Explainer** as the only
web-facing per-series artifact and exclude raw DPRs. Where a scrubbed DPR *is*
wanted (transparency bundles, the `full` profile, the `web` profile's
`docs/series/`), this script emits a scrubbed copy that:

  * strips HTML comments,
  * replaces relative workspace paths with plain-English source names, via a
    substitution map (`--subs-map`) over documented artifact labels,
  * replaces authoring agent ids with a neutral label,
  * neutralises internal process jargon and pipeline-stage markers,

The utility refuses an ambiguous or unknown workspace path before writing
the batch. Quote paths embedded in prose. An unquoted path must end its
line. Each optional substitution must match a whole path and provide a
static plain-text label. A partial regex match cannot consume a prefix.
Use a separate output folder with no existing target files. Inspect the drafts manually and run
`audit.py --project <out-dir> --strict` before considering publication.
The in-memory checks cover draft text, not the rest of the output tree.

Usage:
  python scrub_dprs.py --docs-dir <dir> --out-dir <dir> [--subs-map map.json]
  python scrub_dprs.py --docs-dir <dir> --out-dir <dir> --glob '*_DPR.md'

Part of the Anu Framework — see anu-publish/SKILL.md.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Detector definitions, imported from the audit gate so the two never drift.
# ---------------------------------------------------------------------------

def _load_audit_module():
    path = Path(__file__).resolve().parent / "audit.py"
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("anu_publish_audit", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:                     # noqa: BLE001 — degrade, never crash
        return None


_AUDIT = _load_audit_module()

if _AUDIT is not None:
    PATH_ROOTS = tuple(_AUDIT.PATH_ROOTS_FAIL) + tuple(_AUDIT.PATH_ROOTS_WARN)
    JARGON_TOKENS = list(_AUDIT.DEFAULT_JARGON_TOKENS)
    AGENT_ID_RE = _AUDIT.AGENT_ID_RE
else:                                     # pragma: no cover — audit.py absent
    PATH_ROOTS = ()
    JARGON_TOKENS = []
    AGENT_ID_RE = re.compile(r"(?!x)x")   # matches nothing

AGENT_ID_REPL = "the Anu Framework pipeline"
JARGON_REPL_DEFAULT = "the source-reading protocol"
GENERIC_PATH_REPL = "internal source record"

# Specific internal artifacts -> plain-English source names. Written as
# (root, subpath-regex, replacement) triples rather than literal path strings so
# the shipped file never spells a workspace path itself; more specific rules run
# before the generic fallback.
SPECIFIC_SUBS_SPEC: list[tuple[str, str, str]] = [
    ("Technical", r"research/[\w.\-]+", "research dossier"),
    ("Technical", r"docs/chapters/[\w.\-/]+", "adequacy report"),
    ("Technical", r"docs/series/[\w.\-]+_EPR\.md", "extension provenance record"),
    ("Technical", r"docs/series/[\w.\-]+", "provenance record"),
    ("Technical", r"docs/figures/[\w.\-]+", "figure provenance record"),
    ("Technical", r"series_registry\.json", "series registry"),
    ("Technical", r"[\w.\-]+_METADATA\.json", "subsource registry"),
    ("Inputs", r"[\w.\-/]+", "source input"),
]


class ScrubRefusal(ValueError):
    """The draft cannot be prepared without guessing what to remove."""


def _path_starts() -> re.Pattern:
    """Include malformed references and bare roots in the scrub preflight."""
    if _AUDIT is None:
        raise ScrubRefusal("audit module unavailable")
    roots = "|".join(map(re.escape, PATH_ROOTS))
    return re.compile(r"(?<![\w-])(?:" + roots + r")[/\\]", re.IGNORECASE)


def _path_label(token: str, user_subs: list[tuple[re.Pattern, str]]) -> str:
    """Choose a static label for one entire token. Never return a path fragment."""
    public = _AUDIT.is_layout_token(token)
    for pattern, label in user_subs:
        if pattern.fullmatch(token):
            if not public and not re.fullmatch(r"[\w-]+(?:/[\w-]+)+(?:\.[\w-]+)?", token):
                raise ScrubRefusal("unsupported custom path syntax")
            if not label.strip() or re.search(r"[\\/\r\n\x00]", label):
                raise ScrubRefusal("a path label must be plain text")
            return label
    if not public:
        raise ScrubRefusal("unknown path requires review")
    for root, subpath, label in SPECIFIC_SUBS_SPEC:
        if re.fullmatch(re.escape(root) + "/" + subpath, token):
            return label
    return GENERIC_PATH_REPL


def _scrub_line(line: str, starts: re.Pattern,
                user_subs: list[tuple[re.Pattern, str]]) -> str:
    """Plan complete replacements from the original line, never from a prefix."""
    pieces = []
    cursor = 0
    for hit in starts.finditer(line):
        start = hit.start()
        # Only an isolated quoted reference or a final path on the line has
        # a reliable boundary. Bare whitespace can be part of a filename.
        if start < cursor:
            raise ScrubRefusal("nested path")
        opening = line[start - 1:start] if start else ""
        if opening in _AUDIT._QUOTE:
            start -= 1
            if start and not line[start - 1].isspace():
                raise ScrubRefusal("attached path prefix")
            close = line.find(_AUDIT._QUOTE[opening], hit.end())
            if close < 0 or not re.match(r"[.,;:]?(?:\s|$)", line[close + 1:]):
                raise ScrubRefusal("unpaired or extended path")
            token = line[hit.start():close]
            end = close + 1
        else:
            if opening and not opening.isspace():
                raise ScrubRefusal("attached path prefix")
            end = len(line.rstrip())
            if end and line[end - 1] in ".,;":
                end -= 1
            token = line[start:end]
        if not token or starts.search(token, 1):
            raise ScrubRefusal("empty or nested path")
        label = _path_label(token, user_subs)
        pieces.extend((line[cursor:start], label))
        cursor = end
    return "".join([*pieces, line[cursor:]])


def _replace_paths(text: str, user_subs: list[tuple[re.Pattern, str]]) -> str:
    """Validate boundaries before comment, jargon or user substitutions."""
    starts = _path_starts()
    lines = []
    for number, line in enumerate(text.splitlines(keepends=True), 1):
        try:
            lines.append(_scrub_line(line, starts, user_subs))
        except ScrubRefusal as exc:
            raise ScrubRefusal(f"line {number}: {exc}") from None
    return "".join(lines)


def _check_draft(text: str, groups: list[tuple]) -> None:
    """Apply strict export checks without echoing draft content in diagnostics."""
    for number, line in enumerate(text.splitlines(), 1):
        if any(pattern.search(line) for pattern, *_ in groups):
            raise ScrubRefusal(f"line {number}: draft still triggers a scrub detector")


def _strict_groups(destination: Path) -> list[tuple]:
    if _AUDIT is None:
        raise ScrubRefusal("audit module unavailable")
    fail, warn, _ = _AUDIT.load_scrub_patterns(destination)
    # Always retain the default detectors. Destination settings may add
    # local detector roots and jargon, but cannot weaken these checks.
    groups = _AUDIT.build_active_groups(fail, warn, _AUDIT.DEFAULT_CFG)
    cfg = _AUDIT.load_detector_config(destination, None)
    if cfg != _AUDIT.DEFAULT_CFG:
        groups += _AUDIT.build_active_groups(fail, warn, cfg)
    return groups


# HTML comments (possibly multi-line).
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)

# Dedicated pipeline-stage header lines are dropped whole.
STAGE = _AUDIT.PIPELINE_STAGE if _AUDIT else r"Pipeline[ \t]+stage"
PHASE_LINE_RE = re.compile(rf"^\s*\*\*(?:Phase|{STAGE})\*\*:.*$", re.MULTILINE)
PHASE_PHRASE_SUBS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bPhase \d+\s+adequacy review\b"), "the adequacy review"),
    (re.compile(r"\bPhase \d+\s+adequacy\b"), "the adequacy step"),
    (re.compile(rf"\b{STAGE}\b"), "Processing step"),
    (re.compile(r"\*\*Phase\*\*:\s*\d+"), "**Step**"),
]


def load_user_subs(path: str | None) -> list[tuple[re.Pattern, str]]:
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
            isinstance(v, str) and "\x00" not in v for v in data.values()):
        raise ScrubRefusal("substitution map must contain string labels")
    for label in data.values():
        label.encode("utf-8")
    return [(re.compile(k), v) for k, v in data.items()]


def jargon_patterns(tokens: list[str]) -> list[re.Pattern]:
    return [re.compile(r"\b" + re.escape(t) + r"[\w]*") for t in tokens if t]


def scrub_text(text: str, user_subs: list[tuple[re.Pattern, str]],
               tokens: list[str] | None = None,
               jargon_repl: str = JARGON_REPL_DEFAULT) -> str:
    """Replace whole references or raise ScrubRefusal without returning a draft."""
    tokens = JARGON_TOKENS if tokens is None else tokens
    if "\x00" in text:
        raise ScrubRefusal("unexpected NUL in input")
    text = _replace_paths(text, user_subs)
    text = HTML_COMMENT_RE.sub("", text)
    # Internal process jargon.
    for pat in jargon_patterns(tokens):
        text = pat.sub(lambda _: jargon_repl, text)
    # Authoring agent ids.
    text = AGENT_ID_RE.sub(AGENT_ID_REPL, text)
    # Pipeline-stage jargon: drop dedicated header lines, then neutralise
    # the remaining phrases. Keep ordinary parentheticals in prose.
    text = PHASE_LINE_RE.sub("", text)
    for pat, repl in PHASE_PHRASE_SUBS:
        text = pat.sub(repl, text)
    if "\x00" in text or _path_starts().search(text):
        raise ScrubRefusal("unresolved path after substitutions")
    return text


def scrub_dir(docs_dir: Path, out_dir: Path, glob: str,
              user_subs: list[tuple[re.Pattern, str]],
              tokens: list[str] | None = None,
              jargon_repl: str = JARGON_REPL_DEFAULT) -> list[tuple[str, bool]]:
    """Validate every input and draft before the first write."""
    if out_dir.is_symlink() or docs_dir.resolve() == out_dir.resolve():
        raise ScrubRefusal("separate input and output folders required")
    groups = _strict_groups(out_dir)
    drafts = {}
    for src in sorted(docs_dir.glob(glob)):
        if not src.is_file():
            continue
        dest = out_dir / src.name
        if dest in drafts or dest.is_symlink() or dest.exists():
            raise ScrubRefusal("unsafe or duplicate output name")
        original = src.read_text(encoding="utf-8")
        try:
            _check_draft(src.name, groups)
            scrubbed = scrub_text(original, user_subs, tokens, jargon_repl)
            _check_draft(scrubbed, groups)
        except ScrubRefusal as exc:
            raise ScrubRefusal(f"document {len(drafts) + 1}, {exc}") from None
        # Validate encoding before opening any destination, even for labels
        # supplied directly by a caller or malformed JSON surrogate escapes.
        drafts[dest] = (scrubbed.encode("utf-8"), original != scrubbed)
    if not drafts:
        raise ScrubRefusal("no matching source documents")
    out_dir.mkdir(parents=True, exist_ok=True)
    for dest, (payload, _) in drafts.items():
        with dest.open("xb") as target:
            target.write(payload)
    return [(dest.name, changed) for dest, (_, changed) in drafts.items()]


def main() -> int:
    p = argparse.ArgumentParser(description="Scrub per-series DPRs for publication")
    p.add_argument("--docs-dir", required=True, help="Directory of raw *_DPR.md files")
    p.add_argument("--out-dir", required=True, help="Directory for scrubbed copies")
    p.add_argument("--glob", default="*_DPR.md", help="Glob for files to scrub")
    p.add_argument("--subs-map", default=None,
                   help="JSON object {regex: replacement} — path -> plain-English names")
    p.add_argument("--jargon-replacement", default=JARGON_REPL_DEFAULT,
                   help="Text substituted for an internal process-jargon token")
    args = p.parse_args()

    docs_dir = Path(args.docs_dir).resolve()
    out_dir = Path(args.out_dir).absolute()
    if not docs_dir.is_dir():
        print("ERROR: source folder unavailable", file=sys.stderr)
        return 2
    try:
        user_subs = load_user_subs(args.subs_map)
        results = scrub_dir(docs_dir, out_dir, args.glob, user_subs,
                            JARGON_TOKENS, args.jargon_replacement)
    except ScrubRefusal as exc:
        print(f"[scrub_dprs] REFUSED: {exc}. Inspect the source.", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError, re.error) as exc:
        print(f"[scrub_dprs] ERROR: {type(exc).__name__}. Check configuration and files.",
              file=sys.stderr)
        return 2
    changed = sum(1 for _, c in results if c)
    print(f"[scrub_dprs] scrubbed {len(results)} file(s) "
          f"({changed} modified, {len(results) - changed} unchanged) -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
