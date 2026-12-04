"""Wire side of contracts/inference/v1: request models, fingerprint, taxonomy and model declaration.

The service shares no code with the application; both follow the contract. The fingerprint here is
checked against contracts/inference/v1/examples/request.json by the tests on both sides.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contracts" / "inference" / "v1"
CONTRACT_VERSION = "1.0-draft.2"


def load_contract(name: str) -> dict[str, Any]:
    return json.loads((CONTRACT_DIR / name).read_text("utf-8"))


class Wire(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class ModelSelector(Wire):
    name: str
    version: str


class MediaRef(Wire):
    media_id: uuid.UUID
    url: str = Field(min_length=1, max_length=4000)
    url_expires_at: datetime
    width: int = Field(ge=1, le=20000)
    height: int = Field(ge=1, le=20000)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class InferenceRequest(Wire):
    contract_version: str
    request_id: uuid.UUID
    request_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    attempt_id: uuid.UUID
    context: str
    tasks: list[str] = Field(min_length=1)
    model: ModelSelector
    media: list[MediaRef] = Field(min_length=1, max_length=64)
    options: dict[str, Any] = Field(default_factory=dict)


def fingerprint(r: InferenceRequest) -> str:
    body = {
        "contract_version": r.contract_version,
        "context": r.context,
        "tasks": list(r.tasks),
        "options": r.options,
        "model": {"name": r.model.name, "version": r.model.version},
        "media": [{"media_id": str(m.media_id), "sha256": m.sha256, "width": m.width, "height": m.height}
                  for m in r.media],
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode()).hexdigest()
