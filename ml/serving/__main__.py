"""python -m serving   (run from ml/, with CORE_DATA_ROOT set)

CORE_MODEL_DIR                  model package (default ml/model/core-seg-e2-seed123-repro-v1.0 in this repository)
CORE_DATA_ROOT                  where the pinned DINOv2 backbone is kept; fetched and hash-checked at start-up if missing
CORE_INFERENCE_STATE_DIR        request state (default $CORE_DATA_ROOT/runtime/inference)
CORE_INFERENCE_TOKEN            shared secret; when set, inference calls need it as a Bearer token
CORE_INFERENCE_MEDIA_ORIGINS    comma-separated storage origins media may come from (default: port 8333 on 127.0.0.1 and localhost)
CORE_INFERENCE_PORT             default 8100; the service listens on 127.0.0.1 only
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import uvicorn

from experiments import weights
from experiments.paths import core_data_root
from inference.predictor import Predictor, backbone_dir

from .app import Engine, create_app


PACKAGE_IN_REPO = Path(__file__).resolve().parents[1] / "model" / "core-seg-e2-seed123-repro-v1.0"


def ensure_backbone(package: Path) -> None:
    """Fetch the pinned DINOv2 backbone the package names, if it is not there yet. Each file is
    verified against its pinned hash before it is used, here and again by the predictor."""
    meta = json.loads((package / "model.json").read_text("utf-8"))
    target = backbone_dir(meta["backbone"])
    if not (target / weights.DINOV2_SMALL.checkpoint.name).exists():
        logging.getLogger(__name__).info("fetching the pinned DINOv2 backbone into %s", target)
        weights.download(directory=target)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    package = Path(os.environ.get("CORE_MODEL_DIR") or PACKAGE_IN_REPO)
    ensure_backbone(package)
    engine = Engine(
        Path(os.environ.get("CORE_INFERENCE_STATE_DIR") or core_data_root() / "runtime" / "inference"),
        lambda: Predictor(package),
        set(os.environ.get("CORE_INFERENCE_MEDIA_ORIGINS", "http://127.0.0.1:8333,http://localhost:8333").split(",")),
    )
    uvicorn.run(create_app(engine, os.environ.get("CORE_INFERENCE_TOKEN") or None), host="127.0.0.1", port=int(os.environ.get("CORE_INFERENCE_PORT", "8100")))


if __name__ == "__main__":
    main()
