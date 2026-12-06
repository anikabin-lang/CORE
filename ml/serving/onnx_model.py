"""The E2 model (frozen DINOv2-S + linear head) on ONNX Runtime, with no PyTorch.

The graph in ``model.onnx`` maps a padded, normalised image to the head's logits on the patch grid.
Everything around it (resize, normalise, pad, the two bilinear upsamplings) is NumPy and follows
``inference.predictor.Predictor`` step for step, so the masks agree with the PyTorch path;
``tests/test_onnx_model.py`` checks that on real photographs.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

PATCH = 14
BAND_ROWS = 256  # output rows turned into class ids at a time, so a large photo never holds all logits


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _axis_weights(size_in: int, size_out: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Bilinear taps with half-pixel centres and no antialiasing (torch ``align_corners=False``)."""
    src = np.maximum((np.arange(size_out, dtype=np.float64) + 0.5) * (size_in / size_out) - 0.5, 0.0)
    low = np.minimum(np.floor(src).astype(np.int64), size_in - 1)
    high = np.minimum(low + 1, size_in - 1)
    return low, high, (src - low).astype(np.float32)


def _resize_axis(values: np.ndarray, size_out: int, axis: int) -> np.ndarray:
    low, high, frac = _axis_weights(values.shape[axis], size_out)
    shape = [1] * values.ndim
    shape[axis] = size_out
    frac = frac.reshape(shape)
    return np.take(values, low, axis=axis) * (1 - frac) + np.take(values, high, axis=axis) * frac


def class_mask(logits: np.ndarray, geometry: dict[str, Any]) -> np.ndarray:
    """(K, gh, gw) logits -> (H, W) index of the winning class, at the original photo size."""
    k, gh, gw = logits.shape
    nw, nh = geometry["content_wh"]
    width, height = geometry["original_wh"]
    grid = _resize_axis(_resize_axis(logits, gh * PATCH, 1), gw * PATCH, 2)[:, :nh, :nw]
    wide = _resize_axis(grid, width, 2)  # (K, nh, W)
    low, high, frac = _axis_weights(nh, height)
    out = np.empty((height, width), dtype=np.int64)
    for start in range(0, height, BAND_ROWS):
        rows = slice(start, min(start + BAND_ROWS, height))
        band = wide[:, low[rows]] * (1 - frac[rows])[None, :, None] + wide[:, high[rows]] * frac[rows][None, :, None]
        out[rows] = band.argmax(axis=0)
    return out


class OnnxPredictor:
    """Same surface as ``inference.predictor.Predictor`` for what the service uses: ``meta``,
    ``classes`` and ``predict_arrays``."""

    def __init__(self, package_dir: Path, onnx_path: Path | None = None, threads: int = 0) -> None:
        import onnxruntime as ort

        self.pkg = Path(package_dir)
        self.meta: dict[str, Any] = json.loads((self.pkg / "model.json").read_text("utf-8"))
        head_file = self.pkg / self.meta["head"]["file"]
        if _sha256(head_file) != self.meta["head"]["sha256"]:
            raise RuntimeError("head checkpoint hash differs from the package")
        record = json.loads((self.pkg / "onnx.json").read_text("utf-8"))
        path = Path(onnx_path or os.environ.get("CORE_ONNX_MODEL") or self.pkg / record["file"])
        if _sha256(path) != record["sha256"]:
            raise RuntimeError("the ONNX file is not the one this package was exported to")
        if record["head_sha256"] != self.meta["head"]["sha256"]:
            raise RuntimeError("the ONNX file was exported from a different head")
        pre = self.meta["preprocessing"]
        self.long_side = int(pre["long_side"])
        self.mean = np.asarray(pre["mean"], dtype=np.float32).reshape(3, 1, 1)
        self.std = np.asarray(pre["std"], dtype=np.float32).reshape(3, 1, 1)
        self.classes = self.meta["classes"]
        self.scored_ids = np.array([c["source_id"] for c in self.classes], dtype=np.int64)
        options = ort.SessionOptions()
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

    def preprocess(self, img: Image.Image) -> tuple[np.ndarray, dict[str, Any]]:
        w, h = img.size
        m = max(w, h)
        nw, nh = (2 * w * self.long_side + m) // (2 * m), (2 * h * self.long_side + m) // (2 * m)
        resized = img.resize((nw, nh), resample=Image.Resampling.BILINEAR)
        x = (np.asarray(resized, dtype=np.float32).transpose(2, 0, 1) / 255.0 - self.mean) / self.std
        ph, pw = -(-nh // PATCH) * PATCH, -(-nw // PATCH) * PATCH
        out = np.zeros((3, ph, pw), dtype=np.float32)
        out[:, :nh, :nw] = x
        geometry = {"original_wh": [w, h], "content_wh": [nw, nh], "padded_wh": [pw, ph],
                    "grid_hw": [ph // PATCH, pw // PATCH]}
        return out, geometry

    def predict_arrays(self, img: Image.Image) -> dict[str, Any]:
        x, geometry = self.preprocess(img)
        started = time.perf_counter()
        logits = self.session.run(None, {"x": x[None]})[0][0]
        seconds = time.perf_counter() - started
        return {"mask": self.scored_ids[class_mask(logits, geometry)], "geometry": geometry,
                "model_seconds": seconds}
