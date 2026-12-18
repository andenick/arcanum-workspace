"""PP-DocLayout-plus-L runner — graceful-degrade wrapper (B-T2 borrow).

Wraps PaddleOCR's ``LayoutDetection(model_name='PP-DocLayout_plus-L')`` behind a
small, stable interface that returns normalized ``{label, bbox, score}`` dicts
(bbox in source-image pixels). PP-DocLayout-plus-L is the Apache-2.0 layout model
whose value to us is its *fine-grained* class taxonomy: it emits ``footnote``,
``header``, ``footer``, ``aside_text`` (sidebar), ``chart``, ``formula``, ``seal``
and more as DISTINCT classes — exactly the routing signal the rest of the pipeline
(XY-Cut++ footnote anchoring, equation routing, chart describer) needs.

Two-mode design:

* **paddle present** — if ``paddleocr`` + ``paddlepaddle`` import, the wrapper
  loads the model once (model-load-once) and runs detection in-process.
* **paddle absent** (our ``.venv`` today) — the wrapper still imports and exposes
  the full interface, but :meth:`detect` raises :class:`PaddleUnavailable` with the
  documented install path, and :data:`STATUS` records ``needs-paddle``. This is so
  downstream code can program against the interface now and the class taxonomy /
  routing map are usable for tests without paddle installed.

Paddle is heavy (and on this box must live in an ISOLATED venv — installing it
into ``.venv-gpu`` corrupts the torch/numpy stack, per the layout adapter). So we
DO NOT auto-install it; we document the path and degrade.
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from typing import Optional, Sequence

# ---------------------------------------------------------------------------
# Availability probe (no import side effects).
# ---------------------------------------------------------------------------
def _paddle_importable() -> bool:
    """True if both ``paddleocr`` and ``paddle`` appear importable (no import)."""
    return (
        importlib.util.find_spec("paddleocr") is not None
        and importlib.util.find_spec("paddle") is not None
    )


PADDLE_AVAILABLE = _paddle_importable()

#: Human-readable build status for STATUS.md / programmatic checks.
STATUS = "portable-now" if PADDLE_AVAILABLE else "needs-paddle"

#: The documented install path (NOT executed automatically — paddle is heavy and
#: must be isolated from the torch venv).
INSTALL_NOTE = r"""PP-DocLayout-plus-L requires paddleocr + paddlepaddle, which are
heavy and MUST be installed in an ISOLATED venv (never into .venv-gpu — paddle
downgrades numpy and pins opencv, corrupting the GPU torch stack).

    # one-time, in a dedicated CPU venv:
    py -m venv $HOPPER_HOME/.venv-paddle
    .venv-paddle\Scripts\python -m pip install --upgrade pip
    .venv-paddle\Scripts\python -m pip install paddlepaddle paddleocr

The model weight (PP-DocLayout_plus-L) downloads on first use to PADDLE_PDX_CACHE_HOME.
For production this should run out-of-process via a worker (see hopperline
assess/layout.py PPDocLayout backend) so paddle never enters the torch process.
"""


# ===========================================================================
# Class taxonomy + routing map.
# ===========================================================================
#: PP-DocLayout_plus-L native label list (mirrors the hopperline layout adapter's
#: documented label set). NOTE: Phase-A findings flag a "11-vs-20-vs-23" class-id
#: ambiguity across PaddleX configs — VERIFY this list against the SHIPPED
#: inference.yml when paddle is installed before trusting class-id ordering. The
#: label->canonical mapping below is order-independent (keyed by name), so a
#: count mismatch only affects any id-based code (none here).
PPDOCLAYOUT_LABELS: tuple[str, ...] = (
    "paragraph_title", "image", "text", "number", "abstract", "content",
    "figure_title", "formula", "table", "reference", "doc_title", "footnote",
    "header", "algorithm", "footer", "seal", "chart", "formula_number",
    "aside_text", "reference_content",
)

#: Canonical content-type vocabulary (mirrors hopperline.schema.CONTENT_TYPES).
CONTENT_TYPES: tuple[str, ...] = (
    "text", "title", "list", "table", "figure", "chart", "equation",
    "caption", "header", "footer", "page_number", "footnote", "code", "image",
)

#: Fine-grained PP-DocLayout label -> canonical content type. Identical to the
#: hopperline layout adapter's PPDOCLAYOUT_CLASS_MAP so the two stay in lockstep.
LABEL_MAP: dict[str, str] = {
    "doc_title": "title",
    "paragraph_title": "title",
    "figure_title": "caption",
    "text": "text",
    "abstract": "text",
    "content": "text",
    "reference": "text",
    "reference_content": "text",
    "aside_text": "text",        # sidebar/marginalia (see ROUTING_HINTS)
    "algorithm": "code",
    "number": "page_number",
    "formula_number": "page_number",
    "header": "header",
    "footer": "footer",
    "footnote": "footnote",
    "table": "table",
    "image": "image",
    "figure": "figure",
    "chart": "chart",
    "seal": "figure",
    "formula": "equation",
}

assert set(LABEL_MAP.values()) <= set(CONTENT_TYPES), "LABEL_MAP drifted from CONTENT_TYPES"

#: Routing hints for the rest of the pipeline. Maps the fine-grained native label
#: to a downstream routing intent. This is the payoff of PP-DocLayout-plus: the
#: distinctions DocLayout-YOLO collapses (footnote vs body, sidebar vs body,
#: chart vs figure) are preserved here for the XY-Cut++ anchoring hooks and the
#: per-type extract routing.
ROUTING_HINTS: dict[str, str] = {
    "footnote": "anchor_end_of_section",   # XY-Cut++ footnote sink
    "aside_text": "sidebar",               # XY-Cut++ sidebar placement
    "header": "page_furniture",
    "footer": "page_furniture",
    "number": "page_furniture",
    "formula_number": "page_furniture",
    "formula": "equation_route",           # -> math champion
    "chart": "chart_route",                # -> chart describer (chart->data)
    "table": "table_route",                # -> table champion
    "image": "describe_route",
    "figure": "describe_route",
    "seal": "describe_route",
}


class PaddleUnavailable(RuntimeError):
    """Raised when detection is attempted without paddle installed."""


@dataclass
class LayoutResult:
    """One detected region: ``{label, bbox, score}`` + routing metadata.

    Attributes:
        label: canonical content type (from :data:`LABEL_MAP`).
        bbox: ``[x0, y0, x1, y1]`` in source-image pixels.
        score: detector confidence in ``[0,1]``.
        native_label: the raw PP-DocLayout label (preserved for routing hints).
        route: routing hint from :data:`ROUTING_HINTS`, or ``""``.
    """

    label: str
    bbox: list[float]
    score: float
    native_label: str = ""
    route: str = ""

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "bbox": self.bbox,
            "score": self.score,
            "native_label": self.native_label,
            "route": self.route,
        }


class PPDocLayoutRunner:
    """PP-DocLayout-plus-L wrapper (in-process if paddle present, else stub).

    Args:
        model_name: PP-DocLayout model name (default ``PP-DocLayout_plus-L``).
        device: paddle device string (e.g. ``"cpu"``, ``"gpu"``); paddle picks a
            sensible default if ``None``.
        threshold: detection score threshold.

    The heavy model is loaded once on first :meth:`detect` (lazy model-load-once)
    so merely constructing the runner is cheap and never imports paddle.
    """

    name = "pp_doclayout_plus_l"

    def __init__(
        self,
        model_name: str = "PP-DocLayout_plus-L",
        device: Optional[str] = None,
        threshold: float = 0.5,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.threshold = float(threshold)
        self.available = PADDLE_AVAILABLE
        self._model = None  # lazy
        self.version = model_name

    # --- map helpers (usable without paddle) ---
    @staticmethod
    def map_label(native_label: str) -> Optional[str]:
        """Fold a native PP-DocLayout label to a canonical content type."""
        return LABEL_MAP.get(native_label)

    @staticmethod
    def route_for(native_label: str) -> str:
        """Routing hint for a native label (``""`` if none)."""
        return ROUTING_HINTS.get(native_label, "")

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        if not self.available:
            raise PaddleUnavailable(
                "paddleocr/paddlepaddle not importable in this environment "
                f"(STATUS={STATUS}). Install path:\n{INSTALL_NOTE}"
            )
        from paddleocr import LayoutDetection  # local import — heavy

        kw: dict = {"model_name": self.model_name}
        if self.device is not None:
            kw["device"] = self.device
        self._model = LayoutDetection(**kw)

    def detect(self, image_path: str) -> list[LayoutResult]:
        """Detect layout regions on ``image_path``; return normalized results.

        Raises:
            PaddleUnavailable: if paddle is not installed in this environment.
        """
        self._ensure_model()
        raw = self._model.predict(image_path, batch_size=1)  # type: ignore[union-attr]
        results: list[LayoutResult] = []
        # paddleocr 3.x returns an iterable of result objects; each has .boxes
        # with [{'label','coordinate'/'bbox','score'}, ...].
        for page in raw:
            boxes = self._extract_boxes(page)
            for item in boxes:
                native = item.get("label", "")
                mapped = LABEL_MAP.get(native)
                if mapped is None:
                    continue
                bbox = item.get("coordinate") or item.get("bbox") or []
                if len(bbox) != 4:
                    continue
                score = float(item.get("score", 1.0))
                if score < self.threshold:
                    continue
                results.append(
                    LayoutResult(
                        label=mapped,
                        bbox=[float(v) for v in bbox],
                        score=score,
                        native_label=native,
                        route=ROUTING_HINTS.get(native, ""),
                    )
                )
        return results

    @staticmethod
    def _extract_boxes(page: object) -> Sequence[dict]:
        """Best-effort extraction of the box list from a paddleocr result object.

        paddleocr's result shape has shifted across 3.x versions; try the common
        accessors. Returns a list of ``{label, coordinate/bbox, score}`` dicts.
        """
        # dict-like result (json export)
        if isinstance(page, dict):
            for key in ("boxes", "layout_det_res", "res"):
                if key in page:
                    val = page[key]
                    if isinstance(val, dict) and "boxes" in val:
                        return val["boxes"]
                    if isinstance(val, list):
                        return val
            return []
        # object with .json / .boxes
        for attr in ("boxes",):
            if hasattr(page, attr):
                return getattr(page, attr)
        if hasattr(page, "json"):
            j = page.json
            if isinstance(j, dict):
                return PPDocLayoutRunner._extract_boxes(j)
        return []


if __name__ == "__main__":
    print(f"PP-DocLayout-plus-L runner — STATUS: {STATUS}")
    print(f"paddle available: {PADDLE_AVAILABLE}")
    print(f"native labels ({len(PPDOCLAYOUT_LABELS)}):", ", ".join(PPDOCLAYOUT_LABELS))
    print("\nfine-grained routing examples:")
    for lbl in ("footnote", "aside_text", "formula", "chart", "header"):
        print(f"  {lbl:14s} -> label={PPDocLayoutRunner.map_label(lbl):10s} "
              f"route={PPDocLayoutRunner.route_for(lbl)}")
    if not PADDLE_AVAILABLE:
        runner = PPDocLayoutRunner()
        try:
            runner.detect("nonexistent.png")
        except PaddleUnavailable as exc:
            print("\n[expected] detect() raised PaddleUnavailable (paddle not installed).")
