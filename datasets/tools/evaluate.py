"""Dataset evaluation and audit utility (per dataset; never combines datasets).

Consumes the committed manifest, dataset.yaml, class mapping and split definitions, re-checks
the files under $CORE_DATA_ROOT, and writes a machine-readable JSON report plus a Markdown summary.

Every finding is tagged with one category:
    verified    - a fact or passed check established directly from files / manifests in this run
    inferred    - evidence or groupings derived from heuristics or human review
                  (perceptual hashes, object matches, visual review, CORE inferred split groups)
    warning     - a condition that limits how the data should be used; `basis` says whether it
                  rests on verified checks or on inferred evidence; `severity` is warning|error
    unresolved  - an open question the data cannot answer
Nothing is repaired: source files are only read.

Usage:
    python datasets/tools/evaluate.py codd
    python datasets/tools/evaluate.py cdw-seg [--no-hash] [--min-instances 30] [--min-images 10]
Options for testing / alternative layouts:
    --manifest-dir DIR   folder containing dataset.yaml + manifest.jsonl (+ splits/, review/)
    --out-dir DIR        where evaluation.json / evaluation.md are written
                         (default: <manifest-dir>/reports)
Data root comes from CORE_DATA_ROOT (validated to be outside the repository).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

from common import REPO_ROOT, data_root, read_jsonl, sha256_file

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("PyYAML is required: pip install -r datasets/tools/requirements.txt")

TOOL_VERSION = "evaluate-0.1"
Image.MAX_IMAGE_PIXELS = None
DATASET_VERSIONS = {"codd": "v3", "cdw-seg": "v1"}
EVAL_SPLITS = ("val", "test")
PUBLISHER_SPLIT_ALIASES = {"training": "train", "validation": "val", "testing": "test"}


# --------------------------------------------------------------------------- findings

class Report:
    CATEGORIES = ("verified", "inferred", "warning", "unresolved")

    def __init__(self) -> None:
        self.findings: list[dict[str, Any]] = []

    def add(self, category: str, code: str, message: str, *, count: int | None = None,
            examples: list | None = None, severity: str = "info", basis: str | None = None) -> None:
        assert category in self.CATEGORIES, category
        basis = basis or ("inferred" if category == "inferred" else "verified")
        assert basis in ("verified", "inferred"), basis
        f: dict[str, Any] = {"category": category, "basis": basis, "code": code, "severity": severity, "message": message}
        if count is not None:
            f["count"] = count
        if examples:
            f["examples"] = sorted(map(str, examples))[:10]
        self.findings.append(f)


def digest(path: Path) -> str | None:
    return sha256_file(path) if path.exists() else None


# --------------------------------------------------------------------------- loading

def load_inputs(manifest_dir: Path) -> dict[str, Any]:
    ds_yaml = yaml.safe_load((manifest_dir / "dataset.yaml").read_text("utf-8"))
    manifest = list(read_jsonl(manifest_dir / "manifest.jsonl"))
    class_map_path = (manifest_dir / ds_yaml["annotation"]["class_map"]).resolve()
    class_map = yaml.safe_load(class_map_path.read_text("utf-8")) if class_map_path.exists() else None
    splits = {}
    for p in sorted((manifest_dir / "splits").glob("*.jsonl")):
        splits[p.stem] = {r["source_image_id"]: r for r in read_jsonl(p)}
    review_path = manifest_dir / "review" / "visual_pair_review.json"
    review = json.loads(review_path.read_text("utf-8")) if review_path.exists() else None
    inputs = {
        "dataset.yaml": digest(manifest_dir / "dataset.yaml"),
        "manifest.jsonl": digest(manifest_dir / "manifest.jsonl"),
        "class_map": digest(class_map_path),
        **{f"splits/{k}.jsonl": digest(manifest_dir / "splits" / f"{k}.jsonl") for k in splits},
    }
    if review:
        inputs["review/visual_pair_review.json"] = digest(review_path)
    return {"ds": ds_yaml, "manifest": manifest, "class_map": class_map, "splits": splits,
            "review": review, "input_digests": inputs}


# --------------------------------------------------------------------------- file integrity

def image_header(path: Path) -> tuple[int, int, str] | str:
    try:
        with Image.open(path) as im:
            return im.width, im.height, im.format or "?"
    except Exception as e:  # noqa: BLE001 - reported, not repaired
        return f"{type(e).__name__}: {e}"


def check_files(rows: list[dict], files_root: Path, do_hash: bool, rep: Report) -> dict[str, dict]:
    status: dict[str, dict] = {}
    missing, unreadable, sha_bad, dim_bad = [], [], [], []
    orig_missing, orig_sha_bad, orig_dim_bad = [], [], []
    for r in rows:
        sid = r["source_image_id"]
        st: dict[str, Any] = {}
        p = files_root / r["relative_path"]
        if not p.exists():
            missing.append(sid)
            st["image"] = "missing"
        else:
            hdr = image_header(p)
            if isinstance(hdr, str):
                unreadable.append(f"{sid}: {hdr}")
                st["image"] = "unreadable"
            else:
                st["dims"] = hdr[:2]
                if (r.get("image_width"), r.get("image_height")) != hdr[:2]:
                    dim_bad.append(f"{sid}: manifest {r.get('image_width')}x{r.get('image_height')} file {hdr[0]}x{hdr[1]}")
                if do_hash and sha256_file(p) != r.get("checksum_sha256"):
                    sha_bad.append(sid)
                st["image"] = "ok"
        if r.get("original_image_path"):
            op = files_root / r["original_image_path"]
            if not op.exists():
                orig_missing.append(sid)
            else:
                hdr = image_header(op)
                if not isinstance(hdr, str) and (r.get("original_width"), r.get("original_height")) != hdr[:2]:
                    orig_dim_bad.append(sid)
                if do_hash and sha256_file(op) != r.get("original_sha256"):
                    orig_sha_bad.append(sid)
        status[sid] = st
    n = len(rows)
    rep.add("verified", "images_present", f"{n - len(missing)} of {n} manifest images exist under files_root",
            count=n - len(missing))
    for code, lst, msg in (
        ("image_missing", missing, "manifest image file not found"),
        ("image_unreadable", unreadable, "image file could not be opened"),
        ("image_checksum_mismatch", sha_bad, "image SHA-256 differs from manifest"),
        ("image_dimension_mismatch", dim_bad, "decoded image size differs from manifest"),
        ("original_missing", orig_missing, "original (pre-derivation) image not found"),
        ("original_checksum_mismatch", orig_sha_bad, "original image SHA-256 differs from manifest"),
        ("original_dimension_mismatch", orig_dim_bad, "original image size differs from manifest"),
    ):
        if lst:
            rep.add("warning", code, msg, count=len(lst), examples=lst, severity="error")
    if do_hash:
        rep.add("verified", "checksums_checked", "SHA-256 recomputed for every present image file", count=n - len(missing))
    else:
        rep.add("warning", "checksums_skipped", "run with --no-hash: checksums were NOT verified", severity="warning")
    return status


# --------------------------------------------------------------------------- annotation adapters

def check_voc_polygon_xml(rows: list[dict], files_root: Path, status: dict, rep: Report) -> dict[str, Counter]:
    """CODD-style: one Pascal VOC XML per image with optional <polygon>."""
    found: dict[str, Counter] = {}
    missing, malformed, count_bad, class_bad, size_bad, empty, no_poly, oob = [], [], [], [], [], [], [], []
    for r in rows:
        sid = r["source_image_id"]
        ap = r.get("annotation_path")
        if not ap or not (files_root / ap).exists():
            missing.append(sid)
            continue
        try:
            root = ET.parse(files_root / ap).getroot()
            objs = root.findall("object")
            names = Counter((o.findtext("name") or "").strip() for o in objs)
            w = int(float(root.findtext("size/width")))
            h = int(float(root.findtext("size/height")))
            boxes = [[float(o.findtext(f"bndbox/{k}")) for k in ("xmin", "ymin", "xmax", "ymax")] for o in objs]
        except Exception as e:  # noqa: BLE001
            malformed.append(f"{sid}: {type(e).__name__}: {e}")
            continue
        found[sid] = names
        if not objs:
            empty.append(sid)
        if sum(names.values()) != r.get("instances"):
            count_bad.append(f"{sid}: xml {sum(names.values())} manifest {r.get('instances')}")
        if dict(names) != r.get("source_classes"):
            class_bad.append(sid)
        dims = status.get(sid, {}).get("dims")
        if dims and (w, h) != tuple(dims):
            size_bad.append(f"{sid}: xml {w}x{h} image {dims[0]}x{dims[1]}")
        no_poly += [sid for o in objs if o.find("polygon") is None]
        for b in boxes:
            if b[0] >= b[2] or b[1] >= b[3] or b[0] < -1 or b[1] < -1 or b[2] > w + 1 or b[3] > h + 1:
                oob.append(sid)
    rep.add("verified", "annotations_parsed", "VOC XML files parsed", count=len(found))
    for code, lst, msg, sev in (
        ("annotation_missing", missing, "annotation file not found", "error"),
        ("annotation_malformed", malformed, "annotation file could not be parsed", "error"),
        ("annotation_instance_count_mismatch", count_bad, "XML object count differs from manifest", "error"),
        ("annotation_class_mismatch", class_bad, "XML class counts differ from manifest", "error"),
        ("annotation_size_mismatch", size_bad, "XML <size> differs from decoded image size", "error"),
        ("annotation_empty", empty, "annotation contains no objects", "warning"),
        ("annotation_missing_polygon", no_poly, "object without <polygon>", "warning"),
        ("annotation_box_invalid", oob, "box degenerate or beyond image by more than 1 px", "warning"),
    ):
        if lst:
            rep.add("warning", code, msg, count=len(lst), examples=lst, severity=sev)
    return found


def check_coco_voc_labelme(rows: list[dict], files_root: Path, status: dict, rep: Report) -> dict[str, Counter]:
    """CDW-Seg-style: one COCO JSON + per-image VOC PNG masks + per-image Labelme JSON."""
    found: dict[str, Counter] = {}
    coco_rel = {r["annotation_path"]["coco"] for r in rows if isinstance(r.get("annotation_path"), dict)}
    coco_imgs, cats, anns = {}, {}, defaultdict(list)
    for rel in coco_rel:
        try:
            coco = json.loads((files_root / rel).read_text("utf-8"))
            cats.update({c["id"]: c["name"] for c in coco["categories"]})
            coco_imgs.update({i["id"]: i for i in coco["images"]})
            for a in coco["annotations"]:
                anns[a["image_id"]].append(a)
        except Exception as e:  # noqa: BLE001
            rep.add("warning", "annotation_malformed", f"COCO file unreadable: {rel}", examples=[f"{type(e).__name__}: {e}"],
                    severity="error")
    if not cats:
        return found
    missing_mask, mask_bad, count_bad, class_bad, size_bad, lm_missing, lm_malformed = [], [], [], [], [], [], []
    lm_only_labels: Counter = Counter()
    lm_extra_images = []
    poly_bad = []
    coco_labels = set(cats.values())
    for r in rows:
        sid = r["source_image_id"]
        ap = r["annotation_path"]
        info = coco_imgs.get(ap.get("coco_image_id"))
        if info is None:
            count_bad.append(f"{sid}: no COCO image entry")
            continue
        a_list = anns.get(info["id"], [])
        names = Counter(cats.get(a["category_id"], "?") for a in a_list)
        found[sid] = names
        if sum(names.values()) != r.get("instances"):
            count_bad.append(f"{sid}: coco {sum(names.values())} manifest {r.get('instances')}")
        if dict(names) != r.get("source_classes"):
            class_bad.append(sid)
        dims = status.get(sid, {}).get("dims")
        if dims and (info["width"], info["height"]) != tuple(dims):
            size_bad.append(f"{sid}: coco {info['width']}x{info['height']} image {dims[0]}x{dims[1]}")
        for a in a_list:
            for p in a.get("segmentation") or []:
                if not isinstance(p, list) or len(p) < 6 or len(p) % 2:
                    poly_bad.append(sid)
        for key in ("voc_class_png", "voc_object_png"):
            mp = files_root / ap[key]
            if not mp.exists():
                missing_mask.append(f"{sid}:{key}")
                continue
            hdr = image_header(mp)
            if isinstance(hdr, str) or (dims and hdr[:2] != tuple(dims)):
                mask_bad.append(f"{sid}:{key}")
        if ap.get("labelme"):
            lp = files_root / ap["labelme"]
            if not lp.exists():
                lm_missing.append(sid)
            else:
                try:
                    lm = json.loads(lp.read_text("utf-8"))
                    labels = Counter(s.get("label") for s in lm.get("shapes", []))
                    extra = {k: v for k, v in labels.items() if k not in coco_labels}
                    if extra:
                        lm_only_labels.update(extra)
                        lm_extra_images.append(sid)
                    if dims and (lm.get("imageWidth"), lm.get("imageHeight")) != tuple(dims):
                        size_bad.append(f"{sid}: labelme {lm.get('imageWidth')}x{lm.get('imageHeight')}")
                except Exception as e:  # noqa: BLE001
                    lm_malformed.append(f"{sid}: {type(e).__name__}")
    rep.add("verified", "annotations_parsed", "COCO image entries matched to manifest", count=len(found))
    for code, lst, msg, sev in (
        ("annotation_instance_count_mismatch", count_bad, "COCO instance count differs from manifest", "error"),
        ("annotation_class_mismatch", class_bad, "COCO class counts differ from manifest", "error"),
        ("annotation_size_mismatch", size_bad, "annotation-declared size differs from decoded image", "error"),
        ("annotation_polygon_invalid", poly_bad, "COCO polygon with <3 points or odd coordinates", "error"),
        ("mask_missing", missing_mask, "VOC mask file not found", "error"),
        ("mask_unreadable_or_size_mismatch", mask_bad, "VOC mask unreadable or not image-sized", "error"),
        ("labelme_missing", lm_missing, "Labelme file not found", "error"),
        ("labelme_malformed", lm_malformed, "Labelme file could not be parsed", "error"),
    ):
        if lst:
            rep.add("warning", code, msg, count=len(lst), examples=lst, severity=sev)
    if lm_only_labels:
        rep.add("warning", "labelme_labels_absent_from_published_ground_truth",
                f"labels present only in Labelme originals: {dict(lm_only_labels)}",
                count=sum(lm_only_labels.values()), examples=lm_extra_images, severity="warning")
        rep.add("unresolved", "labelme_only_label_meaning",
                f"meaning and intended use of {sorted(lm_only_labels)} not documented by the source", severity="warning")
    return found


ADAPTERS = {"pascal_voc_xml_with_polygon": check_voc_polygon_xml, "coco_json": check_coco_voc_labelme}


# --------------------------------------------------------------------------- duplicates & pair evidence

def pair_evidence(ds_id: str, rows: list[dict], review: dict | None, rep: Report) -> list[dict]:
    """Collect pairs of images believed to show the same scene/object. Each pair carries its basis."""
    pairs: list[dict] = []
    by_sha: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        if r.get("checksum_sha256"):
            by_sha[r["checksum_sha256"]].append(r["source_image_id"])
    exact = [sorted(v) for v in by_sha.values() if len(v) > 1]
    rep.add("verified", "exact_duplicate_groups", "groups of byte-identical images (manifest SHA-256)", count=len(exact))
    if exact:
        rep.add("warning", "exact_duplicate_images", "byte-identical images under different ids",
                count=len(exact), examples=[" = ".join(g) for g in exact], severity="warning")
    for g in exact:
        for b in g[1:]:
            pairs.append({"a": g[0], "b": b, "basis": "exact_sha256", "category": "verified"})

    wd = data_root() / "work" / ds_id / DATASET_VERSIONS.get(ds_id, "")
    known = {r["source_image_id"] for r in rows}
    if ds_id == "cdw-seg":
        dpath = wd / "duplicates.json"
        if dpath.exists():
            d = json.loads(dpath.read_text("utf-8"))
            stem = lambda p: Path(p).stem  # noqa: E731
            for kind, key in (("perceptual_near", "near_duplicate_pairs"), ("perceptual_uncertain", "uncertain_pairs")):
                for p in d.get(key, []):
                    if stem(p["a"]) in known and stem(p["b"]) in known:
                        pairs.append({"a": stem(p["a"]), "b": stem(p["b"]), "basis": kind, "category": "inferred"})
            rep.add("inferred", "perceptual_duplicates",
                    f"{len(d.get('near_duplicate_pairs', []))} near-duplicate and {len(d.get('uncertain_pairs', []))} "
                    f"uncertain perceptual pairs (pHash/dHash thresholds {d.get('thresholds')})")
        else:
            rep.add("warning", "perceptual_evidence_missing", f"no perceptual duplicate output under work/{ds_id}", severity="warning")
    if ds_id == "codd":
        opath = wd / "object_matches.json"
        if opath.exists():
            o = json.loads(opath.read_text("utf-8"))
            for kind, key in (("object_reoccurrence_strong", "strong_pairs_list"), ("object_reoccurrence_uncertain", "uncertain_pairs_list")):
                for p in o.get(key, []):
                    if p["a"] in known and p["b"] in known:
                        pairs.append({"a": p["a"], "b": p["b"], "basis": kind, "category": "inferred"})
            rep.add("inferred", "object_reoccurrence",
                    f"{o.get('strong_pairs')} strong and {o.get('uncertain_pairs')} uncertain same-object pairs "
                    f"(object-level; several objects can link the same image pair). Box IoU + crop hash; "
                    f"re-posed objects are undetectable")
        else:
            rep.add("warning", "object_match_evidence_missing", f"no object-match output under work/{ds_id}", severity="warning")
    if review:
        for p in review.get("same_scene", []):
            if p["a"] in known and p["b"] in known:
                pairs.append({"a": p["a"], "b": p["b"], "basis": "visual_review_same_scene", "category": "inferred"})
        rep.add("inferred", "visual_review", f"{len(review.get('same_scene', []))} same-scene and "
                f"{len(review.get('different_scene', []))} different-scene pairs from human visual review")
    return pairs


# --------------------------------------------------------------------------- splits

def split_definitions(rows: list[dict], splits: dict[str, dict]) -> dict[str, dict]:
    defs: dict[str, dict] = {}
    if any(r.get("source_split") for r in rows):
        defs["publisher"] = {
            "kind": "publisher",
            "assign": {r["source_image_id"]: PUBLISHER_SPLIT_ALIASES.get(r["source_split"], r["source_split"]) for r in rows},
            "group": {},
        }
    for name, recs in splits.items():
        defs[name] = {
            "kind": "core_inferred_groups",
            "assign": {k: v["split"] for k, v in recs.items()},
            "group": {k: v.get("inferred_group") for k, v in recs.items()},
        }
    return defs


def mapped_counts(classes: dict[str, int], cmap: dict | None) -> tuple[Counter, Counter, Counter]:
    mapped, ignored, unresolved = Counter(), Counter(), Counter()
    lut = {l["source_label"]: l for l in (cmap or {}).get("labels", [])}
    for label, n in classes.items():
        m = lut.get(label)
        if m is None or m.get("mapping_type") == "unresolved" or not m.get("core_candidate"):
            unresolved[label] += n
        elif m.get("mapping_type") == "ignore":
            ignored[m["core_candidate"]] += n
        else:
            mapped[m["core_candidate"]] += n
    return mapped, ignored, unresolved


def evaluate_split(name: str, d: dict, rows: list[dict], pairs: list[dict], cmap: dict | None,
                   min_inst: int, min_img: int, rep: Report) -> dict:
    assign = d["assign"]
    ids = {r["source_image_id"] for r in rows}
    unassigned = sorted(ids - set(assign))
    unknown = sorted(set(assign) - ids)
    splits_present = sorted(set(assign.values()))
    images = Counter(assign.get(i, "unassigned") for i in ids)
    by_split_src: dict[str, Counter] = defaultdict(Counter)
    img_with: dict[str, Counter] = defaultdict(Counter)
    by_split_core: dict[str, Counter] = defaultdict(Counter)
    unresolved_by_split: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        s = assign.get(r["source_image_id"], "unassigned")
        by_split_src[s].update(r.get("source_classes", {}))
        img_with[s].update(r.get("source_classes", {}).keys())
        m, _ign, unr = mapped_counts(r.get("source_classes", {}), cmap)
        by_split_core[s].update(m)
        unresolved_by_split[s].update(unr)

    # group integrity (only meaningful when the definition carries groups)
    group_violations = []
    if d["group"]:
        g_splits: dict[str, set] = defaultdict(set)
        for k, g in d["group"].items():
            if g is not None and assign.get(k) not in (None,) and not str(assign.get(k)).startswith("excluded"):
                g_splits[g].add(assign[k])
        group_violations = sorted(g for g, s in g_splits.items() if len(s) > 1)

    def live(x: str) -> bool:
        s = assign.get(x)
        return s is not None and not str(s).startswith("excluded")

    crossing: dict[str, list[str]] = defaultdict(list)
    seen: set[tuple[str, str, str]] = set()
    for p in pairs:
        a_, b_ = sorted((p["a"], p["b"]))
        key = (a_, b_, p["basis"])
        if key in seen:
            continue
        seen.add(key)
        if live(a_) and live(b_) and assign[a_] != assign[b_]:
            crossing[p["basis"]].append(f"{a_}|{b_} ({assign[a_]}/{assign[b_]})")

    # coverage
    all_src = sorted({c for c in by_split_src.values() for c in c})
    all_core = sorted({c for c in by_split_core.values() for c in c})
    insufficient = []
    for cls in all_src:
        for s in EVAL_SPLITS:
            if s not in splits_present:
                continue
            n_i, n_img = by_split_src[s].get(cls, 0), img_with[s].get(cls, 0)
            if n_i < min_inst or n_img < min_img:
                insufficient.append({"class": cls, "split": s, "instances": n_i, "images": n_img})

    tag = f"[{name}]"
    if unassigned:
        rep.add("warning", "split_unassigned_images", f"{tag} images in manifest without a split", count=len(unassigned),
                examples=unassigned, severity="error")
    if unknown:
        rep.add("warning", "split_unknown_images", f"{tag} split entries not in manifest", count=len(unknown),
                examples=unknown, severity="error")
    if group_violations:
        rep.add("warning", "split_group_spans_splits", f"{tag} inferred groups assigned to more than one split",
                count=len(group_violations), examples=group_violations, severity="error")
    for kind, lst in sorted(crossing.items()):
        rep.add("warning", f"split_crossing_{kind}",
                f"{tag} image pairs ({kind}) whose images fall in different splits",
                count=len(lst), examples=lst, basis="verified" if kind == "exact_sha256" else "inferred",
                severity="error" if kind in ("exact_sha256", "object_reoccurrence_strong",
                                             "visual_review_same_scene", "perceptual_near") else "warning")
    if d["group"]:
        rep.add("inferred", "core_inferred_split_groups",
                f"{tag} {len({g for g in d['group'].values() if g})} CORE-inferred groups (not source metadata); "
                f"{len(group_violations)} span more than one split")
    if insufficient:
        rep.add("warning", "insufficient_eval_coverage",
                f"{tag} classes below {min_inst} instances or {min_img} images in val/test", count=len(insufficient),
                examples=[f'{x["class"]}@{x["split"]}: {x["instances"]} inst / {x["images"]} img' for x in insufficient],
                severity="warning")
    if any(unresolved_by_split.values()):
        rep.add("unresolved", "unmapped_labels_in_split",
                f"{tag} instances whose source label is unresolved in the class map",
                count=sum(sum(c.values()) for c in unresolved_by_split.values()),
                examples=sorted({l for c in unresolved_by_split.values() for l in c}))
    return {
        "kind": d["kind"],
        "splits_present": splits_present,
        "images": dict(sorted(images.items())),
        "instances_by_source_class": {s: dict(sorted(c.items())) for s, c in sorted(by_split_src.items())},
        "images_containing_source_class": {s: dict(sorted(c.items())) for s, c in sorted(img_with.items())},
        "instances_by_core_candidate": {s: dict(sorted(c.items())) for s, c in sorted(by_split_core.items())},
        "unresolved_label_instances": {s: dict(sorted(c.items())) for s, c in sorted(unresolved_by_split.items())},
        "coverage_table_source": {cls: {s: by_split_src[s].get(cls, 0) for s in splits_present} for cls in all_src},
        "coverage_table_core": {cls: {s: by_split_core[s].get(cls, 0) for s in splits_present} for cls in all_core},
        "insufficient_eval_coverage": insufficient,
        "inferred_groups": len({g for g in d["group"].values() if g}) if d["group"] else None,
        "group_violations": group_violations,
        "evidence_pairs_crossing": {k: len(v) for k, v in sorted(crossing.items())},
        "evidence_image_pairs_considered": dict(sorted(Counter(b for _, _, b in seen).items())),
    }


# --------------------------------------------------------------------------- site independence

def site_independence(rows: list[dict], ds: dict, rep: Report) -> dict:
    gids = [r.get("group_id") for r in rows]
    with_gid = sum(1 for g in gids if g)
    reasons = []
    if with_gid == 0:
        reasons.append("source provides no site / pile / sequence identifiers (group_id null for all records)")
    geo = str(ds.get("domain", {}).get("geography", ""))
    if "one " in geo.lower() or "single" in geo.lower():
        reasons.append(f"single acquisition site per dataset.yaml: {geo}")
    possible = not reasons
    if possible:
        rep.add("verified", "site_independent_evaluation",
                "source site identifiers exist; site-held-out evaluation may be possible")
    else:
        rep.add("warning", "site_independent_evaluation_not_possible", "; ".join(reasons), severity="warning")
    return {"possible": possible, "records_with_source_group_id": with_gid, "reasons": reasons}


# --------------------------------------------------------------------------- markdown

def to_markdown(out: dict) -> str:
    L: list[str] = []
    ds = out["dataset"]
    L.append(f"# Evaluation report: {ds['id']} {ds['version']}\n")
    L.append(f"Generated by `datasets/tools/{Path(__file__).name}` ({out['tool_version']}). "
             "Metadata only; no image data. A clean report does **not** establish dataset quality or model performance.\n")
    L.append(f"- Licence: `{ds['licence']}`  \n- Records: {out['counts']['records']}  \n"
             f"- Checksums verified: {out['parameters']['hash']}  \n"
             f"- Coverage thresholds: ≥{out['parameters']['min_instances']} instances and ≥{out['parameters']['min_images']} images per class in val/test\n")
    L.append("## Findings by category\n")
    for cat in Report.CATEGORIES:
        fs = [f for f in out["findings"] if f["category"] == cat]
        L.append(f"### {cat.capitalize()} ({len(fs)})\n")
        if not fs:
            L.append("_none_\n")
        for f in fs:
            c = f" — {f['count']}" if "count" in f else ""
            b = f" (basis: {f['basis']})" if cat == "warning" else ""
            L.append(f"- **{f['code']}** [{f['severity']}]{b}{c}: {f['message']}")
            if f.get("examples"):
                L.append(f"  - e.g. `{'`, `'.join(f['examples'][:3])}`")
        L.append("")
    L.append("## Split definitions\n")
    for name, s in out["splits"].items():
        L.append(f"### `{name}` ({s['kind']})\n")
        L.append(f"Images: {s['images']}  ")
        if s["inferred_groups"] is not None:
            L.append(f"Inferred groups: {s['inferred_groups']}; groups spanning splits: {len(s['group_violations'])}  ")
        L.append(f"Evidence image pairs considered: {s['evidence_image_pairs_considered'] or 'none'}  ")
        L.append(f"Evidence image pairs crossing splits: {s['evidence_pairs_crossing'] or 'none'}\n")
        cols = s["splits_present"]
        L.append("| Source class | " + " | ".join(cols) + " |")
        L.append("|---|" + "---|" * len(cols))
        for cls, row in s["coverage_table_source"].items():
            L.append(f"| {cls} | " + " | ".join(str(row.get(c, 0)) for c in cols) + " |")
        L.append("")
        if s["insufficient_eval_coverage"]:
            L.append("Insufficient val/test coverage: " + ", ".join(
                f"{x['class']}@{x['split']} ({x['instances']}/{x['images']})" for x in s["insufficient_eval_coverage"]) + "\n")
    si = out["site_independence"]
    L.append("## Site-independent evaluation\n")
    L.append(f"Possible: **{si['possible']}**. " + "; ".join(si["reasons"]) + "\n")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset_id")
    ap.add_argument("--manifest-dir")
    ap.add_argument("--out-dir")
    ap.add_argument("--no-hash", action="store_true")
    ap.add_argument("--min-instances", type=int, default=30)
    ap.add_argument("--min-images", type=int, default=10)
    a = ap.parse_args(argv)

    root = data_root()
    mdir = Path(a.manifest_dir) if a.manifest_dir else (
        REPO_ROOT / "datasets" / "manifests" / "public" / a.dataset_id / DATASET_VERSIONS[a.dataset_id])
    inp = load_inputs(mdir)
    ds, rows = inp["ds"], inp["manifest"]
    if any(r.get("dataset_id") != ds["id"] for r in rows):
        sys.exit("manifest contains records from another dataset; evaluation is per dataset only")
    files_root = root / ds["extraction"]["files_root"]
    rep = Report()

    ids = [r["source_image_id"] for r in rows]
    dup_ids = [k for k, v in Counter(ids).items() if v > 1]
    if dup_ids:
        rep.add("verified", "manifest_duplicate_ids", "source_image_id not unique", count=len(dup_ids), examples=dup_ids, severity="error")
    status = check_files(rows, files_root, not a.no_hash, rep)
    fmt = ds["annotation"]["formats"][0]
    adapter = ADAPTERS.get(fmt)
    if adapter is None:
        rep.add("unresolved", "no_annotation_adapter", f"no adapter for annotation format {fmt}", severity="warning")
    else:
        adapter(rows, files_root, status, rep)

    if ds.get("licence", {}).get("commercial_use") in ("unknown", "not-allowed"):
        rep.add("warning", "licence_blocks_use", f"commercial_use={ds['licence']['commercial_use']}", severity="error")
    if inp["class_map"] is None:
        rep.add("unresolved", "class_map_missing", "class map file not found; CORE coverage not computed", severity="warning")
    else:
        unresolved = [l["source_label"] for l in inp["class_map"].get("labels", []) if l.get("mapping_type") == "unresolved"]
        if unresolved:
            rep.add("unresolved", "class_map_unresolved_labels", "source labels with unresolved CORE mapping",
                    count=len(unresolved), examples=unresolved)
    if any(r.get("group_id") is None for r in rows):
        rep.add("verified", "source_group_id_absent", "records without a source-provided group_id (none invented)",
                count=sum(1 for r in rows if r.get("group_id") is None))

    pairs = pair_evidence(ds["id"], rows, inp["review"], rep)
    defs = split_definitions(rows, inp["splits"])
    if "publisher" not in defs:
        rep.add("verified", "publisher_split_absent", "source distributes no split assignments")
        rep.add("warning", "publisher_split_unavailable",
                "published benchmark results cannot be reproduced split-for-split", severity="warning")
    split_out = {name: evaluate_split(name, d, rows, pairs, inp["class_map"], a.min_instances, a.min_images, rep)
                 for name, d in defs.items()}
    si = site_independence(rows, ds, rep)

    by_cls = Counter()
    for r in rows:
        by_cls.update(r.get("source_classes", {}))
    out = {
        "tool_version": TOOL_VERSION,
        "dataset": {"id": ds["id"], "version": ds["version"], "licence": ds["licence"]["spdx"],
                    "files_root": "$CORE_DATA_ROOT/" + ds["extraction"]["files_root"]},
        "parameters": {"hash": not a.no_hash, "min_instances": a.min_instances, "min_images": a.min_images},
        "input_digests": inp["input_digests"],
        "counts": {"records": len(rows), "instances": sum(r.get("instances") or 0 for r in rows),
                   "instances_by_source_class": dict(sorted(by_cls.items()))},
        "splits": split_out,
        "site_independence": si,
        "findings": sorted(rep.findings, key=lambda f: (Report.CATEGORIES.index(f["category"]), f["code"], f["message"])),
        "finding_counts": dict(Counter(f["category"] for f in rep.findings)),
        "errors": sum(1 for f in rep.findings if f["severity"] == "error"),
    }
    od = Path(a.out_dir) if a.out_dir else mdir / "reports"
    od.mkdir(parents=True, exist_ok=True)
    (od / "evaluation.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (od / "evaluation.md").write_text(to_markdown(out), encoding="utf-8", newline="\n")
    print(f"{ds['id']}: {len(rows)} records | findings {out['finding_counts']} | errors {out['errors']} -> {od}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
