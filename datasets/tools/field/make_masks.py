"""Derived indexed masks from canonical field-annotation files (the vector files stay authoritative).

    python datasets/tools/field/make_masks.py ANN.json [...] [--out-dir DIR] [--field-root DIR]

For each annotation revision writes ``<out-dir>/<image_id>/<annotation file stem>.png`` (8-bit, one value per pixel)
and ``.json`` sidecar (source file sha256, class table, pixel counts). Default out-dir: <field-root>/derived/masks.

Class table (``MASK_CLASSES``, mask-classes-0.1): 0 = ``no_region`` (no polygon covers the pixel: unannotated, NOT
background and NOT unknown); 1..N = fieldlib.REGION_LABELS in order (19 materials, mixed, unknown,
ignore_container, ignore_background, ignore_unlabelled, person, vehicle_plate). These are CORE annotation ids, NOT the
model's class ids (evaluation_mapping.yaml maps between them). Values are class ids, not instance ids.
Rasterisation: fieldlib.rasterize - pixel-centre sampling, ascending z_order (higher layer wins). A same-layer
overlap is refused (the validator reports it as an error first). Output is deterministic; files are never overwritten.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402

MASK_TABLE_VERSION = "mask-classes-0.1"
MASK_CLASSES = {"no_region": 0, **{n: i + 1 for i, n in enumerate(fl.REGION_LABELS)}}
assert len(set(MASK_CLASSES.values())) == len(MASK_CLASSES) and max(MASK_CLASSES.values()) < 256


def mask_for(ann: dict) -> tuple[np.ndarray, dict[str, int]]:
    lab, cnt = fl.rasterize(ann["regions"], ann["image_width"], ann["image_height"], list(fl.REGION_LABELS))
    if (cnt > 1).any():
        raise ValueError(f"{ann['image_id']}: {int((cnt > 1).sum())} px claimed by two regions of one layer")
    m = lab.astype(np.uint8)            # rasterize index k == MASK_CLASSES[label] by construction
    vals, cts = np.unique(m, return_counts=True)
    inv = {v: k for k, v in MASK_CLASSES.items()}
    return m, {inv[int(v)]: int(c) for v, c in zip(vals, cts)}


def png_bytes(m: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(m).save(buf, format="PNG", optimize=False, compress_level=6)
    return buf.getvalue()


def write_mask(ann_path: Path, out_dir: Path) -> dict:
    ann = json.loads(ann_path.read_text(encoding="utf-8"))
    m, counts = mask_for(ann)
    dest = out_dir / ann["image_id"] / f"{ann_path.stem}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    data = png_bytes(m)
    with dest.open("xb") as f:
        f.write(data)
    side = {"format": MASK_TABLE_VERSION, "source_annotation": ann_path.name,
            "source_sha256": fl.sha256_file(ann_path), "image_id": ann["image_id"],
            "width": ann["image_width"], "height": ann["image_height"], "classes": MASK_CLASSES,
            "pixel_counts": counts, "rasterisation": "pixel-centre, half-open edges, ascending z_order",
            "authoritative": "the vector annotation file; this mask is derived"}
    fl.write_new(dest.with_suffix(".json"), json.dumps(side, indent=1, sort_keys=True) + "\n")
    return {"mask": str(dest), "pixel_counts": counts}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", type=Path)
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--field-root")
    a = ap.parse_args(argv)
    out = a.out_dir or fl.field_root(a.field_root) / "derived" / "masks"
    print(json.dumps([write_mask(p, out) for p in a.files], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
