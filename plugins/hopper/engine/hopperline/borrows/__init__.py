"""Hopper Line — architecture borrows (B-T2), engine-owned copies.

These four modules are PORTABLE ports of upstream document-AI machinery, vendored
into the engine so ``hopperline`` imports them by package path with NO cross-dir
``sys.path`` hacks. They are wired into the line ADDITIVELY and DEFAULT-OFF — see
the engine documentation for the toggles and the gold battery that
must validate each one before it becomes a default.

Provenance: copied verbatim from
the architecture-borrows research tree (46 tests passing). The copies here are the single source of
truth FOR THE ENGINE; refresh from research only with a deliberate re-vendor.

Portable-now (no GPU, no paddle):
  * :mod:`hopperline.borrows.xycut_pp` — XY-Cut++ reading order (numpy only).
  * :mod:`hopperline.borrows.mineru_crop` — coarse-to-fine crop geometry (PIL+numpy).
  * :mod:`hopperline.borrows.retry_queue` — olmOCR retry ladder + WorkQueue (stdlib).

Needs-paddle (interface + taxonomy usable now; ``detect()`` requires an isolated
paddle venv — NOT wired at runtime here):
  * :mod:`hopperline.borrows.pp_doclayout` — PP-DocLayout-plus-L runner + LABEL_MAP
    + ROUTING_HINTS. The live paddle path stays in ``hopperline.assess.layout``
    (out-of-process subprocess bridge); this module is the documented interface only.
"""
from __future__ import annotations

# Re-export the portable public APIs at the package level for convenience. These
# imports are dependency-light (numpy / PIL / stdlib) and never touch a GPU.
from .xycut_pp import LayoutBlock, order_from_boxes, xycut_order
from .mineru_crop import (
    CropSpec,
    coarse_downsample,
    crop_region,
    map_box_to_native,
    plan_crop,
    plan_crops,
)
from .retry_queue import (
    LocalBackend,
    RetryOutcome,
    WorkQueue,
    default_retry_predicate,
    detect_repetition,
    make_key,
    retry_loop,
)

__all__ = [
    # xycut_pp
    "LayoutBlock",
    "order_from_boxes",
    "xycut_order",
    # mineru_crop
    "CropSpec",
    "coarse_downsample",
    "crop_region",
    "map_box_to_native",
    "plan_crop",
    "plan_crops",
    # retry_queue
    "LocalBackend",
    "RetryOutcome",
    "WorkQueue",
    "default_retry_predicate",
    "detect_repetition",
    "make_key",
    "retry_loop",
]
