"""Build per-image metadata manifests (committed to Git) from audit outputs (kept outside Git).

Usage:
    python datasets/tools/build_manifest.py codd
    python datasets/tools/build_manifest.py cdw-seg

Writes datasets/manifests/public/<id>/<version>/manifest.jsonl inside the repository.
Manifests contain metadata only: paths are relative to the dataset's `files_root`
(declared in dataset.yaml, itself relative to $CORE_DATA_ROOT), never absolute,
and no media bytes. group_id is only filled when the SOURCE provides it; inferred groupings
live in split files, never here.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from common import REPO_ROOT, data_root, read_jsonl, work_dir, write_jsonl

CFG = {
    "codd": {"version": "v3", "licence": "CC-BY-4.0", "annotation_format": "pascal_voc_xml_with_polygon"},
    "cdw-seg": {"version": "v1", "licence": "CC0-1.0", "annotation_format": "coco_json+voc_png+labelme_json"},
}


def out_path(ds: str) -> Path:
    return REPO_ROOT / "datasets" / "manifests" / "public" / ds / CFG[ds]["version"] / "manifest.jsonl"


def codd() -> list[dict]:
    ver = CFG["codd"]["version"]
    wd = work_dir("codd", ver)
    inv = {r["path"]: r for r in read_jsonl(wd / "inventory.jsonl")}
    audit = json.loads((wd / "annotation_audit.json").read_text("utf-8"))
    om = json.loads((wd / "object_matches.json").read_text("utf-8"))
    cross = {x for r in om["strong_pairs_list"] if r["a"].split("/")[0] != r["b"].split("/")[0] for x in (r["a"], r["b"])}
    in_comp = {x for c in om["components"] for x in c}
    flagged = {}
    for k, lst in audit["issues"].items():
        for item in lst:
            key = item.split("(CODD)/")[-1].split(".xml")[0]
            flagged.setdefault(key, []).append(k)
    # paths are relative to files_root declared in dataset.yaml
    root_rel = "wds85kt64j-3/Construction and Demolition Waste Object Detection Dataset  (CODD)/"
    strip = lambda p: p[len(root_rel):] if p and p.startswith(root_rel) else p
    rows = []
    for r in read_jsonl(wd / "images.jsonl"):
        sid = f'{r["split"]}/{r["stem"]}'
        ir = inv.get(r["image"], {}) if r["image"] else {}
        ar = inv.get(r["annotation"], {}) if r["annotation"] else {}
        flags = sorted(set(flagged.get(sid, [])))
        if sid in in_comp:
            flags.append("object_reoccurs_in_other_image")
        if sid in cross:
            flags.append("object_reoccurs_across_source_splits")
        rows.append({
            "dataset_id": "codd",
            "dataset_version": ver,
            "source_image_id": sid,
            "source_split": r["split"],
            "relative_path": strip(r["image"]),
            "checksum_sha256": ir.get("sha256"),
            "image_width": ir.get("width"),
            "image_height": ir.get("height"),
            "image_format": ir.get("format"),
            "annotation_path": strip(r["annotation"]),
            "annotation_sha256": ar.get("sha256"),
            "source_classes": r["classes"],
            "instances": r["objects"],
            "group_id": None,
            "group_id_status": "not_provided_by_source",
            "licence": CFG["codd"]["licence"],
            "provenance": "public",
            "stage": "post-demolition",
            "flags": flags,
        })
    return rows


def cdwseg() -> list[dict]:
    ver = CFG["cdw-seg"]["version"]
    wd = work_dir("cdw-seg", ver)
    inv = {r["path"]: r for r in read_jsonl(wd / "inventory.jsonl")}
    dup_path = wd / "duplicates.json"
    near, exact = set(), set()
    if dup_path.exists():
        d = json.loads(dup_path.read_text("utf-8"))
        for c in d["near_duplicate_clusters"]:
            near.update(Path(p).stem for p in c)
        for c in d["exact_duplicate_groups"]:
            exact.update(Path(p).stem for p in c)
    orig_imgs = {Path(p).stem: p for p in inv if p.startswith("Original_Images_and_Annotation_Files/")
                 and Path(p).suffix.lower() in (".jpg", ".jpeg", ".png")}
    rows = []
    for r in read_jsonl(wd / "images.jsonl"):
        stem = r["stem"]
        # primary image = derived COCO JPEG: EXIF orientation already applied, so it is pixel-aligned
        # with COCO, VOC and Labelme coordinates (verified for all 430 images)
        img_rel = f"Ground_Truths_COCO_Format/Ground_Truths_COCO_Format/JPEGImages/{stem}.jpg"
        ir = inv.get(img_rel, {})
        orig_rel = orig_imgs.get(stem)
        orr = inv.get(orig_rel, {}) if orig_rel else {}
        exif = orr.get("exif", {})
        flags = []
        if stem in near:
            flags.append("perceptual_near_duplicate")
        if stem in exact:
            flags.append("exact_duplicate_image_with_different_annotation")
        if "GPSInfo" in exif:
            flags.append("original_has_exif_gps")
        if exif.get("Orientation") not in (None, "1"):
            flags.append("original_requires_exif_transpose")
        if r.get("labelme") and r["labelme"]["shapes"] != r["objects"]:
            flags.append("labelme_has_shapes_absent_from_coco")
        rows.append({
            "dataset_id": "cdw-seg",
            "dataset_version": ver,
            "source_image_id": stem,
            "source_split": None,
            "relative_path": img_rel,
            "checksum_sha256": ir.get("sha256"),
            "image_width": ir.get("width"),
            "image_height": ir.get("height"),
            "image_format": ir.get("format"),
            "original_image_path": orig_rel,
            "original_sha256": orr.get("sha256"),
            "original_width": orr.get("width"),
            "original_height": orr.get("height"),
            "original_exif_orientation": exif.get("Orientation"),
            "capture_datetime_exif": exif.get("DateTimeOriginal") or exif.get("DateTime"),
            "capture_device_exif": " ".join(x for x in (exif.get("Make"), exif.get("Model")) if x and x != "--") or None,
            "annotation_path": {
                "coco": "Ground_Truths_COCO_Format/Ground_Truths_COCO_Format/annotations.json",
                "coco_image_id": r["coco_image_id"],
                "voc_class_png": f"Ground_Truths_VOC_Format/Ground_Truths_VOC_Format/SegmentationClassPNG/{stem}.png",
                "voc_object_png": f"Ground_Truths_VOC_Format/Ground_Truths_VOC_Format/SegmentationObjectPNG/{stem}.png",
                "labelme": r["labelme"]["path"] if r.get("labelme") else None,
            },
            "source_classes": r["classes"],
            "instances": r["objects"],
            "labelme_shapes": r["labelme"]["shapes"] if r.get("labelme") else None,
            "group_id": None,
            "group_id_status": "not_provided_by_source",
            "licence": CFG["cdw-seg"]["licence"],
            "provenance": "public",
            "stage": "post-demolition",
            "flags": flags,
        })
    return rows


def main() -> None:
    ds = sys.argv[1]
    data_root()  # validates CORE_DATA_ROOT is outside the repo
    rows = codd() if ds == "codd" else cdwseg()
    n = write_jsonl(out_path(ds), rows)
    print(f"{n} records -> {out_path(ds).relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
