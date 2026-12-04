"""CVAT Community v2.84.0 <-> CORE field-annotation mapping shared by cvat_export.py and import_cvat.py.

Everything CVAT sees is generated from the CORE taxonomy (fieldlib, which reads candidates-0.1 and the guide's lists),
so the CVAT project cannot drift from ANNOTATION_GUIDE.md without the importer noticing (``label_config_mismatch``).
See ANNOTATION_CONVERTER.md for the full mapping table.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import fieldlib as fl

CVAT_VERSION = "2.84.0"                     # pinned release (ANNOTATION_PLATFORM_DECISION.md)
CVAT_FORMAT = "CVAT for images 1.1"         # native export format the importer accepts
XML_VERSION = "1.1"
LABEL_CONFIG_VERSION = "core-cvat-labels-0.1"
IMAGE_LEVEL_TAG = "image_level"              # CVAT tag label carrying image-level fields
UNDEFINED = "__undefined__"                  # CVAT's blank select option: forces an explicit choice
STAGED_RE = re.compile(r"^(fimg-[0-9a-f]{16})\.png$")

HAZARD_ATTR = {f: f"hz_{f}" for f in fl.HAZARD_FLAGS}          # one checkbox per hazard flag (flags, never classes)
COMMON_MATERIAL_ATTRS = ("object_type", "occlusion", "truncated", "surface_obscured", "label_confidence",
                         "boundary_uncertain", "notes")

# Fixed, documented colours make screenshots comparable across machines; they carry no meaning.
_PALETTE = ["#8c8c8c", "#b5523b", "#d9a066", "#c9c1a8", "#6f8fa6", "#7a5c3a", "#5b4636", "#4f6d7a", "#9aa5b1",
            "#707b84", "#2a9d8f", "#94d2bd", "#5e548e", "#e9d8a6", "#ee9b00", "#bb8f5e", "#ae2012", "#62b6cb",
            "#222222", "#e76f51", "#f4a261", "#3d405b", "#264653", "#adb5bd", "#000000", "#ff00ff", "#00ffff"]


def _select(name: str, values: list[str], default: str) -> dict:
    return {"name": name, "mutable": False, "input_type": "select", "default_value": default, "values": values}


def _check(name: str) -> dict:
    return {"name": name, "mutable": False, "input_type": "checkbox", "default_value": "false", "values": ["false"]}


def _text(name: str) -> dict:
    return {"name": name, "mutable": False, "input_type": "text", "default_value": "", "values": [""]}


def _material_attrs(label: str) -> list[dict]:
    attrs: list[dict] = []
    if label in fl.SUBTYPE_ATTRIBUTES:
        key, values = fl.SUBTYPE_ATTRIBUTES[label]
        attrs.append(_select(key, list(values), "unknown"))
    if label == "unknown":
        attrs.append(_select("reason", [UNDEFINED, *fl.UNKNOWN_REASONS], UNDEFINED))
        attrs.append(_select("best_guess", ["none", *fl.MATERIALS], "none"))
    if label == "mixed":
        attrs.append(_text("mixed_components"))
        attrs.append(_select("dominant_component", ["none_clear", *fl.MATERIALS], "none_clear"))
    else:
        attrs.append(_select("object_type", ["region", "object"], "region"))
    attrs += [_select("occlusion", list(fl.OCCLUSION), "none"), _check("truncated"),
              _select("surface_obscured", list(fl.SURFACE_OBSCURED), "none"),
              _select("label_confidence", list(fl.LABEL_CONFIDENCE), "confident"), _check("boundary_uncertain")]
    attrs += [_check(HAZARD_ATTR[f]) for f in fl.HAZARD_FLAGS]
    attrs.append(_text("notes"))
    return attrs


def label_config() -> list[dict]:
    """CVAT 'Raw' label-constructor JSON. Every region label is polygon-only; one tag label holds image-level fields."""
    out = []
    for i, name in enumerate(fl.REGION_LABELS):
        attrs = _material_attrs(name) if name in fl.MATERIALS + fl.REVIEW_LABELS else []
        out.append({"name": name, "color": _PALETTE[i % len(_PALETTE)], "type": "polygon", "attributes": attrs})
    out.append({"name": IMAGE_LEVEL_TAG, "color": "#ffffff", "type": "tag", "attributes": [
        _select("segmentation_status", [UNDEFINED, *fl.SEGMENTATION_STATUS], UNDEFINED),
        _text("not_feasible_reason"), _text("extra_materials_present"), _text("notes")]})
    return out


def config_signature(labels: list[dict]) -> dict[str, dict[str, tuple]]:
    """{label: {attr: (input_type, values...)}} - the part of a label set that must match exactly."""
    return {lb["name"]: {a["name"]: (a["input_type"], *sorted(a.get("values") or [])) for a in lb.get("attributes", [])}
            | {"__type__": (lb.get("type", "any"),)} for lb in labels}


def config_sha256(labels: list[dict] | None = None) -> str:
    return hashlib.sha256(fl.canonical_json(label_config() if labels is None else labels)).hexdigest()


def parse_points(s: str) -> list[list[float]]:
    pts = []
    for pair in s.strip().split(";"):
        x, y = pair.split(",")
        pts.append([float(x), float(y)])
    return pts


def fmt_points(ring: list[list[float]]) -> str:
    return ";".join(f"{x:.2f},{y:.2f}" for x, y in ring)


def as_bool(v: Any) -> bool | None:
    return {"true": True, "false": False}.get(str(v).strip().lower())


def json_text(obj: Any) -> str:
    return json.dumps(obj, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
