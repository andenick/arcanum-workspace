"""Hopper Line — Station 4½: DESCRIBE figures / charts / diagrams.

The text/table extractor (Station 4) deliberately does NOT describe non-text
regions in prose — that is this station's job. The assessor (Station 2) already
localizes ``figure / image / chart / diagram`` regions; here we:

  1. CROP each such region out of the rendered page image and SAVE it (nothing on
     the page is discarded), then
  2. send the crop to a strong general "describer" VLM with the HDARP-style figure
     prompt (``prompts/p06_figure_describe.txt``) — type, verbatim embedded text,
     axes/structure, "what it depicts", trends, and (charts only) a fenced
     ``json`` block of MODEL-ESTIMATED chart data — and
  3. emit one ``ContentBlock`` per figure: ``type="chart"`` when estimated data was
     recovered, else ``type="figure"``; ``image_path`` -> the saved crop;
     ``data`` -> the parsed (always ``estimated=True``) chart dict, or ``None``.

The describer is duck-typed: anything exposing ``infer(image_path, prompt) ->
(text, secs)`` and a ``.model`` attribute works (the real one is
``engine.server.ModelServer`` running Qwen3.6-VL-REAP; a mock satisfies the same
shape for CPU tests). There is intentionally NO hard import of the engine here.

Coordinate convention (see schema.py): layout ``Region.bbox`` is ``[x0,y0,x1,y1]``
in PIXELS of the rendered page image at the page's ``dpi``. We crop in those pixels
and emit ``ContentBlock.bbox`` normalized to the 0-1000 MinerU range using the page
image width/height.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Optional, Protocol

from hopperline.schema import PageAssessment, Region, ContentBlock

# Region classes Station 4½ owns: anything pictorial gets cropped + described.
FIGURE_CLASSES = {"figure", "chart", "image", "diagram"}

# Default figure-describer prompt (shipped under engine/prompts).
_DEFAULT_PROMPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "prompts" / "p06_figure_describe.txt"
)

# Matches a fenced ```json ... ``` block (the optional chart-data table). Tolerant of
# a missing/uppercase language tag and of surrounding prose. DOTALL so the body spans
# lines; non-greedy so we stop at the first closing fence.
_JSON_FENCE_RE = re.compile(
    r"```[ \t]*(?:json|JSON)?[ \t]*\r?\n(.*?)\r?\n?```",
    re.DOTALL,
)


class _Describer(Protocol):
    """Structural type the describer must satisfy (duck-typed; not imported)."""

    model: str

    def infer(self, image: Path, prompt: str) -> tuple[str, float]:  # pragma: no cover
        ...


# --------------------------------------------------------------------------- #
# coordinate / IO helpers
# --------------------------------------------------------------------------- #
def _norm_bbox(bbox: list[float], width: int, height: int) -> list[float]:
    """Normalize an image-pixel bbox to the 0-1000 MinerU range using page image size."""
    if not width or not height:
        return [0.0, 0.0, 1000.0, 1000.0]
    x0, y0, x1, y1 = bbox
    return [
        round(x0 * 1000.0 / width, 2),
        round(y0 * 1000.0 / height, 2),
        round(x1 * 1000.0 / width, 2),
        round(y1 * 1000.0 / height, 2),
    ]


def _clamp_box(bbox: list[float], width: int, height: int, pad: int) -> Optional[tuple[int, int, int, int]]:
    """Pad an image-pixel bbox by ``pad`` px and clamp it to ``[0,width]x[0,height]``.

    Returns an integer ``(left, upper, right, lower)`` PIL crop box, or ``None`` if the
    box is degenerate (zero/negative area after clamping).
    """
    x0, y0, x1, y1 = bbox
    # normalize order in case the layout model emitted x1<x0 etc.
    left, right = sorted((x0, x1))
    upper, lower = sorted((y0, y1))
    left = int(max(0, left - pad))
    upper = int(max(0, upper - pad))
    right = int(min(width, right + pad))
    lower = int(min(height, lower + pad))
    if right <= left or lower <= upper:
        return None
    return left, upper, right, lower


# --------------------------------------------------------------------------- #
# Step 1 — crop figure regions out of the page image
# --------------------------------------------------------------------------- #
def crop_regions(
    assessment: PageAssessment,
    out_dir: str | Path,
    pad: int = 6,
) -> list[tuple[int, Region, str]]:
    """Crop every figure-class region from the page image and save each crop.

    For each region whose ``cls`` is in :data:`FIGURE_CLASSES`, the region bbox is
    padded by ``pad`` px (clamped to the image bounds), cropped from
    ``assessment.image_path`` with PIL, and saved to
    ``out_dir/p{page+1:04d}_fig{k:02d}.png`` (``k`` enumerates figures on the page,
    0-based). Cyrillic / ``[ ]`` paths are handled via :class:`pathlib.Path`.

    Args:
        assessment: assessor output for the page (provides ``image_path``, ``regions``,
            ``page_idx``, ``width``, ``height``).
        out_dir: directory the crops are written to (created if missing).
        pad: pixels of padding added around each region before cropping.

    Returns:
        A list of ``(region_idx, region, crop_path)`` tuples, in region order. Empty if
        the page has no image, no figure regions, or the image cannot be opened.
    """
    if not assessment.image_path:
        return []

    img_path = Path(assessment.image_path)
    if not img_path.exists():
        return []

    fig_indices = [
        i for i, r in enumerate(assessment.regions or [])
        if (r.cls or "").lower() in FIGURE_CLASSES
    ]
    if not fig_indices:
        return []

    try:
        from PIL import Image
    except Exception:
        # PIL unavailable: cannot crop. Caller still flows; nothing is emitted.
        return []

    try:
        image = Image.open(img_path)
        image.load()
    except Exception:
        return []

    width = assessment.width or image.width
    height = assessment.height or image.height

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    results: list[tuple[int, Region, str]] = []
    for k, idx in enumerate(fig_indices):
        region = assessment.regions[idx]
        box = _clamp_box(region.bbox, width, height, pad)
        if box is None:
            continue  # degenerate region: skip, keep the line moving
        crop_path = out / f"p{assessment.page_idx + 1:04d}_fig{k:02d}.png"
        try:
            crop = image.crop(box)
            crop.save(crop_path)
        except Exception:
            continue  # a single bad crop must not abort the page
        results.append((idx, region, str(crop_path)))

    return results


# --------------------------------------------------------------------------- #
# Step 2 — parse the optional estimated-chart-data block
# --------------------------------------------------------------------------- #
def parse_chart_data(text: str) -> Optional[dict]:
    """Extract the fenced ``json`` estimated-chart-data block from model output.

    Scans ``text`` for fenced code blocks, ``json.loads`` each candidate, and returns
    the first object that *looks like* estimated chart data — i.e. it carries
    ``"estimated"`` truthy and/or chart structure keys (``series`` / any ``axis_*``).
    ``estimated=True`` is force-set on whatever is returned (these readings are never
    ground truth). Tolerant: returns ``None`` on no block, malformed JSON, or a block
    that is valid JSON but not chart-data-shaped.

    Args:
        text: the full describer output (prose + optional fenced block).

    Returns:
        The estimated chart-data dict (with ``estimated=True``), or ``None``.
    """
    if not text:
        return None

    for match in _JSON_FENCE_RE.finditer(text):
        body = match.group(1).strip()
        if not body:
            continue
        try:
            obj = json.loads(body)
        except (ValueError, TypeError):
            continue  # malformed JSON in this block -> try the next, else None
        if not isinstance(obj, dict):
            continue
        looks_like_chart = (
            bool(obj.get("estimated"))
            or "series" in obj
            or any(key.startswith("axis_") for key in obj)
        )
        if not looks_like_chart:
            continue
        obj["estimated"] = True  # never silently promote an estimate to fact
        return obj

    return None


def _strip_json_blocks(text: str) -> str:
    """Remove fenced ``json`` block(s) from prose, leaving a clean description.

    Only fences whose body parses as a JSON object are removed (so a code listing the
    model happened to fence isn't eaten). Collapses the blank lines left behind.
    """
    if not text:
        return ""

    def _drop(m: re.Match) -> str:
        body = m.group(1).strip()
        try:
            parsed = json.loads(body)
        except (ValueError, TypeError):
            return m.group(0)  # not JSON -> keep it in the prose
        return "" if isinstance(parsed, dict) else m.group(0)

    cleaned = _JSON_FENCE_RE.sub(_drop, text)
    # collapse 3+ newlines (left by a removed block) down to a paragraph break
    cleaned = re.sub(r"\n[ \t]*\n[ \t]*\n+", "\n\n", cleaned)
    return cleaned.strip()


# Describe-pass generation guards (learned from the 2026-05-23 integration test, where a
# hybrid-thinking describer emitted runaway <think> reasoning and looped for ~23 min):
#   * cap output length so a loop can't run to thousands of tokens,
#   * add a repetition penalty to break loops,
#   * strip <think>...</think> reasoning that some models leak into content.
# (Prefer a describer with thinking DISABLED in its roster config, e.g. gemma-4-26B-A4B.)
DESCRIBE_MAX_TOKENS = 1024
DESCRIBE_SAMP = {"repeat_penalty": 1.2}

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


_CHANNEL_RE = re.compile(r"<\|?\s*channel\s*\|?>", re.IGNORECASE)        # <|channel>  <channel|>
_HARMONY_RE = re.compile(r"<\|[^>]{0,40}\|?>|<[^>]{0,40}\|>")            # stray harmony tokens
_CHANLABEL_RE = re.compile(r"^\s*(thought|analysis|final|commentary)\b[:>]?\s*", re.IGNORECASE)


def _strip_think(text: str) -> str:
    """Strip reasoning/channel scaffolding some models leak into content:
      * ``<think>...</think>`` (and an unclosed ``<think>`` -> drop from it onward),
      * gemma/harmony channel markers (``<|channel>thought<channel|>`` etc.) and a
        leading channel label (``thought``/``analysis``/``final``).
    An empty description beats pages of leaked reasoning."""
    if not text:
        return ""
    text = _THINK_RE.sub("", text)
    low = text.lower()
    i = low.rfind("<think>")
    if i != -1 and "</think>" not in low[i:]:
        text = text[:i]
    text = _CHANNEL_RE.sub("", text)
    text = _HARMONY_RE.sub("", text)
    text = _CHANLABEL_RE.sub("", text)
    return text.strip()


# --------------------------------------------------------------------------- #
# Step 2½ — A2 chart->points extraction (production parity with the frozen champion)
# --------------------------------------------------------------------------- #
# The general figure describer (p06) already estimates chart data, but in a loose,
# prose-coupled schema. For CANONICAL numeric recovery on chart-class regions we reuse
# the EXACT prompt + parser from the frozen A2 race (race_a2.py) so production chart
# extraction reproduces the A2 benchmark (Qwen3.6-VL-REAP, nMAE ~0.007 on the A2 eval).
# The recovered points are ALWAYS flagged estimated (``method="chart_estimated"``) and
# are never promoted to primary data — they feed a separate, clearly-marked artifact.
_CHART_POINTS_PROMPT = (
    "This image is a line chart titled '{title}' showing {units} on the y-axis versus "
    "{xlabel} on the x-axis. Read the chart and extract EVERY data point. Output ONLY "
    "JSON in this exact form: {{\"points\": [{{\"x\": <x as integer>, \"y\": <value as "
    "number>}}, ...]}}. Estimate each y-value as precisely as the chart allows. No prose, no markdown."
)


def parse_points(txt: str) -> dict:
    """Parse ``{x: y}`` from an A2-style points JSON reply (mirrors race_a2.parse_points).

    Tolerant of channel markers and ```` ```json ```` fences; slices to the outermost
    ``{...}`` before ``json.loads``. ``x`` is coerced to ``int`` and ``y`` to ``float``
    exactly as the A2 race scorer expects (so the integrated path reproduces its nMAE).
    Returns ``{}`` on any failure (never raises)."""
    if not txt:
        return {}
    for marker in ("<channel|>", "<|channel|>", "<|channel>"):
        if marker in txt:
            txt = txt.split(marker)[-1]
    if "```" in txt:
        parts = txt.split("```")
        txt = parts[1] if len(parts) > 1 else txt
        if txt.lstrip().lower().startswith("json"):
            txt = txt.split("\n", 1)[1] if "\n" in txt else txt
    if "{" in txt and "}" in txt:
        txt = txt[txt.index("{"): txt.rindex("}") + 1]
    try:
        obj = json.loads(txt)
    except (ValueError, TypeError):
        return {}
    pts = obj.get("points", obj if isinstance(obj, list) else [])
    out: dict = {}
    if not isinstance(pts, list):
        return out
    for p in pts:
        try:
            out[int(p["x"])] = float(p["y"])
        except Exception:
            continue
    return out


def extract_chart_points(
    crop_path: str | Path,
    server: _Describer,
    title: str = "",
    units: str = "values",
    xlabel: str = "Year",
    max_tokens: int = 2048,
) -> Optional[dict]:
    """Run the A2 chart->points prompt on one chart crop; return a canonical estimated dict.

    Uses the frozen A2 prompt + :func:`parse_points` so the recovered numbers match the
    A2 benchmark. Production callers usually lack the chart's true ``title``/``units`` (an
    untitled crop); those default to generic grounding. In the A2 validation harness the
    real title/units are supplied, which is how we prove the integrated path reproduces
    the standalone nMAE.

    Returns ``{"estimated": True, "method": "chart_estimated", "points": [[x, y], ...],
    "n_points": N, "extractor": "A2-points"}`` (points sorted by x), or ``None`` if no
    point parsed. Never raises on an inference error — returns ``None``."""
    prompt = _CHART_POINTS_PROMPT.format(
        title=title or "(untitled)", units=units or "values", xlabel=xlabel or "x"
    )
    try:
        text, _secs = server.infer(Path(crop_path), prompt, max_tokens=max_tokens)
    except TypeError:
        text, _secs = server.infer(Path(crop_path), prompt)
    except Exception:
        return None
    pts = parse_points(_strip_think(text or ""))
    if not pts:
        return None
    return {
        "estimated": True,
        "method": "chart_estimated",
        "points": [[x, pts[x]] for x in sorted(pts)],
        "n_points": len(pts),
        "extractor": "A2-points",
    }


# --------------------------------------------------------------------------- #
# FIGURE_DESC v2 schema describer.        #
# --------------------------------------------------------------------------- #
# The figv2 path swaps the free-prose describe prompt for the schema prompt
# (prompts/figdesc_v2.txt, copied verbatim from the figdesc_v2 eval) and emits a
# STRUCTURED JSON figure object (figure_type, x/y axes+units+ranges, series,
# numeric_landmarks, trend_narrative, ...). The structured object lands in the
# figure block's ``data`` field; the legacy prose ``description`` field is kept
# POPULATED (synthesized from trend_narrative + axes) so the 4-artifact output
# shape is backward-compatible. Default ON (cfg figdesc_v2); rollback = OFF ->
# the old gemma free-prose path (describe_figure with the p06 prompt) is used.
# Champion model: Qwen3-VL-8B-Instruct (figv2). Grammar OFF (no GBNF) per ship.
_FIGDESC_V2_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "figdesc_v2.txt"
# JSON-object span finder: figv2 returns one bare JSON object (no fences per the prompt),
# but we tolerate stray fences / channel markers the same way parse_points does.
_JSON_OBJ_RE = re.compile(r"\{.*\}", re.DOTALL)


def _load_figdesc_v2_prompt() -> str:
    """Read the figv2 schema prompt; fall back to a terse inline schema prompt if missing."""
    try:
        return _FIGDESC_V2_PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "Read the figure and emit ONE JSON object with keys: figure_type, "
            "caption_transcription, x_axis, y_axis, secondary_y_axis, series, "
            "numeric_landmarks, trend_narrative, surrounding_commentary, "
            "spatial_description, data_extractable, confidence_notes. Use null over a "
            "guess. Output ONLY the JSON object."
        )


def parse_figdesc_v2(text: str) -> Optional[dict]:
    """Parse the figv2 JSON object from a describer reply. Tolerant; returns None on failure.

    Strips ``<think>``/channel scaffolding, then loads the outermost ``{...}``. Returns the
    parsed dict (the figv2 schema object) or ``None`` if no valid JSON object is present.
    """
    if not text:
        return None
    cleaned = _strip_think(text)
    # tolerate a ```json fence the model may have added despite the no-fence instruction
    m = _JSON_FENCE_RE.search(cleaned)
    candidate = m.group(1) if m else None
    if candidate is None:
        m2 = _JSON_OBJ_RE.search(cleaned)
        candidate = m2.group(0) if m2 else None
    if not candidate:
        return None
    try:
        obj = json.loads(candidate)
    except (ValueError, TypeError):
        return None
    return obj if isinstance(obj, dict) else None


def _axis_phrase(axis: Optional[dict], which: str) -> str:
    """One human phrase for an axis object, e.g. 'x-axis Year (1880-1885)'. '' if absent."""
    if not isinstance(axis, dict):
        return ""
    label = axis.get("label")
    if not label:
        return ""
    units = axis.get("units")
    rmin, rmax = axis.get("range_min"), axis.get("range_max")
    parts = f"{which} {label}"
    if units:
        parts += f" ({units})"
    if rmin is not None and rmax is not None:
        parts += f" [{rmin}–{rmax}]"
    return parts


def figv2_to_prose(obj: dict) -> str:
    """Synthesize a backward-compatible prose ``description`` from a figv2 JSON object.

    Keeps the legacy free-prose figure field populated (the 4-artifact shape expects a
    human description) using the schema's trend_narrative + axes + caption + type. Never
    raises; returns '' for an empty/degenerate object.
    """
    if not isinstance(obj, dict):
        return ""
    bits: list[str] = []
    ftype = obj.get("figure_type")
    if ftype:
        bits.append(f"TYPE: {ftype}.")
    cap = obj.get("caption_transcription")
    if cap:
        bits.append(f"CAPTION: {cap}")
    ax = _axis_phrase(obj.get("x_axis"), "x-axis")
    ay = _axis_phrase(obj.get("y_axis"), "y-axis")
    axes = "; ".join(p for p in (ax, ay) if p)
    if axes:
        bits.append(f"AXES: {axes}.")
    trend = obj.get("trend_narrative")
    if trend:
        bits.append(str(trend))
    spatial = obj.get("spatial_description")
    if spatial and not trend:
        bits.append(str(spatial))
    comm = obj.get("surrounding_commentary")
    if comm:
        bits.append(f"COMMENTARY: {comm}")
    return " ".join(bits).strip()


def describe_figure_v2(
    crop_path: str | Path,
    server: _Describer,
    prompt_text: str,
    max_tokens: int = DESCRIBE_MAX_TOKENS,
    extra_samp: Optional[dict] = None,
) -> dict:
    """Run the figv2 schema describer on one crop; return {description, data, raw}.

    ``data`` carries the structured figv2 JSON object (the new authoritative figure record);
    ``description`` is the synthesized prose (backward-compat). On a parse miss, ``data`` is
    None and the raw (think-stripped) text is used as the prose so nothing is lost.
    """
    samp = DESCRIBE_SAMP if extra_samp is None else extra_samp
    try:
        text, _secs = server.infer(Path(crop_path), prompt_text,
                                   max_tokens=max_tokens, extra_samp=samp)
    except TypeError:
        text, _secs = server.infer(Path(crop_path), prompt_text)
    text = _strip_think(text or "")
    obj = parse_figdesc_v2(text)
    if obj is not None:
        return {"description": figv2_to_prose(obj), "data": obj, "raw": text}
    # parse miss: keep the raw text as prose so the figure is still described (no fabrication).
    return {"description": text, "data": None, "raw": text}


# --------------------------------------------------------------------------- #
# Step 3 — describe one cropped figure
# --------------------------------------------------------------------------- #
def describe_figure(
    crop_path: str | Path,
    server: _Describer,
    prompt_text: str,
    max_tokens: int = DESCRIBE_MAX_TOKENS,
    extra_samp: Optional[dict] = None,
) -> dict:
    """Run the describer VLM on one figure crop and split prose from chart data.

    Caps `max_tokens` and applies a repetition penalty (``extra_samp``) so a model
    that loops can't run away; strips any leaked ``<think>`` reasoning from the output.

    Args:
        crop_path: path to the saved figure crop (PNG).
        server: describer with ``infer(Path, str, max_tokens=?, extra_samp=?) -> (text, secs)``
            and ``.model``. (A minimal 2-arg ``infer`` is tolerated via fallback.)
        prompt_text: the HDARP-style figure prompt to send.
        max_tokens: output cap for the description (default 1024).
        extra_samp: sampling overrides (default {"repeat_penalty": 1.2}).

    Returns:
        ``{"description": <prose, think+json stripped>, "data": <dict|None>, "raw": <full output>}``.
    """
    samp = DESCRIBE_SAMP if extra_samp is None else extra_samp
    try:
        text, _secs = server.infer(Path(crop_path), prompt_text,
                                   max_tokens=max_tokens, extra_samp=samp)
    except TypeError:
        # a minimal describer (e.g. a test mock) may only accept (image, prompt)
        text, _secs = server.infer(Path(crop_path), prompt_text)
    text = _strip_think(text or "")
    data = parse_chart_data(text)
    description = _strip_json_blocks(text)
    return {"description": description, "data": data, "raw": text}


# --------------------------------------------------------------------------- #
# Station 4½ entry point — describe every figure on a page
# --------------------------------------------------------------------------- #
def describe_page(
    assessment: PageAssessment,
    server: _Describer,
    out_dir: str | Path,
    prompt_text: Optional[str] = None,
    chart_extractor: Optional[_Describer] = None,
    figdesc_v2: bool = False,
) -> list[ContentBlock]:
    """Crop, describe, and block-ify every figure-class region on a page.

    Resolves ``prompt_text`` (defaulting to the on-disk
    ``prompts/p06_figure_describe.txt``; caller may override), crops the page's figure
    regions, runs the describer on each crop, and builds one :class:`ContentBlock` per
    figure:

      * ``type``        = ``"chart"`` if estimated data was recovered, else ``"figure"``
      * ``page_idx``    = ``assessment.page_idx``
      * ``bbox``        = region bbox NORMALIZED to 0-1000 via ``width``/``height``
      * ``description`` = the prose (raw json block stripped out)
      * ``image_path``  = the saved crop
      * ``data``        = the parsed chart dict, or ``None``
      * ``estimated``   = ``True`` iff ``data`` is present
      * ``model``       = ``server.model`` (``"?"`` if absent)

    Never raises on a single bad figure — a failing crop/describe is skipped and the
    rest of the page continues.

    Returns:
        The list of figure/chart blocks (empty if the page has no figures).
    """
    # figv2 swaps the prose prompt for the schema prompt and the
    # describer for describe_figure_v2 (structured JSON). Default-OFF (figdesc_v2=False) keeps
    # the exact legacy free-prose path. ROLLBACK: pass figdesc_v2=False.
    if prompt_text is None:
        prompt_text = _load_figdesc_v2_prompt() if figdesc_v2 else _load_default_prompt()

    model = getattr(server, "model", "?") or "?"
    crops = crop_regions(assessment, out_dir)

    blocks: list[ContentBlock] = []
    for _idx, region, crop_path in crops:
        try:
            described = (describe_figure_v2(crop_path, server, prompt_text) if figdesc_v2
                         else describe_figure(crop_path, server, prompt_text))
        except Exception:
            # transient/inference error on one figure -> skip it, keep the page going
            continue
        data = described["data"]
        # figv2: the structured object is the FAITHFUL figure record (not model-estimated
        # chart data), so it does NOT flip the block to type="chart" nor set estimated=True.
        # The legacy prose path keeps its semantics (estimated chart-data dict -> chart/estimated).
        figv2_obj = described["data"] if figdesc_v2 else None
        is_chart = (region.cls or "").lower() == "chart"
        # the default layout backend (DocLayout-YOLO) never emits
        # class "chart", so `is_chart` was universally False and the A2 chart->points pass never
        # fired (0 chart_data over 6,628 figures). figv2 already classifies the crop
        # (figure_type line/bar/scatter/pie = charts); use that verdict as a second trigger.
        # Toggle: cfg key `chart_points_from_figv2` (cli setdefault True) exported as env
        # HOPPER_CHART_POINTS_FROM_FIGV2; rollback `--config {"chart_points_from_figv2": false}`.
        if (not is_chart and figdesc_v2 and isinstance(figv2_obj, dict)
                and os.environ.get("HOPPER_CHART_POINTS_FROM_FIGV2", "1").strip().lower() in {"1", "true", "yes", "on"}):
            _ft = str(figv2_obj.get("figure_type", "")).strip().lower()
            if _ft in {"line", "bar", "scatter", "pie"}:
                is_chart = True
        # F2: for chart-class regions, recover CANONICAL numeric ESTIMATED points with the frozen
        # A2 extractor (exact A2 prompt + parser). The crop carries no known title/units, so we
        # ground generically; the points are flagged estimated and override the looser data for
        # the chart_data artifact. A None result keeps the (figv2 or p06) data. In figv2 mode the
        # A2 estimated points (when found) take the ``data`` slot for chart-class regions; the
        # faithful figv2 description still rides in ``description``.
        a2 = None
        if chart_extractor is not None and is_chart:
            try:
                a2 = extract_chart_points(crop_path, chart_extractor)
            except Exception:
                a2 = None
        if a2 is not None:
            data = a2
            _estimated = True
            _btype = "chart"
        elif figdesc_v2:
            # faithful structured figv2 record: keep it as the data, NOT estimated.
            data = figv2_obj
            _estimated = False
            _btype = "figure"
        else:
            _estimated = bool(data)
            _btype = "chart" if data else "figure"
        blocks.append(
            ContentBlock(
                type=_btype,
                page_idx=assessment.page_idx,
                bbox=_norm_bbox(region.bbox, assessment.width, assessment.height),
                description=described["description"],
                image_path=crop_path,
                data=data,
                estimated=_estimated,
                score=region.conf,
                model=model,
            )
        )
    return blocks


def _load_default_prompt() -> str:
    """Read the default HDARP-style figure prompt; fall back to a terse inline prompt."""
    try:
        return _DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "Describe this figure faithfully: state its TYPE, transcribe all embedded "
            "text verbatim, describe its structure and what it depicts, and note any "
            "trends. For charts only, append a fenced ```json``` block of estimated "
            'data with "estimated": true. Describe only what is visibly present.'
        )


# --------------------------------------------------------------------------- #
# Smoke test — CPU-only, MOCK describer (no GPU, no model). Run with the venv python:
#   set PYTHONUTF8=1
#   python -m hopperline.describe
# (run from the engine folder)
# --------------------------------------------------------------------------- #
if __name__ == "__main__":
    import tempfile

    def _snippet(s: Optional[str], n: int = 80) -> str:
        if not s:
            return ""
        s = " ".join(s.split())
        return s if len(s) <= n else s[: n - 1] + "…"

    # Canned describer output WITH a fenced estimated-chart-data block.
    _CHART_OUTPUT = (
        "TYPE: line chart.\n\n"
        "EMBEDDED TEXT (verbatim): Title 'Output 1880-1885'; x-axis 'Year'; "
        "y-axis 'Millions of poods'; legend 'Pig iron'.\n\n"
        "STRUCTURE: x-axis Year (1880-1885, linear); y-axis Millions of poods "
        "(0-50, linear).\n\n"
        "DESCRIPTION: A single rising line tracks pig-iron output across six years, "
        "climbing steadily from the lower-left to the upper-right of the plot.\n\n"
        "ANALYSIS: Output roughly doubles over the period, with the steepest gain "
        "between 1883 and 1884; no declines are visible.\n\n"
        "```json\n"
        '{"estimated": true, "axis_x": {"label": "Year", "min": 1880, "max": 1885, '
        '"scale": "linear"}, "axis_y": {"label": "Millions of poods", "min": 0, '
        '"max": 50, "scale": "linear"}, "series": [{"name": "Pig iron", '
        '"points": [[1880, 12], [1882, 20], [1884, 38], [1885, 44]]}], '
        '"legibility": "axis ticks legible; values interpolated between gridlines"}\n'
        "```\n"
    )

    # Canned describer output with NO json block (a plain illustration).
    _FIGURE_OUTPUT = (
        "TYPE: photograph.\n\n"
        "EMBEDDED TEXT (verbatim): caption 'Fig. 2 — The new foundry, 1882'.\n\n"
        "STRUCTURE: a single full-frame photograph; no axes.\n\n"
        "DESCRIPTION: A large brick foundry building stands behind a rail siding; "
        "smoke rises from two chimneys.\n\n"
        "ANALYSIS: No quantitative data are recoverable from this image."
    )

    class _MockServer:
        """Duck-typed stand-in for engine.server.ModelServer (no GPU, no network).

        Alternates between a chart output (with a json data block) and a plain-figure
        output (no json block) so describe_page exercises BOTH branches.
        """

        model = "MOCK"

        def __init__(self) -> None:
            self._n = 0

        def infer(self, image: Path, prompt: str) -> tuple[float]:  # type: ignore[override]
            # signature matches ModelServer.infer(image, prompt) -> (text, secs)
            assert isinstance(image, Path), "infer must receive a pathlib.Path"
            assert "TYPE" in prompt or "figure" in prompt.lower(), "prompt not passed through"
            out = _CHART_OUTPUT if self._n % 2 == 0 else _FIGURE_OUTPUT
            self._n += 1
            return out, 0.01

    # FIGURE_DESC v2 unit checks (CPU, no GPU) ----------------------------- #
    print("=" * 78)
    print("UNIT TEST — figv2: parse_figdesc_v2 / figv2_to_prose / describe_figure_v2")
    print("=" * 78)
    _figv2_obj = {"figure_type": "line",
                  "x_axis": {"label": "Year", "range_min": 1880, "range_max": 1885},
                  "y_axis": {"label": "Output", "units": "poods", "range_min": 0, "range_max": 50},
                  "trend_narrative": "Output roughly doubles over the period.",
                  "data_extractable": True}
    # bare JSON (the prompt's expected output), fenced JSON, and <think>-prefixed all parse:
    assert parse_figdesc_v2(json.dumps(_figv2_obj)) == _figv2_obj
    assert parse_figdesc_v2("```json\n" + json.dumps(_figv2_obj) + "\n```") == _figv2_obj
    assert parse_figdesc_v2("<think>look</think>\n" + json.dumps(_figv2_obj)) == _figv2_obj
    assert parse_figdesc_v2("no json at all") is None
    assert parse_figdesc_v2("{bad,,json}") is None
    prose = figv2_to_prose(_figv2_obj)
    assert "doubles" in prose and "Year" in prose, prose
    assert _FIGDESC_V2_PROMPT_PATH.exists(), "figdesc_v2.txt prompt not copied into engine"

    class _Figv2Mock:
        model = "Qwen3-VL-8B-Instruct"
        def infer(self, image, prompt, max_tokens=1024, extra_samp=None):
            assert "JSON" in prompt or "schema" in prompt.lower(), "figv2 prompt not passed"
            return json.dumps(_figv2_obj), 0.01

    r = describe_figure_v2("x.png", _Figv2Mock(), _load_figdesc_v2_prompt())
    assert r["data"] == _figv2_obj and "doubles" in r["description"], r
    print("  PASS: figv2 parse (bare/fenced/think) + prose synth + describe_figure_v2 + prompt on disk.")

    print("=" * 78)
    print("UNIT TEST — parse_chart_data (good / missing / malformed)")
    print("=" * 78)

    good = parse_chart_data(_CHART_OUTPUT)
    print(f"  good block      -> {type(good).__name__}  "
          f"series={good and len(good.get('series', []))}  estimated={good and good.get('estimated')}")
    assert isinstance(good, dict), "good block should parse to a dict"
    assert good["estimated"] is True, "estimated must be forced True"
    assert good["series"][0]["name"] == "Pig iron"

    none_case = parse_chart_data(_FIGURE_OUTPUT)
    print(f"  no block        -> {none_case!r}")
    assert none_case is None, "a string with no json block must return None"

    malformed = (
        "TYPE: bar chart.\n\nANALYSIS: some prose.\n\n"
        "```json\n{\"estimated\": true, \"series\": [oops not valid json,,}\n```\n"
    )
    bad_case = parse_chart_data(malformed)
    print(f"  malformed block -> {bad_case!r}")
    assert bad_case is None, "malformed JSON must return None (tolerant)"

    # bonus: a valid-JSON block that is NOT chart-shaped must be ignored
    not_chart = "prose\n```json\n{\"hello\": \"world\"}\n```"
    assert parse_chart_data(not_chart) is None, "non-chart JSON must return None"
    print("  PASS: parse_chart_data handles good / missing / malformed / non-chart.")

    print()
    print("=" * 78)
    print("SMOKE TEST — crop_regions + describe_page on the real p0002 figure region")
    print("=" * 78)

    sample = Path(__import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "Processing", "sample_doc"))
    if not sample.exists():
        print(f"  SKIP: sample assessment not found at {sample}")
        raise SystemExit(0)

    pa = PageAssessment.from_dict(json.loads(sample.read_text(encoding="utf-8")))
    n_fig = sum(1 for r in pa.regions if (r.cls or "").lower() in FIGURE_CLASSES)
    print(f"  assessment: page_idx={pa.page_idx}  image={pa.image_path}")
    print(f"  page {pa.width}x{pa.height}px @ {pa.dpi}dpi  "
          f"regions={len(pa.regions)}  figure-class regions={n_fig}")
    assert n_fig > 0, "expected at least one figure-class region on p0002"

    tmp_dir = Path(tempfile.mkdtemp(prefix="hopper_describe_smoke_"))
    print(f"  crops -> {tmp_dir}")

    # --- crop_regions ---
    crops = crop_regions(pa, tmp_dir)
    print(f"  crop_regions -> {len(crops)} crop(s):")
    for ridx, region, cpath in crops:
        exists = Path(cpath).exists()
        size = Path(cpath).stat().st_size if exists else 0
        print(f"     region#{ridx} cls={region.cls!r}  {Path(cpath).name}  "
              f"exists={exists}  {size}B")
        assert exists, f"crop file missing: {cpath}"
        assert size > 0, f"crop file empty: {cpath}"
    assert len(crops) == n_fig, "one crop per figure-class region expected"

    # --- describe_page (mock alternates chart / figure) ---
    blocks = describe_page(pa, _MockServer(), tmp_dir)
    print(f"\n  describe_page -> {len(blocks)} block(s):")
    assert len(blocks) == n_fig, "one block per figure-class region expected"

    saw_chart = saw_figure = False
    for b in blocks:
        print(f"     type={b.type!r:7} estimated={b.estimated!s:5} "
              f"model={b.model!r} bbox={b.bbox}")
        print(f"            image_path={Path(b.image_path).name!r}")
        print(f"            description={_snippet(b.description, 78)!r}")
        print(f"            data={'<dict>' if b.data else None}"
              + (f" series={len(b.data.get('series', []))}" if b.data else ""))
        # bbox must be normalized to 0-1000
        assert all(0.0 <= c <= 1000.0 for c in b.bbox), f"bbox not normalized: {b.bbox}"
        assert b.page_idx == pa.page_idx
        assert b.model == "MOCK"
        assert b.image_path and Path(b.image_path).exists()
        # description must NOT still contain a raw json fence
        assert "```json" not in (b.description or ""), "json block not stripped from prose"
        if b.type == "chart":
            saw_chart = True
            assert b.estimated is True, "chart block must be flagged estimated"
            assert isinstance(b.data, dict), "chart block must carry a data dict"
            assert b.data["estimated"] is True
        else:
            saw_figure = True
            assert b.type == "figure"
            assert b.data is None, "figure block must have data=None"
            assert b.estimated is False

    assert saw_chart, "mock should have produced at least one chart block"
    assert saw_figure, "mock should have produced at least one figure block"
    print("\n  PASS: crop file(s) written; one block per figure region; chart branch "
          "-> type='chart'/estimated/data-dict; figure branch -> type='figure'/data=None; "
          "bboxes normalized; json stripped from prose.")

    print("\nALL SMOKE TESTS PASSED.")
