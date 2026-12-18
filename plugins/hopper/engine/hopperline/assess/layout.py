"""Hopper Line — Station 2 layout-detection adapter (swappable).

This module localizes typed regions on a rendered page image. It exposes a small,
backend-agnostic interface so the Hopper *battery* can race competing layout
detectors against one another and pick a winner without the rest of the line
caring which detector ran.

Contract
--------
Every backend's ``detect`` returns ``list[schema.Region]`` where:
- ``Region.cls``  is one of ``schema.CONTENT_TYPES``,
- ``Region.bbox`` is ``[x0, y0, x1, y1]`` in **pixels** of the page image
  (original image resolution, NOT the model's internal resize),
- ``Region.conf`` is the detector's confidence in ``[0, 1]``.

Backends
--------
- ``DocLayoutYOLO`` : WORKING — DocLayout-YOLO (DocStructBench weight) via
  ``doclayout_yolo``. CPU by default (P1 is CPU-only). Weights load once in
  ``__init__`` (model-load-once pattern).
- ``PPDocLayout``   : WORKING (out-of-process) — PaddleOCR PP-DocLayout_plus-L,
  the Apache-2.0-licensed alternative with a richer region set (incl. a dedicated
  ``formula`` class). Runs via a subprocess bridge to an ISOLATED paddle venv
  (``.venv-paddle``) so paddle is never imported into the torch venv. Backend key
  ``"ppdoclayout"`` (alias ``"pp_doclayout"``).

Use ``get_backend(name, **kw)`` to construct a backend by name.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING

from hopperline.schema import Region, CONTENT_TYPES

if TYPE_CHECKING:  # heavy / optional deps — only for type checkers, never at runtime
    pass


# ---------------------------------------------------------------------------
# DocLayout-YOLO DocStructBench class -> Hopper CONTENT_TYPES mapping
# ---------------------------------------------------------------------------
# The DocStructBench weight emits these 10 native classes (model.names):
#   0 title            1 plain text      2 abandon         3 figure
#   4 figure_caption   5 table           6 table_caption   7 table_footnote
#   8 isolate_formula  9 formula_caption
#
# We fold them onto the canonical Hopper vocabulary (schema.CONTENT_TYPES):
#   title           -> "title"
#   plain text       -> "text"
#   abandon          -> "header"      (DocStructBench "abandon" = page furniture:
#                                       running heads/feet, page numbers, marginalia.
#                                       Bucketed to "header"; the triage station's
#                                       page_number_guess refines page numbers later.)
#   figure           -> "figure"
#   figure_caption   -> "caption"
#   table            -> "table"
#   table_caption    -> "caption"
#   table_footnote   -> "footnote"
#   isolate_formula  -> "equation"
#   formula_caption  -> "caption"
#
# CONTENT_TYPES the model never emits (list, chart, page_number, code, image)
# are left for other stations (triage, reading-order, downstream extract) to
# infer; this adapter only reports what the layout detector can see.
DOCLAYOUT_CLASS_MAP: dict[str, str] = {
    "title": "title",
    "plain text": "text",
    "abandon": "header",
    "figure": "figure",
    "figure_caption": "caption",
    "table": "table",
    "table_caption": "caption",
    "table_footnote": "footnote",
    "isolate_formula": "equation",
    "formula_caption": "caption",
}

# fail fast if the mapping ever drifts away from the canonical vocabulary
assert set(DOCLAYOUT_CLASS_MAP.values()) <= set(CONTENT_TYPES), (
    "DOCLAYOUT_CLASS_MAP targets a class not in schema.CONTENT_TYPES"
)


class LayoutBackend(ABC):
    """Abstract layout-detection backend.

    A backend localizes typed regions on a single page image and returns them as
    ``schema.Region`` objects (pixel bboxes, canonical class names). Implementations
    should load any heavy model weights once in ``__init__`` (model-load-once) and
    keep ``detect`` cheap to call per page.
    """

    #: short backend identifier (used by the battery / manifest)
    name: str = "layout-backend"
    #: backend version string (model + weight identity where applicable)
    version: str = "0"

    @abstractmethod
    def detect(self, image_path: str) -> list[Region]:
        """Detect layout regions on the page image at ``image_path``.

        Args:
            image_path: filesystem path to a rendered page image (PNG/JPEG).

        Returns:
            Regions with pixel bboxes and ``schema.CONTENT_TYPES`` classes,
            ordered as the detector returns them (reading order is recovered
            later by ``assess.readingorder``).
        """
        raise NotImplementedError

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"<{type(self).__name__} name={self.name!r} version={self.version!r}>"


class DocLayoutYOLO(LayoutBackend):
    """DocLayout-YOLO backend (DocStructBench weight) via ``doclayout_yolo``.

    Loads the cached DocStructBench weight once on construction and reuses the
    in-memory model for every ``detect`` call. CPU by default; pass
    ``device='cuda'`` (or an index) to use the GPU.

    Args:
        device: torch device passed to ``YOLOv10.predict`` (default ``"cpu"``).
        conf: detection confidence threshold (default ``0.2``).
        imgsz: inference image size; the DocStructBench weight is trained at 1024.
        weight_path: optional explicit path to a ``.pt`` weight; if omitted the
            DocStructBench weight is fetched from the HF cache via
            ``huggingface_hub.hf_hub_download`` (already cached locally).
    """

    name = "doclayout_yolo"

    _HF_REPO = "juliozhao/DocLayout-YOLO-DocStructBench"
    _HF_FILE = "doclayout_yolo_docstructbench_imgsz1024.pt"

    def __init__(
        self,
        device: str = "cpu",
        conf: float = 0.2,
        imgsz: int = 1024,
        weight_path: str | Path | None = None,
    ) -> None:
        # Imports are local so that merely importing this module (e.g. to reach
        # the abstract base or the stub backend) does not require the heavy dep.
        from huggingface_hub import hf_hub_download
        from doclayout_yolo import YOLOv10

        self.device = device
        self.conf = conf
        self.imgsz = imgsz

        if weight_path is None:
            weight_path = hf_hub_download(self._HF_REPO, self._HF_FILE)
        self.weight_path = str(weight_path)

        # model-load-once: weights are read here and held for the backend lifetime
        self._model = YOLOv10(self.weight_path)
        # native class-index -> name map straight from the loaded weight
        self._names: dict[int, str] = dict(self._model.names)
        self.version = f"docstructbench-imgsz{self.imgsz}"

    def detect(self, image_path: str) -> list[Region]:
        """Run DocLayout-YOLO on one page image and map detections to Regions.

        Bboxes come back in the original image's pixel coordinates (the model
        rescales internally and reports in source resolution), which is exactly
        the ``schema.Region`` pixel convention.
        """
        results = self._model.predict(
            str(image_path),
            imgsz=self.imgsz,
            conf=self.conf,
            device=self.device,
            verbose=False,
        )
        if not results:
            return []

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return []

        # Pull tensors to plain Python once (cheap; avoids per-row tensor ops).
        xyxy = boxes.xyxy.tolist()
        cls_idx = boxes.cls.tolist()
        confs = boxes.conf.tolist()

        regions: list[Region] = []
        for (x0, y0, x1, y1), ci, cf in zip(xyxy, cls_idx, confs):
            native = self._names.get(int(ci))
            if native is None:
                continue  # defensive: unknown class index from an unexpected weight
            mapped = DOCLAYOUT_CLASS_MAP.get(native)
            if mapped is None:
                continue  # native class we deliberately do not surface
            regions.append(
                Region(
                    cls=mapped,
                    bbox=[float(x0), float(y0), float(x1), float(y1)],
                    conf=float(cf),
                )
            )
        return regions


# ---------------------------------------------------------------------------
# PP-DocLayout_plus-L label -> Hopper CONTENT_TYPES mapping
# ---------------------------------------------------------------------------
# PP-DocLayout_plus-L (paddlex inference.yml label_list, 23 classes) emits:
#   paragraph_title, image, text, number, abstract, content, figure_title,
#   formula, table, reference, doc_title, footnote, header, algorithm, footer,
#   seal, chart, formula_number, aside_text, reference_content
#
# Folded onto the canonical Hopper vocabulary (schema.CONTENT_TYPES). The key win
# over DocLayout-YOLO is a dedicated `formula` class -> "equation", which finally
# activates MODE B's equation routing (pipelines/_common._EQUATION_CLASSES).
PPDOCLAYOUT_CLASS_MAP: dict[str, str] = {
    "doc_title": "title",
    "paragraph_title": "title",
    "figure_title": "caption",
    "text": "text",
    "abstract": "text",
    "content": "text",          # PP-DocLayout "content" = a body-text content block
    "reference": "text",
    "reference_content": "text",
    "aside_text": "text",
    "algorithm": "code",
    "number": "page_number",     # standalone page/section numbers
    "formula_number": "page_number",
    "header": "header",
    "footer": "footer",
    "footnote": "footnote",
    "table": "table",
    "image": "image",
    "figure": "figure",
    "chart": "chart",
    "seal": "figure",            # seals/stamps are pictorial -> describer route
    "formula": "equation",       # <-- the unlock: routes equations to the math champion
}

# fail fast if the mapping ever drifts away from the canonical vocabulary
assert set(PPDOCLAYOUT_CLASS_MAP.values()) <= set(CONTENT_TYPES), (
    "PPDOCLAYOUT_CLASS_MAP targets a class not in schema.CONTENT_TYPES"
)


class PPDocLayout(LayoutBackend):
    """PaddleOCR PP-DocLayout backend via an isolated-venv subprocess bridge.

    PP-DocLayout is the Apache-2.0-licensed layout detector with a much richer
    region vocabulary than DocLayout-YOLO — crucially a dedicated ``formula``
    class (mapped to Hopper ``equation``), which lets MODE B's per-type equation
    routing finally fire.

    **Isolation contract (do not break):** ``paddlepaddle``/``paddleocr`` must
    NEVER be imported into the torch venv (``.venv-gpu``) — installing paddle
    there downgrades numpy and pins opencv, corrupting the GPU stack. So this
    backend shells out to a worker script (:data:`_DEFAULT_WORKER`) running under
    a SEPARATE paddle-only venv (:data:`_DEFAULT_PADDLE_PY`), passes it the image
    path, and parses the worker's JSON ``[{label, bbox, score}, ...]`` (pixel
    coords) back into :class:`~hopperline.schema.Region` objects. No paddle import
    ever happens in this (torch) process.

    A subprocess is spawned per ``detect`` call. The paddle model is cached on the
    worker side; per-call overhead is the python+paddle import + model load
    (~3-5 s warm, model files already on disk). That is fine for the few-page
    Mode-B re-race; for production throughput a persistent worker daemon would
    amortize the load (noted, not built here).

    Args:
        paddle_python: path to the paddle venv's python.exe (default
            ``.venv-paddle``). Override for a relocated venv.
        worker: path to ``ppdoclayout_worker.py`` (default ``$HOPPER_HOME\\_runtime``).
        model_name: PP-DocLayout model (default ``PP-DocLayout_plus-L``).
        cache_home: paddle model cache dir (default ``$HOPPER_HOME\\_models\\paddle``).
        timeout: per-call subprocess timeout in seconds.
    """

    name = "ppdoclayout"

    _DEFAULT_PADDLE_PY = __import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), ".venv-paddle", "Scripts", "python.exe")
    _DEFAULT_WORKER = __import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "_runtime", "ppdoclayout_worker.py")
    _DEFAULT_CACHE = __import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "_models", "paddle")

    def __init__(
        self,
        paddle_python: str | Path | None = None,
        worker: str | Path | None = None,
        model_name: str = "PP-DocLayout_plus-L",
        cache_home: str | Path | None = None,
        timeout: float = 300.0,
        **_ignored: object,
    ) -> None:
        self.paddle_python = str(paddle_python or self._DEFAULT_PADDLE_PY)
        self.worker = str(worker or self._DEFAULT_WORKER)
        self.model_name = str(model_name)
        self.cache_home = str(cache_home or self._DEFAULT_CACHE)
        self.timeout = float(timeout)
        self.version = self.model_name

        if not Path(self.paddle_python).exists():
            raise NotImplementedError(
                f"PPDocLayout: paddle venv python not found at {self.paddle_python}. "
                "Create .venv-paddle (CPU paddlepaddle + paddleocr) — do NOT install "
                "paddle into .venv-gpu. Falling back: use get_backend('doclayout_yolo')."
            )
        if not Path(self.worker).exists():
            raise NotImplementedError(
                f"PPDocLayout: worker script not found at {self.worker}."
            )

    def detect(self, image_path: str) -> list[Region]:
        """Run PP-DocLayout (out-of-process) on one page image; map to Regions.

        Spawns the paddle-venv worker, parses its JSON, and folds each PP-DocLayout
        label onto :data:`PPDOCLAYOUT_CLASS_MAP`. Unknown labels are skipped. Bboxes
        come back in source-image pixel coords (PP-DocLayout's native convention),
        matching the :class:`~hopperline.schema.Region` pixel contract.
        """
        env = dict(os.environ)
        env["PADDLE_PDX_CACHE_HOME"] = self.cache_home
        env["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
        env["HOPPER_PPDOC_MODEL"] = self.model_name
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        proc = subprocess.run(
            [self.paddle_python, self.worker, str(image_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=self.timeout,
        )
        if not proc.stdout.strip():
            raise RuntimeError(
                f"PPDocLayout worker produced no output (rc={proc.returncode}). "
                f"stderr tail: {proc.stderr[-400:]!r}"
            )
        try:
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"PPDocLayout worker emitted non-JSON: {proc.stdout[-400:]!r}"
            ) from exc
        if not payload.get("ok"):
            raise RuntimeError(f"PPDocLayout worker error: {payload.get('error')}")

        regions: list[Region] = []
        for item in payload.get("regions", []):
            native = item.get("label")
            mapped = PPDOCLAYOUT_CLASS_MAP.get(native)
            if mapped is None:
                continue  # native label we deliberately do not surface
            bbox = item.get("bbox") or []
            if len(bbox) != 4:
                continue
            regions.append(
                Region(
                    cls=mapped,
                    bbox=[float(v) for v in bbox],
                    conf=float(item.get("score", 1.0)),
                )
            )
        return regions


# ---------------------------------------------------------------------------
# factory
# ---------------------------------------------------------------------------
_BACKENDS: dict[str, type[LayoutBackend]] = {
    "doclayout_yolo": DocLayoutYOLO,
    "ppdoclayout": PPDocLayout,
    "pp_doclayout": PPDocLayout,   # alias (back-compat with the former stub key)
}

# P3.2 (PHASE 3, default-OFF) — persistent layout-daemon backend keys. Resolved LAZILY in
# get_backend so the throughput import (which imports PPDocLayout/Region) never loads on the
# default doclayout_yolo / ppdoclayout paths. Behaviour for the two existing keys is byte-
# identical; the daemon keys exist only when a caller explicitly asks (layout_daemon=True ->
# cli/orchestrator maps the backend to "ppdoclayout_daemon"). ROLLBACK: never request a
# *_daemon key (config.layout_daemon=False).
_DAEMON_BACKEND_KEYS = frozenset({"ppdoclayout_daemon", "pp_doclayout_daemon"})


def get_backend(name: str = "doclayout_yolo", **kw: object) -> LayoutBackend:
    """Construct a layout backend by name.

    Args:
        name: backend key — ``"doclayout_yolo"`` (default, working), ``"ppdoclayout"``
            (per-call subprocess), or ``"ppdoclayout_daemon"`` (P3.2 persistent worker,
            default-OFF; opt-in via ``config.layout_daemon``).
        **kw: forwarded to the backend constructor (e.g. ``device``, ``conf``).

    Returns:
        An initialized :class:`LayoutBackend`.

    Raises:
        ValueError: if ``name`` is not a registered backend.
    """
    if name in _DAEMON_BACKEND_KEYS:
        # lazy import — keeps the daemon code (and its imports) off the default paths.
        from hopperline.throughput.layout_daemon import PPDocLayoutDaemon
        return PPDocLayoutDaemon(**kw)  # type: ignore[arg-type]
    try:
        cls = _BACKENDS[name]
    except KeyError:
        raise ValueError(
            f"unknown layout backend {name!r}; available: "
            f"{sorted(set(_BACKENDS) | _DAEMON_BACKEND_KEYS)}"
        ) from None
    return cls(**kw)  # type: ignore[arg-type]


if __name__ == "__main__":
    import glob

    img_dir = __import__("os").path.join((__import__("os").environ.get("HOPPER_HOME") or __import__("os").path.expanduser("~/hopper")), "sample_images")
    pngs = sorted(glob.glob(str(Path(img_dir) / "*.png")))
    if not pngs:
        raise SystemExit(f"no .png page images found under {img_dir}")
    sample = pngs[0]
    print(f"[smoke] sample image: {sample}")

    t0 = time.time()
    backend = get_backend("doclayout_yolo", device="cpu")
    print(f"[smoke] backend={backend.name} version={backend.version} "
          f"(load {time.time() - t0:.2f}s)")

    t1 = time.time()
    regions = backend.detect(sample)
    dt = time.time() - t1
    print(f"[smoke] detected {len(regions)} region(s) in {dt:.2f}s (CPU):")
    for i, r in enumerate(regions):
        bbox = [round(v, 1) for v in r.bbox]
        print(f"  [{i:2d}] cls={r.cls:<10} conf={r.conf:.3f} bbox={bbox}")

    # sanity: every region must use the canonical vocabulary
    bad = [r.cls for r in regions if r.cls not in CONTENT_TYPES]
    assert not bad, f"non-canonical region classes emitted: {bad}"
    print("[smoke] OK — all region classes are in schema.CONTENT_TYPES")
