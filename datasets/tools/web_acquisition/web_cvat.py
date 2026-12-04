"""CVAT route for web images: a separate project from the field pilot. Never uses the field importer.

    python datasets/tools/web_acquisition/web_cvat.py labels --out <new file outside Git>
    python datasets/tools/web_acquisition/web_cvat.py import --export <CVAT for images 1.1 .xml|.zip>
        --annotator ann-XXXX --reviewer rev-XX --verified-utc <ISO 8601> [--dry-run]

`stage` is called by promote.py. Staged copies are EXIF-oriented, metadata-free PNGs named <image_id>.png; the
register keeps the original's SHA-256, source and licence. `import` rasterises reviewed polygons into
`web-segmentation-0.1` sidecars and masks (class table mask-classes-0.1) under
$CORE_DATA_ROOT/web-acquisition/v0.1/training/annotations/. Nothing is overwritten, and nothing is invented:
an image without polygons gets no file. Field code is only read (label list, rasteriser, PNG staging).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "field"))
import cvat_export  # noqa: E402  (read-only reuse: staged_png)
import cvatlib  # noqa: E402  (read-only reuse: label_config, parse_points)
import human_review as hr  # noqa: E402
import training_readiness as tr  # noqa: E402
import wa_common as wa  # noqa: E402
from make_masks import MASK_CLASSES, MASK_TABLE_VERSION, mask_for, png_bytes  # noqa: E402

PROJECT_NAME = "CORE web segmentation v0.3"
PROVENANCE_FIELDS = ("source_page_url", "author", "attribution", "licence_id", "licence_url", "grouping_key",
                     "similarity_group", "visual_sequence")


def stage(dataset: Path, rows: list[dict]) -> list[dict]:
    folder = dataset / "segmentation_candidates" / "cvat_staging"
    folder.mkdir(parents=True, exist_ok=False)
    register = []
    for r in rows:
        data = cvat_export.staged_png(dataset / r["image_path"])
        name = f"{r['image_id']}.png"
        (folder / name).write_bytes(data)
        register.append({"image_id": r["image_id"], "name": name, "original_sha256": r["sha256"],
                         "staged_sha256": hashlib.sha256(data).hexdigest(), "width": r["oriented_width"],
                         "height": r["oriented_height"], "annotation_status": "not_annotated",
                         **{k: r.get(k) for k in PROVENANCE_FIELDS}})
    (dataset / "segmentation_candidates" / "cvat_labels.json").write_text(
        json.dumps(cvatlib.label_config(), indent=1) + "\n", encoding="utf-8", newline="\n")
    return register


def read_export(path: Path) -> ET.Element:
    raw = path.read_bytes()
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = [n for n in z.namelist() if n.endswith("annotations.xml")]
            if len(names) != 1:
                raise ValueError("expected one annotations.xml in the export")
            raw = z.read(names[0])
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        raise ValueError("export declares a DTD or entities; refused")
    root = ET.fromstring(raw)
    if root.tag != "annotations":
        raise ValueError("not a CVAT for images export")
    return root


def convert(export: Path, register: list[dict], annotator: str, reviewer: str, verified_utc: str,
            taxonomy_version: str) -> tuple[list[tuple[dict, bytes]], list[str]]:
    """([(sidecar, mask png bytes)], problems). Any problem means nothing may be written."""
    problems: list[str] = []
    if not tr.annotator(annotator) or not tr.person(reviewer) or annotator == reviewer:
        problems.append("annotator and reviewer must be two different people's pseudonyms (not rev-AI)")
    if not hr._stamp_ok(verified_utc):
        problems.append("--verified-utc must be ISO 8601 with a time zone")
    by_name = {r["name"]: r for r in register}
    out, seen = [], set()
    raw_sha = wa.sha256_file(export)
    for el in read_export(export).findall("image"):
        name = Path(el.get("name", "")).name
        r = by_name.get(name)
        if r is None or name in seen:
            problems.append(f"{name}: not a staged web candidate, or listed twice")
            continue
        seen.add(name)
        w, h = int(el.get("width", 0)), int(el.get("height", 0))
        if (w, h) != (r["width"], r["height"]):
            problems.append(f"{name}: size {(w, h)} differs from the staged image {(r['width'], r['height'])}")
            continue
        regions = []
        for shape in el:
            if shape.tag == "tag":
                continue
            label = shape.get("label")
            if shape.tag != "polygon":
                problems.append(f"{name}: only polygons are accepted, found {shape.tag}")
                continue
            if label not in MASK_CLASSES or label == "no_region":
                problems.append(f"{name}: unknown label {label!r}")
                continue
            ring = cvatlib.parse_points(shape.get("points", ""))
            if len(ring) < 3 or any(not (0 <= x <= w and 0 <= y <= h) for x, y in ring):
                problems.append(f"{name}: polygon with fewer than 3 points or outside the image")
                continue
            regions.append({"label": label, "polygons": [{"exterior": ring}], "z_order": int(shape.get("z_order", 0))})
        if not regions:
            continue                                    # not annotated: stays not annotated
        try:
            mask, counts = mask_for({"image_id": r["image_id"], "image_width": w, "image_height": h,
                                     "regions": regions})
        except ValueError as e:
            problems.append(str(e))
            continue
        data = png_bytes(mask)
        out.append(({
            "schema": tr.SEG_SCHEMA, "image_id": r["image_id"], "image_sha256": r["original_sha256"],
            "class_table": MASK_TABLE_VERSION, "taxonomy_version": taxonomy_version, "annotator": annotator,
            "reviewer": reviewer, "verified_utc": verified_utc, "mask_file": f"{r['image_id']}.png",
            "mask_sha256": hashlib.sha256(data).hexdigest(), "pixel_counts": counts, "width": w, "height": h,
            "staged_sha256": r["staged_sha256"], "export_sha256": raw_sha, "regions": regions,
            "provenance": {k: r.get(k) for k in PROVENANCE_FIELDS},
        }, data))
    return out, problems


def write(root: Path, converted: list[tuple[dict, bytes]]) -> int:
    folder = root / "training" / "annotations"
    folder.mkdir(parents=True, exist_ok=True)
    clash = [d["image_id"] for d, _ in converted
             if (folder / f"{d['image_id']}.json").exists() or (folder / d["mask_file"]).exists()]
    if clash:
        raise FileExistsError(f"annotations already exist for {clash[:3]}")
    for doc, data in converted:
        wa.write_new(folder / doc["mask_file"], data)
        wa.write_new(folder / f"{doc['image_id']}.json", json.dumps(doc, indent=1, sort_keys=True))
    return len(converted)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    labels = sub.add_parser("labels")
    labels.add_argument("--out", type=Path, required=True)
    imp = sub.add_parser("import")
    for flag in ("--export", "--annotator", "--reviewer", "--verified-utc"):
        imp.add_argument(flag, required=True)
    imp.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "labels":
        if hr.inside_repository(a.out):
            ap.error("--out must be outside the repository")
        wa.write_new(a.out, json.dumps(cvatlib.label_config(), indent=1))
        return 0
    import promote
    root = wa.acq_root(create=False)
    register = list(wa.read_jsonl(promote.dataset_dir(root) / "manifests" / "cvat_import.jsonl"))
    version, _ = tr.taxonomy()
    converted, problems = convert(Path(a.export), register, a.annotator, a.reviewer, a.verified_utc, version)
    written = 0 if problems or a.dry_run else write(root, converted)
    print(json.dumps({"annotated_images_in_export": len(converted), "written": written, "problems": problems}, indent=1))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
