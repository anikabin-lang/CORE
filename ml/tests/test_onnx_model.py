"""The ONNX path against the PyTorch path, on real photographs. Skipped unless the exported model is present
(python -m serving.export_onnx <dir>, then CORE_ONNX_MODEL=<dir>/model.onnx or <CORE_DATA_ROOT>/onnx/model.onnx)."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from serving.onnx_model import PATCH, class_mask

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "ml" / "model" / "core-seg-e2-seed123-repro-v1.0"
PHOTOS = sorted((ROOT / "frontend" / "e2e" / "fixtures").glob("debris-*.jpg"))


def _onnx() -> Path | None:
    for candidate in (os.environ.get("CORE_ONNX_MODEL"),
                      Path(os.environ.get("CORE_DATA_ROOT", ".")) / "onnx" / "model.onnx"):
        if candidate and Path(candidate).exists():
            return Path(candidate)
    return None


def test_class_mask_matches_torch_bilinear_upsampling():
    torch = pytest.importorskip("torch")
    rng = np.random.default_rng(0)
    logits = rng.normal(size=(9, 28, 37)).astype(np.float32)
    geometry = {"original_wh": [1500, 1100], "content_wh": [518, 385]}
    z = torch.nn.functional.interpolate(torch.from_numpy(logits)[None], size=(28 * PATCH, 37 * PATCH),
                                        mode="bilinear", align_corners=False)[:, :, :385, :518]
    z = torch.nn.functional.interpolate(z, size=(1100, 1500), mode="bilinear", align_corners=False)[0]
    assert (class_mask(logits, geometry) == z.argmax(0).numpy()).mean() > 0.9999


@pytest.mark.skipif(_onnx() is None, reason="no exported ONNX model")
@pytest.mark.parametrize("photo", PHOTOS, ids=lambda p: p.name)
def test_onnx_masks_agree_with_the_pytorch_model(photo):
    pytest.importorskip("torch")
    from inference.predictor import Predictor
    from serving.onnx_model import OnnxPredictor

    img = Image.open(photo).convert("RGB")
    reference = Predictor(PACKAGE).predict_arrays(img)["mask"]
    got = OnnxPredictor(PACKAGE, _onnx()).predict_arrays(img)["mask"]
    assert got.shape == reference.shape
    assert (got == reference).mean() > 0.995
