"""Audit CDW-Seg v1 train/val data and freeze it as CORE_CDW_SEGMENTATION_v1.0.

Only train and val are ever opened. Manifest rows for other ids are skipped on their raw id and never
parsed (`experiments.e2.read_manifest_allowed`); no path is built for them. Source files are opened
read-only and copied byte for byte. Defects are recorded, never repaired. A snapshot with a blocking
finding is written as `<name>-candidate`, never under the release name.

The audit runs first on the source; the snapshot is then written to `<dest>.building`, re-verified and
renamed. An existing destination is never overwritten.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import zipfile
import zlib
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from PIL import Image, ImageDraw

from experiments.e2 import (E2Config, load_label_space, patch_targets, padded, read_jsonl, read_manifest_allowed,
                            resize_dims)
from experiments.weights import sha256_file

SNAPSHOT_NAME = "CORE_CDW_SEGMENTATION_v1.0"
SPLITS = ("train", "val")
GPS_IFD = 0x8825
NEAR_P, NEAR_D, UNC_P, UNC_D = 6, 10, 12, 16  # as datasets/tools/duplicates.py and the split summary
LABELME_MIN_AGREEMENT = 0.95

EXCLUDED_SOURCES = [
    ("CODD v3", "detection annotations; masks are SAM pseudo-labels; different taxonomy"),
    ("RECONMATIC v1.2", "laboratory patch classification; not full-scene segmentation"),
    ("Wikimedia web acquisition v0.1", "0 human-approved images, 0 masks, open provenance and privacy decisions"),
    ("ReCoDeWaste", "no appropriate licence"),
    ("AI screening decisions, pseudo-labels, visual shortlists", "never ground truth"),
]


class BuildError(RuntimeError):
    pass


@dataclass(frozen=True)
class BuildPaths:
    manifest_dir: Path      # datasets/manifests/public/cdw-seg/v1
    mapping_path: Path
    data_root: Path
    split_id: str = "cdw-seg-v1-inferred-groups-v0"


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows)


def _phash_functions():
    """Reuse the ingestion tools' perceptual hashes (datasets/tools/common.py)."""
    import importlib.util
    p = Path(__file__).resolve().parents[2] / "datasets" / "tools" / "common.py"
    spec = importlib.util.spec_from_file_location("core_dataset_common", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.phash, m.dhash


def _rasterise_labelme(path: Path, size: tuple[int, int], ids: dict[str, int]) -> tuple[np.ndarray, Counter, list[str]]:
    doc = json.loads(path.read_text("utf-8"))
    canvas = Image.new("L", size, 0)
    draw = ImageDraw.Draw(canvas)
    counts: Counter = Counter()
    other: list[str] = []
    for s in doc.get("shapes", []):
        label, kind, pts = s.get("label"), s.get("shape_type", "polygon"), [tuple(p) for p in s.get("points", [])]
        counts[label] += 1
        value = ids.get(label, 0)  # labels outside the published ground truth (GL) are class 0 there
        if kind == "polygon" and len(pts) >= 3:
            draw.polygon(pts, fill=value)
        elif kind == "rectangle" and len(pts) == 2:
            (x0, y0), (x1, y1) = pts
            draw.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], fill=value)
        else:
            other.append(f"{label}:{kind}:{len(pts)}")
    return np.asarray(canvas), counts, other


def _crc_matches(path: Path, archive: zipfile.ZipFile, member: str) -> bool:
    try:
        info = archive.getinfo(member)
    except KeyError:
        return False
    data = path.read_bytes()
    return len(data) == info.file_size and zlib.crc32(data) == info.CRC


def audit(paths: BuildPaths, *, expected_counts: dict[str, int] | None = None,
          e2_checksums: Path | None = None, verify_archives: bool = True, log=print) -> dict:
    cfg = E2Config()
    phash, dhash = _phash_functions()
    ds = yaml.safe_load((paths.manifest_dir / "dataset.yaml").read_text("utf-8"))
    mapping = yaml.safe_load(paths.mapping_path.read_text("utf-8"))
    space = load_label_space(paths.mapping_path)
    label_ids = {l["source_label"]: int(l["source_id"]) for l in mapping["labels"] if l.get("source_id") is not None}
    id_label = {v: k for k, v in label_ids.items()}
    valid_values = set(id_label)

    split_file = paths.manifest_dir / "splits" / f"{paths.split_id}.jsonl"
    split_rows = list(read_jsonl(split_file))  # ids, partition and group only
    if len({r["source_image_id"] for r in split_rows}) != len(split_rows):
        raise BuildError("split file lists an id more than once")
    part = {r["source_image_id"]: r["split"] for r in split_rows if r["split"] in SPLITS}
    group = {r["source_image_id"]: r["inferred_group"] for r in split_rows if r["split"] in SPLITS}
    split_counts = dict(Counter(r["split"] for r in split_rows))
    manifest_path = paths.manifest_dir / "manifest.jsonl"
    records = {r["source_image_id"]: r for r in read_manifest_allowed(manifest_path, set(part))}

    issues: list[dict] = []
    blockers: list[str] = []

    def issue(image: str | None, code: str, detail: str, disposition: str, severity: str = "warning") -> None:
        issues.append({"image_id": image, "code": code, "severity": severity, "detail": detail,
                       "disposition": disposition})
        if severity == "blocker":
            blockers.append(f"{image or '-'}: {code}: {detail}")

    for sid in sorted(set(part) - set(records)):
        issue(sid, "missing_manifest_record", "split id has no manifest row", "blocks release", "blocker")
    if len(records) != len(part):
        raise BuildError("; ".join(blockers[:5]))
    if expected_counts and {k: split_counts.get(k, 0) for k in expected_counts} != expected_counts:
        issue(None, "split_counts", f"{split_counts} != {expected_counts}", "blocks release", "blocker")

    # ---------------------------------------------------------------- licence and source integrity
    files_root = paths.data_root / ds["extraction"]["files_root"]
    original_root = files_root.parent
    lic: dict[str, Any] = {"declared_spdx": ds.get("licence", {}).get("spdx"), "url": ds.get("licence", {}).get("url")}
    meta = original_root / "source_metadata" / "figshare_article.json"
    if meta.is_file():
        art = json.loads(meta.read_text("utf-8"))
        lic.update({"evidence_file": meta.relative_to(paths.data_root).as_posix(), "evidence_sha256": sha256_file(meta),
                    "evidence_licence_name": art.get("license", {}).get("name"),
                    "evidence_licence_url": art.get("license", {}).get("url"), "evidence_doi": art.get("doi"),
                    "evidence_version": art.get("version")})
    lic["verified"] = lic.get("declared_spdx") == "CC0-1.0" and "publicdomain/zero/1.0" in str(lic.get("evidence_licence_url"))
    if not lic["verified"]:
        issue(None, "licence_unverified", json.dumps(lic, sort_keys=True), "blocks release", "blocker")

    archives: dict[str, zipfile.ZipFile] = {}
    archive_results = []
    for a in ds.get("acquisition", {}).get("archives", []):
        p = original_root / "archives" / a["file"]
        if not p.is_file():
            issue(None, "archive_missing", a["file"], "blocks release", "blocker")
            continue
        if verify_archives:
            log(f"hashing archive {a['file']}")
            ok = sha256_file(p) == a["sha256"]  # opaque bytes; members are not decoded
            archive_results.append({"file": a["file"], "sha256": a["sha256"], "match": ok})
            if not ok:
                issue(None, "archive_hash_mismatch", a["file"], "blocks release", "blocker")
        archives[Path(a["file"]).stem] = zipfile.ZipFile(p)
    if not archive_results and verify_archives:
        issue(None, "no_archives", "dataset.yaml lists no archives", "blocks release", "blocker")

    def from_archive(sid: str, rel: str) -> None:
        top, _, member = rel.partition("/")
        if top not in archives or not _crc_matches(files_root / rel, archives[top], member):
            issue(sid, "extracted_file_differs_from_archive", rel, "blocks release", "blocker")

    # ---------------------------------------------------------------- per image
    items: dict[str, dict] = {}
    pixels = {s: Counter() for s in SPLITS}
    images_with = {s: Counter() for s in SPLITS}
    instances = {s: Counter() for s in SPLITS}
    patch_counts = {s: Counter() for s in SPLITS}
    labelme_totals: Counter = Counter()
    agreements: list[float] = []
    exif_gps = {"derived_jpeg": 0, "original": 0}
    pre = cfg.preprocess
    for n, sid in enumerate(sorted(part), 1):
        if n % 50 == 0:
            log(f"audited {n}/{len(part)}")
        rec, split = records[sid], part[sid]
        ann = rec["annotation_path"]
        img_rel, mask_rel, lm_rel = rec["relative_path"], ann["voc_class_png"], ann.get("labelme")
        img_p, mask_p = files_root / img_rel, files_root / mask_rel
        if not img_p.is_file() or not mask_p.is_file():
            issue(sid, "missing_file", f"image={img_p.is_file()} mask={mask_p.is_file()}", "blocks release", "blocker")
            continue
        if Path(img_rel).stem != sid or Path(mask_rel).stem != sid:
            issue(sid, "image_mask_name_mismatch", f"{img_rel} / {mask_rel}", "blocks release", "blocker")
        img_sha, mask_sha = sha256_file(img_p), sha256_file(mask_p)
        if img_sha != rec["checksum_sha256"]:
            issue(sid, "image_hash_differs_from_manifest", img_sha, "blocks release", "blocker")
        if archives:
            from_archive(sid, img_rel)
            from_archive(sid, mask_rel)
        try:
            with Image.open(img_p) as im:
                exif = im.getexif()
                im.load()
                size, fmt = im.size, im.format
                rgb = im.convert("RGB")
            with Image.open(mask_p) as m:
                if m.mode not in ("P", "L"):
                    raise ValueError(f"mask mode {m.mode}")
                m.load()
                mask_size = m.size
                mask = np.asarray(m, dtype=np.uint8).copy()
        except Exception as e:  # noqa: BLE001
            issue(sid, "undecodable", f"{type(e).__name__}: {e}", "blocks release", "blocker")
            continue
        if size != (rec["image_width"], rec["image_height"]) or mask_size != size:
            issue(sid, "dimension_mismatch", f"image {size}, mask {mask_size}, manifest "
                  f"{(rec['image_width'], rec['image_height'])}", "blocks release", "blocker")
            continue
        if exif.get(0x0112, 1) != 1:
            issue(sid, "derived_image_has_orientation_tag", str(exif.get(0x0112)), "blocks release", "blocker")
        if exif.get_ifd(GPS_IFD):
            exif_gps["derived_jpeg"] += 1
        values, counts = np.unique(mask, return_counts=True)
        bad = sorted(int(v) for v in values if int(v) not in valid_values)
        if bad:
            issue(sid, "invalid_mask_values", str(bad), "blocks release", "blocker")
            continue
        for v, c in zip(values, counts):
            pixels[split][id_label[int(v)]] += int(c)
            images_with[split][id_label[int(v)]] += 1
        for label, c in rec.get("source_classes", {}).items():
            instances[split][label] += c
        if not (mask > 0).any():
            issue(sid, "empty_mask", "no labelled pixel", "kept as published; contributes no target")

        nw, nh = resize_dims(*size, pre.long_side)
        grid = (padded(nh, pre.pad_multiple) // pre.pad_multiple, padded(nw, pre.pad_multiple) // pre.pad_multiple)
        target = patch_targets(mask, space, (nh, nw), grid, pre.pad_multiple, cfg.targets)
        for v, c in zip(*np.unique(target, return_counts=True)):
            name = "ignore_255" if int(v) == cfg.targets.ignore_index else space.scored[int(v)].name
            patch_counts[split][name] += int(c)
        if not (target != cfg.targets.ignore_index).any():
            issue(sid, "no_scored_patch", "every patch is ignored", "kept; contributes no training target")

        orig_p = files_root / rec["original_image_path"]
        if not orig_p.is_file() or sha256_file(orig_p) != rec["original_sha256"]:
            issue(sid, "original_image_differs_from_manifest", rec["original_image_path"],
                  "recorded; original is not used for training")
        else:
            with Image.open(orig_p) as o:
                exif_gps["original"] += bool(o.getexif().get_ifd(GPS_IFD))

        labelme_sha = None
        if lm_rel and (files_root / lm_rel).is_file():
            labelme_sha = sha256_file(files_root / lm_rel)
            raster, lm_counts, other = _rasterise_labelme(files_root / lm_rel, size, label_ids)
            labelme_totals.update(lm_counts)
            if other:
                issue(sid, "labelme_unrasterised_shapes", ", ".join(other), "kept as published", "info")
            published = {k: v for k, v in lm_counts.items() if k in label_ids}
            if published != rec.get("source_classes", {}):
                issue(sid, "labelme_instance_counts_differ", f"labelme {published} vs manifest "
                      f"{rec.get('source_classes')}", "VOC class mask used as published")
            union = (mask > 0) | (raster > 0)
            agree = float((mask[union] == raster[union]).mean()) if union.any() else 1.0
            agreements.append(agree)
            if agree < LABELME_MIN_AGREEMENT:
                issue(sid, "mask_polygon_disagreement", f"pixel agreement {agree:.4f} over labelled union",
                      "kept as published; VOC class mask used")
            if lm_counts.get("GL"):
                issue(sid, "glass_labelme_only", f"{lm_counts['GL']} GL polygon(s), class 0 in the VOC mask",
                      "ignored (unlabelled), per protocol 4.4", "info")
        else:
            issue(sid, "labelme_missing", str(lm_rel), "VOC class mask used; correspondence not cross-checked")

        items[sid] = {"split": split, "group": group[sid], "rec": rec, "img_rel": img_rel, "mask_rel": mask_rel,
                      "image_sha256": img_sha, "mask_sha256": mask_sha, "labelme_sha256": labelme_sha,
                      "size": size, "format": fmt, "phash": phash(rgb), "dhash": dhash(rgb),
                      "values": [int(v) for v in values]}
    for z in archives.values():
        z.close()

    # ---------------------------------------------------------------- duplicates and leakage
    by_sha: dict[str, list[str]] = defaultdict(list)
    for sid, it in items.items():
        by_sha[it["image_sha256"]].append(sid)
    exact = sorted(sorted(v) for v in by_sha.values() if len(v) > 1)
    exact_report = []
    for g in exact:
        crosses = len({items[s]["split"] for s in g}) > 1
        masks = []
        for s in g:
            with Image.open(files_root / items[s]["mask_rel"]) as m:
                masks.append(np.asarray(m, dtype=np.uint8).copy())
        union = np.logical_or.reduce([m > 0 for m in masks])
        agree = float(np.logical_and.reduce([m == masks[0] for m in masks])[union].mean()) if union.any() else 1.0
        exact_report.append({"ids": g, "splits": sorted({items[s]["split"] for s in g}),
                             "mask_agreement_on_labelled_union": round(agree, 4)})
        for s in g:
            issue(s, "exact_duplicate_image", f"identical bytes with {[x for x in g if x != s]}; "
                  f"mask agreement {agree:.4f}",
                  "blocks release" if crosses else "kept as published, both annotations, same split",
                  "blocker" if crosses else "warning")
    near, uncertain = [], []
    ids = sorted(items)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            x, y = items[a], items[b]
            if x["split"] == y["split"] or x["image_sha256"] == y["image_sha256"]:
                continue
            dp, dd = (x["phash"] ^ y["phash"]).bit_count(), (x["dhash"] ^ y["dhash"]).bit_count()
            pair = {"a": a, "b": b, "phash_dist": dp, "dhash_dist": dd}
            if dp <= NEAR_P and dd <= NEAR_D:
                near.append(pair)
                issue(a, "near_duplicate_across_splits", json.dumps(pair), "blocks release", "blocker")
            elif dp <= UNC_P or dd <= UNC_D:
                uncertain.append(pair)
                issue(a, "possible_near_duplicate_across_splits", json.dumps(pair),
                      "split unchanged; hash-only candidate, listed for human review")
    groups = defaultdict(set)
    for r in split_rows:
        groups[r["inferred_group"]].add(r["split"])
    spanning = sorted(g for g, s in groups.items() if len(s) > 1)
    if spanning:
        issue(None, "inferred_group_spans_splits", f"{len(spanning)} group(s)", "blocks release", "blocker")
    times = {s: [] for s in SPLITS}
    for it in items.values():
        t = it["rec"].get("capture_datetime_exif")
        if t:
            times[it["split"]].append(datetime.strptime(t, "%Y:%m:%d %H:%M:%S").timestamp())
    gap = None
    if times["train"] and times["val"]:
        tr = np.sort(np.array(times["train"]))
        gap = float(min(np.abs(tr - v).min() for v in times["val"])) / 60.0

    e2_match = None
    if e2_checksums is not None:
        want = {l.split()[0] for l in e2_checksums.read_text("utf-8").splitlines() if l.strip()}
        have = {it["image_sha256"] for it in items.values()}
        e2_match = {"file": e2_checksums.name, "sha256": sha256_file(e2_checksums), "e2_unique": len(want),
                    "snapshot_unique": len(have), "identical": want == have}
        if want != have:
            issue(None, "differs_from_e2_inputs", f"{len(want - have)} missing, {len(have - want)} extra",
                  "blocks release", "blocker")
    if not blockers and len(items) != len(part):
        issue(None, "silent_drop", f"{len(items)} of {len(part)}", "blocks release", "blocker")

    return {
        "paths": paths, "dataset_yaml": ds, "mapping": mapping, "space": space, "items": items,
        "split_counts": split_counts, "issues": issues, "blockers": blockers,
        "summary": {
            "images": {s: sum(it["split"] == s for it in items.values()) for s in SPLITS},
            "test_images_sealed": split_counts.get("test", 0),
            "inferred_groups": {s: len({it["group"] for it in items.values() if it["split"] == s}) for s in SPLITS},
            "pixels": {s: dict(pixels[s]) for s in SPLITS},
            "images_with_label": {s: dict(images_with[s]) for s in SPLITS},
            "instances": {s: dict(instances[s]) for s in SPLITS},
            "patch_targets": {s: dict(patch_counts[s]) for s in SPLITS},
            "labelme_shapes": dict(labelme_totals),
            "mask_polygon_agreement": ({"n": len(agreements), "min": round(min(agreements), 4),
                                        "median": round(float(np.median(agreements)), 4)} if agreements else None),
            "exact_duplicate_groups": exact_report, "near_duplicate_cross_split": near,
            "uncertain_cross_split": uncertain, "groups_spanning_splits": len(spanning),
            "min_capture_gap_train_val_minutes": None if gap is None else round(gap, 1),
            "images_with_capture_time": {s: len(times[s]) for s in SPLITS},
            "exif_gps_images": exif_gps, "licence": lic, "archives": archive_results, "e2_input_match": e2_match,
            "issue_counts": dict(Counter(i["code"] for i in issues)), "blockers": len(blockers),
            "source_hashes": {"manifest.jsonl": sha256_file(manifest_path),
                              "dataset.yaml": sha256_file(paths.manifest_dir / "dataset.yaml"),
                              "split_file": sha256_file(split_file), "mapping": sha256_file(paths.mapping_path)},
        },
    }


# ============================================================================ freeze

def taxonomy(mapping: dict, space) -> dict:
    scored = [c.id for c in space.scored]
    out = []
    for l in mapping["labels"]:
        sid = l.get("source_id")
        c = None if sid is None else space.get(sid)
        out.append({"source_label": l["source_label"], "mask_value": sid,
                    "core_candidate": l.get("core_candidate"), "mapping_type": l.get("mapping_type"),
                    "role": "ignore" if c is None else c.role,
                    "head_index": scored.index(sid) if sid in scored else None,
                    "reason": ("not in the published class masks (class 0 there)" if sid is None else c.reason)})
    return {"version": space.version, "dataset": "cdw-seg@v1", "ignore_patch_index": 255,
            "head_outputs": len(scored), "labels": out}


def snapshot_id(checksums: dict[str, str]) -> str:
    """Identity of the DATA: images, masks, manifests, taxonomy, split and the E2 view. Documents are left out,
    and so is `e2_view/dataset.yaml`, which only names the snapshot's location (both stay checksummed)."""
    docs = {"DATASET_CARD.md", "QUALITY_AUDIT.md", "PROVENANCE.json", "audit.json", "e2_view/dataset.yaml"}
    lines = "".join(f"{h}  {p}\n" for p, h in sorted(checksums.items()) if p not in docs)
    return "core-cdw-seg-v1.0-" + hashlib.sha256(lines.encode()).hexdigest()[:16]


def freeze(result: dict, dest_parent: Path, *, name: str = SNAPSHOT_NAME, documents=None,
           provenance_extra: dict | None = None, log=print) -> dict:
    paths: BuildPaths = result["paths"]
    summary = result["summary"]
    released = not result["blockers"]
    final = dest_parent / (name if released else name + "-candidate")
    building = final.with_name(final.name + ".building")
    if final.exists() or building.exists():
        raise FileExistsError(f"{final} (or its .building directory) exists; snapshots are never overwritten")
    ds = result["dataset_yaml"]
    files_root = paths.data_root / ds["extraction"]["files_root"]
    try:
        rel_final = final.resolve().relative_to(paths.data_root.resolve()).as_posix()
    except ValueError:
        raise BuildError("the snapshot must live under CORE_DATA_ROOT") from None
    building.mkdir(parents=True)

    rows, e2_rows, excluded = [], [], []
    for sid in sorted(result["items"]):
        it = result["items"][sid]
        img = f"images/{it['split']}/{sid}{Path(it['img_rel']).suffix}"
        msk = f"masks/{it['split']}/{sid}.png"
        blocked = [i["code"] for i in result["issues"] if i["image_id"] == sid and i["severity"] == "blocker"]
        for src, rel, want in ((it["img_rel"], img, it["image_sha256"]), (it["mask_rel"], msk, it["mask_sha256"])):
            out = building / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(files_root / src, out)
            if sha256_file(out) != want:
                raise BuildError(f"{sid}: copy of {rel} differs from source")
        w, h = it["size"]
        rows.append({
            "image_id": f"cdw-seg/v1/{sid}", "source_image_id": sid, "source_dataset": "cdw-seg@v1",
            "image_path": img, "annotation_path": msk, "source_image_path": it["img_rel"],
            "source_annotation_path": it["mask_rel"], "image_sha256": it["image_sha256"],
            "annotation_sha256": it["mask_sha256"], "labelme_sha256": it["labelme_sha256"], "width": w, "height": h,
            "mask_values": it["values"], "taxonomy_version": result["space"].version, "split": it["split"],
            "source_group_id": it["group"], "source_group_basis": "inferred (time/GPS/similarity); not a site id",
            "licence": "CC0-1.0", "licence_ref": "PROVENANCE.json#licence",
            "validation_status": "blocked" if blocked else "passed",
            "issues": sorted({i["code"] for i in result["issues"] if i["image_id"] == sid}),
        })
        e2_rows.append({"source_image_id": sid, "relative_path": img, "annotation_path": {"voc_class_png": msk},
                        "checksum_sha256": it["image_sha256"], "image_width": w, "image_height": h,
                        "licence": "CC0-1.0"})

    _write(building / "manifest.jsonl", _jsonl(rows))
    _write(building / "train_manifest.jsonl", _jsonl([r for r in rows if r["split"] == "train"]))
    _write(building / "validation_manifest.jsonl", _jsonl([r for r in rows if r["split"] == "val"]))
    _write(building / "taxonomy.json", _dump(taxonomy(result["mapping"], result["space"])))
    counts = summary["images"]
    _write(building / "split_manifest.json", _dump({
        "split_id": paths.split_id, "status": "inferred groups; NOT site-independent",
        "source_split_file_sha256": summary["source_hashes"]["split_file"], "counts": counts,
        "test": {"images": summary["test_images_sealed"], "status": "sealed; not part of this snapshot"},
        "assignments": [{"source_image_id": r["source_image_id"], "split": r["split"],
                         "inferred_group": r["source_group_id"]} for r in rows],
    }))
    cfg = E2Config()
    _write(building / "dataset_config.yaml", yaml.safe_dump({
        "name": name, "status": "frozen" if released else "candidate (blocked)", "task": "semantic segmentation",
        "splits": {"train": "train_manifest.jsonl", "val": "validation_manifest.jsonl"},
        "taxonomy": "taxonomy.json", "taxonomy_version": result["space"].version,
        "preprocess": json.loads(json.dumps(asdict(cfg.preprocess))), "targets": asdict(cfg.targets),
        "training_baseline": json.loads(json.dumps(asdict(cfg.train))),
        "selection": json.loads(json.dumps(asdict(cfg.selection))),
    }, sort_keys=True))
    # the unchanged E2 runner reads this view: same code path, train/val rows only
    _write(building / "e2_view" / "manifest.jsonl", _jsonl(e2_rows))
    _write(building / "e2_view" / "dataset.yaml",
           yaml.safe_dump({"id": "cdw-seg", "version": "v1", "extraction": {"files_root": rel_final}}))
    _write(building / "e2_view" / "splits" / f"{paths.split_id}.jsonl", _jsonl(
        [{"source_image_id": r["source_image_id"], "split": r["split"], "inferred_group": r["source_group_id"]}
         for r in rows]))
    shutil.copyfile(paths.mapping_path, building / "e2_view" / "mapping.yaml")

    excluded += [{"scope": "partition", "item": "test", "images": summary["test_images_sealed"],
                  "reason": "locked test set; not opened, copied or listed"}]
    excluded += [{"scope": "source", "item": s, "reason": r} for s, r in EXCLUDED_SOURCES]
    excluded += [{"scope": "label", "item": l["source_label"], "mask_value": l["mask_value"], "role": l["role"],
                  "reason": l["reason"] or "skip bin: trained and scored, excluded from material mIoU and composition"}
                 for l in taxonomy(result["mapping"], result["space"])["labels"] if l["role"] != "material"]
    _write(building / "EXCLUDED_RECORDS.jsonl", _jsonl(excluded))
    _write(building / "ISSUES.jsonl", _jsonl(result["issues"]))
    _write(building / "audit.json", _dump(summary))

    def hashes() -> dict[str, str]:
        return {p.relative_to(building).as_posix(): sha256_file(p) for p in sorted(building.rglob("*")) if p.is_file()}

    sid_ = snapshot_id(hashes())
    _write(building / "PROVENANCE.json", _dump({
        "snapshot_id": sid_, "name": name, "released": released, "licence": summary["licence"],
        "source": {"dataset": "CDW-Seg v1", "doi": ds.get("source_doi"), "paper_doi": ds.get("paper_doi"),
                   "files_root": ds["extraction"]["files_root"], "archives": summary["archives"],
                   "hashes": summary["source_hashes"]},
        **(provenance_extra or {}),
    }))
    card, report = documents(summary, result["issues"], sid_, released) if documents else ("", "")
    _write(building / "DATASET_CARD.md", card)
    _write(building / "QUALITY_AUDIT.md", report)
    final_hashes = hashes()
    _write(building / "checksums.sha256", "".join(f"{h}  {p}\n" for p, h in sorted(final_hashes.items())))
    os.replace(building, final)
    for p in final.rglob("*"):
        if p.is_file():
            os.chmod(p, stat.S_IREAD)
    log(f"{'FROZEN' if released else 'CANDIDATE'} {final} {sid_}")
    return {"path": str(final), "snapshot_id": sid_, "released": released, "files": len(final_hashes) + 1,
            "checksums_sha256": sha256_file(final / "checksums.sha256"), "card": card, "report": report}
