"""Show a snapshot sample: image, ground-truth mask, overlay and class-pixel distribution.

    python scripts/ai/inspect_sample.py --split train --index 0 --out C:\\core-data\\work\\inspect
    python scripts/ai/inspect_sample.py --split val --id 2022_0025 --out <dir outside Git>

For checking annotations and preprocessing only. It never edits a label.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from experiments.paths import core_data_root  # noqa: E402
from segdata import build, loader  # noqa: E402

COLOURS = [(0, 0, 0), (128, 128, 128), (230, 25, 75), (170, 110, 40), (245, 130, 48), (0, 130, 200),
           (70, 240, 240), (145, 30, 180), (240, 50, 230), (255, 225, 25), (60, 180, 75)]
PANEL = 640


def render(ds: loader.SnapshotDataset, index: int) -> tuple[Image.Image, list[dict]]:
    img, mask, _ = ds.raw(index)
    names = {c.id: (c.name, c.role) for c in ds.space.classes}
    colour = Image.fromarray(np.array(COLOURS, dtype=np.uint8)[mask])
    scale = PANEL / max(img.size)
    size = (round(img.width * scale), round(img.height * scale))
    small = img.resize(size, Image.Resampling.BILINEAR)
    small_mask = colour.resize(size, Image.Resampling.NEAREST)
    labelled = Image.fromarray(((mask > 0) * 150).astype(np.uint8)).resize(size, Image.Resampling.NEAREST)
    overlay = Image.composite(small_mask, small, labelled)
    rows = [{"value": int(v), "class": names[int(v)][0], "role": names[int(v)][1], "pixels": int(c),
             "share": c / mask.size} for v, c in zip(*np.unique(mask, return_counts=True))]
    legend_h = 18 * (len(rows) + 1)
    canvas = Image.new("RGB", (3 * size[0] + 20, size[1] + legend_h + 10), (255, 255, 255))
    for k, panel in enumerate((small, small_mask, overlay)):
        canvas.paste(panel, (k * (size[0] + 10), 0))
    draw = ImageDraw.Draw(canvas)
    for n, r in enumerate(rows):
        y = size[1] + 10 + 18 * n
        draw.rectangle([4, y, 18, y + 12], fill=COLOURS[r["value"]], outline=(0, 0, 0))
        draw.text((26, y), f"{r['value']:>2} {r['class']} ({r['role']}): {r['pixels']:,} px, "
                           f"{100 * r['share']:.2f}%", fill=(0, 0, 0))
    return canvas, rows


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=build.SPLITS, required=True)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--index", type=int)
    g.add_argument("--id")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--snapshot", type=Path)
    a = ap.parse_args()
    out = a.out.resolve()
    if out.is_relative_to(REPO):
        ap.error("--out must be outside the repository (dataset imagery is never committed)")
    ds = loader.SnapshotDataset(a.snapshot or core_data_root() / "datasets" / build.SNAPSHOT_NAME, a.split)
    index = a.index if a.index is not None else [r["source_image_id"] for r in ds.records].index(a.id)
    canvas, rows = render(ds, index)
    sid = ds.records[index]["source_image_id"]
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"{a.split}-{sid}.png"
    canvas.save(target)
    for r in rows:
        print(f"{r['value']:>2}  {r['class']:<22}{r['role']:<22}{r['pixels']:>12,}  {100 * r['share']:6.2f}%")
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
