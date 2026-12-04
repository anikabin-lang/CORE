"""Content-addressed feature cache (outside Git).

key = sha256(canonical JSON of every input that can change the features): source image sha256,
model repo / revision / checkpoint sha256, preprocessing config, input and padded sizes, extraction
config, dataset and taxonomy versions, and library versions. Any change gives a new key, so stale
entries are never read; they are kept on disk unused (no automatic pruning).

Each entry: <root>/<key[:2]>/<key>.npy (float32, allow_pickle=False) and <key>.json sidecar with the
key inputs, array shape and sha256 of the .npy bytes. Writes are atomic (tmp + os.replace). Reads
re-verify the sidecar inputs and the .npy hash; any mismatch is treated as a miss and reported.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import numpy as np


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def cache_key(inputs: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(inputs).encode()).hexdigest()


class FeatureCache:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.hits = 0
        self.misses = 0
        self.invalid: list[str] = []

    def _paths(self, key: str) -> tuple[Path, Path]:
        d = self.root / key[:2]
        return d / f"{key}.npy", d / f"{key}.json"

    def get(self, inputs: dict[str, Any]) -> np.ndarray | None:
        key = cache_key(inputs)
        npy, side = self._paths(key)
        if not (npy.exists() and side.exists()):
            self.misses += 1
            return None
        try:
            meta = json.loads(side.read_text("utf-8"))
            raw = npy.read_bytes()
            if meta.get("inputs") != json.loads(canonical(inputs)):
                raise ValueError("sidecar inputs differ from requested inputs")
            if hashlib.sha256(raw).hexdigest() != meta.get("npy_sha256"):
                raise ValueError("feature file hash mismatch")
            arr = np.load(npy, allow_pickle=False)
            if list(arr.shape) != meta.get("shape") or str(arr.dtype) != meta.get("dtype"):
                raise ValueError("shape/dtype mismatch")
        except Exception as e:  # noqa: BLE001 - corrupt entry -> miss, recorded
            self.invalid.append(f"{key}: {type(e).__name__}: {e}")
            self.misses += 1
            return None
        self.hits += 1
        return arr

    def put(self, inputs: dict[str, Any], arr: np.ndarray) -> str:
        if arr.dtype != np.float32:
            raise TypeError("features must be float32")
        key = cache_key(inputs)
        npy, side = self._paths(key)
        npy.parent.mkdir(parents=True, exist_ok=True)
        tmp = npy.with_suffix(".npy.part")
        with tmp.open("wb") as f:
            np.save(f, np.ascontiguousarray(arr), allow_pickle=False)
        digest = hashlib.sha256(tmp.read_bytes()).hexdigest()
        os.replace(tmp, npy)
        side_tmp = side.with_suffix(".json.part")
        side_tmp.write_text(json.dumps({"key": key, "inputs": json.loads(canonical(inputs)), "shape": list(arr.shape),
                                        "dtype": str(arr.dtype), "npy_sha256": digest}, indent=1, sort_keys=True),
                            encoding="utf-8")
        os.replace(side_tmp, side)
        return key

    def stats(self) -> dict[str, Any]:
        return {"root": str(self.root), "hits": self.hits, "misses": self.misses, "invalid_entries": self.invalid}
