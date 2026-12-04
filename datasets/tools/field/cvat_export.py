"""CORE -> CVAT: project labels, staging copies for annotation, and seed annotations for adjudication tasks.

    python datasets/tools/field/cvat_export.py labels [--out FILE]
    python datasets/tools/field/cvat_export.py stage --manifest M.jsonl --batch-id b01 [--image-ids FILE]
           [--field-root DIR]
    python datasets/tools/field/cvat_export.py annotations --register R.jsonl --out annotations.xml ANN.json [...]

``labels``      CVAT 'Raw' label-constructor JSON generated from the CORE taxonomy (polygon-only labels + one
                image_level tag). Paste it into the CVAT project's Raw tab. Prints its sha256.
``stage``       For each selected manifest image: decode the ORIGINAL (or its privacy-filtered derivative when one is
                recorded), apply EXIF orientation, drop every metadata block (EXIF, GPS, XMP, ICC), and write a
                lossless PNG named ``<image_id>.png`` into ``derived/cvat_staging/<batch_id>/`` (CVAT's read-only
                connected share). Writes ``provenance/cvat/staging-<batch_id>.jsonl`` mapping staged sha256 ->
                image_id -> original sha256. Originals are only read. Images without granted permission or without a
                privacy review are refused, with the reason in the report. Existing files are never overwritten.
``annotations`` Canonical field-annotation files -> CVAT 1.1 XML that can be uploaded into a NEW adjudication task as
                its starting point. Regions with holes cannot be represented as CVAT polygons and are refused.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from collections import Counter
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cvatlib as cv  # noqa: E402
import fieldlib as fl  # noqa: E402


# --------------------------------------------------------------------------- labels

def cmd_labels(out: Path | None) -> int:
    text = json.dumps(cv.label_config(), indent=1, ensure_ascii=False) + "\n"
    if out:
        fl.write_new(out, text)
    else:
        sys.stdout.write(text)
    print(json.dumps({"label_config_version": cv.LABEL_CONFIG_VERSION, "sha256": cv.config_sha256(),
                      "labels": len(cv.label_config())}), file=sys.stderr)
    return 0


# --------------------------------------------------------------------------- stage

def staged_png(src: Path) -> bytes:
    """EXIF-oriented, metadata-free, lossless PNG bytes (deterministic for a given Pillow version)."""
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        mode = "RGBA" if im.mode in ("RGBA", "LA", "PA") else "RGB"
        clean = Image.frombytes(mode, im.size, im.convert(mode).tobytes())   # pixels only: no info, no ICC, no EXIF
    buf = io.BytesIO()
    clean.save(buf, format="PNG", optimize=False, compress_level=6)
    return buf.getvalue()


def stage(rows: list[dict], batch_id: str, field_root: Path, wanted: set[str] | None) -> tuple[list[dict], list[dict]]:
    if not batch_id.replace("-", "").isalnum():
        raise SystemExit("batch id: letters, digits and '-' only")
    out_dir = field_root / "derived" / "cvat_staging" / batch_id
    images = field_root / "original" / "images"
    register, refused = [], []
    for r in sorted(rows, key=lambda x: x["image_id"]):
        iid = r["image_id"]
        if wanted is not None and iid not in wanted:
            continue
        why = []
        if r.get("permission_status") != "granted":
            why.append(f"permission_status={r.get('permission_status')}")
        if r.get("privacy_review_status") in (None, "not_reviewed"):
            why.append("privacy review not done")
        if why:
            refused.append({"image_id": iid, "reasons": why})
            continue
        src_rel = r.get("privacy_filtered_path")
        src = (field_root / src_rel) if src_rel else images / r["relative_path"]
        if not src_rel and fl.sha256_file(src) != r["checksum_sha256"]:
            refused.append({"image_id": iid, "reasons": ["original does not match the manifest checksum"]})
            continue
        data = staged_png(src)
        with Image.open(io.BytesIO(data)) as chk:
            size = chk.size
        if size != (r["oriented_width"], r["oriented_height"]):
            refused.append({"image_id": iid, "reasons": [f"oriented size {size} differs from the manifest"]})
            continue
        dest = out_dir / f"{iid}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("xb") as f:                     # never overwrite
            f.write(data)
        register.append({"format": "cvat-staging-0.1", "batch_id": batch_id, "image_id": iid,
                         "staged_name": dest.name, "staged_sha256": hashlib.sha256(data).hexdigest(),
                         "original_sha256": r["checksum_sha256"],
                         "staged_from": "privacy_filtered" if src_rel else "original",
                         "width": size[0], "height": size[1], "pillow_version": Image.__version__})
    return register, refused


def cmd_stage(a) -> int:
    root = fl.field_root(a.field_root)
    rows = list(fl.read_jsonl(a.manifest))
    wanted = set(a.image_ids.read_text(encoding="utf-8").split()) if a.image_ids else None
    reg_path = root / "provenance" / "cvat" / f"staging-{a.batch_id}.jsonl"
    if reg_path.exists():
        raise SystemExit(f"{reg_path} exists; a batch is staged once (use a new batch id)")
    register, refused = stage(rows, a.batch_id, root, wanted)
    if not register:
        print(json.dumps({"staged": 0, "refused": refused}, indent=1))
        return 1
    fl.write_new(reg_path, "".join(json.dumps(x, sort_keys=True) + "\n" for x in register))
    print(json.dumps({"staged": len(register), "register": str(reg_path), "refused": refused,
                      "cvat_share_path": f"{a.batch_id}/"}, indent=1))
    return 0


# --------------------------------------------------------------------------- annotations (seed for adjudication)

def to_cvat_xml(anns: list[dict], register: dict[str, dict]) -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<annotations>", f"  <version>{cv.XML_VERSION}</version>"]
    for n, a in enumerate(sorted(anns, key=lambda x: x["image_id"])):
        reg = register.get(a["image_id"])
        if reg is None:
            raise SystemExit(f"{a['image_id']}: not in the staging register")
        lines.append(f'  <image id="{n}" name={quoteattr(reg["staged_name"])} width="{a["image_width"]}" '
                     f'height="{a["image_height"]}">')
        # one CVAT group per multi-part object: several polygons in one region, or several regions (parts on
        # different layers) sharing an instance_id
        shared = {k for k, n in Counter(
            rg.get("instance_id") for rg in a["regions"] if rg.get("instance_id")).items() if n > 1}
        group_of: dict[str, int] = {}
        groups = 0
        for rg in a["regions"]:
            if any(p.get("holes") for p in rg["polygons"]):
                raise SystemExit(f"{a['image_id']}:{rg['region_id']}: holes cannot be represented as CVAT polygons")
            gid = ""
            if rg.get("instance_id") in shared:
                if rg["instance_id"] not in group_of:
                    groups += 1
                    group_of[rg["instance_id"]] = groups
                gid = f' group_id="{group_of[rg["instance_id"]]}"'
            elif len(rg["polygons"]) > 1:
                groups += 1
                gid = f' group_id="{groups}"'
            for p in rg["polygons"]:
                lines.append(f'    <polygon label={quoteattr(rg["label"])} source="file" occluded="0" '
                             f'points="{cv.fmt_points(p["exterior"])}" z_order="{int(rg.get("z_order", 0))}"{gid}>')
                for k, v in sorted(_attrs_for_cvat(rg).items()):
                    lines.append(f"      <attribute name={quoteattr(k)}>{_esc(v)}</attribute>")
                lines.append("    </polygon>")
        il = a.get("image_level") or {}
        drawn = {rg["label"] for rg in a["regions"]}
        extra = [m for m in il.get("materials_present", []) if m not in drawn]      # present but not segmented
        tag = {"segmentation_status": il.get("segmentation_status", cv.UNDEFINED),
               "not_feasible_reason": il.get("not_feasible_reason", ""),
               "extra_materials_present": ", ".join(extra), "notes": a.get("notes") or ""}
        lines.append(f'    <tag label="{cv.IMAGE_LEVEL_TAG}" source="file">')
        for k, v in tag.items():
            lines.append(f'      <attribute name="{k}">{_esc(v)}</attribute>')
        lines.append("    </tag>")
        lines.append("  </image>")
    lines.append("</annotations>")
    return "\n".join(lines) + "\n"


def _esc(v: str) -> str:
    return str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _attrs_for_cvat(rg: dict) -> dict[str, str]:
    lab, at = rg["label"], dict(rg.get("attributes") or {})
    if lab not in fl.MATERIALS + fl.REVIEW_LABELS:
        return {}
    out: dict[str, str] = {}
    if lab in fl.SUBTYPE_ATTRIBUTES:
        k = fl.SUBTYPE_ATTRIBUTES[lab][0]
        out[k] = at.get(k, "unknown")
    if lab == "unknown":
        out["reason"] = at.get("reason", cv.UNDEFINED)
        out["best_guess"] = at.get("best_guess") or "none"
    if lab == "mixed":
        out["mixed_components"] = ",".join(at.get("mixed_components", []))
        out["dominant_component"] = at.get("dominant_component", "none_clear")
    else:
        out["object_type"] = "region" if rg.get("is_region", True) else "object"
    out["occlusion"] = rg.get("occlusion", "none")
    out["truncated"] = "true" if rg.get("truncated") else "false"
    out["surface_obscured"] = rg.get("surface_obscured", "none")
    out["label_confidence"] = rg.get("label_confidence", "confident")
    out["boundary_uncertain"] = "true" if rg.get("boundary_uncertain") else "false"
    for f in fl.HAZARD_FLAGS:
        out[cv.HAZARD_ATTR[f]] = "true" if f in (rg.get("hazard_flags") or []) else "false"
    out["notes"] = at.get("notes", "")
    return out


def cmd_annotations(a) -> int:
    register = {x["image_id"]: x for x in fl.read_jsonl(a.register)}
    anns = [json.loads(Path(p).read_text(encoding="utf-8")) for p in a.files]
    if len({x["image_id"] for x in anns}) != len(anns):
        raise SystemExit("one annotation file per image")
    fl.write_new(a.out, to_cvat_xml(anns, register))
    print(json.dumps({"written": str(a.out), "images": len(anns)}))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    lb = sub.add_parser("labels")
    lb.add_argument("--out", type=Path)
    st = sub.add_parser("stage")
    st.add_argument("--manifest", required=True, type=Path)
    st.add_argument("--batch-id", required=True)
    st.add_argument("--image-ids", type=Path, help="whitespace-separated image ids; default: whole manifest")
    st.add_argument("--field-root")
    an = sub.add_parser("annotations")
    an.add_argument("--register", required=True, type=Path)
    an.add_argument("--out", required=True, type=Path)
    an.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "labels":
        return cmd_labels(a.out)
    return cmd_stage(a) if a.cmd == "stage" else cmd_annotations(a)


if __name__ == "__main__":
    raise SystemExit(main())
