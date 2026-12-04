"""Loader for human-annotated, gate-eligible web images. Separate from the frozen CDW-Seg snapshot.

Reads only a manifest written by `promote.py training-manifest`, which lists the images the readiness gate
found eligible. Every sample needs a verified `web-segmentation-0.1` mask; anything else raises.

Web masks use `mask-classes-0.1`, which has classes the E2 head does not (brick, tile, stone, ...). There is
no default mapping: targets need an explicit `class_map` that names every class present, fixed by a decision.
"""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .loader import SnapshotError

SCHEMA = "web-segmentation-0.1"
IGNORE = 255


def _verified_bytes(path: Path, digest: str) -> bytes:
    if not path.is_file():
        raise SnapshotError(f"{path.name}: missing")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SnapshotError(f"{path.name}: sha256 differs")
    return data


class WebSegmentationDataset:
    def __init__(self, web_root: Path, manifest: Path, split: str, mask_classes: dict[str, int]) -> None:
        if split not in ("train", "val"):
            raise SnapshotError(f"web images only have train and val, not {split!r}")
        self.root = Path(web_root)
        self.names = {v: k for k, v in mask_classes.items()}
        rows = [json.loads(l) for l in Path(manifest).read_text("utf-8").splitlines() if l.strip()]
        self.records = [r for r in rows if r["split"] == split]

    def __len__(self) -> int:
        return len(self.records)

    def raw(self, index: int) -> tuple[Image.Image, np.ndarray, dict]:
        r = self.records[index]
        iid = r["image_id"]
        if not r.get("annotation_path") or not r.get("annotation_sha256"):
            raise SnapshotError(f"{iid}: no annotation; an unannotated image is never ground truth")
        side_path = self.root / r["annotation_path"]
        side = json.loads(_verified_bytes(side_path, r["annotation_sha256"]))
        reviewer = side.get("reviewer", "")
        if side.get("schema") != SCHEMA or side.get("image_id") != iid or side.get("image_sha256") != r["image_sha256"]:
            raise SnapshotError(f"{iid}: annotation does not belong to this image")
        if not reviewer.startswith("rev-") or reviewer.upper().startswith("REV-AI") or reviewer == side.get("annotator"):
            raise SnapshotError(f"{iid}: mask not verified by a second person")
        mask_bytes = _verified_bytes(side_path.parent / side["mask_file"], side["mask_sha256"])
        with Image.open(io.BytesIO(_verified_bytes(self.root / r["image_path"], r["image_sha256"]))) as im:
            img = ImageOps.exif_transpose(im).convert("RGB")
        with Image.open(io.BytesIO(mask_bytes)) as m:
            if m.mode not in ("L", "P"):
                raise SnapshotError(f"{iid}: mask is not an index map")
            mask = np.asarray(m, dtype=np.uint8).copy()
        if mask.shape != (img.height, img.width):
            raise SnapshotError(f"{iid}: mask size differs from the image")
        values = set(np.unique(mask).tolist())
        if values - set(self.names) or not values - {0}:
            raise SnapshotError(f"{iid}: mask has unknown class ids or no labelled pixel")
        return img, mask, r

    def head_mask(self, index: int, class_map: dict[str, int]) -> np.ndarray:
        """Mask in the given head indices (255 = ignored). `class_map` must name every class in the mask."""
        _, mask, r = self.raw(index)
        out = np.full(mask.shape, IGNORE, dtype=np.uint8)
        for v in np.unique(mask):
            name = self.names[int(v)]
            if name == "no_region":
                continue
            if name not in class_map:
                raise SnapshotError(f"{r['image_id']}: class {name!r} has no entry in the class map")
            out[mask == v] = class_map[name]
        return out
