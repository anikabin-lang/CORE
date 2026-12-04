"""One rendition (bytes) -> the contract's per-media result: class masks and visible-area composition."""
from __future__ import annotations

import base64
import hashlib
import io
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageOps

from .protocol import MediaRef

MAX_PIXELS = 25_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
# the training label of the skip bin, as the contract names it
CODE_FOR = {"ignore_container": "container"}


class ItemFailed(Exception):
    def __init__(self, code: str, retryable: bool = False) -> None:
        super().__init__(code)
        self.code, self.retryable = code, retryable


def decode(data: bytes) -> Image.Image:
    """Upright RGB. Transparency is flattened on white. Rejects anything not a whole JPEG, PNG or WebP."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ALLOWED_FORMATS:
                raise ItemFailed("unsupported_format")
            if im.width * im.height > MAX_PIXELS:
                raise ItemFailed("image_too_large")
            im = ImageOps.exif_transpose(im)
            im.load()
            if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
                rgba = im.convert("RGBA")
                flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                flat.alpha_composite(rgba)
                return flat.convert("RGB")
            return im.convert("RGB")
    except ItemFailed:
        raise
    except Exception:  # a hostile or truncated file can raise many types
        raise ItemFailed("media_corrupt") from None


def _png(mask: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(mask.astype(np.uint8) * 255, mode="L").save(buf, "PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def result_from_mask(mask: np.ndarray, names: dict[int, str], material: set[str], tasks: list[str]) -> dict[str, Any]:
    """mask: (H, W) of class source ids. Confidence is never reported (uncalibrated)."""
    h, w = mask.shape
    counts = {CODE_FOR.get(n, n): (i, int((mask == i).sum())) for i, n in names.items()}
    present = sorted(((c, i, k) for c, (i, k) in counts.items() if k), key=lambda x: (-x[2], x[0]))
    out: dict[str, Any] = {}
    if "region" in tasks:
        out["regions"] = [{"label": c, "confidence": None, "area_fraction": k / (h * w),
                           "mask": {"encoding": "png_base64", "data": _png(mask == i), "width": w, "height": h}}
                          for c, i, k in present]
    total = sum(k for c, _, k in present if c in material)
    if "composition" in tasks and total:
        out["composition"] = {"basis": "visible_area_fraction", "components": [
            {"label": c, "fraction": k / total} for c, _, k in present if c in material]}
    return out


def run_item(ref: MediaRef, tasks: list[str], fetch: Callable[[str], bytes], predict: Callable[[Image.Image], np.ndarray],
             names: dict[int, str], material: set[str]) -> dict[str, Any]:
    data = fetch(ref.url)
    if hashlib.sha256(data).hexdigest() != ref.sha256:
        raise ItemFailed("media_integrity_mismatch")
    img = decode(data)
    if img.size != (ref.width, ref.height):
        raise ItemFailed("media_dimensions_mismatch")
    return result_from_mask(predict(img), names, material, tasks)
