"""python -m serving   (run from ml/, with CORE_DATA_ROOT set)

CORE_MODEL_DIR                  model package (default $CORE_DATA_ROOT/models/core-seg-e2-seed123-repro-v1.0)
CORE_INFERENCE_STATE_DIR        request state (default $CORE_DATA_ROOT/runtime/inference)
CORE_INFERENCE_MEDIA_ORIGINS    comma-separated storage origins media may come from (default: port 8333 on 127.0.0.1 and localhost)
CORE_INFERENCE_PORT             default 8100; the service listens on 127.0.0.1 only
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import uvicorn

from experiments.paths import core_data_root
from inference.predictor import Predictor

from .app import Engine, create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    package = Path(os.environ.get("CORE_MODEL_DIR") or core_data_root() / "models" / "core-seg-e2-seed123-repro-v1.0")
    engine = Engine(
        Path(os.environ.get("CORE_INFERENCE_STATE_DIR") or core_data_root() / "runtime" / "inference"),
        lambda: Predictor(package),
        set(os.environ.get("CORE_INFERENCE_MEDIA_ORIGINS", "http://127.0.0.1:8333,http://localhost:8333").split(",")),
    )
    uvicorn.run(create_app(engine), host="127.0.0.1", port=int(os.environ.get("CORE_INFERENCE_PORT", "8100")))


if __name__ == "__main__":
    main()
