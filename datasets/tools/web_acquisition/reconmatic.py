"""RECONMATIC (Zenodo 23563446, CC BY 4.0): fetch ONLY the image-patch subset by byte range, verify, build manifest.

    python datasets/tools/web_acquisition/reconmatic.py fetch
    python datasets/tools/web_acquisition/reconmatic.py manifest
The 9.55 GB source-photo archive is not downloaded. Layout follows datasets/README.md (public/<id>/<version>/).
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wa_common as wa  # noqa: E402
import zenodo as z  # noqa: E402

RID, ARCHIVE, SIZE = "23563446", "CDW_dataset_v1.2.zip", 9601102096
MEMBER = "CDW_dataset_v1.2/CDW_image_subsets_v1.2.zip"
CLASSES = ("AAC", "Asphalt", "Ceramics", "Concrete")


def base() -> Path:
    return wa.data_root() / "public" / "reconmatic" / "v1.2"


def fetch() -> None:
    root = wa.acq_root()
    dest = base() / "original" / "archives" / "CDW_image_subsets_v1.2.zip"
    if not dest.exists():
        if shutil.disk_usage(wa.data_root()).free < 5 << 30:
            raise SystemExit("less than 5 GB free; not downloading")
        client = wa.Client(root / "logs" / "requests.jsonl")
        zf, reader = z.open_remote_zip(client, RID, ARCHIVE, SIZE)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        with zf.open(MEMBER) as src, part.open("wb") as out:       # zipfile checks the member CRC at EOF
            shutil.copyfileobj(src, out, 1 << 20)
        part.rename(dest)
        print("fetched", dest.stat().st_size, "bytes; range bytes", reader.fetched)
    meta = base() / "original" / "source_metadata"
    meta.mkdir(parents=True, exist_ok=True)
    for p in (root / "metadata" / "zenodo" / RID).rglob("*"):
        if p.is_file() and p.suffix in (".json", ".md", ".csv") and not (meta / p.name).exists():
            shutil.copy2(p, meta / p.name)
    out_dir = base() / "original" / "extracted"
    expected = {r["path"]: r["sha256"] for r in csv.DictReader((meta / "manifest_patches_v1.2.csv").open(encoding="utf-8"))}
    with zipfile.ZipFile(dest) as zf:
        names = {i.filename: i for i in zf.infolist() if not i.is_dir()}
        n = 0
        for path in expected:                                       # only manifest-listed paths are written
            member = path if path in names else next((m for m in names if m.endswith("/" + path)), None)
            pp = PurePosixPath(path)
            if member is None or pp.is_absolute() or ".." in pp.parts:
                raise SystemExit(f"manifest path missing or unsafe: {path}")
            target = out_dir.joinpath(*pp.parts)
            if not target.exists():
                wa.write_new(target, zf.read(member))
            n += 1
    bad = [p for p, h in expected.items() if wa.sha256_file(out_dir / p) != h]
    print(f"extracted {n} patches; SHA-256 mismatches against the publisher manifest: {len(bad)}")
    if bad:
        raise SystemExit(bad[:5])


def manifest() -> None:
    meta = base() / "original" / "source_metadata"
    out = Path(__file__).resolve().parents[2] / "manifests" / "public" / "reconmatic" / "v1.2"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for r in csv.DictReader((meta / "manifest_patches_v1.2.csv").open(encoding="utf-8")):
        p = base() / "original" / "extracted" / r["path"]
        with Image.open(p) as im:
            w, h, fmt = im.width, im.height, im.format
        rows.append({"source_image_id": r["path"].split("/", 1)[1].rsplit(".", 1)[0], "dataset_id": "reconmatic",
                     "dataset_version": "v1.2", "relative_path": r["path"], "checksum_sha256": r["sha256"],
                     "image_width": w, "image_height": h, "image_format": fmt, "source_classes": {r["class"]: 1},
                     "source_split": r["split"], "group_id": None, "group_id_status": "not_provided",
                     "capture_session": r["source_crop"].split("/")[0], "licence": "CC-BY-4.0", "provenance": "public",
                     "stage": "post-demolition", "flags": ["cropped_surface_patch_not_a_scene"]})
    rows.sort(key=lambda x: x["relative_path"])
    wa.write_jsonl(out / "manifest.jsonl", rows)
    print("manifest rows", len(rows))


if __name__ == "__main__":
    {"fetch": fetch, "manifest": manifest}[sys.argv[1]]()
