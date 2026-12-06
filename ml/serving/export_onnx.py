"""python -m serving.export_onnx OUT_DIR   (run from ml/, with CORE_DATA_ROOT set; needs PyTorch)

Exports the packaged model (frozen DINOv2-S + head) to ``OUT_DIR/model.onnx`` and writes
``onnx.json`` (file name, SHA-256, the head it came from) into the package directory.
The ONNX file is about 88 MB, so it is built here and deployed, never committed.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import torch

from inference.predictor import Predictor

from .__main__ import PACKAGE_IN_REPO, ensure_backbone
from .onnx_model import PATCH, _sha256


class _Graph(torch.nn.Module):
    def __init__(self, backbone: torch.nn.Module, head: torch.nn.Module) -> None:
        super().__init__()
        self.backbone, self.head = backbone, head

    def forward(self, x: torch.Tensor) -> torch.Tensor:  # (1, 3, H, W) -> (1, K, H/14, W/14)
        tokens = self.backbone(pixel_values=x).last_hidden_state
        gh, gw = x.shape[2] // PATCH, x.shape[3] // PATCH
        return self.head(tokens[:, 1:].reshape(1, gh, gw, -1).permute(0, 3, 1, 2))


def main() -> None:
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    ensure_backbone(PACKAGE_IN_REPO)
    predictor = Predictor(PACKAGE_IN_REPO)
    graph = _Graph(predictor.backbone.model, predictor.head).eval()
    sample = torch.zeros(1, 3, 518, 518)
    target = out_dir / "model.onnx"
    torch.onnx.export(graph, (sample,), str(target), input_names=["x"], output_names=["logits"],
                      dynamic_axes={"x": {2: "h", 3: "w"}, "logits": {2: "gh", 3: "gw"}},
                      opset_version=18, dynamo=False)
    record = {"file": "model.onnx", "sha256": _sha256(target), "opset": 18,
              "head_sha256": predictor.meta["head"]["sha256"],
              "backbone_checkpoint_sha256": predictor.meta["backbone"]["checkpoint_sha256"]}
    (PACKAGE_IN_REPO / "onnx.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
