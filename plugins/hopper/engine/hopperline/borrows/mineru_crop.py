"""MinerU coarse-to-fine crop geometry — preprocessing only (B-T2 borrow).

Reimplements the two geometry rules from MinerU 2.5's coarse-to-fine pipeline,
with NO model calls — this is pure PIL/numpy preprocessing:

1. **Coarse detect downsample.** Layout/region detection runs on a downsampled
   page whose *longest edge* is ~1036 px (MinerU's detect resolution). Detecting
   on the small image is fast and the boxes are mapped back to native resolution
   for recognition. :func:`coarse_downsample` returns the small image plus the
   scale factor needed to map detect-space boxes back to native pixels.

2. **Fine recognition crop with a visual-token budget clamp.** Each detected
   region is re-cropped from the **original native-resolution** page (never the
   downsampled one — that would throw away the resolution recognition needs).
   The crop is then clamped so its area ``w*h`` does not exceed the per-image
   visual-token budget ``~2048 * 28 * 28`` px (Qwen-VL-family patch math: 28px
   ViT patch, ~2048 patches/image budget), **preserving aspect ratio**. Crops
   under budget are left at native resolution.

Why this helps us: fewer visual tokens per recognition call -> lower latency on
our single-resident-model constraint, while keeping native fidelity where it
matters (inside the crop, not across the whole page).

bbox convention: ``[x0, y0, x1, y1]`` in pixels of the NATIVE page image.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np
from PIL import Image

# ---------------------------------------------------------------------------
# Tunables (MinerU 2.5 defaults).
# ---------------------------------------------------------------------------
#: Longest-edge target (px) for the coarse detect downsample.
DETECT_LONGEST_EDGE = 1036
#: ViT patch size (px) used by the Qwen-VL-family recognizer.
PATCH = 28
#: Max visual-token (patch) budget per recognition crop.
MAX_PATCHES = 2048
#: Derived max crop area in pixels: 2048 patches * 28 * 28.
MAX_CROP_AREA = MAX_PATCHES * PATCH * PATCH  # = 1,605,632 px


@dataclass
class CropSpec:
    """A fine-recognition crop derived from one detected region.

    Attributes:
        region_index: index of the source region in the caller's box list.
        src_bbox: the region bbox in native page pixels, after clamping to the
            page bounds: ``[x0, y0, x1, y1]``.
        crop_size: ``(w, h)`` of the emitted crop image after the area clamp.
        scale: linear scale applied to the native crop to meet the budget
            (1.0 = no downscale; <1.0 = shrunk).
        n_patches: estimated visual-token count of the emitted crop
            (``ceil(w/28)*ceil(h/28)``).
    """

    region_index: int
    src_bbox: list[float]
    crop_size: tuple[int, int]
    scale: float
    n_patches: int


# ---------------------------------------------------------------------------
# (1) Coarse detect downsample.
# ---------------------------------------------------------------------------
def coarse_downsample(
    image: Image.Image, longest_edge: int = DETECT_LONGEST_EDGE
) -> tuple[Image.Image, float]:
    """Downsample a page so its longest edge is ~``longest_edge`` px.

    Args:
        image: the native-resolution page image (PIL).
        longest_edge: target for the longer side (default 1036).

    Returns:
        ``(small_image, scale)`` where ``scale`` maps detect-space coords back to
        native pixels: ``native = detect * scale``. If the page is already at/below
        the target, the original image is returned with ``scale == 1.0`` (never
        upscale for detection).
    """
    w, h = image.size
    longest = max(w, h)
    if longest <= longest_edge:
        return image, 1.0
    down = longest_edge / float(longest)  # < 1.0
    new_w = max(1, int(round(w * down)))
    new_h = max(1, int(round(h * down)))
    small = image.resize((new_w, new_h), Image.LANCZOS)
    # scale to go FROM detect-space TO native-space is the inverse of the downscale
    scale = longest / float(longest_edge)
    return small, scale


def map_box_to_native(
    bbox: Sequence[float], scale: float
) -> list[float]:
    """Map a detect-space bbox back to native pixels (multiply by ``scale``)."""
    return [bbox[0] * scale, bbox[1] * scale, bbox[2] * scale, bbox[3] * scale]


# ---------------------------------------------------------------------------
# (2) Fine recognition crop + area clamp.
# ---------------------------------------------------------------------------
def _clamp_bbox(bbox: Sequence[float], w: int, h: int) -> list[float]:
    """Clamp a bbox to the page bounds and normalize x0<=x1, y0<=y1."""
    x0, y0, x1, y1 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    x0 = max(0.0, min(x0, w))
    x1 = max(0.0, min(x1, w))
    y0 = max(0.0, min(y0, h))
    y1 = max(0.0, min(y1, h))
    return [x0, y0, x1, y1]


def n_patches_for(w: int, h: int) -> int:
    """Visual-token (patch) count for a ``w x h`` crop: ceil(w/28)*ceil(h/28)."""
    if w <= 0 or h <= 0:
        return 0
    return math.ceil(w / PATCH) * math.ceil(h / PATCH)


def _budget_scale(w: float, h: float, max_area: int) -> float:
    """Linear scale s<=1.0 such that (w*s)*(h*s) <= max_area, aspect preserved."""
    area = w * h
    if area <= max_area or area <= 0:
        return 1.0
    return math.sqrt(max_area / area)


def plan_crop(
    bbox: Sequence[float],
    page_w: int,
    page_h: int,
    region_index: int = -1,
    max_area: int = MAX_CROP_AREA,
) -> CropSpec:
    """Plan a single fine-recognition crop (geometry only; no pixels touched).

    Clamps the bbox to the page, then computes the aspect-preserving scale needed
    to bring the crop area within ``max_area``.

    Args:
        bbox: region bbox in native pixels.
        page_w, page_h: native page dimensions.
        region_index: source region index (for traceability).
        max_area: visual-token area budget (default ``MAX_CROP_AREA``).

    Returns:
        A :class:`CropSpec`.
    """
    sb = _clamp_bbox(bbox, page_w, page_h)
    w = sb[2] - sb[0]
    h = sb[3] - sb[1]
    scale = _budget_scale(w, h, max_area)
    out_w = max(1, int(round(w * scale)))
    out_h = max(1, int(round(h * scale)))
    return CropSpec(
        region_index=region_index,
        src_bbox=sb,
        crop_size=(out_w, out_h),
        scale=scale,
        n_patches=n_patches_for(out_w, out_h),
    )


def crop_region(
    image: Image.Image,
    bbox: Sequence[float],
    region_index: int = -1,
    max_area: int = MAX_CROP_AREA,
) -> tuple[Image.Image, CropSpec]:
    """Crop one region from the NATIVE image and clamp it to the token budget.

    Args:
        image: the native-resolution page image (the crop is taken from THIS, not
            the downsample).
        bbox: region bbox in native pixels.
        region_index: source region index.
        max_area: visual-token area budget.

    Returns:
        ``(crop_image, CropSpec)``. The crop is downscaled (LANCZOS) only if it
        exceeds the budget; otherwise returned at native resolution.
    """
    page_w, page_h = image.size
    spec = plan_crop(bbox, page_w, page_h, region_index, max_area)
    x0, y0, x1, y1 = spec.src_bbox
    box = (int(math.floor(x0)), int(math.floor(y0)),
           int(math.ceil(x1)), int(math.ceil(y1)))
    # Guard against zero-area crops.
    if box[2] <= box[0]:
        box = (box[0], box[1], box[0] + 1, box[3])
    if box[3] <= box[1]:
        box = (box[0], box[1], box[2], box[1] + 1)
    crop = image.crop(box)
    if spec.scale < 1.0:
        crop = crop.resize(spec.crop_size, Image.LANCZOS)
    return crop, spec


def plan_crops(
    bboxes: Sequence[Sequence[float]],
    page_w: int,
    page_h: int,
    max_area: int = MAX_CROP_AREA,
) -> list[CropSpec]:
    """Plan crops for a whole page's region list (geometry only)."""
    return [
        plan_crop(bb, page_w, page_h, region_index=i, max_area=max_area)
        for i, bb in enumerate(bboxes)
    ]


if __name__ == "__main__":
    print(f"MAX_CROP_AREA = {MAX_CROP_AREA} px ({MAX_PATCHES}*{PATCH}*{PATCH})")
    # Synthetic native page 3000x4000; one huge region forces a clamp.
    img = Image.new("RGB", (3000, 4000), "white")
    small, scale = coarse_downsample(img)
    print(f"native {img.size} -> detect {small.size} (scale back x{scale:.4f})")
    huge = [100, 100, 2900, 3900]
    crop, spec = crop_region(img, huge, region_index=0)
    print(f"region {huge} -> crop {crop.size} scale={spec.scale:.4f} "
          f"patches={spec.n_patches} (budget {MAX_PATCHES})")
