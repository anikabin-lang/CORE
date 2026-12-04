"""Annotation and integrity audit for CDW-Seg v1 (COCO JSON, VOC PNG masks, Labelme JSON originals).

Usage:
    python datasets/tools/audit_cdwseg.py

Reads extracted archives + inventory.jsonl. Writes:
    $CORE_DATA_ROOT/work/cdw-seg/v1/annotation_audit.json
    $CORE_DATA_ROOT/work/cdw-seg/v1/images.jsonl
Reports problems; never modifies source files.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from common import data_root, read_jsonl, work_dir, write_jsonl

DS, VER = "cdw-seg", "v1"
Image.MAX_IMAGE_PIXELS = None


def voc_stats(args: tuple[str, str]) -> dict:
    cls_png, obj_png = args
    out: dict = {}
    with Image.open(cls_png) as im:
        a = np.asarray(im)
        u, c = np.unique(a, return_counts=True)
        out["class_pixels"] = {int(k): int(v) for k, v in zip(u, c)}
        out["mask_size"] = [im.width, im.height]
        out["mask_mode"] = im.mode
    with Image.open(obj_png) as im:
        b = np.asarray(im)
        ids = np.unique(b)
        out["object_ids"] = int(len([i for i in ids if i != 0]))
        # instances whose pixels map to >1 class (inconsistency between object and class masks)
        mixed = 0
        for i in ids:
            if i == 0:
                continue
            cl = np.unique(a[b == i])
            if len(cl) > 1:
                mixed += 1
        out["object_ids_spanning_classes"] = mixed
    return out


def main() -> None:
    root = data_root() / "public" / DS / VER / "original" / "extracted"
    wd = work_dir(DS, VER)
    inv = {r["path"]: r for r in read_jsonl(wd / "inventory.jsonl")}
    issues: dict[str, list] = defaultdict(list)

    coco_dir = root / "Ground_Truths_COCO_Format" / "Ground_Truths_COCO_Format"
    voc_dir = root / "Ground_Truths_VOC_Format" / "Ground_Truths_VOC_Format"
    orig_root = root / "Original_Images_and_Annotation_Files"
    coco = json.loads((coco_dir / "annotations.json").read_text("utf-8"))
    cats = {c["id"]: c["name"] for c in coco["categories"]}
    images = {i["id"]: i for i in coco["images"]}
    anns_by_img: dict[int, list] = defaultdict(list)
    for a in coco["annotations"]:
        anns_by_img[a["image_id"]].append(a)

    # --- COCO schema checks
    ids = [a["id"] for a in coco["annotations"]]
    if len(ids) != len(set(ids)):
        issues["coco_duplicate_annotation_ids"].append(len(ids) - len(set(ids)))
    for a in coco["annotations"]:
        if a["image_id"] not in images:
            issues["coco_annotation_unknown_image"].append(a["id"])
        if a["category_id"] not in cats or cats[a["category_id"]] == "_background_":
            issues["coco_annotation_bad_or_background_category"].append(a["id"])
        segs = a.get("segmentation")
        if not isinstance(segs, list) or not segs:
            issues["coco_non_polygon_or_empty_segmentation"].append(a["id"])
        else:
            for p in segs:
                if len(p) < 6 or len(p) % 2:
                    issues["coco_polygon_lt_3_points_or_odd"].append(a["id"])
        x, y, w, h = a["bbox"]
        img = images.get(a["image_id"])
        if w <= 0 or h <= 0 or a.get("area", 0) <= 0:
            issues["coco_degenerate_bbox_or_area"].append(a["id"])
        if img and (x < -1 or y < -1 or x + w > img["width"] + 1 or y + h > img["height"] + 1):
            issues["coco_bbox_out_of_bounds"].append(a["id"])
        if a.get("iscrowd"):
            issues["coco_iscrowd"].append(a["id"])
    if any("\\" in i["file_name"] for i in images.values()):
        issues["coco_file_name_uses_backslash"].append(
            sum(1 for i in images.values() if "\\" in i["file_name"]))

    # --- per-image records + COCO vs files vs VOC
    rows = []
    jobs = []
    for iid, info in sorted(images.items()):
        stem = Path(info["file_name"].replace("\\", "/")).stem
        coco_img_rel = f"Ground_Truths_COCO_Format/Ground_Truths_COCO_Format/{info['file_name'].replace(chr(92), '/')}"
        voc_img_rel = f"Ground_Truths_VOC_Format/Ground_Truths_VOC_Format/JPEGImages/{stem}.jpg"
        ir = inv.get(coco_img_rel)
        if ir is None:
            issues["coco_image_file_missing"].append(coco_img_rel)
        elif (ir.get("width"), ir.get("height")) != (info["width"], info["height"]):
            issues["coco_size_vs_file_mismatch"].append(
                f"{stem}: coco {info['width']}x{info['height']} file {ir.get('width')}x{ir.get('height')}")
        vr = inv.get(voc_img_rel)
        if ir and vr and ir["sha256"] != vr["sha256"]:
            issues["coco_vs_voc_jpeg_bytes_differ"].append(stem)
        if not anns_by_img.get(iid):
            issues["image_without_annotations"].append(stem)
        cc = Counter(cats[a["category_id"]] for a in anns_by_img.get(iid, []))
        rows.append({"stem": stem, "coco_image_id": iid, "width": info["width"], "height": info["height"],
                     "classes": dict(sorted(cc.items())), "objects": sum(cc.values())})
        jobs.append((str(voc_dir / "SegmentationClassPNG" / f"{stem}.png"),
                     str(voc_dir / "SegmentationObjectPNG" / f"{stem}.png")))

    with ProcessPoolExecutor(max_workers=6) as ex:
        voc = list(ex.map(voc_stats, jobs, chunksize=4))
    pix_total = Counter()
    for r, v in zip(rows, voc):
        r["voc"] = v
        for k, n in v["class_pixels"].items():
            pix_total[k] += n
        coco_cls_ids = {cid for cid, name in cats.items() if name in r["classes"]}
        voc_cls_ids = {k for k in v["class_pixels"] if k != 0}
        if coco_cls_ids != voc_cls_ids:
            issues["coco_vs_voc_class_set_mismatch"].append(
                f"{r['stem']}: coco_only={sorted(coco_cls_ids - voc_cls_ids)} voc_only={sorted(voc_cls_ids - coco_cls_ids)}")
        if v["object_ids"] != r["objects"]:
            issues["coco_vs_voc_instance_count_mismatch"].append(
                f"{r['stem']}: coco {r['objects']} voc_object_ids {v['object_ids']}")
        if v["object_ids_spanning_classes"]:
            issues["voc_object_id_spans_multiple_classes"].append(f"{r['stem']}: {v['object_ids_spanning_classes']}")
        if tuple(v["mask_size"]) != (r["width"], r["height"]):
            issues["voc_mask_size_mismatch"].append(r["stem"])

    # --- Labelme originals (if extracted)
    labelme = {"present": False}
    lm_files = sorted(orig_root.rglob("*.json")) if orig_root.exists() else []
    if lm_files:
        labelme = {"present": True, "json_files": len(lm_files), "labels": Counter(), "shape_types": Counter(),
                   "shapes": 0, "image_files": 0, "parse_errors": 0}
        lm_imgs = [p for p in orig_root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")]
        labelme["image_files"] = len(lm_imgs)
        by_stem = {r["stem"]: r for r in rows}
        for p in lm_files:
            try:
                j = json.loads(p.read_text("utf-8"))
            except Exception:
                labelme["parse_errors"] += 1
                issues["labelme_parse_error"].append(p.name)
                continue
            shapes = j.get("shapes", [])
            labelme["shapes"] += len(shapes)
            for s in shapes:
                labelme["labels"][s.get("label")] += 1
                labelme["shape_types"][s.get("shape_type")] += 1
            r = by_stem.get(p.stem)
            if r is None:
                issues["labelme_json_without_coco_image"].append(p.name)
            elif len(shapes) != r["objects"]:
                issues["labelme_vs_coco_shape_count_mismatch"].append(f"{p.stem}: labelme {len(shapes)} coco {r['objects']}")
            if r is not None:
                r["labelme"] = {"path": p.relative_to(root).as_posix(), "shapes": len(shapes),
                                "imageHeight": j.get("imageHeight"), "imageWidth": j.get("imageWidth")}
        labelme["labels"] = dict(labelme["labels"].most_common())
        labelme["shape_types"] = dict(labelme["shape_types"])

    by_cls = Counter()
    for r in rows:
        by_cls.update(r["classes"])
    summary = {
        "dataset_id": DS, "version": VER,
        "coco_categories": cats,
        "images": len(images), "annotations": len(coco["annotations"]),
        "objects_by_class": dict(sorted(by_cls.items())),
        "images_containing_class": dict(sorted(Counter(c for r in rows for c in r["classes"]).items())),
        "voc_class_pixels_by_index": {f"{k}:{cats.get(k, '?')}": v for k, v in sorted(pix_total.items())},
        "voc_labelled_pixels_excl_background": sum(v for k, v in pix_total.items() if k != 0),
        "image_sizes": dict(Counter(f"{r['width']}x{r['height']}" for r in rows)),
        "objects_per_image": {"min": min(r["objects"] for r in rows), "median": sorted(r["objects"] for r in rows)[len(rows) // 2],
                              "max": max(r["objects"] for r in rows)},
        "labelme": labelme,
        "issue_counts": {k: len(v) for k, v in sorted(issues.items())},
        "issues": {k: v[:50] for k, v in sorted(issues.items())},
    }
    (wd / "annotation_audit.json").write_text(json.dumps(summary, indent=1, default=str), encoding="utf-8")
    write_jsonl(wd / "images.jsonl", rows)
    print(json.dumps({k: v for k, v in summary.items() if k != "issues"}, indent=1, default=str))


if __name__ == "__main__":
    main()
