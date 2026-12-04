"""Validate the CORE field-pilot dataset: manifest, files, privacy metadata, groups, annotations, splits, coverage.

    python datasets/tools/field/validate.py --manifest MANIFEST.jsonl
           [--annotations DIR] [--split SPLIT.jsonl] [--field-root DIR] [--out REPORT.json]

Read-only: originals, annotations and splits are never modified. Findings carry one of four statuses
(verified / inferred / warning / unresolved) and a severity (info / warning / error). Reports contain pseudonymous
ids, relative paths and counts only; sensitive EXIF is reported by tag name, never by value.
Default report location: <field-root>/reports/validation-<UTC>.json (+ .md), outside Git.
Exit code: 0 no errors, 1 errors found.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402

TOOL_VERSION = "field-validate-0.1"
MIN_GROUPS_PROVISIONAL = 3      # provisional: E2.1 showed classes in <= 3 validation groups were not evaluable
MIN_OBJECT_PX = 32              # ANNOTATION_GUIDE §6.3


# --------------------------------------------------------------------------- manifest

def check_schema(rows: list[dict], rep: fl.Report) -> None:
    by_code: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        for code, msg in fl.check_row(r):
            by_code[code].append(f"{r.get('image_id')}: {msg}")
    for code, ex in sorted(by_code.items()):
        sev = "error" if code in ("forbidden_key", "null_not_allowed", "path_not_relative", "invalid_value",
                                  "missing_field", "null_without_status") else "warning"
        rep.add("unresolved" if sev == "error" else "warning", f"schema_{code}", f"{len(ex)} schema problem(s): {code}",
                severity=sev, count=len(ex), examples=ex)
    if rows and not by_code:
        rep.add("verified", "schema_ok", f"all {len(rows)} rows match {fl.MANIFEST_FORMAT}", count=len(rows))
    inel = {r.get("image_id"): fl.eval_eligible(r)[1] for r in rows if not fl.eval_eligible(r)[0]}
    if inel:
        rep.add("warning", "not_evaluation_eligible",
                "images lacking a real group key or granted permission; they may only be in split 'excluded'",
                severity="warning", count=len(inel), examples=[f"{k}: {','.join(v)}" for k, v in inel.items()])
    nulls = Counter(k[:-7] for r in rows for k, v in r.items() if k.endswith("_status") and k[:-7] in fl.MANIFEST_FIELDS
                    and r.get(k[:-7]) is None)
    if nulls:
        rep.add("verified", "metadata_completeness", "fields recorded as null with an explicit status (not invented)",
                count=sum(nulls.values()), examples=[f"{k}: {n}" for k, n in sorted(nulls.items())])


def check_uniqueness(rows: list[dict], rep: fl.Report) -> None:
    for key, code in (("image_id", "duplicate_image_id"), ("relative_path", "duplicate_relative_path"),
                      ("checksum_sha256", "exact_duplicate_image")):
        c = Counter(r.get(key) for r in rows)
        d = sorted(str(k) for k, n in c.items() if n > 1 and k is not None)
        if d:
            rep.add("unresolved", code, f"{len(d)} {key} value(s) occur more than once", severity="error",
                    count=len(d), examples=d)


# --------------------------------------------------------------------------- files and EXIF

def check_files(rows: list[dict], files_root: Path, field_root: Path, rep: fl.Report) -> dict[str, dict]:
    info: dict[str, dict] = {}
    missing, mism, dims, orient, priv_gps, gps_orig, sens, limits = [], [], [], [], [], [], [], []
    for r in rows:
        iid, rel = r.get("image_id"), r.get("relative_path")
        if not isinstance(rel, str):
            continue
        p = files_root / rel
        if not p.is_file():
            missing.append(f"{iid}: {rel}")
            continue
        if r.get("checksum_sha256") != fl.sha256_file(p):
            mism.append(f"{iid}: {rel}")
            continue
        try:
            h = fl.inspect_image(p)
        except Exception as e:  # noqa: BLE001
            dims.append(f"{iid}: cannot decode ({type(e).__name__})")
            continue
        info[iid] = h
        if (h["width"], h["height"]) != (r.get("image_width"), r.get("image_height")) or \
                tuple(h["oriented_wh"]) != (r.get("oriented_width"), r.get("oriented_height")) or \
                h["format"] != r.get("image_format"):
            dims.append(f"{iid}: file {h['format']} {h['width']}x{h['height']} oriented {h['oriented_wh']}")
        if h["width"] < MIN_OBJECT_PX * 4 or h["height"] < MIN_OBJECT_PX * 4:
            dims.append(f"{iid}: {h['width']}x{h['height']} is too small for annotation (< {MIN_OBJECT_PX * 4} px side)")
        if h["width"] * h["height"] > fl.INFERENCE_MAX_PIXELS or Path(rel).suffix.lower() not in fl.INFERENCE_SUFFIXES:
            limits.append(f"{iid}: {h['width']}x{h['height']} {Path(rel).suffix}")
        if h["exif_orientation"] != r.get("exif_orientation"):
            orient.append(f"{iid}: file {h['exif_orientation']} manifest {r.get('exif_orientation')}")
        if h["gps_present"]:
            gps_orig.append(iid)
        if [t for t in h["sensitive_tags"] if t != "GPSInfo"]:
            sens.append(f"{iid}: {','.join(t for t in h['sensitive_tags'] if t != 'GPSInfo')}")
        if bool(h["gps_present"]) != bool(r.get("gps_in_original")):
            orient.append(f"{iid}: gps_in_original in manifest disagrees with file")
        dp = r.get("privacy_filtered_path")
        if isinstance(dp, str):
            q = field_root / dp
            if not q.is_file():
                missing.append(f"{iid}: privacy derivative {dp}")
            elif fl.inspect_image(q)["sensitive_tags"]:
                priv_gps.append(f"{iid}: {dp}")
    for lst, code, sev, msg in (
            (missing, "file_missing", "error", "files listed in the manifest do not exist"),
            (mism, "checksum_mismatch", "error", "file bytes differ from the manifest checksum"),
            (dims, "image_dimension_mismatch", "error", "decoded size/format/orientation-adjusted size differ or is unusable"),
            (orient, "exif_orientation_mismatch", "error", "EXIF orientation / GPS presence differ from the manifest"),
            (priv_gps, "privacy_derivative_has_sensitive_exif", "error", "privacy-filtered derivatives still carry GPS or identifying EXIF"),
            (limits, "exceeds_inference_limits", "error", f"over {fl.INFERENCE_MAX_PIXELS:,} px or not {fl.INFERENCE_SUFFIXES}: "
             "model v0.1-e2-s123 cannot process these originals (re-capture in JPEG at <= 25 MP)")):
        if lst:
            rep.add("unresolved", code, msg, severity=sev, count=len(lst), examples=lst)
    if gps_orig:
        rep.add("warning", "gps_in_originals", "originals contain GPS EXIF: keep them in restricted storage; use "
                "privacy-filtered derivatives for ordinary research; never copy coordinates into Git",
                severity="warning", count=len(gps_orig), examples=gps_orig)
    if sens:
        rep.add("warning", "sensitive_exif_tags", "originals carry identifying EXIF tags (names listed, values not read out)",
                severity="warning", count=len(sens), examples=sens)
    if info and not (missing or mism or dims or orient):
        rep.add("verified", "files_ok", "files exist, checksums, dimensions and orientation match", count=len(info))
    return info


def oriented_thumb(p: Path) -> Image.Image:
    with Image.open(p) as im:
        im.draft("RGB", (256, 256))
        return ImageOps.exif_transpose(im).convert("RGB")


def near_duplicates(rows: list[dict], files_root: Path) -> list[dict]:
    hashes = []
    for r in rows:
        p = files_root / str(r.get("relative_path"))
        if p.is_file():
            t = oriented_thumb(p)
            hashes.append((r, fl.phash(t), fl.dhash(t)))
    pairs = []
    for i in range(len(hashes)):
        for j in range(i + 1, len(hashes)):
            (a, pa, da), (b, pb, db) = hashes[i], hashes[j]
            hp, hd = fl.hamming(pa, pb), fl.hamming(da, db)
            kind = "near_duplicate" if hp <= fl.NEAR_P and hd <= fl.NEAR_D else \
                "uncertain" if hp <= fl.UNC_P or hd <= fl.UNC_D else None
            if kind:
                pairs.append({"a": a["image_id"], "b": b["image_id"], "kind": kind, "phash": hp, "dhash": hd,
                              "same_load": a.get("load_id") is not None and a.get("load_id") == b.get("load_id"),
                              "same_session": a.get("capture_session_id") is not None and
                              a.get("capture_session_id") == b.get("capture_session_id")})
    return pairs


def check_near_duplicates(pairs: list[dict], rep: fl.Report) -> None:
    within = [p for p in pairs if p["kind"] == "near_duplicate" and (p["same_load"] or p["same_session"])]
    across = [p for p in pairs if p["kind"] == "near_duplicate" and not (p["same_load"] or p["same_session"])]
    unc = [p for p in pairs if p["kind"] == "uncertain"]
    if within:
        rep.add("verified", "near_duplicates_within_group", "near-identical shots inside one load/session (expected; "
                "kept together by grouping)", count=len(within), examples=[f"{p['a']}~{p['b']}" for p in within])
    if across:
        rep.add("warning", "near_duplicates_across_groups", "near-identical images recorded under different loads and "
                "sessions: possibly the same physical load; check the capture logs", severity="warning",
                count=len(across), examples=[f"{p['a']}~{p['b']}" for p in across])
    if unc:
        rep.add("inferred", "near_duplicate_uncertain", "perceptual-hash candidates below the near-duplicate threshold",
                count=len(unc), examples=[f"{p['a']}~{p['b']}" for p in unc])


# --------------------------------------------------------------------------- groups

def check_groups(rows: list[dict], rep: fl.Report) -> None:
    seq: dict[tuple, list[str]] = defaultdict(list)
    parent: dict[str, dict[str, set]] = {k: defaultdict(set) for k in ("capture_session_id", "load_id", "project_id")}
    for r in rows:
        if r.get("capture_session_id") is not None and r.get("sequence_index") is not None:
            seq[(r["capture_session_id"], r["sequence_index"])].append(r["image_id"])
        for k in parent:
            if r.get(k) is not None:
                parent[k][r[k]].add(r.get("site_id"))
    dup = [f"{s}#{i}: {','.join(sorted(v))}" for (s, i), v in seq.items() if len(v) > 1]
    if dup:
        rep.add("unresolved", "sequence_overlap", "the same capture_session_id + sequence_index is used by several "
                "images", severity="error", count=len(dup), examples=dup)
    for k, m in parent.items():
        bad = [f"{g}: sites {sorted(map(str, s))}" for g, s in m.items() if len(s) > 1]
        if bad:
            rep.add("unresolved", f"{k}_spans_sites", f"a {k} is recorded under more than one site_id (or under a "
                    "missing site); physical groups must nest inside one site", severity="error", count=len(bad),
                    examples=bad)
    load_sess: dict[str, set] = defaultdict(set)
    for r in rows:
        if r.get("capture_session_id") is not None:
            load_sess[r["capture_session_id"]].add(r.get("load_id"))
    multi = [f"{s}: {sorted(map(str, v))}" for s, v in load_sess.items() if len(v) > 1]
    if multi:
        rep.add("inferred", "session_covers_several_loads", "one capture session photographed several loads "
                "(allowed; the split unit must then be the session or the site, not the load)", count=len(multi),
                examples=multi)
    sites = {r.get("site_id") for r in rows if r.get("site_id")}
    rep.add("verified", "group_counts", "independent group identities recorded", examples=[
        f"sites={len(sites)}", f"projects={len({r.get('project_id') for r in rows if r.get('project_id')})}",
        f"loads={len({r.get('load_id') for r in rows if r.get('load_id')})}",
        f"sessions={len({r.get('capture_session_id') for r in rows if r.get('capture_session_id')})}"])


# --------------------------------------------------------------------------- annotations

SENSITIVE_TEXT = (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),               # e-mail address
                  re.compile(r"(?<!\d)(?:\+?\d[\s-]?){10,}(?!\d)"),          # phone-like digit run
                  re.compile(r"-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}"),       # decimal lat,lon pair
                  re.compile(r"https?://", re.I))
TOOL_SOURCES = ("manual", "semi-auto", "auto", "file", "consensus")
SUBMISSION_RE = re.compile(r"^sub-[0-9a-f]{16}$")


SCHEMA_PATH = fl.REPO_ROOT / "datasets" / "manifests" / "field" / "pilot-v0.1" / "annotation.schema.json"
_SCHEMA: list = []


def schema_problems(a: dict) -> list[str]:
    """JSON Schema check against annotation.schema.json (structure only; semantics are checked below)."""
    if not _SCHEMA:
        try:
            import jsonschema
        except ImportError:                       # optional dependency; semantic checks still run
            return []
        _SCHEMA.append(jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))))
    errs = sorted(_SCHEMA[0].iter_errors(a), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message[:160]}" for e in errs[:10]]


def sensitive_text(s: Any) -> bool:
    return isinstance(s, str) and any(p.search(s) for p in SENSITIVE_TEXT)


def _v02_problems(a: dict) -> list[tuple[str, str]]:
    """File-level checks that apply to every format version, plus the field-annotation-0.2 additions."""
    out: list[tuple[str, str]] = []
    for key, pat in (("annotator_id", "annotator_id"), ("reviewer_id", "reviewer_id")):
        v = a.get(key)
        if v not in (None, "") and not re.match(fl.ID_PATTERNS[pat], str(v)):
            out.append(("invalid_identifier", f"{key} {v!r} is not a pseudonymous {pat} (never a name or e-mail)"))
    texts = [a.get("notes")] + [(rg.get("attributes") or {}).get("notes") for rg in a.get("regions") or []
                                if isinstance(rg, dict) and isinstance(rg.get("attributes"), dict)]
    if any(sensitive_text(s) for s in texts):
        out.append(("sensitive_text", "notes contain an e-mail, phone number, coordinates or URL"))
    if a.get("format") != "field-annotation-0.2":
        if any(isinstance(rg, dict) and ("z_order" in rg or "tool_source" in rg) for rg in a.get("regions") or []):
            out.append(("malformed_annotation", "z_order / tool_source need format field-annotation-0.2"))
        return out
    sub = a.get("submission")
    if not isinstance(sub, dict) or not SUBMISSION_RE.match(str(sub.get("submission_id"))) or             not sub.get("submitted_at") or not re.match(r"^[0-9a-f]{64}$", str(sub.get("export_sha256"))):
        out.append(("missing_provenance", "submission {submission_id, submitted_at, export_sha256} required in 0.2"))
    df = a.get("derived_from")
    if not isinstance(df, list) or not all(SUBMISSION_RE.match(str(x)) for x in df):
        out.append(("missing_provenance", "derived_from must be a list of submission ids"))
    elif a.get("annotation_pass") == "adjudicated" and not df:
        out.append(("missing_provenance", "an adjudicated pass must name the submissions it was derived from"))
    regions = [rg for rg in a.get("regions") or [] if isinstance(rg, dict)]
    srcs = {rg.get("tool_source", "manual") for rg in regions}
    if srcs - set(TOOL_SOURCES):
        out.append(("malformed_region", f"tool_source {sorted(srcs - set(TOOL_SOURCES))}"))
    if srcs & {"semi-auto", "auto", "consensus"} and a.get("assistance") == "none":
        out.append(("undeclared_assistance", "regions made by AI / automatic tools but assistance is 'none'"))
    if "file" in srcs and a.get("annotation_pass") != "adjudicated":
        out.append(("not_independent", "regions uploaded from another annotation ('file') outside an adjudicated "
                                       "pass; primary and independent passes must be drawn from scratch"))
    if any(not isinstance(rg.get("z_order", 0), int) or isinstance(rg.get("z_order", 0), bool) for rg in regions):
        out.append(("malformed_region", "z_order must be an integer"))
    return out


def _region_problems(rg: dict, w: int, h: int, fmt: str | None = None) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    lab = rg.get("label")
    if lab == "hazardous_suspect" or lab in fl.HAZARD_FLAGS:
        return [("hazard_as_class", f"hazard '{lab}' used as a region label; hazards are flags on a material region")]
    if lab not in fl.REGION_LABELS:
        return [("unresolved_label", f"label {lab!r} is not in {fl.TAXONOMY_VERSION} or the guide's privacy labels")]
    polys = rg.get("polygons")
    if not isinstance(polys, list) or not polys:
        return [("missing_polygons", "region has no polygons")]
    for poly in polys:
        for p in fl.polygon_problems(poly, w, h):
            out.append(("invalid_polygon", p))
    if not isinstance(rg.get("is_region"), bool):
        out.append(("malformed_region", "is_region must be true/false"))
    elif rg["is_region"] is False and rg.get("instance_id") in (None, ""):
        out.append(("malformed_region", "object (is_region=false) needs an instance_id"))
    attrs = rg.get("attributes") or {}
    if not isinstance(attrs, dict):
        return out + [("malformed_region", "attributes must be an object")]
    for cls, (key, values) in fl.SUBTYPE_ATTRIBUTES.items():
        if key in attrs and (lab != cls or attrs[key] not in values):
            out.append(("invalid_attribute", f"{key}={attrs[key]!r} on label {lab}"))
    if lab == "unknown" and attrs.get("reason") not in fl.UNKNOWN_REASONS:
        out.append(("invalid_attribute", "unknown needs reason in " + ",".join(fl.UNKNOWN_REASONS)))
    if lab == "mixed":
        comps = attrs.get("mixed_components", [])
        dom = attrs.get("dominant_component", "none_clear")
        if not isinstance(comps, list) or any(c not in fl.MATERIALS for c in comps) or \
                dom not in (*fl.MATERIALS, "none_clear"):
            out.append(("invalid_attribute", "mixed_components / dominant_component must be material ids"))
    flags = rg.get("hazard_flags", []) or []
    if not isinstance(flags, list) or any(f not in fl.HAZARD_FLAGS for f in flags):
        out.append(("invalid_hazard_flag", f"hazard_flags {flags!r}"))
    elif flags and lab in fl.NON_MATERIAL + fl.PRIVACY_LABELS:
        out.append(("hazard_on_non_material", f"hazard flag on {lab}"))
    if lab == "glass" and attrs.get("glass_subtype") == "tube_lamp" and "mercury_lamp" not in flags:
        out.append(("missing_required_flag", "glass tube_lamp requires the mercury_lamp flag (guide §4.1)"))
    for key, allowed in (("occlusion", fl.OCCLUSION), ("surface_obscured", fl.SURFACE_OBSCURED),
                         ("label_confidence", fl.LABEL_CONFIDENCE)):
        if key in rg and rg[key] not in allowed:
            out.append(("invalid_attribute", f"{key}={rg[key]!r}"))
    for key in ("truncated", "boundary_uncertain"):
        if key in rg and not isinstance(rg[key], bool):
            out.append(("invalid_attribute", f"{key} must be true/false"))
    return out


def load_annotations(ann_dir: Path) -> list[tuple[str, Any]]:
    out = []
    for p in sorted(ann_dir.rglob("*.json")):
        try:
            out.append((p.relative_to(ann_dir).as_posix(), json.loads(p.read_text(encoding="utf-8"))))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            out.append((p.relative_to(ann_dir).as_posix(), e))
    return out


def check_annotations(rows: list[dict], anns: list[tuple[str, Any]], rep: fl.Report) -> dict[str, dict]:
    """Returns {image_id: {"reference": ann|None, "passes": [...], "raster": {label: pixels}, ...}}."""
    by_id = {r.get("image_id"): r for r in rows}
    probs: dict[str, list[str]] = defaultdict(list)
    per_image: dict[str, list[dict]] = defaultdict(list)
    revs: Counter = Counter()
    for name, a in anns:
        if not isinstance(a, dict):
            probs["malformed_annotation"].append(f"{name}: not valid JSON")
            continue
        if a.get("format") not in fl.ANNOTATION_FORMATS:
            probs["malformed_annotation"].append(f"{name}: format {a.get('format')!r}")
            continue
        for code, msg in _v02_problems(a):
            probs[code].append(f"{name}: {msg}")
        for msg in schema_problems(a):
            probs["schema_violation"].append(f"{name}: {msg}")
        iid = a.get("image_id")
        r = by_id.get(iid)
        if r is None:
            probs["annotation_unknown_image"].append(f"{name}: {iid}")
            continue
        if a.get("image_sha256") != r.get("checksum_sha256"):
            probs["annotation_checksum_mismatch"].append(f"{name}: annotation refers to other image bytes")
            continue
        if a.get("coordinate_frame") != "exif_oriented":
            probs["annotation_wrong_frame"].append(f"{name}: coordinate_frame {a.get('coordinate_frame')!r}")
        w, h = a.get("image_width"), a.get("image_height")
        if (w, h) != (r.get("oriented_width"), r.get("oriented_height")):
            code = "annotation_in_raw_frame" if (w, h) == (r.get("image_width"), r.get("image_height")) else \
                "annotation_dimension_mismatch"
            probs[code].append(f"{name}: {w}x{h} vs oriented {r.get('oriented_width')}x{r.get('oriented_height')}")
            continue
        for k in ("annotation_id", "annotator_id", "created_at", "tool", "tool_version"):
            if a.get(k) in (None, ""):
                probs["missing_provenance"].append(f"{name}: {k}")
        if not isinstance(a.get("revision"), int) or a.get("revision", 0) < 1:
            probs["missing_provenance"].append(f"{name}: revision")
        if a.get("guide_version") != fl.GUIDE_VERSION or a.get("taxonomy_version") != fl.TAXONOMY_VERSION:
            probs["version_mismatch"].append(f"{name}: {a.get('guide_version')}/{a.get('taxonomy_version')}")
        if a.get("annotation_pass") not in ("primary", "independent", "adjudicated"):
            probs["missing_provenance"].append(f"{name}: annotation_pass")
        st = a.get("review_status")
        if st not in fl.REVIEW_STATUS:
            probs["invalid_review_status"].append(f"{name}: {st!r}")
        elif st in ("reviewed", "adjudicated"):
            if a.get("reviewer_id") in (None, "") or a.get("reviewed_at") in (None, ""):
                probs["review_without_reviewer"].append(name)
            elif a.get("reviewer_id") == a.get("annotator_id"):
                probs["self_review"].append(name)
        if not fl.ASSISTANCE_RE.match(str(a.get("assistance"))):
            probs["missing_provenance"].append(f"{name}: assistance")
        il = a.get("image_level") or {}
        if il.get("segmentation_status") not in fl.SEGMENTATION_STATUS:
            probs["image_level_metadata"].append(f"{name}: segmentation_status")
        if any(m not in fl.MATERIALS + fl.REVIEW_LABELS for m in il.get("materials_present", []) or []):
            probs["image_level_metadata"].append(f"{name}: materials_present has non-material ids")
        regions = a.get("regions")
        if not isinstance(regions, list):
            probs["malformed_annotation"].append(f"{name}: regions must be a list")
            continue
        ids = Counter(rg.get("region_id") for rg in regions if isinstance(rg, dict))
        if any(n > 1 for n in ids.values()):
            probs["malformed_annotation"].append(f"{name}: duplicate region_id")
        bad_region = False
        for rg in regions:
            if not isinstance(rg, dict):
                probs["malformed_annotation"].append(f"{name}: region is not an object")
                bad_region = True
                continue
            for code, msg in _region_problems(rg, w, h, a.get("format")):
                probs[code].append(f"{name}:{rg.get('region_id')}: {msg}")
                bad_region = bad_region or code in ("invalid_polygon", "missing_polygons", "unresolved_label",
                                                    "hazard_as_class")
        if il.get("segmentation_status") in ("complete", "partial") and not regions:
            probs["image_level_metadata"].append(f"{name}: segmentation_status says annotated but no regions")
        revs[(a.get("annotation_id"), a.get("revision"))] += 1
        a = {**a, "_file": name, "_geometry_ok": not bad_region}
        if not bad_region:
            lab, cnt = fl.rasterize(regions, w, h, list(fl.REGION_LABELS))
            over = cnt > 1
            if over.any():
                core = int(_erode(over).sum())   # overlap that survives a 3x3 erosion = real shared area
                code = "region_overlap" if core else "shared_boundary_pixels"
                probs[code].append(f"{name}: {int(over.sum())} px claimed by two regions of the same z layer "
                                   f"({core} interior); put the front region on a higher layer or fix the boundary")
            if len({rg.get("z_order", 0) for rg in regions}) > 1:     # layered: check nothing is buried by mistake
                for rg, (own, vis) in zip(regions, fl.region_visibility(regions, w, h)):
                    if own and vis == 0:
                        probs["region_fully_hidden"].append(f"{name}:{rg.get('region_id')} ({rg.get('label')}) is "
                                                            f"entirely covered by higher layers; check its z_order")
                    elif own and vis / own < 0.5:
                        probs["region_mostly_hidden"].append(f"{name}:{rg.get('region_id')} ({rg.get('label')}) "
                                                             f"keeps {vis}/{own} px after layering; check its z_order")
            small = [rg.get("region_id") for rg in regions if rg.get("is_region") is False and _bbox_small(rg)]
            if small:
                probs["object_below_min_size"].append(f"{name}: {len(small)} object(s) < {MIN_OBJECT_PX}px")
            vals, cts = np.unique(lab, return_counts=True)
            a["_pixels"] = {("_unannotated" if v == 0 else fl.REGION_LABELS[v - 1]): int(c) for v, c in zip(vals, cts)}
        per_image[iid].append(a)
    dup_rev = [f"{k[0]} r{k[1]}" for k, n in revs.items() if n > 1]
    if dup_rev:
        probs["duplicate_revision"] += dup_rev
    errors = {"malformed_annotation", "annotation_unknown_image", "annotation_checksum_mismatch", "annotation_wrong_frame",
              "annotation_in_raw_frame", "annotation_dimension_mismatch", "invalid_polygon", "missing_polygons",
              "hazard_as_class", "region_overlap", "duplicate_revision", "invalid_review_status", "self_review",
              "review_without_reviewer", "missing_provenance", "invalid_attribute", "invalid_hazard_flag",
              "missing_required_flag", "malformed_region", "invalid_identifier", "sensitive_text",
              "undeclared_assistance", "not_independent", "schema_violation", "region_fully_hidden"}
    for code, ex in sorted(probs.items()):
        sev = "error" if code in errors else "warning"
        cat = "unresolved" if code in errors or code == "unresolved_label" else "warning"
        rep.add(cat, code, f"annotation check: {code}", severity=sev, count=len(ex), examples=ex)

    result: dict[str, dict] = {}
    double, same_annot = [], []
    for iid, lst in per_image.items():
        ok = [x for x in lst if x["_geometry_ok"] and x.get("review_status") in ("reviewed", "adjudicated")
              and not (str(x.get("assistance")) != "none" and x.get("review_status") == "draft")]
        adj = sorted((x for x in ok if x.get("annotation_pass") == "adjudicated"), key=lambda x: x["revision"])
        prim = sorted((x for x in ok if x.get("annotation_pass") == "primary"), key=lambda x: x["revision"])
        ref = adj[-1] if adj else (prim[-1] if prim else None)
        passes = {x.get("annotation_pass"): x.get("annotator_id") for x in lst}
        if "primary" in passes and "independent" in passes:
            (same_annot if passes["primary"] == passes["independent"] else double).append(iid)
        result[iid] = {"reference": ref, "n_files": len(lst)}
    if same_annot:
        rep.add("unresolved", "double_annotation_not_independent", "primary and independent pass by the same "
                "annotator", severity="error", count=len(same_annot), examples=same_annot)
    no_ref = sorted(set(by_id) - {i for i, v in result.items() if v["reference"]})
    if no_ref:
        rep.add("unresolved", "no_reviewed_annotation", "images without a reviewed or adjudicated, geometry-valid "
                "annotation (not usable as ground truth yet)", severity="warning", count=len(no_ref), examples=no_ref)
    n = len(by_id)
    per_site = Counter(by_id[i].get("site_id") for i in double)
    site_tot = Counter(r.get("site_id") for r in by_id.values())
    rep.add("verified" if n and len(double) / n >= 0.10 else "warning", "double_annotation_coverage",
            f"{len(double)}/{n} images independently double-annotated (guide §9 target: at least 10%, sampled by site)",
            severity="info" if n and len(double) / n >= 0.10 else "warning", count=len(double),
            examples=[f"{s}: {per_site.get(s, 0)}/{t}" for s, t in site_tot.items()])
    no_double = sorted(str(s) for s in site_tot if s and not per_site.get(s))
    if double and no_double:
        rep.add("warning", "double_annotation_site_gap", "sites with no double-annotated image (sample across sites)",
                severity="warning", count=len(no_double), examples=no_double)
    return result


def _erode(m: np.ndarray) -> np.ndarray:
    p = np.pad(m, 1)
    out = m.copy()
    for dy in (0, 1, 2):
        for dx in (0, 1, 2):
            out &= p[dy:dy + m.shape[0], dx:dx + m.shape[1]]
    return out


def _bbox_small(rg: dict) -> bool:
    pts = np.concatenate([np.asarray(p["exterior"], dtype=float) for p in rg["polygons"]])
    return bool((np.ptp(pts[:, 0]) < MIN_OBJECT_PX) and (np.ptp(pts[:, 1]) < MIN_OBJECT_PX))


# --------------------------------------------------------------------------- splits

def read_split(path: Path) -> list[dict]:
    return list(fl.read_jsonl(path))


def check_split(rows: list[dict], split_rows: list[dict], pairs: list[dict], rep: fl.Report) -> dict[str, str]:
    by_id = {r["image_id"]: r for r in rows if r.get("image_id")}
    assign: dict[str, str] = {}
    bad = []
    for s in split_rows:
        iid, sp = s.get("image_id"), s.get("split")
        if s.get("format") != fl.SPLIT_FORMAT or sp not in fl.SPLITS:
            bad.append(f"{iid}: format/split {s.get('format')}/{sp}")
        elif iid not in by_id:
            bad.append(f"{iid}: not in manifest")
        elif iid in assign:
            bad.append(f"{iid}: assigned twice")
        else:
            assign[iid] = sp
    unassigned = sorted(set(by_id) - set(assign))
    if bad or unassigned:
        rep.add("unresolved", "invalid_split_definition", "split file entries invalid or images unassigned",
                severity="error", count=len(bad) + len(unassigned), examples=bad + [f"{i}: unassigned" for i in unassigned])
    if len({s.get("split_id") for s in split_rows}) > 1:
        rep.add("unresolved", "invalid_split_definition", "more than one split_id in one split file", severity="error")
    inel = [i for i, sp in assign.items() if sp != "excluded" and not fl.eval_eligible(by_id[i])[0]]
    if inel:
        rep.add("unresolved", "ineligible_image_in_split", "images without real group keys or permission are in an "
                "evaluation/development split", severity="error", count=len(inel), examples=inel)
    for key in fl.GROUP_KEYS:
        spl: dict[str, set] = defaultdict(set)
        for i, sp in assign.items():
            g = by_id[i].get(key)
            if g is not None and sp != "excluded":
                spl[g].add(sp)
        leak = sorted(f"{g}: {sorted(v)}" for g, v in spl.items() if len(v) > 1)
        if leak:
            rep.add("unresolved", "site_leakage" if key == "site_id" else "group_leakage",
                    f"{key} groups appear in more than one split (locked evaluation would be contaminated)",
                    severity="error", count=len(leak), examples=leak)
    xs = [f"{p['a']}~{p['b']}" for p in pairs if p["kind"] == "near_duplicate" and
          {assign.get(p["a"]), assign.get(p["b"])} == {"locked_eval", "dev"}]
    if xs:
        rep.add("unresolved", "near_duplicate_leakage", "near-duplicate images straddle locked_eval and dev",
                severity="error", count=len(xs), examples=xs)
    sites = {by_id[i].get("site_id") for i, sp in assign.items() if sp == "locked_eval"}
    if len(sites) < 3:
        rep.add("warning", "site_generalisation_not_assessable", f"locked_eval spans {len(sites)} site(s); "
                "site-independent generalisation cannot be assessed with fewer than 3 independent sites",
                severity="warning", count=len(sites))
    if not any(c in rep.codes("error") for c in ("site_leakage", "group_leakage", "invalid_split_definition",
                                                 "near_duplicate_leakage", "ineligible_image_in_split")):
        rep.add("verified", "split_group_integrity", "no site/project/load/session crosses splits",
                count=len(assign))
    return assign


# --------------------------------------------------------------------------- coverage

def coverage(rows: list[dict], anns: dict[str, dict], assign: dict[str, str] | None) -> dict[str, Any]:
    by_id = {r["image_id"]: r for r in rows if r.get("image_id")}
    scope = [i for i in by_id if assign is None or assign.get(i) == "locked_eval"]
    sites = {by_id[i].get("site_id") for i in scope}
    unit = "site_id" if len(sites) >= MIN_GROUPS_PROVISIONAL else "load_id"
    acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"images": set(), "sites": set(), "groups": set(), "pixels": 0})
    sub: Counter = Counter()
    flags: Counter = Counter()
    for i in scope:
        ref = (anns.get(i) or {}).get("reference")
        if not ref:
            continue
        r = by_id[i]
        present = set(ref.get("_pixels", {})) - {"_unannotated"}
        present |= set((ref.get("image_level") or {}).get("materials_present", []) or [])
        for lab in present:
            a = acc[lab]
            a["images"].add(i)
            a["sites"].add(r.get("site_id"))
            a["groups"].add(r.get(unit) or r.get("capture_session_id"))
            a["pixels"] += ref.get("_pixels", {}).get(lab, 0)
        for rg in ref.get("regions", []):
            for key, _ in fl.SUBTYPE_ATTRIBUTES.values():
                if key in (rg.get("attributes") or {}):
                    sub[f"{key}={rg['attributes'][key]}"] += 1
            for f in rg.get("hazard_flags", []) or []:
                flags[f] += 1
    classes = {}
    for lab in fl.REGION_LABELS:
        a = acc.get(lab)
        n_groups = len(a["groups"]) if a else 0
        classes[lab] = {"images": len(a["images"]) if a else 0, "sites": len(a["sites"]) if a else 0,
                        "independent_groups": n_groups, "pixels": a["pixels"] if a else 0,
                        "status": "absent" if not a else "sufficient_provisional" if n_groups >= MIN_GROUPS_PROVISIONAL
                        else "insufficient"}
    cond = {k: dict(sorted(Counter(str(by_id[i].get(k)) for i in scope).items()))
            for k in ("viewpoint", "lighting", "weather", "surface_condition", "site_kind")}
    return {"scope": "locked_eval" if assign is not None else "all_images", "images_in_scope": len(scope),
            "group_unit": unit, "min_groups_provisional": MIN_GROUPS_PROVISIONAL, "classes": classes,
            "subtype_regions": dict(sorted(sub.items())), "hazard_flag_regions": dict(sorted(flags.items())),
            "capture_conditions": cond}


# --------------------------------------------------------------------------- driver

def validate(rows: list[dict], files_root: Path, field_root: Path, ann_dir: Path | None, split_path: Path | None,
             near_dups: bool = True) -> dict[str, Any]:
    rep = fl.Report()
    check_schema(rows, rep)
    check_uniqueness(rows, rep)
    check_files(rows, files_root, field_root, rep)
    pairs = near_duplicates(rows, files_root) if near_dups else []
    check_near_duplicates(pairs, rep)
    check_groups(rows, rep)
    anns = check_annotations(rows, load_annotations(ann_dir), rep) if ann_dir else {}
    if not ann_dir:
        rep.add("unresolved", "annotations_not_supplied", "no annotation directory given; ground truth not checked",
                severity="warning")
    assign = check_split(rows, read_split(split_path), pairs, rep) if split_path else None
    if not split_path:
        rep.add("unresolved", "split_not_supplied", "no split file given; split integrity not checked", severity="warning")
    cov = coverage(rows, anns, assign)
    for lab, c in cov["classes"].items():
        if c["status"] == "insufficient":
            rep.add("warning", "class_coverage_insufficient", f"{lab}: present in {c['independent_groups']} independent "
                    f"group(s) (< {MIN_GROUPS_PROVISIONAL}); report coverage only, no per-class metric",
                    severity="info", count=c["independent_groups"])
    return {"tool_version": TOOL_VERSION, "manifest_format": fl.MANIFEST_FORMAT, "images": len(rows),
            "summary": rep.summary(), "findings": rep.findings, "near_duplicate_pairs": pairs, "coverage": cov,
            "test_split_accessed": False,
            "note": "validation of data readiness only; says nothing about model performance"}


def to_markdown(out: dict) -> str:
    lines = [f"# Field dataset validation ({out['tool_version']})", "",
             f"Images: {out['images']} · errors {out['summary']['error']} · warnings {out['summary']['warning']}", "",
             "| Status | Severity | Code | Count | Message |", "|---|---|---|---|---|"]
    for f in out["findings"]:
        lines.append(f"| {f['category']} | {f['severity']} | `{f['code']}` | {f.get('count', '')} | {f['message']} |")
    lines += ["", "## Class coverage (" + out["coverage"]["scope"] + ")", "",
              "| Label | Images | Sites | Independent groups | Pixels | Status |", "|---|---|---|---|---|---|"]
    for lab, c in out["coverage"]["classes"].items():
        lines.append(f"| {lab} | {c['images']} | {c['sites']} | {c['independent_groups']} | {c['pixels']} | {c['status']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--annotations", type=Path)
    ap.add_argument("--split", type=Path)
    ap.add_argument("--field-root")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    root = fl.field_root(a.field_root)
    for p in (root, a.manifest, a.annotations, a.split):
        if p is not None:
            fl.refuse_public(p)
    rows = list(fl.read_jsonl(a.manifest))
    out = validate(rows, root / "original" / "images", root, a.annotations, a.split)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = a.out or root / "reports" / f"validation-{ts}.json"
    out["created_utc"] = ts
    fl.write_new(dest, json.dumps(out, indent=1, sort_keys=True) + "\n")
    fl.write_new(dest.with_suffix(".md"), to_markdown(out))
    print(json.dumps({"report": str(dest), **out["summary"]}, indent=1))
    return 1 if out["summary"]["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
