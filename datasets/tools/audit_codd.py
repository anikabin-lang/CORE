"""Annotation and integrity audit for CODD v3 (Pascal VOC XML with an extra <polygon> element).

Usage:
    python datasets/tools/audit_codd.py

Reads extracted data + inventory.jsonl + Mendeley source listings (publisher SHA-256).
Writes $CORE_DATA_ROOT/work/codd/v3/annotation_audit.json and images.jsonl.
Reports problems; never modifies source files.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

from common import data_root, read_jsonl, work_dir, write_jsonl

DS, VER = "codd", "v3"
SPLITS = ("training", "validation", "testing")


def poly_points(obj: ET.Element) -> tuple[list[tuple[float, float]], list[str]]:
    issues: list[str] = []
    poly = obj.find("polygon")
    if poly is None:
        return [], ["no_polygon"]
    vals: dict[str, float] = {}
    for c in poly:
        try:
            vals[c.tag] = float(c.text or "")
        except ValueError:
            issues.append(f"bad_polygon_value:{c.tag}")
    n = len([k for k in vals if k.startswith("x")])
    pts = []
    for i in range(1, n + 1):
        if f"x{i}" not in vals or f"y{i}" not in vals:
            issues.append("polygon_index_gap")
            break
        pts.append((vals[f"x{i}"], vals[f"y{i}"]))
    if 0 < len(pts) < 3:
        issues.append("polygon_lt_3_points")
    return pts, issues


def shoelace(pts: list[tuple[float, float]]) -> float:
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def main() -> None:
    root = data_root() / "public" / DS / VER / "original"
    ext = next((root / "extracted").glob("*/*"))  # .../wds85kt64j-3/<dataset folder>
    base_rel = ext.relative_to(root / "extracted").as_posix()
    wd = work_dir(DS, VER)
    inv = {r["path"]: r for r in read_jsonl(wd / "inventory.jsonl")}

    # publisher hashes (Mendeley listing; capped at 1000 entries per folder by the API)
    pub: dict[tuple[str, str], str] = {}
    folders = {f["id"]: f["name"] for f in json.loads((root / "source_metadata" / "folders.json").read_text("utf-8"))}
    for lf in (root / "source_metadata").glob("files_*.json"):
        for f in json.loads(lf.read_text("utf-8")):
            pub[(folders.get(f["folder_id"], "?"), f["filename"])] = f["content_details"]["sha256_hash"]

    summary: dict = {"dataset_id": DS, "version": VER, "splits": {}}
    issues: dict[str, list] = defaultdict(list)
    class_by_split: dict[str, Counter] = defaultdict(Counter)
    flags = Counter()
    images = []
    hash_checked = hash_mismatch = 0
    poly_box_ious = []

    for split in SPLITS:
        d = ext / split
        jpgs = {p.stem: p for p in d.glob("*.jpg")}
        xmls = {p.stem: p for p in d.glob("*.xml")}
        summary["splits"][split] = {"images": len(jpgs), "xml": len(xmls)}
        for s in sorted(set(jpgs) - set(xmls)):
            issues["image_without_xml"].append(f"{split}/{s}")
        for s in sorted(set(xmls) - set(jpgs)):
            issues["xml_without_image"].append(f"{split}/{s}")

        for stem in sorted(set(jpgs) | set(xmls), key=lambda s: (len(s), s)):
            img_rel = f"{base_rel}/{split}/{stem}.jpg"
            xml_rel = f"{base_rel}/{split}/{stem}.xml"
            ir = inv.get(img_rel, {})
            for rel, name in ((img_rel, f"{stem}.jpg"), (xml_rel, f"{stem}.xml")):
                ph = pub.get((split, name))
                if ph and rel in inv:
                    hash_checked += 1
                    if ph != inv[rel]["sha256"]:
                        hash_mismatch += 1
                        issues["publisher_sha256_mismatch"].append(rel)
            if ir and not ir.get("decode_ok", False):
                issues["image_decode_failed"].append(img_rel)
            rec = {"split": split, "stem": stem, "image": img_rel if stem in jpgs else None,
                   "annotation": xml_rel if stem in xmls else None, "classes": {}, "objects": 0}
            if stem in xmls:
                try:
                    tree = ET.parse(xmls[stem])
                except ET.ParseError as e:
                    issues["xml_parse_error"].append(f"{xml_rel}: {e}")
                    images.append(rec)
                    continue
                a = tree.getroot()
                fn = (a.findtext("filename") or "").strip()
                if fn and fn != f"{stem}.jpg":
                    issues["xml_filename_mismatch"].append(f"{xml_rel}: {fn}")
                w = int(float(a.findtext("size/width") or 0))
                h = int(float(a.findtext("size/height") or 0))
                if ir and (w, h) != (ir.get("width"), ir.get("height")):
                    issues["xml_size_vs_image_mismatch"].append(f"{xml_rel}: xml {w}x{h} image {ir.get('width')}x{ir.get('height')}")
                objs = a.findall("object")
                if not objs:
                    issues["empty_annotation"].append(xml_rel)
                seen_boxes = Counter()
                for o in objs:
                    name = (o.findtext("name") or "").strip()
                    class_by_split[split][name] += 1
                    rec["classes"][name] = rec["classes"].get(name, 0) + 1
                    for fl in ("truncated", "difficult", "occluded"):
                        if (o.findtext(fl) or "0").strip() not in ("0", ""):
                            flags[fl] += 1
                    try:
                        bx = tuple(float(o.findtext(f"bndbox/{k}")) for k in ("xmin", "ymin", "xmax", "ymax"))
                    except (TypeError, ValueError):
                        issues["bad_bbox"].append(f"{xml_rel}:{name}")
                        continue
                    seen_boxes[bx] += 1
                    if bx[0] >= bx[2] or bx[1] >= bx[3]:
                        issues["degenerate_bbox"].append(f"{xml_rel}:{name}:{bx}")
                    if bx[0] < 0 or bx[1] < 0 or (w and bx[2] > w) or (h and bx[3] > h):
                        issues["bbox_out_of_bounds"].append(f"{xml_rel}:{name}:{bx}")
                    pts, pi = poly_points(o)
                    for p in pi:
                        issues[p].append(f"{xml_rel}:{name}")
                    if len(pts) >= 3:
                        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                        if min(xs) < 0 or min(ys) < 0 or (w and max(xs) > w) or (h and max(ys) > h):
                            issues["polygon_out_of_bounds"].append(f"{xml_rel}:{name}")
                        if shoelace(pts) < 1.0:
                            issues["polygon_zero_area"].append(f"{xml_rel}:{name}")
                        pb = (min(xs), min(ys), max(xs), max(ys))
                        poly_box_ious.append(iou(bx, pb))
                rec["objects"] = len(objs)
                for bx, c in seen_boxes.items():
                    if c > 1:
                        issues["duplicate_bbox_in_image"].append(f"{xml_rel}:{bx}x{c}")
            images.append(rec)

    ious = sorted(poly_box_ious)
    summary.update({
        "total_images": sum(v["images"] for v in summary["splits"].values()),
        "total_xml": sum(v["xml"] for v in summary["splits"].values()),
        "total_objects": sum(sum(c.values()) for c in class_by_split.values()),
        "objects_by_split_and_class": {s: dict(sorted(c.items())) for s, c in class_by_split.items()},
        "objects_by_class": dict(sorted(sum(class_by_split.values(), Counter()).items())),
        "object_flags_nonzero": dict(flags),
        "publisher_hash_check": {"files_checked": hash_checked, "mismatches": hash_mismatch,
                                  "note": "Mendeley listing API returns at most 1000 files per folder"},
        "polygon_vs_bbox_iou": {
            "n": len(ious),
            "p01": ious[int(0.01 * len(ious))] if ious else None,
            "p05": ious[int(0.05 * len(ious))] if ious else None,
            "median": ious[len(ious) // 2] if ious else None,
            "below_0_5": sum(1 for x in ious if x < 0.5),
        },
        "issue_counts": {k: len(v) for k, v in sorted(issues.items())},
        "issues": {k: v[:50] for k, v in sorted(issues.items())},
    })
    (wd / "annotation_audit.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_jsonl(wd / "images.jsonl", images)
    print(json.dumps({k: summary[k] for k in summary if k != "issues"}, indent=1))


if __name__ == "__main__":
    main()
