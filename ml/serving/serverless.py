"""The inference service as a serverless function: ONNX Runtime, no PyTorch, answered synchronously.

Entry point for hosts that import an ASGI ``app`` (Vercel). Configuration:
CORE_INFERENCE_MEDIA_ORIGINS   comma-separated storage origins media may come from (required)
CORE_MODEL_DIR                 model package (default ml/model/core-seg-e2-seed123-repro-v1.0)
CORE_ONNX_MODEL                path of model.onnx (default: next to the package's onnx.json)
CORE_INFERENCE_TOKEN           shared secret; when set, inference calls need it as a Bearer token
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .app import Engine, create_app
from .onnx_model import OnnxPredictor

PACKAGE = Path(os.environ.get("CORE_MODEL_DIR") or Path(__file__).resolve().parents[1] / "model" / "core-seg-e2-seed123-repro-v1.0")

app = create_app(Engine(
    Path(tempfile.gettempdir()) / "core-inference",
    lambda: OnnxPredictor(PACKAGE),
    {o for o in os.environ.get("CORE_INFERENCE_MEDIA_ORIGINS", "").split(",") if o},
    synchronous=True,
), os.environ.get("CORE_INFERENCE_TOKEN") or None)
