"""Manifest-driven loader for the frozen snapshot.

Reads only files listed in the snapshot's `checksums.sha256`. Train and val are the only splits that
exist. Preprocessing and patch targets are E2's own functions, unchanged. A missing, altered or invalid
record raises `SnapshotError`; nothing is ever skipped.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from typing import Iterator

import numpy as np
import torch
from PIL import Image

from experiments.e2 import E2Config, load_label_space, patch_targets, preprocess
from experiments.weights import sha256_file

from .build import SPLITS, snapshot_id

PATCH = 14
MANIFESTS = {"train": "train_manifest.jsonl", "val": "validation_manifest.jsonl"}


class SnapshotError(RuntimeError):
    pass


def read_checksums(root: Path) -> dict[str, str]:
    f = Path(root) / "checksums.sha256"
    if not f.is_file():
        raise SnapshotError(f"{root}: no checksums.sha256")
    out = {}
    for line in f.read_text("utf-8").splitlines():
        digest, rel = line.split("  ", 1)
        out[rel] = digest
    return out


def verify_snapshot(root: Path, expected_id: str | None = None) -> dict:
    """Every listed file present and unchanged, no unlisted file, released, and the id recomputes."""
    root = Path(root)
    sums = read_checksums(root)
    present = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} - {"checksums.sha256"}
    if present != set(sums):
        raise SnapshotError(f"file set differs: missing {sorted(set(sums) - present)[:3]}, "
                            f"unlisted {sorted(present - set(sums))[:3]}")
    for rel, digest in sums.items():
        if sha256_file(root / rel) != digest:
            raise SnapshotError(f"{rel}: sha256 differs from checksums.sha256")
    prov = json.loads((root / "PROVENANCE.json").read_text("utf-8"))
    sid = snapshot_id(sums)
    if sid != prov["snapshot_id"] or (expected_id and sid != expected_id):
        raise SnapshotError(f"snapshot id mismatch: computed {sid}, recorded {prov['snapshot_id']}, "
                            f"expected {expected_id}")
    if not prov["released"]:
        raise SnapshotError("snapshot is a blocked candidate, not a release")
    return {"snapshot_id": sid, "files_verified": len(sums)}


class SnapshotDataset:
    def __init__(self, root: Path, split: str) -> None:
        if split not in SPLITS:
            raise SnapshotError(f"split {split!r} does not exist in this snapshot (only {SPLITS}; test is sealed)")
        self.root, self.split = Path(root), split
        self.sums = read_checksums(self.root)
        manifest = self._read(MANIFESTS[split]).decode("utf-8")
        self.records = [json.loads(l) for l in manifest.splitlines() if l.strip()]
        ids = [r["source_image_id"] for r in self.records]
        if not ids or len(ids) != len(set(ids)) or ids != sorted(ids):
            raise SnapshotError("manifest ids are empty, repeated or unsorted")
        if any(r["split"] != split for r in self.records):
            raise SnapshotError("manifest contains rows of another split")
        self._read("e2_view/mapping.yaml")
        self.space = load_label_space(self.root / "e2_view" / "mapping.yaml")
        self.valid_values = {c.id for c in self.space.classes}
        self.cfg = E2Config()

    def _read(self, rel: str) -> bytes:
        if rel not in self.sums:
            raise SnapshotError(f"{rel}: not part of the snapshot")
        p = self.root / rel
        if not p.is_file():
            raise SnapshotError(f"{rel}: missing")
        data = p.read_bytes()
        if hashlib.sha256(data).hexdigest() != self.sums[rel]:
            raise SnapshotError(f"{rel}: sha256 differs from checksums.sha256")
        return data

    def __len__(self) -> int:
        return len(self.records)

    def order(self, seed: int, epoch: int = 0, shuffle: bool = True) -> list[int]:
        """Deterministic order for (seed, epoch). Validation is never shuffled."""
        if not shuffle or self.split != "train":
            return list(range(len(self)))
        g = torch.Generator().manual_seed(seed * 100_003 + epoch)
        return torch.randperm(len(self), generator=g).tolist()

    def raw(self, index: int) -> tuple[Image.Image, np.ndarray, dict]:
        r = self.records[index]
        sid = r["source_image_id"]
        try:
            with Image.open(io.BytesIO(self._read(r["image_path"]))) as im:
                img = im.convert("RGB")
            with Image.open(io.BytesIO(self._read(r["annotation_path"]))) as m:
                if m.mode not in ("P", "L"):
                    raise SnapshotError(f"{sid}: mask mode {m.mode} is not an index map")
                mask = np.asarray(m, dtype=np.uint8).copy()
        except SnapshotError:
            raise
        except Exception as e:  # noqa: BLE001
            raise SnapshotError(f"{sid}: cannot decode: {type(e).__name__}: {e}") from e
        if img.size != (r["width"], r["height"]) or mask.shape != (r["height"], r["width"]):
            raise SnapshotError(f"{sid}: size mismatch (image {img.size}, mask {mask.shape[::-1]})")
        bad = sorted(set(np.unique(mask).tolist()) - self.valid_values)
        if bad:
            raise SnapshotError(f"{sid}: mask values outside the taxonomy: {bad}")
        return img, mask, r

    def __getitem__(self, index: int) -> dict:
        img, mask, r = self.raw(index)
        x, geom = preprocess(img, self.cfg.preprocess)
        target = patch_targets(mask, self.space, tuple(geom["content_wh"][::-1]), tuple(geom["grid_hw"]), PATCH,
                               self.cfg.targets)
        return {"id": r["source_image_id"], "image": x, "target": torch.from_numpy(target), "mask": mask,
                "geom": geom}

    def iterate(self, seed: int = 0, epoch: int = 0, shuffle: bool = True) -> Iterator[dict]:
        for i in self.order(seed, epoch, shuffle):
            yield self[i]
