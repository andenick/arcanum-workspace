"""Hopper Line — shared data contracts.

Every station produces/consumes these dataclasses. They are the single source of
truth that the parallel module implementations build against. Keep them stable;
changing a field here ripples through intake/assess/dispatch/extract/describe/assemble.

Coordinate convention: all bboxes are [x0, y0, x1, y1] in PIXELS of the rendered
page image at the page's `dpi`. The output `ContentBlock.bbox` is additionally
normalized to 0-1000 (MinerU convention) by the assemble stage.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any, Optional


# ---- canonical content-type vocabulary (used by layout classes and output blocks) ----
CONTENT_TYPES = (
    "text", "title", "list", "table", "figure", "chart", "equation",
    "caption", "header", "footer", "page_number", "footnote", "code", "image",
)


@dataclass
class Region:
    """A localized region on a page, from the layout model."""
    cls: str                      # one of CONTENT_TYPES
    bbox: list[float]             # [x0,y0,x1,y1] pixels
    conf: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PageAssessment:
    """The assessor's per-page work-order seed (Station 2 output)."""
    page_idx: int
    width: int                    # page image width px
    height: int                   # page image height px
    dpi: int
    is_scanned: bool
    has_text_layer: bool
    embedded_text: Optional[str]  # PyMuPDF text if digital-native, else None
    languages: list[dict]         # [{"lang":"ru","conf":0.97}, ...] ranked
    columns: int
    reading_order: list[int]      # indices into `regions`, in reading order
    regions: list[Region]
    has_tables: bool
    has_equations: bool
    has_figures: bool
    page_number_guess: Optional[str]
    image_path: Optional[str] = None       # rendered page PNG/JPEG
    assessor_versions: dict = field(default_factory=dict)  # {"layout":"...","lang":"..."}

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def from_dict(d: dict) -> "PageAssessment":
        d = dict(d)
        d["regions"] = [Region(**r) for r in d.get("regions", [])]
        return PageAssessment(**d)


@dataclass
class WorkOrder:
    """Dispatcher output (Station 3): how to extract this page."""
    page_idx: int
    route: str                    # "embedded_text" | "default" | "table" | "equation" | "cyrillic" | "scan" | ...
    model: str                    # model id to run (engine roster name)
    prompt_id: str                # prompt id from Inference_Scripts/prompts
    dpi: int                      # render DPI for this page (assessor may bump for tables)
    engine: str = "llama.cpp"     # "llama.cpp" | "vllm"
    runtime: str = "llama.cpp"    # "llama.cpp" | "native" — how the model is HOSTED
                                  # (llama.cpp GGUF server vs a native transformers model).
                                  # Additive; defaults to "llama.cpp" so existing routes are unchanged.
    region_idxs: Optional[list[int]] = None   # if region-routing (Option B), which regions
    describe_figures: bool = False            # send figure crops to the describer station
    #: region-aware OUTPUT-token cap for this page's server.infer(...) call.
    #: ``None`` (default) preserves the legacy behaviour exactly: extract.py calls
    #: ``server.infer(image, prompt)`` with NO max_tokens, so the server's own 4096 default applies.
    #: When dispatch sets it (table/structural -> max_tokens_table>=24576, text -> max_tokens_text),
    #: extract.py forwards it so large tables are no longer silently truncated at 4096 output tokens.
    max_tokens: Optional[int] = None
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ContentBlock:
    """One typed, reading-ordered block of extracted content (the authoritative
    per-page output — MinerU `content_list` shape). Tables carry `cells`/`html`;
    equations carry `latex`; figures/charts carry `description`+`image_path`(+`data`)."""
    type: str                     # one of CONTENT_TYPES
    page_idx: int
    bbox: list[float]             # normalized 0-1000
    text: Optional[str] = None
    text_level: int = 0           # 0 body, 1 h1, 2 h2, ...
    latex: Optional[str] = None
    html: Optional[str] = None
    cells: Optional[list] = None
    description: Optional[str] = None     # figure/chart description (HDARP-style)
    image_path: Optional[str] = None      # saved figure crop
    data: Optional[dict] = None           # chart->data (MODEL-ESTIMATED, flagged)
    estimated: bool = False               # True if `data` is model-estimated
    score: float = 1.0
    model: str = ""
    lang: Optional[str] = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class DocManifest:
    """Document-level provenance + table-of-contents (one per PDF)."""
    doc_id: str
    source_name: str
    md5: str
    page_count: int
    date_in: str
    languages: list[dict] = field(default_factory=list)
    classification: str = ""               # yearbook|academic|census|directory|...
    born_digital_fraction: float = 0.0
    page_images: list[str] = field(default_factory=list)
    pipeline: str = ""                     # which pipeline option ran (A/B/C)
    models_used: dict = field(default_factory=dict)   # {stage: model}
    status: str = "PENDING"
    artifacts: dict = field(default_factory=dict)      # pointers: content_list, markdown, tables, figures
    stats: dict = field(default_factory=dict)          # n_tables, n_equations, n_figures, ...

    def to_dict(self) -> dict:
        return asdict(self)


def dumps(obj: Any) -> str:
    """JSON-dump any contract object (or list of them)."""
    def enc(o):
        if hasattr(o, "to_dict"):
            return o.to_dict()
        raise TypeError(type(o))
    return json.dumps(obj, default=enc, ensure_ascii=False, indent=2)
