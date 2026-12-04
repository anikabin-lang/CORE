"""Visual outputs: segmentation overlay with legend, and a labelled confidence map."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Visually distinct colours (Tableau-like), keyed by class name; unknown names fall back to grey.
PALETTE = {
    "ignore_container": (127, 127, 127),
    "concrete": (31, 119, 180),
    "soil_fines": (140, 86, 75),
    "timber": (255, 127, 14),
    "plastic_rigid": (214, 39, 40),
    "plastic_film": (227, 119, 194),
    "metal_ferrous": (23, 190, 207),
    "textile": (148, 103, 189),
    "gypsum_plasterboard": (188, 189, 34),
}
DISPLAY = {"ignore_container": "skip bin / container (non-material)", "soil_fines": "soil / fines",
           "plastic_rigid": "rigid plastic", "plastic_film": "plastic film", "metal_ferrous": "ferrous metal",
           "gypsum_plasterboard": "gypsum plasterboard"}


def _font(size: int):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def overlay(img: Image.Image, mask: np.ndarray, classes: list[dict], alpha: float = 0.5) -> Image.Image:
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("alpha must be in [0, 1]")
    base = np.asarray(img.convert("RGB"), dtype=np.float32)
    col = np.zeros_like(base)
    present = []
    for c in classes:
        m = mask == c["source_id"]
        if m.any():
            col[m] = c["colour"]
            present.append(c)
    blend = Image.fromarray(((1 - alpha) * base + alpha * col).clip(0, 255).astype(np.uint8))
    W, H = blend.size
    fs = max(14, min(W, H) // 45)
    font = _font(fs)
    row = int(fs * 1.5)
    lw = int(fs * 24)
    legend = Image.new("RGB", (lw, row * (len(present) + 1) + fs), (255, 255, 255))
    d = ImageDraw.Draw(legend)
    d.text((fs // 2, fs // 3), "Predicted class (visible area)", fill=(0, 0, 0), font=font)
    for i, c in enumerate(present, 1):
        y = i * row + fs // 3
        d.rectangle([fs // 2, y, fs // 2 + fs, y + fs], fill=tuple(c["colour"]), outline=(0, 0, 0))
        d.text((fs * 2, y), DISPLAY.get(c["name"], c["name"].replace("_", " ")), fill=(0, 0, 0), font=font)
    canvas = Image.new("RGB", (W + lw, max(H, legend.height)), (255, 255, 255))
    canvas.paste(blend, (0, 0))
    canvas.paste(legend, (W, 0))
    return canvas


def _viridis(t: np.ndarray) -> np.ndarray:
    stops = np.array([[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]], dtype=np.float32)
    x = np.clip(t, 0, 1) * (len(stops) - 1)
    i = np.minimum(x.astype(np.int64), len(stops) - 2)
    f = (x - i)[..., None]
    return (stops[i] * (1 - f) + stops[i + 1] * f).astype(np.uint8)


def confidence_map(conf: np.ndarray, low_threshold: float) -> Image.Image:
    if not np.isfinite(conf).all():
        raise ValueError("confidence contains non-finite values")
    H, W = conf.shape
    img = Image.fromarray(_viridis(conf))
    fs = max(14, min(W, H) // 45)
    font = _font(fs)
    bar_h = fs * 7
    canvas = Image.new("RGB", (W, H + bar_h), (255, 255, 255))
    canvas.paste(img, (0, 0))
    d = ImageDraw.Draw(canvas)
    x0, x1, y0 = fs, W - fs, H + fs // 2
    grad = _viridis(np.linspace(0, 1, max(x1 - x0, 2))[None, :].repeat(fs, axis=0))
    canvas.paste(Image.fromarray(grad), (x0, y0))
    for v in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = int(x0 + v * (x1 - x0 - 1))
        d.line([x, y0 + fs, x, y0 + fs + fs // 3], fill=(0, 0, 0))
        d.text((x - fs // 2, y0 + fs + fs // 3), f"{v:.2f}", fill=(0, 0, 0), font=font)
    tx = int(x0 + low_threshold * (x1 - x0 - 1))
    d.line([tx, y0 - 2, tx, y0 + fs + 2], fill=(255, 0, 0), width=2)
    d.text((x0, y0 + 2 * fs + fs // 2), "Max softmax, UNCALIBRATED (not a probability of correctness)",
           fill=(0, 0, 0), font=font)
    d.text((x0, y0 + 3 * fs + fs), f"Red tick: low-confidence threshold {low_threshold:.2f}", fill=(0, 0, 0), font=font)
    return canvas
