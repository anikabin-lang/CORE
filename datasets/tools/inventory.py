"""Inventory every file in an extracted dataset: checksum, size, and for images,
decode check, dimensions, format, mode, EXIF summary and perceptual hashes.

Usage:
    python datasets/tools/inventory.py <dataset_id> <version> [--exclude-dir NAME ...]

Reads:  $CORE_DATA_ROOT/public/<id>/<version>/original/extracted/
Writes: $CORE_DATA_ROOT/work/<id>/<version>/inventory.jsonl
Never modifies source files.
"""
from __future__ import annotations

import argparse
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import ExifTags, Image

from common import IMAGE_EXTS, data_root, dhash, phash, rel_posix, sha256_file, work_dir, write_jsonl

Image.MAX_IMAGE_PIXELS = None  # trusted research data; we still record dimensions
EXIF_KEYS = {"DateTime", "DateTimeOriginal", "Make", "Model", "Orientation", "GPSInfo", "Software"}


def _exif(img: Image.Image) -> dict:
    try:
        ex = img.getexif()
    except Exception:
        return {}
    out = {}
    for k, v in ex.items():
        name = ExifTags.TAGS.get(k, str(k))
        if name in EXIF_KEYS:
            out[name] = "present" if name == "GPSInfo" else str(v)
    try:
        sub = ex.get_ifd(ExifTags.IFD.Exif)
        for k, v in sub.items():
            name = ExifTags.TAGS.get(k, str(k))
            if name in EXIF_KEYS:
                out[name] = str(v)
    except Exception:
        pass
    return out


def describe(args: tuple[str, str]) -> dict:
    path_s, base_s = args
    path, base = Path(path_s), Path(base_s)
    row: dict = {
        "path": rel_posix(path, base),
        "bytes": path.stat().st_size,
        "ext": path.suffix.lower(),
        "sha256": sha256_file(path),
    }
    if row["ext"] not in IMAGE_EXTS:
        return row
    row["is_image"] = True
    try:
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            with Image.open(path) as img:
                row.update(width=img.width, height=img.height, format=img.format, mode=img.mode)
                row["exif"] = _exif(img)
                img.load()  # full decode: catches truncation/corruption
                row["dhash"] = f"{dhash(img):016x}"
                row["phash"] = f"{phash(img):016x}"
            if w:
                row["decode_warnings"] = sorted({str(x.message) for x in w})
        row["decode_ok"] = True
    except Exception as e:  # recorded, never fixed
        row["decode_ok"] = False
        row["decode_error"] = f"{type(e).__name__}: {e}"
    return row


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset_id")
    ap.add_argument("version")
    ap.add_argument("--exclude-dir", action="append", default=[])
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()

    base = data_root() / "public" / a.dataset_id / a.version / "original" / "extracted"
    if not base.is_dir():
        raise SystemExit(f"missing {base}")
    files = sorted(
        p for p in base.rglob("*")
        if p.is_file() and not any(part in a.exclude_dir for part in p.relative_to(base).parts)
    )
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        rows = list(ex.map(describe, [(str(p), str(base)) for p in files], chunksize=8))
    out = work_dir(a.dataset_id, a.version) / "inventory.jsonl"
    n = write_jsonl(out, rows)
    print(f"{n} files -> {out}")


if __name__ == "__main__":
    main()
