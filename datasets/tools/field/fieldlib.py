"""Shared definitions for the CORE field-validation pilot tools (``core-field-pilot`` v0.1).

Standard library + Pillow + numpy + PyYAML only. Nothing here reads real data on import.

Sources of truth this module follows (it does not redefine them):
- identifiers, capture fields, labels, attributes, hazard flags and provenance: ANNOTATION_GUIDE.md v0.1
- material / review / non-material ids: datasets/mappings/core_candidate_categories.yaml (candidates-0.1)
- the field manifest and annotation formats below are the pilot's own (field-manifest-0.1 / field-annotation-0.1),
  documented in docs/03-ai-and-data/FIELD_VALIDATION_PROTOCOL.md.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from common import REPO_ROOT, dhash, hamming, phash, read_jsonl, sha256_file  # noqa: E402,F401
from duplicates import NEAR_D, NEAR_P, UNC_D, UNC_P  # noqa: E402,F401  (same thresholds as public audits)

MANIFEST_FORMAT = "field-manifest-0.1"
ANNOTATION_FORMAT = "field-annotation-0.2"        # current; 0.2 = 0.1 + z_order layers + submission provenance
ANNOTATION_FORMATS = ("field-annotation-0.1", ANNOTATION_FORMAT)   # 0.1 files stay valid (no z_order: one layer)
SPLIT_FORMAT = "field-split-0.1"
DATASET_ID, DATASET_VERSION = "core-field-pilot", "v0.1"
FIELD_SUBDIR = Path("field") / "core-pilot" / "v0.1"
GUIDE_VERSION, TAXONOMY_VERSION = "annotation-guide-0.1", "candidates-0.1"
CANDIDATES = REPO_ROOT / "datasets" / "mappings" / "core_candidate_categories.yaml"

# --------------------------------------------------------------------------- findings

CATEGORIES = ("verified", "inferred", "warning", "unresolved")
SEVERITIES = ("info", "warning", "error")


class Report:
    """Four-status findings, the same categories as datasets/tools/evaluate.py, plus a severity."""

    def __init__(self) -> None:
        self.findings: list[dict[str, Any]] = []

    def add(self, category: str, code: str, message: str, *, severity: str = "info", count: int | None = None,
            examples: list | None = None) -> None:
        assert category in CATEGORIES and severity in SEVERITIES, (category, severity)
        f: dict[str, Any] = {"category": category, "code": code, "severity": severity, "message": message}
        if count is not None:
            f["count"] = count
        if examples:
            f["examples"] = sorted({str(e) for e in examples})[:20]
        self.findings.append(f)

    def codes(self, severity: str | None = None) -> set[str]:
        return {f["code"] for f in self.findings if severity is None or f["severity"] == severity}

    def summary(self) -> dict[str, int]:
        c = Counter(f["severity"] for f in self.findings)
        return {s: c.get(s, 0) for s in SEVERITIES}


# --------------------------------------------------------------------------- paths

def field_root(explicit: str | Path | None = None) -> Path:
    """$CORE_DATA_ROOT/field/core-pilot/v0.1 (or an explicit root). Refuses roots inside the repository."""
    if explicit is not None:
        root = Path(explicit).resolve()
    else:
        raw = os.environ.get("CORE_DATA_ROOT")
        if not raw:
            raise SystemExit("CORE_DATA_ROOT is not set (field data must live outside the repository).")
        root = (Path(raw) / FIELD_SUBDIR).resolve()
    if root == REPO_ROOT or REPO_ROOT in root.parents:
        raise SystemExit(f"field root {root} is inside the repository; refusing (no field media in Git).")
    return root


def refuse_public(path: Path) -> None:
    """Field tools never read public research datasets: they must stay in separate manifests."""
    raw = os.environ.get("CORE_DATA_ROOT")
    if raw:
        pub = (Path(raw) / "public").resolve()
        p = Path(path).resolve()
        if p == pub or pub in p.parents:
            raise SystemExit(f"{p} is under {pub}; field tools never read public datasets.")


# --------------------------------------------------------------------------- vocabularies

def load_candidates(path: Path = CANDIDATES) -> dict[str, list[str]]:
    import yaml
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {k: [x["id"] for x in d[k]] for k in ("materials", "review_labels", "non_material")}


_C = load_candidates()
MATERIALS: tuple[str, ...] = tuple(_C["materials"])
REVIEW_LABELS: tuple[str, ...] = tuple(x for x in _C["review_labels"] if x != "hazardous_suspect")  # mixed, unknown
NON_MATERIAL: tuple[str, ...] = tuple(_C["non_material"])
PRIVACY_LABELS = ("person", "vehicle_plate")          # guide §4.4: privacy regions only, never training classes
REGION_LABELS = MATERIALS + REVIEW_LABELS + NON_MATERIAL + PRIVACY_LABELS

HAZARD_FLAGS = ("asbestos_suspect", "mercury_lamp", "lead_paint_suspect", "treated_timber_suspect",
                "chemical_container", "e_waste_battery", "contaminated_suspect", "other_hazard_suspect")
SUBTYPE_ATTRIBUTES = {  # guide §4.1; the attribute is only valid on its class
    "concrete": ("cementitious_subtype", ("concrete", "mortar_plaster", "fibre_cement", "unknown")),
    "masonry_brick": ("brick_subtype", ("clay_fired", "unknown")),
    "masonry_block_other": ("block_subtype", ("aac", "fly_ash", "cement_block", "unknown")),
    "tile_ceramic": ("tile_subtype", ("ceramic", "vitrified", "sanitary", "unknown")),
    "natural_stone": ("stone_subtype", ("kota", "granite", "marble", "sandstone", "other", "unknown")),
    "insulation": ("insulation_subtype", ("foam", "mineral_wool", "unknown")),
    "glass": ("glass_subtype", ("flat", "container", "tube_lamp", "unknown")),
}
UNKNOWN_REASONS = ("low_light", "blur", "coated_or_dusty", "too_small", "unfamiliar", "other")
OCCLUSION = ("none", "partial", "heavy")
SURFACE_OBSCURED = ("dust", "mud", "water", "paint", "none")
LABEL_CONFIDENCE = ("confident", "uncertain")          # provisional pilot field (proposal §6)
REVIEW_STATUS = ("draft", "reviewed", "adjudicated", "rejected")
SEGMENTATION_STATUS = ("complete", "partial", "not_feasible")
ASSISTANCE_RE = re.compile(r"^(none|model:[^@\s]+@\S+|sam:\S+)$")

VIEWPOINT = ("truck_bed_top_down", "truck_bed_oblique", "tipping_floor_pile", "conveyor", "skip_or_bin",
             "building_interior", "building_exterior", "other")
LIGHTING = ("direct_sun", "overcast", "shade", "artificial", "low_light", "night")
WEATHER = ("dry", "rain", "after_rain", "dust", "haze_smog")
SURFACE = ("dry", "wet", "dusty", "mixed")
SITE_KIND = ("demolition_site", "construction_site", "renovation_site", "recovery_facility", "collection_point",
             "storage_area", "other")
STAGE = ("post-demolition", "pre-demolition")
PERMISSION_STATUS = ("granted", "pending", "refused", "withdrawn", "unknown")
PRIVACY_REVIEW = ("not_reviewed", "reviewed_none_visible", "reviewed_regions_marked", "filtered_derivative_made")
NULL_STATUS = ("not_recorded", "unavailable", "not_yet_assigned", "withheld_sensitive", "not_applicable")
ID_PATTERNS = {
    "site_id": r"^site-[A-Z0-9]{2,12}$", "project_id": r"^proj-[A-Z0-9-]{2,24}$", "load_id": r"^load-[A-Z0-9-]{2,24}$",
    "pile_id": r"^pile-[A-Z0-9-]{1,24}$", "capture_session_id": r"^sess-[A-Z0-9-]{2,32}$",
    "permission_record_id": r"^perm-[A-Z0-9-]{2,24}$", "photographer_id": r"^op-[A-Z0-9]{2,12}$",
    "annotator_id": r"^ann-[A-Z0-9]{2,12}$", "reviewer_id": r"^rev-[A-Z0-9]{2,12}$",
}

# Manifest field spec: name -> (kind, allowed, nullable_with_status, needed_for_evaluation)
#   kind: str | int | float | bool | enum | id | iso_datetime | list
MANIFEST_FIELDS: dict[str, tuple[str, Any, bool, bool]] = {
    "format": ("enum", (MANIFEST_FORMAT,), False, True),
    "dataset_id": ("enum", (DATASET_ID,), False, True),
    "dataset_version": ("enum", (DATASET_VERSION,), False, True),
    "provenance": ("enum", ("core",), False, True),
    "stage": ("enum", STAGE, False, True),
    "image_id": ("str", r"^fimg-[0-9a-f]{16}$", False, True),
    "relative_path": ("str", None, False, True),
    "checksum_sha256": ("str", r"^[0-9a-f]{64}$", False, True),
    "file_bytes": ("int", None, False, True),
    "image_format": ("enum", ("JPEG", "PNG", "WEBP"), False, True),
    "image_width": ("int", None, False, True),
    "image_height": ("int", None, False, True),
    "exif_orientation": ("int", None, True, False),
    "oriented_width": ("int", None, False, True),
    "oriented_height": ("int", None, False, True),
    "organization_id": ("str", None, True, False),
    "media_asset_id": ("str", None, True, False),
    "site_id": ("id", "site_id", True, True),
    "site_kind": ("enum", SITE_KIND, True, False),
    "project_id": ("id", "project_id", True, False),
    "load_id": ("id", "load_id", True, False),
    "pile_id": ("id", "pile_id", True, False),
    "capture_session_id": ("id", "capture_session_id", True, True),
    "sequence_index": ("int", None, True, True),
    "captured_at": ("iso_datetime", None, True, False),
    "captured_at_source": ("enum", ("exif", "capture_log", "capture_app"), True, False),
    "device_make": ("str", None, True, False),
    "device_model": ("str", None, True, False),
    "app_version": ("str", None, True, False),
    "photographer_id": ("id", "photographer_id", True, False),
    "viewpoint": ("enum", VIEWPOINT, True, False),
    "lighting": ("enum", LIGHTING, True, False),
    "weather": ("enum", WEATHER, True, False),
    "surface_condition": ("enum", SURFACE, True, False),
    "camera_height_m": ("float", None, True, False),
    "distance_m": ("float", None, True, False),
    "permission_record_id": ("id", "permission_record_id", True, True),
    "permission_status": ("enum", PERMISSION_STATUS, False, True),
    "privacy_review_status": ("enum", PRIVACY_REVIEW, False, True),
    "privacy_filtered_path": ("str", None, True, False),
    "gps_in_original": ("bool", None, False, False),
    "sensitive_exif_tags": ("list", None, False, False),
    "flags": ("list", None, False, False),
}
# Columns that must never appear in a repository manifest (real-world identifying information).
FORBIDDEN_KEYS = ("site_name", "facility_name", "address", "latitude", "longitude", "gps_lat", "gps_lon", "gps",
                  "contact_name", "contact_phone", "contact_email", "owner_name", "vehicle_registration",
                  "photographer_name", "annotator_name", "notes")
# Input limits of the frozen predictor (ml/inference/predictor.py SUPPORTED / MAX_PIXELS). Field originals that
# exceed them can never be evaluated with v0.1-e2-s123, and originals are never re-encoded.
INFERENCE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp")
INFERENCE_MAX_PIXELS = 25_000_000
GROUP_KEYS = ("site_id", "project_id", "load_id", "capture_session_id")
SPLITS = ("locked_eval", "dev", "excluded")


def make_image_id(sha256: str) -> str:
    """Deterministic, non-identifying id derived from the file bytes (never typed in by hand)."""
    return "fimg-" + sha256[:16]


def is_null_with_status(row: dict, name: str) -> bool:
    return row.get(name) is None and row.get(f"{name}_status") in NULL_STATUS


def check_row(row: dict) -> list[tuple[str, str]]:
    """Schema problems of one manifest row as (code, message). Nulls are legal only with a *_status."""
    probs: list[tuple[str, str]] = []
    for k in row:
        if k.lower() in FORBIDDEN_KEYS:
            probs.append(("forbidden_key", f"key '{k}' must not appear in a repository manifest"))
    for name, (kind, allowed, nullable, _) in MANIFEST_FIELDS.items():
        if name not in row:
            probs.append(("missing_field", f"{name} missing (use null plus {name}_status if unknown)"))
            continue
        v = row[name]
        if v is None:
            if not nullable:
                probs.append(("null_not_allowed", f"{name} may not be null"))
            elif row.get(f"{name}_status") not in NULL_STATUS:
                probs.append(("null_without_status", f"{name} is null without a valid {name}_status {NULL_STATUS}"))
            continue
        ok = True
        if kind == "enum":
            ok = v in allowed
        elif kind == "id":
            ok = isinstance(v, str) and re.match(ID_PATTERNS[allowed], v) is not None
        elif kind == "str":
            ok = isinstance(v, str) and v != "" and (allowed is None or re.match(allowed, v) is not None)
        elif kind == "int":
            ok = isinstance(v, int) and not isinstance(v, bool) and v >= 0
        elif kind == "float":
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
        elif kind == "bool":
            ok = isinstance(v, bool)
        elif kind == "list":
            ok = isinstance(v, list)
        elif kind == "iso_datetime":
            ok = isinstance(v, str) and _iso_with_offset(v)
        if not ok:
            probs.append(("invalid_value", f"{name}={v!r} is not a valid {kind}{'' if allowed is None else ' ' + str(allowed)}"))
    rp = row.get("relative_path")
    if isinstance(rp, str) and (rp.startswith(("/", "\\")) or ":" in rp or ".." in Path(rp).parts):
        probs.append(("path_not_relative", f"relative_path {rp!r} must be relative to original/images without '..'"))
    return probs


def _iso_with_offset(s: str) -> bool:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).tzinfo is not None
    except ValueError:
        return False


def eval_eligible(row: dict) -> tuple[bool, list[str]]:
    """An image may enter an evaluation split only with real (not null) group keys and granted permission."""
    reasons = [f"{n}_missing" for n, spec in MANIFEST_FIELDS.items() if spec[3] and row.get(n) is None]
    if row.get("permission_status") != "granted":
        reasons.append(f"permission_{row.get('permission_status')}")
    return (not reasons), reasons


# --------------------------------------------------------------------------- image header / EXIF

SENSITIVE_TAGS = {0x010E: "ImageDescription", 0x013B: "Artist", 0x8298: "Copyright", 0x9C9C: "XPComment",
                  0x9C9D: "XPAuthor", 0xA430: "CameraOwnerName", 0xA431: "BodySerialNumber",
                  0xA435: "LensSerialNumber"}
EXIF_IFD_SENSITIVE = {0x9286: "UserComment", 0x927C: "MakerNote", 0xA430: "CameraOwnerName",
                      0xA431: "BodySerialNumber", 0xA435: "LensSerialNumber"}


def inspect_image(path: Path) -> dict[str, Any]:
    """Header facts only. Sensitive EXIF is reported by tag NAME; values (e.g. coordinates) are never returned."""
    with Image.open(path) as im:
        exif = im.getexif()
        orient = exif.get(0x0112)
        w, h = im.size
        gps = exif.get_ifd(0x8825) if 0x8825 in exif else {}
        sens = [n for t, n in SENSITIVE_TAGS.items() if exif.get(t) not in (None, "", b"")]
        try:
            sub = exif.get_ifd(0x8769)
        except Exception:  # noqa: BLE001
            sub = {}
        sens += [n for t, n in EXIF_IFD_SENSITIVE.items() if sub.get(t) not in (None, "", b"")]
        dt = sub.get(0x9003) or exif.get(0x0132)
        return {"format": im.format, "width": w, "height": h,
                "exif_orientation": int(orient) if orient else None,
                "oriented_wh": (h, w) if orient in (5, 6, 7, 8) else (w, h),
                "gps_present": bool(gps), "sensitive_tags": sorted(set(sens) | ({"GPSInfo"} if gps else set())),
                "exif_datetime_original": str(dt) if dt else None,
                "device_make": (str(exif.get(0x010F)).strip("\x00 ") or None) if exif.get(0x010F) else None,
                "device_model": (str(exif.get(0x0110)).strip("\x00 ") or None) if exif.get(0x0110) else None}


# --------------------------------------------------------------------------- geometry

def _ring_problems(ring: Any, w: int, h: int, tol: float = 0.5) -> list[str]:
    if not isinstance(ring, list) or len(ring) < 3:
        return ["fewer_than_3_points"]
    try:
        a = np.asarray(ring, dtype=np.float64)
    except (TypeError, ValueError):
        return ["non_numeric_coordinates"]
    if a.ndim != 2 or a.shape[1] != 2:
        return ["malformed_coordinates"]
    if not np.isfinite(a).all():
        return ["non_finite_coordinates"]
    if np.allclose(a[0], a[-1]) and len(a) > 3:
        a = a[:-1]                                   # tolerate an explicitly closed ring
    probs = []
    if (a[:, 0] < -tol).any() or (a[:, 1] < -tol).any() or (a[:, 0] > w + tol).any() or (a[:, 1] > h + tol).any():
        probs.append("out_of_bounds")
    if abs(ring_area(a)) < 1.0:
        probs.append("zero_area")
    elif self_intersects(a):
        probs.append("self_intersection")
    return probs


def ring_area(a: np.ndarray) -> float:
    x, y = a[:, 0], a[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def self_intersects(a: np.ndarray) -> bool:
    """True if any two non-adjacent edges of the closed ring properly intersect or touch (vectorised O(n^2))."""
    n = len(a)
    if n < 4:
        return False
    p, q = a, np.roll(a, -1, axis=0)

    def orient(p1, p2, p3):
        return np.sign((p2[..., 0] - p1[..., 0]) * (p3[..., 1] - p1[..., 1]) -
                       (p2[..., 1] - p1[..., 1]) * (p3[..., 0] - p1[..., 0]))

    P, Q = p[:, None, :], q[:, None, :]
    R, S = p[None, :, :], q[None, :, :]
    o1, o2, o3, o4 = orient(P, Q, R), orient(P, Q, S), orient(R, S, P), orient(R, S, Q)
    cross = (o1 * o2 < 0) & (o3 * o4 < 0)
    i, j = np.indices((n, n))
    adjacent = (np.abs(i - j) <= 1) | (np.abs(i - j) == n - 1)
    cross &= ~adjacent & (i < j)
    if cross.any():
        return True
    # collinear overlap / vertex touching a non-adjacent edge
    def on_seg(P1, P2, X):
        return ((np.minimum(P1[..., 0], P2[..., 0]) <= X[..., 0]) & (X[..., 0] <= np.maximum(P1[..., 0], P2[..., 0])) &
                (np.minimum(P1[..., 1], P2[..., 1]) <= X[..., 1]) & (X[..., 1] <= np.maximum(P1[..., 1], P2[..., 1])))
    touch = ((o1 == 0) & on_seg(P, Q, R)) | ((o2 == 0) & on_seg(P, Q, S)) | \
            ((o3 == 0) & on_seg(R, S, P)) | ((o4 == 0) & on_seg(R, S, Q))
    touch &= ~adjacent & (i < j)
    return bool(touch.any())


def _point_in_ring(pt: np.ndarray, ring: np.ndarray) -> bool:
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, np.roll(ring, -1, axis=0)):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def polygon_problems(poly: Any, w: int, h: int) -> list[str]:
    """poly = {"exterior": [[x, y], ...], "holes": [[[x, y], ...], ...]} in the EXIF-oriented pixel frame."""
    if not isinstance(poly, dict) or "exterior" not in poly:
        return ["polygon_missing_exterior"]
    probs = _ring_problems(poly["exterior"], w, h)
    for hole in poly.get("holes", []) or []:
        hp = _ring_problems(hole, w, h)
        probs += [f"hole_{p}" for p in hp]
        if not hp and not probs:
            ext = np.asarray(poly["exterior"], dtype=float)
            if not all(_point_in_ring(v, ext) for v in np.asarray(hole, dtype=float)):
                probs.append("hole_outside_exterior")
    return probs


def fill_polygon(poly: dict, w: int, h: int) -> tuple[int, int, np.ndarray] | None:
    """Pixel-centre rasterisation of one polygon (exterior + holes, even-odd rule). Returns (x0, y0, bbox_mask).

    Convention (ANNOTATION_CONVERTER.md §5): pixel (row r, col c) covers [c, c+1) x [r, r+1) and belongs to the polygon
    iff its centre (c + 0.5, r + 0.5) is inside. Edge crossings are half-open (an edge spans y1 <= yc < y2) and a centre
    lying exactly on an edge counts as inside when the edge is on its left, so two polygons that share an edge never
    both claim a pixel, and every pixel along a shared edge goes to exactly one of them.
    """
    rings = [np.asarray(poly["exterior"], dtype=np.float64)] +         [np.asarray(hh, dtype=np.float64) for hh in (poly.get("holes") or [])]
    ext = rings[0]
    x0, y0 = max(int(math.floor(ext[:, 0].min())), 0), max(int(math.floor(ext[:, 1].min())), 0)
    x1, y1 = min(int(math.ceil(ext[:, 0].max())), w), min(int(math.ceil(ext[:, 1].max())), h)
    if x1 <= x0 or y1 <= y0:
        return None
    a = np.concatenate([r for r in rings])
    b = np.concatenate([np.roll(r, -1, axis=0) for r in rings])
    ax, ay, bx, by = a[:, 0], a[:, 1], b[:, 0], b[:, 1]
    yc = np.arange(y0, y1, dtype=np.float64)[:, None] + 0.5
    span = ((ay <= yc) & (by > yc)) | ((by <= yc) & (ay > yc))
    with np.errstate(divide="ignore", invalid="ignore"):
        xs = np.where(span, ax + (yc - ay) * (bx - ax) / (by - ay), np.inf)
    xs.sort(axis=1)
    xc = np.arange(x0, x1, dtype=np.float64) + 0.5
    out = np.zeros((y1 - y0, x1 - x0), dtype=bool)
    for i in range(y1 - y0):
        row = xs[i]
        row = row[np.isfinite(row)]
        if row.size:
            out[i] = (np.searchsorted(row, xc, side="right") % 2) == 1
    return x0, y0, out


def rasterize(regions: list[dict], w: int, h: int, labels: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """Label-index map (uint16; 0 = no region, k = labels[k-1]) and per-pixel count of regions on the SAME z layer.

    Regions are drawn in ascending ``z_order`` (default 0; field-annotation-0.1 files have one layer), so where layers
    overlap the higher layer owns the pixel: guide §6.2 "the front object owns the shared pixels". A count > 1 means
    two regions of one layer claim a pixel, which no layer rule resolves (an error in validate.py and import_cvat.py).
    Cost scales with region size: each polygon is filled inside its bounding box only.
    """
    lab = np.zeros((h, w), dtype=np.uint16)
    worst = np.zeros((h, w), dtype=np.uint8)
    index = {n: i + 1 for i, n in enumerate(labels)}
    order = sorted(range(len(regions)), key=lambda i: (int(regions[i].get("z_order", 0) or 0), i))
    level, cnt = None, None
    for i in order:
        r = regions[i]
        z = int(r.get("z_order", 0) or 0)
        if z != level:
            if cnt is not None:
                np.maximum(worst, cnt, out=worst)
            level, cnt = z, np.zeros((h, w), dtype=np.uint8)
        k = index[r["label"]]
        for poly in r["polygons"]:
            f = fill_polygon(poly, w, h)
            if f is None:
                continue
            x0, y0, mm = f
            sl = (slice(y0, y0 + mm.shape[0]), slice(x0, x0 + mm.shape[1]))
            cnt[sl] += mm
            lab[sl][mm] = k
    if cnt is not None:
        np.maximum(worst, cnt, out=worst)
    return lab, worst


def region_visibility(regions: list[dict], w: int, h: int) -> list[tuple[int, int]]:
    """(own pixels, pixels it still owns after layering) per region, drawn in ascending z_order like rasterize()."""
    owner = np.full((h, w), -1, dtype=np.int32)
    own = [0] * len(regions)
    order = sorted(range(len(regions)), key=lambda i: (int(regions[i].get("z_order", 0) or 0), i))
    for i in order:
        for poly in regions[i]["polygons"]:
            f = fill_polygon(poly, w, h)
            if f is None:
                continue
            x0, y0, mm = f
            own[i] += int(mm.sum())
            owner[y0:y0 + mm.shape[0], x0:x0 + mm.shape[1]][mm] = i
    ids, counts = np.unique(owner[owner >= 0], return_counts=True)
    vis = dict(zip(ids.tolist(), counts.tolist()))
    return [(own[i], vis.get(i, 0)) for i in range(len(regions))]


# --------------------------------------------------------------------------- canonical hashing

def canonical_json(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def digest_files(files: dict[str, Path]) -> tuple[str, dict[str, str]]:
    """sha256 over the canonical {logical_name: file_sha256} map; order-independent and reproducible."""
    hashes = {k: sha256_file(Path(p)) for k, p in sorted(files.items())}
    return hashlib.sha256(canonical_json(hashes)).hexdigest(), hashes


def write_new(path: Path, text: str) -> None:
    """Write a new file; never overwrite (records are append-only)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        f.write(text)
