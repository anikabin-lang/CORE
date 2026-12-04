"""Import a CVAT Community v2.84.0 native export ("CVAT for images 1.1") into canonical field-annotation-0.2 files.

    python datasets/tools/field/import_cvat.py --export EXPORT.zip --submission SUBMISSION.json
           --manifest M.jsonl --register provenance/cvat/staging-<batch>.jsonl [--field-root DIR]
           [--out-dir DIR] [--dry-run] [--report REPORT.md]

Inputs
  export      the job- or task-level CVAT export (zip with annotations.xml, or the bare XML). Project exports are
              refused: they mix tasks and therefore annotators.
  submission  a cvat-submission-0.1 record written by the coordinator (templates/cvat_submission.template.json):
              who annotated, which pass, which CVAT task/job, review outcome. CVAT exports carry no per-shape author,
              so this record - cross-checked against the export's task/job id and job assignee - is the provenance.
  register    the staging register written by ``cvat_export.py stage``: staged file -> image_id -> original sha256.

All checks run before anything is written; any error means nothing is written and the exit code is 1. On success:
  <out-dir>/<image_id>/<annotation_id>.r<NNN>.json   one new append-only revision per image (never overwritten);
                                                      skipped when identical to the latest revision (re-import)
  <field-root>/provenance/restricted/cvat_exports/<submission_id>.<ext>   the raw export, kept because it contains
                                                      CVAT usernames and e-mail addresses (never copied into Git)
  <field-root>/provenance/imports/<submission_id>.md   the readable import report
Image copies inside the export are never extracted or used. Original photographs are never opened for writing.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from defusedxml import ElementTree as SafeET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cvatlib as cv  # noqa: E402
import fieldlib as fl  # noqa: E402
import validate as fv  # noqa: E402

SUBMISSION_FORMAT = "cvat-submission-0.1"
PASSES = ("primary", "independent", "adjudicated")
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic")
UNSUPPORTED_SHAPES = ("box", "polyline", "points", "mask", "ellipse", "cuboid", "skeleton")
ERRORS = {"unreadable_export", "unsupported_export_scope", "unsupported_mode", "submission_invalid", "job_mismatch",
          "task_mismatch", "annotator_mismatch", "label_config_mismatch", "unknown_image", "duplicate_export_image",
          "filename_collision", "checksum_mismatch", "dimension_mismatch", "missing_image", "unsupported_shape",
          "unknown_label", "unknown_attribute", "invalid_attribute", "invalid_geometry", "inconsistent_group",
          "duplicate_shape", "missing_image_level_tag", "image_level_incomplete", "unannotated_image",
          "sensitive_text", "undeclared_assistance", "not_independent", "staged_file_mismatch", "unexpected_image"}
IGNORED_VALIDATOR_CODES = {"double_annotation_coverage", "double_annotation_site_gap", "no_reviewed_annotation"}


class Problems:
    def __init__(self) -> None:
        self.items: dict[str, list[str]] = defaultdict(list)

    def add(self, code: str, msg: str) -> None:
        self.items[code].append(msg)

    def errors(self) -> int:
        return sum(len(v) for k, v in self.items.items() if k in ERRORS)


# --------------------------------------------------------------------------- reading

def read_export(path: Path, probs: Problems) -> tuple[bytes, Any, list[str]]:
    """(raw export bytes, parsed XML root, names of image files found inside the export)."""
    images: list[str] = []
    try:
        raw = path.read_bytes()
    except OSError as e:
        probs.add("unreadable_export", f"{path.name}: {e.strerror or e}")
        return b"", None, images
    try:
        if zipfile.is_zipfile(io.BytesIO(raw)):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names = z.namelist()
                images = sorted(n for n in names if n.lower().endswith(IMAGE_SUFFIXES))
                xmls = [n for n in names if n.endswith("annotations.xml")]
                if len(xmls) != 1:
                    probs.add("unreadable_export", f"expected one annotations.xml, found {len(xmls)}")
                    return raw, None, images
                xml = z.read(xmls[0])
        else:
            xml = raw
        root = SafeET.fromstring(xml)
    except Exception as e:  # noqa: BLE001 - any parse failure is a refusal, reported cleanly
        probs.add("unreadable_export", f"{type(e).__name__}: {e}")
        return raw, None, images
    if root.tag != "annotations" or (root.findtext("version") or "").strip() != cv.XML_VERSION:
        probs.add("unreadable_export", f"not a CVAT {cv.XML_VERSION} export")
        return raw, None, images
    return raw, root, images


def read_submission(path: Path, probs: Problems) -> dict:
    try:
        s = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        probs.add("submission_invalid", str(e))
        return {}
    bad = []
    if s.get("format") != SUBMISSION_FORMAT:
        bad.append(f"format must be {SUBMISSION_FORMAT}")
    p = s.get("annotation_pass")
    if p not in PASSES:
        bad.append(f"annotation_pass must be one of {PASSES}")
    if not re.match(fl.ID_PATTERNS["annotator_id"], str(s.get("annotator_id"))):
        bad.append("annotator_id must be a pseudonym ann-XX")
    st = s.get("review_status")
    if st not in ("draft", "reviewed", "adjudicated"):
        bad.append("review_status must be draft | reviewed | adjudicated")
    if (p == "adjudicated") != (st == "adjudicated"):
        bad.append("review_status adjudicated <=> annotation_pass adjudicated")
    if st in ("reviewed", "adjudicated"):
        if not re.match(fl.ID_PATTERNS["reviewer_id"], str(s.get("reviewer_id"))) or utc(str(s.get("reviewed_at"))
                                                                                          .replace("Z", "+00:00")) is None:
            bad.append("reviewed/adjudicated needs reviewer_id (rev-XX) and reviewed_at (UTC ISO 8601)")
    elif s.get("reviewer_id") not in (None, ""):
        bad.append("a draft has no reviewer_id")
    if not fl.ASSISTANCE_RE.match(str(s.get("assistance"))):
        bad.append("assistance must be none | model:<name>@<version> | sam:<version>")
    if not isinstance(s.get("cvat_task_id"), int):
        bad.append("cvat_task_id (integer) required")
    if s.get("cvat_job_id") is not None and not isinstance(s.get("cvat_job_id"), int):
        bad.append("cvat_job_id must be an integer or null")
    if not str(s.get("batch_id") or "").replace("-", "").isalnum():
        bad.append("batch_id required")
    df = s.get("derived_from", [])
    if not isinstance(df, list) or not all(re.match(r"^sub-[0-9a-f]{16}$", str(x)) for x in df):
        bad.append("derived_from must be a list of submission ids")
    elif p == "adjudicated" and not df:
        bad.append("an adjudicated pass names the submissions it resolves (derived_from)")
    ids = s.get("image_ids")
    if ids is not None and (not isinstance(ids, list) or not all(re.match(r"^fimg-[0-9a-f]{16}$", str(i)) for i in ids)):
        bad.append("image_ids must be a list of fimg-... ids (or omitted)")
    if s.get("adjudication_id") not in (None, "") and p != "adjudicated":
        bad.append("adjudication_id only on an adjudicated pass")
    if fv.sensitive_text(s.get("notes")):
        bad.append("notes contain personal or location data")
    for b in bad:
        probs.add("submission_invalid", b)
    return s


def utc(stamp: str) -> str | None:
    try:
        d = datetime.fromisoformat(stamp.strip())
    except (ValueError, AttributeError):
        return None
    if d.tzinfo is None:
        return None
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def read_meta(root, sub: dict, probs: Problems) -> dict[str, Any]:
    meta = root.find("meta")
    if meta is None:
        probs.add("unreadable_export", "no <meta>")
        return {}
    if meta.find("project") is not None:
        probs.add("unsupported_export_scope", "project-level export; export each task or job separately")
        return {}
    kind = "job" if meta.find("job") is not None else "task" if meta.find("task") is not None else None
    if kind is None:
        probs.add("unreadable_export", "<meta> has neither <job> nor <task>")
        return {}
    m = meta.find(kind)
    mid = int((m.findtext("id") or "-1").strip())
    if (m.findtext("mode") or "annotation").strip() != "annotation":
        probs.add("unsupported_mode", f"task mode {m.findtext('mode')!r}; image annotation mode only")
    if kind == "job" and sub.get("cvat_job_id") != mid:
        probs.add("job_mismatch", f"export is job {mid}; submission names job {sub.get('cvat_job_id')}")
    if kind == "task" and sub.get("cvat_task_id") != mid:
        probs.add("task_mismatch", f"export is task {mid}; submission names task {sub.get('cvat_task_id')}")
    assignee = (m.findtext("assignee/username") or "").strip()
    if kind == "task" and len(m.findall("segments/segment")) > 1:
        probs.add("unsupported_export_scope", "task export with several jobs (possibly several annotators); "
                                              "export each job separately")
    try:
        size = int((m.findtext("size") or "").strip())
    except ValueError:
        size = None
    labels = []
    for lb in m.iterfind("labels/label"):
        attrs = [{"name": (at.findtext("name") or "").strip(), "input_type": (at.findtext("input_type") or "").strip(),
                  "values": [v for v in (at.findtext("values") or "").split("\n")]}
                 for at in lb.iterfind("attributes/attribute")]
        labels.append({"name": (lb.findtext("name") or "").strip(), "type": (lb.findtext("type") or "any").strip(),
                       "attributes": attrs})
    want, got = cv.config_signature(cv.label_config()), cv.config_signature(labels)
    for name in sorted(set(want) | set(got)):
        if want.get(name) != got.get(name):
            what = "missing from the CVAT project" if name not in got else "not in the CORE taxonomy" \
                if name not in want else "attributes or shape type differ"
            probs.add("label_config_mismatch", f"label {name!r}: {what}")
    return {"kind": kind, "id": mid, "assignee": assignee, "size": size,
            "dumped": (meta.findtext("dumped") or "").strip()}


# --------------------------------------------------------------------------- shapes -> regions

def label_attrs() -> dict[str, dict[str, dict]]:
    return {lb["name"]: {a["name"]: a for a in lb["attributes"]} for lb in cv.label_config()}


def convert_shape(el, w: int, h: int, spec: dict[str, dict], where: str, probs: Problems) -> dict | None:
    lab = el.get("label")
    if lab not in fl.REGION_LABELS:
        probs.add("unknown_label", f"{where}: {lab!r}")
        return None
    try:
        ring = cv.parse_points(el.get("points") or "")
    except ValueError:
        probs.add("invalid_geometry", f"{where}: unparseable points")
        return None
    for p in fl.polygon_problems({"exterior": ring}, w, h):
        probs.add("invalid_geometry", f"{where} ({lab}): {p}")
    vals: dict[str, str] = {}
    allowed = spec[lab]
    for at in el.iterfind("attribute"):
        name = at.get("name")
        if name not in allowed:
            probs.add("unknown_attribute", f"{where} ({lab}): {name!r}")
            continue
        vals[name] = at.text or ""
    for name, a in allowed.items():
        v = vals.setdefault(name, a["default_value"])
        if a["input_type"] == "select" and v not in a["values"]:
            probs.add("invalid_attribute", f"{where} ({lab}): {name}={v!r}")
        if a["input_type"] == "checkbox" and cv.as_bool(v) is None:
            probs.add("invalid_attribute", f"{where} ({lab}): {name}={v!r} is not true/false")
        if a["input_type"] == "text" and fv.sensitive_text(v):
            probs.add("sensitive_text", f"{where} ({lab}): {name} contains personal or location data")
    try:
        z = int(el.get("z_order", "0"))
    except ValueError:
        probs.add("invalid_geometry", f"{where}: z_order {el.get('z_order')!r}")
        z = 0
    rg: dict[str, Any] = {"label": lab, "polygons": [{"exterior": ring}], "z_order": z,
                          "tool_source": el.get("source", "manual"), "_group": int(el.get("group_id", "0") or 0),
                          "_occluded_flag": el.get("occluded") == "1"}
    if lab in fl.MATERIALS + fl.REVIEW_LABELS:
        attrs: dict[str, Any] = {}
        if lab in fl.SUBTYPE_ATTRIBUTES:
            k = fl.SUBTYPE_ATTRIBUTES[lab][0]
            attrs[k] = vals[k]
        if lab == "unknown":
            if vals["reason"] == cv.UNDEFINED:
                probs.add("invalid_attribute", f"{where} (unknown): reason not chosen")
            attrs["reason"] = vals["reason"]
            if vals["best_guess"] != "none":
                attrs["best_guess"] = vals["best_guess"]
        if lab == "mixed":
            comps = [c.strip() for c in vals["mixed_components"].split(",") if c.strip()]
            bad = [c for c in comps if c not in fl.MATERIALS]
            if bad:
                probs.add("invalid_attribute", f"{where} (mixed): mixed_components {bad} are not material ids")
            attrs["mixed_components"] = sorted(set(comps), key=fl.MATERIALS.index) if not bad else comps
            attrs["dominant_component"] = vals["dominant_component"]
            rg["is_region"] = True
        else:
            rg["is_region"] = vals["object_type"] == "region"
        if vals["notes"].strip():
            attrs["notes"] = vals["notes"].strip()
        rg["attributes"] = attrs
        rg["hazard_flags"] = [f for f in fl.HAZARD_FLAGS if cv.as_bool(vals[cv.HAZARD_ATTR[f]])]
        rg.update(occlusion=vals["occlusion"], truncated=bool(cv.as_bool(vals["truncated"])),
                  surface_obscured=vals["surface_obscured"], label_confidence=vals["label_confidence"],
                  boundary_uncertain=bool(cv.as_bool(vals["boundary_uncertain"])))
    else:
        rg["is_region"] = True
        rg["attributes"] = {}
    return rg


def merge_groups(shapes: list[dict], where: str, probs: Problems) -> list[dict]:
    """CVAT groups (group_id) of same-label, same-attribute shapes are one object (guide §6.2: multi-part polygons).

    All parts on one layer -> one region with several polygons. Parts on different layers (what the CVAT UI produces
    when each part is brought to the foreground, found in the UI acceptance test) -> one region per part, each keeping
    its own z_order, all sharing one instance_id. Nothing is discarded or re-layered.
    """
    out, groups = [], defaultdict(list)
    for s in shapes:
        (groups[s["_group"]] if s["_group"] else out).append(s)
    for gid, members in sorted(groups.items()):
        key = {json.dumps({k: v for k, v in m.items() if k not in ("polygons", "_occluded_flag", "z_order")},
                          sort_keys=True) for m in members}
        if len(key) > 1:
            probs.add("inconsistent_group", f"{where}: group {gid} mixes labels or attributes")
            continue
        if len({m["z_order"] for m in members}) == 1:
            merged = dict(members[0])
            merged["polygons"] = [m["polygons"][0] for m in members]
            merged["_occluded_flag"] = any(m["_occluded_flag"] for m in members)
            out.append(merged)
            continue
        geo = sorted(fl.canonical_json(m["polygons"][0]) for m in members)
        inst = "g-" + hashlib.sha256(b"|".join(geo)).hexdigest()[:12]
        probs.add("group_parts_on_layers", f"{where}: group {gid} has parts on layers "
                                           f"{sorted({m['z_order'] for m in members})}; kept as {len(members)} "
                                           f"regions sharing instance_id {inst}")
        out += [{**m, "_instance": inst} for m in members]
    return out


def finish_regions(shapes: list[dict], where: str, probs: Problems) -> list[dict]:
    regions = []
    for s in shapes:
        if s.pop("_occluded_flag") and s.get("occlusion") == "none":
            probs.add("occlusion_flag_ignored", f"{where} ({s['label']}): CVAT 'occluded' is set but the CORE "
                                                f"occlusion attribute says none; the attribute is authoritative")
        s.pop("_group")
        inst = s.pop("_instance", None)
        s["polygons"] = sorted(s["polygons"], key=lambda p: fl.canonical_json(p))
        digest = hashlib.sha256(fl.canonical_json({k: s[k] for k in ("label", "z_order", "polygons")})).hexdigest()
        s["region_id"] = "r-" + digest[:12]
        if inst:
            s["instance_id"] = inst
        elif not s["is_region"]:
            s["instance_id"] = s["region_id"]
        regions.append(s)
    dup = [k for k, n in Counter(r["region_id"] for r in regions).items() if n > 1]
    for d in dup:
        probs.add("duplicate_shape", f"{where}: identical shape drawn twice ({d})")
    return sorted({r["region_id"]: r for r in regions}.values(), key=lambda r: (r["z_order"], r["region_id"]))


def image_level(tags: list, regions: list[dict], spec: dict, where: str, probs: Problems) -> tuple[dict, str | None]:
    mine = [t for t in tags if t.get("label") == cv.IMAGE_LEVEL_TAG]
    for t in tags:
        if t.get("label") != cv.IMAGE_LEVEL_TAG:
            probs.add("unknown_label", f"{where}: tag {t.get('label')!r}")
    if len(mine) != 1:
        probs.add("missing_image_level_tag", f"{where}: {len(mine)} image_level tags (exactly one required)")
        return {"segmentation_status": None, "materials_present": []}, None
    vals = {a["name"]: a["default_value"] for a in spec[cv.IMAGE_LEVEL_TAG].values()}
    for at in mine[0].iterfind("attribute"):
        if at.get("name") not in vals:
            probs.add("unknown_attribute", f"{where} (image_level): {at.get('name')!r}")
            continue
        vals[at.get("name")] = at.text or ""
    status = vals["segmentation_status"]
    if status not in fl.SEGMENTATION_STATUS:
        probs.add("image_level_incomplete", f"{where}: segmentation_status not chosen")
    extras = [m.strip() for m in vals["extra_materials_present"].split(",") if m.strip()]
    bad = [m for m in extras if m not in fl.MATERIALS + fl.REVIEW_LABELS]
    if bad:
        probs.add("invalid_attribute", f"{where} (image_level): extra_materials_present {bad}")
    for k in ("not_feasible_reason", "notes"):
        if fv.sensitive_text(vals[k]):
            probs.add("sensitive_text", f"{where} (image_level): {k} contains personal or location data")
    present = {r["label"] for r in regions if r["label"] in fl.MATERIALS + fl.REVIEW_LABELS} | set(extras) - set(bad)
    order = list(fl.MATERIALS + fl.REVIEW_LABELS)
    il = {"segmentation_status": status, "materials_present": sorted(present, key=order.index)}
    if vals["not_feasible_reason"].strip():
        il["not_feasible_reason"] = vals["not_feasible_reason"].strip()
    return il, (vals["notes"].strip() or None)


# --------------------------------------------------------------------------- build

def build(export: Path, sub_path: Path, manifest: list[dict], register: list[dict],
          staging_dir: Path | None = None) -> tuple[list[dict], Problems, dict]:
    probs = Problems()
    sub = read_submission(sub_path, probs)
    raw, root, inner_images = read_export(export, probs)
    export_sha = hashlib.sha256(raw).hexdigest()
    info = {"export_sha256": export_sha, "submission_id": "sub-" + export_sha[:16],
            "submission_record_sha256": fl.sha256_file(sub_path), "images_inside_export": len(inner_images)}
    if inner_images:
        probs.add("export_contains_image_copies", f"{len(inner_images)} image file(s) inside the export were ignored "
                                                  "(export annotations only; images are never imported)")
    if root is None or not sub:
        return [], probs, info
    meta = read_meta(root, sub, probs)
    if not meta:
        return [], probs, info
    info["cvat"] = {"export_scope": meta["kind"], "id": meta["id"], "task_id": sub.get("cvat_task_id"),
                    "job_id": sub.get("cvat_job_id"), "format": cv.CVAT_FORMAT, "version": cv.CVAT_VERSION}
    submitted = utc(meta["dumped"])
    if submitted is None:
        probs.add("unreadable_export", f"<dumped> {meta['dumped']!r} is not a timestamp with an offset")
    info["submitted_at"] = submitted
    if sub["annotation_pass"] in ("primary", "independent"):
        if not meta["assignee"]:
            probs.add("annotator_unverified", "export names no job assignee; annotator taken from the submission record")
        elif meta["assignee"] not in (sub["annotator_id"], sub.get("reviewer_id")):
            # a job in validation is assigned to its reviewer, so a reviewed export may name the reviewer
            probs.add("annotator_mismatch", f"CVAT assignee {meta['assignee']!r} is neither the submission annotator "
                                            f"{sub['annotator_id']!r} nor its reviewer")
    if root.find("track") is not None:
        probs.add("unsupported_shape", "tracks (video interpolation) are not supported")

    rows = {r["image_id"]: r for r in manifest}
    reg = {x["staged_name"]: x for x in register if x.get("batch_id") == sub.get("batch_id")}
    if not reg:
        probs.add("submission_invalid", f"batch {sub.get('batch_id')!r} not in the staging register")
    spec = label_attrs()
    seen: dict[str, list[str]] = defaultdict(list)
    docs = []
    for el in root.iterfind("image"):
        name = el.get("name") or ""
        base = name.replace("\\", "/").rsplit("/", 1)[-1]
        m = cv.STAGED_RE.match(base)
        if not m or base not in reg:
            probs.add("unknown_image", f"{name!r} is not a staged image of batch {sub.get('batch_id')}")
            continue
        seen[base].append(name)
        iid = m.group(1)
        r, rec = rows.get(iid), reg[base]
        if r is None:
            probs.add("unknown_image", f"{iid} is not in the manifest")
            continue
        if rec["original_sha256"] != r["checksum_sha256"]:
            probs.add("checksum_mismatch", f"{iid}: staged from bytes {rec['original_sha256'][:12]} but the manifest "
                                           f"says {r['checksum_sha256'][:12]}")
            continue
        if staging_dir is not None:
            f = staging_dir / sub["batch_id"] / base
            if f.is_file() and fl.sha256_file(f) != rec["staged_sha256"]:
                probs.add("staged_file_mismatch", f"{iid}: staged file changed after staging")
        w, h = int(el.get("width", -1)), int(el.get("height", -1))
        if (w, h) != (r["oriented_width"], r["oriented_height"]):
            probs.add("dimension_mismatch", f"{iid}: CVAT {w}x{h} vs manifest oriented "
                                            f"{r['oriented_width']}x{r['oriented_height']}")
            continue
        where = iid
        shapes = []
        for child in el:
            if child.tag in UNSUPPORTED_SHAPES:
                probs.add("unsupported_shape", f"{where}: <{child.tag}> ({child.get('label')}); polygons only")
            elif child.tag == "polygon":
                s = convert_shape(child, w, h, spec, where, probs)
                if s:
                    shapes.append(s)
        regions = finish_regions(merge_groups(shapes, where, probs), where, probs)
        tags = [c for c in el if c.tag == "tag"]
        if not regions and not tags:
            probs.add("unannotated_image", f"{where}: no shapes and no image_level tag")
            continue
        il, notes = image_level(tags, regions, spec, where, probs)
        docs.append(make_doc(r, sub, info, regions, il, notes))
    for base, names in seen.items():
        if len(set(names)) > 1:
            probs.add("filename_collision", f"{base} appears under different paths {sorted(set(names))}")
        elif len(names) > 1:
            probs.add("duplicate_export_image", f"{base} appears {len(names)} times")
    dup = {base for base, names in seen.items() if len(names) > 1}
    docs = [d for d in docs if d["image_id"] + ".png" not in dup]
    # Completeness is checked against the export's own scope (a job is usually a subset of the staged batch):
    # CVAT exports every frame of the job, annotated or not, so <image> count must equal the job size.
    n_images = len(root.findall("image"))
    if meta.get("size") is None or n_images != meta["size"]:
        probs.add("missing_image", f"export has {n_images} image(s) but its {meta['kind']} size is {meta.get('size')}")
    if sub.get("image_ids") is not None:
        got = {b[:-4] for b in seen}
        for iid in sorted(set(sub["image_ids"]) - got):
            probs.add("missing_image", f"{iid} is listed in the submission record but not in the export")
        for iid in sorted(got - set(sub["image_ids"])):
            probs.add("unexpected_image", f"{iid} is in the export but not listed in the submission record")
    return sorted(docs, key=lambda d: d["image_id"]), probs, info


def annotation_id(image_id: str, pass_: str, annotator: str) -> str:
    return "fann-" + hashlib.sha256(f"{image_id}|{pass_}|{annotator}".encode()).hexdigest()[:16]


def make_doc(r: dict, sub: dict, info: dict, regions: list[dict], il: dict, notes: str | None) -> dict:
    return {"format": fl.ANNOTATION_FORMAT,
            "annotation_id": annotation_id(r["image_id"], sub["annotation_pass"], sub["annotator_id"]),
            "revision": None, "annotation_pass": sub["annotation_pass"],
            "image_id": r["image_id"], "image_sha256": r["checksum_sha256"], "coordinate_frame": "exif_oriented",
            "image_width": r["oriented_width"], "image_height": r["oriented_height"],
            "annotator_id": sub["annotator_id"], "reviewer_id": sub.get("reviewer_id") or None,
            "review_status": sub["review_status"], "created_at": info.get("submitted_at"),
            "reviewed_at": utc(str(sub["reviewed_at"]).replace("Z", "+00:00")) if sub.get("reviewed_at") else None,
            "guide_version": fl.GUIDE_VERSION,
            "taxonomy_version": fl.TAXONOMY_VERSION, "tool": "cvat", "tool_version": cv.CVAT_VERSION,
            "assistance": sub["assistance"], "notes": notes,
            "submission": {"submission_id": info["submission_id"], "submitted_at": info.get("submitted_at"),
                           "export_sha256": info["export_sha256"],
                           "submission_record_sha256": info["submission_record_sha256"],
                           "label_config_sha256": cv.config_sha256(), "cvat": info.get("cvat")},
            "derived_from": sorted(sub.get("derived_from") or []), "adjudication_id": sub.get("adjudication_id"),
            "image_level": il, "regions": regions}


def validate_docs(docs: list[dict], manifest: list[dict], probs: Problems) -> None:
    """Run the dataset validator's annotation checks on the would-be files (one rule set, not two)."""
    rep = fl.Report()
    fv.check_annotations(manifest, [(d["image_id"], {**d, "revision": 1}) for d in docs], rep)
    for f in rep.findings:
        if f["code"] in IGNORED_VALIDATOR_CODES:
            continue
        for ex in f.get("examples") or [f["message"]]:
            probs.add(f["code"] if f["severity"] != "error" else "validator:" + f["code"], ex)


# --------------------------------------------------------------------------- write

def plan_writes(docs: list[dict], out_dir: Path) -> list[tuple[Path | None, dict, str]]:
    """(path or None when unchanged, doc, action). Revisions append; an identical re-import writes nothing."""
    plan = []
    for d in docs:
        d_dir = out_dir / d["image_id"]
        existing = sorted(d_dir.glob(f"{d['annotation_id']}.r*.json")) if d_dir.exists() else []
        revs = []
        for p in existing:
            m = re.match(r".*\.r(\d+)\.json$", p.name)
            if m:
                revs.append((int(m.group(1)), p))
        if revs:
            n, latest = max(revs)
            prev = json.loads(latest.read_text(encoding="utf-8"))
            if {**prev, "revision": None} == d:
                plan.append((None, {**d, "revision": n}, f"unchanged (r{n})"))
                continue
            d = {**d, "revision": n + 1}
        else:
            d = {**d, "revision": 1}
        plan.append((d_dir / f"{d['annotation_id']}.r{d['revision']:03d}.json", d, f"new r{d['revision']}"))
    return plan


def report_md(info: dict, probs: Problems, plan: list, dry: bool) -> str:
    lines = [f"# CVAT import report: {info.get('submission_id')}", "",
             f"- export sha256: `{info.get('export_sha256')}`", f"- CVAT: {json.dumps(info.get('cvat'))}",
             f"- submitted at (UTC): {info.get('submitted_at')}", f"- mode: {'DRY RUN' if dry else 'write'}",
             f"- errors: **{probs.errors()}** (any error: nothing is written)", "", "## Findings", ""]
    if not probs.items:
        lines.append("None.")
    for code in sorted(probs.items):
        sev = "ERROR" if code in ERRORS or code.startswith("validator:") else "warning"
        ex = probs.items[code]
        lines.append(f"- **{sev}** `{code}` ({len(ex)}): " + "; ".join(ex[:8]) + (" ..." if len(ex) > 8 else ""))
    lines += ["", "## Files", ""]
    lines += [f"- {d['image_id']}: {act}" + (f" -> `{p.name}`" if p else "") for p, d, act in plan] or ["None."]
    return "\n".join(lines) + "\n"


def run(export: Path, sub_path: Path, manifest_path: Path, register_path: Path, field_root: Path,
        out_dir: Path | None = None, dry_run: bool = False) -> tuple[int, str, list]:
    manifest = list(fl.read_jsonl(manifest_path))
    register = list(fl.read_jsonl(register_path))
    docs, probs, info = build(export, sub_path, manifest, register, field_root / "derived" / "cvat_staging")
    if probs.errors() == 0:
        validate_docs(docs, manifest, probs)
    out_dir = out_dir or field_root / "derived" / "annotations"
    errors = probs.errors() + sum(len(v) for k, v in probs.items.items() if k.startswith("validator:"))
    plan = plan_writes(docs, out_dir) if errors == 0 else []
    md = report_md(info, probs, plan, dry_run)
    if errors or dry_run:
        return (1 if errors else 0), md, plan
    for p, d, _ in plan:
        if p is not None:
            fl.write_new(p, cv.json_text(d))
    arch = field_root / "provenance" / "restricted" / "cvat_exports" / f"{info['submission_id']}{export.suffix}"
    if not arch.exists():
        arch.parent.mkdir(parents=True, exist_ok=True)
        with arch.open("xb") as f:
            f.write(export.read_bytes())
    rp = field_root / "provenance" / "imports" / f"{info['submission_id']}.md"
    if not rp.exists():
        fl.write_new(rp, md)
    return 0, md, plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--export", required=True, type=Path)
    ap.add_argument("--submission", required=True, type=Path)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--register", required=True, type=Path)
    ap.add_argument("--field-root")
    ap.add_argument("--out-dir", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", type=Path, help="also write the report here (new file)")
    a = ap.parse_args(argv)
    root = fl.field_root(a.field_root)
    code, md, _ = run(a.export, a.submission, a.manifest, a.register, root, a.out_dir, a.dry_run)
    sys.stdout.write(md)
    if a.report:
        fl.write_new(a.report, md)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
