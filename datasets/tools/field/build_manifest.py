"""Build the field-pilot manifest (field-manifest-0.1) from a capture log CSV and the original images.

    python datasets/tools/field/build_manifest.py --capture-log LOG.csv --out manifest.jsonl
           [--field-root DIR]          # default $CORE_DATA_ROOT/field/core-pilot/v0.1

The capture log is the filled-in ``templates/image_capture_log.template.csv``. Each row names one file under
``<field-root>/original/images/`` by relative path. The tool computes everything that can be measured from the
file (SHA-256, size, format, dimensions, EXIF orientation, presence of GPS / sensitive EXIF tags) and copies the
human-recorded fields. It never invents metadata:

- an empty cell becomes ``null`` plus ``<field>_status`` (the status column if filled, otherwise ``not_recorded``;
  ``organization_id`` / ``media_asset_id`` default to ``not_yet_assigned``);
- device make/model are taken from EXIF only when the log leaves them empty (``device_source: exif``);
- EXIF capture times have no UTC offset, so they are NOT turned into ``captured_at``; the row is flagged instead.

Output is deterministic (sorted rows, sorted keys, LF) and is never overwritten. Original images are read only.
Exit code 2 if any row cannot be built (missing file, exact duplicate bytes, forbidden column); nothing is written.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fieldlib as fl  # noqa: E402

COMPUTED = {"format", "dataset_id", "dataset_version", "provenance", "image_id", "checksum_sha256", "file_bytes",
            "image_format", "image_width", "image_height", "exif_orientation", "oriented_width", "oriented_height",
            "gps_in_original", "sensitive_exif_tags", "flags"}
LOGGED = [k for k in fl.MANIFEST_FIELDS if k not in COMPUTED and k != "relative_path"]
DEFAULT_NULL_STATUS = {"organization_id": "not_yet_assigned", "media_asset_id": "not_yet_assigned"}
CASTS = {"sequence_index": int, "camera_height_m": float, "distance_m": float}


def build_rows(log_rows: list[dict[str, str]], images_root: Path) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    rows: list[dict] = []
    seen: dict[str, str] = {}
    for i, lr in enumerate(log_rows, start=2):           # line 1 is the header
        bad = [k for k in lr if k and k.strip().lower() in fl.FORBIDDEN_KEYS]
        if bad:
            errors.append(f"line {i}: forbidden column(s) {bad}; keep identifying details in restricted logs only")
            continue
        rel = (lr.get("relative_path") or "").strip().replace("\\", "/")
        p = images_root / rel
        if not rel or not p.is_file():
            errors.append(f"line {i}: file not found: {rel!r}")
            continue
        sha = fl.sha256_file(p)
        if sha in seen:
            errors.append(f"line {i}: {rel} has identical bytes to {seen[sha]} (exact duplicate); resolve by hand")
            continue
        seen[sha] = rel
        try:
            info = fl.inspect_image(p)
        except Exception as e:  # noqa: BLE001  (e.g. HEIC without a decoder, truncated file)
            errors.append(f"line {i}: {rel} cannot be decoded ({type(e).__name__}); capture JPEG, not HEIC")
            continue
        ow, oh = info["oriented_wh"]
        row: dict = {"format": fl.MANIFEST_FORMAT, "dataset_id": fl.DATASET_ID, "dataset_version": fl.DATASET_VERSION,
                     "provenance": "core", "image_id": fl.make_image_id(sha), "relative_path": rel,
                     "checksum_sha256": sha, "file_bytes": p.stat().st_size, "image_format": info["format"],
                     "image_width": info["width"], "image_height": info["height"],
                     "exif_orientation": info["exif_orientation"], "oriented_width": ow, "oriented_height": oh,
                     "gps_in_original": info["gps_present"], "sensitive_exif_tags": info["sensitive_tags"], "flags": []}
        if info["exif_orientation"] is None:
            row["exif_orientation_status"] = "unavailable"
        for k in LOGGED:
            raw = (lr.get(k) or "").strip()
            if raw == "":
                row[k] = None
                row[f"{k}_status"] = (lr.get(f"{k}_status") or "").strip() or DEFAULT_NULL_STATUS.get(k, "not_recorded")
                continue
            try:
                row[k] = CASTS[k](raw) if k in CASTS else raw
            except ValueError:
                errors.append(f"line {i}: {k}={raw!r} is not a number")
        for k in ("device_make", "device_model"):
            if row.get(k) is None and info[k]:
                row[k] = info[k]
                row.pop(f"{k}_status", None)
                row["device_source"] = "exif"
        if row.get("captured_at") is None and info["exif_datetime_original"]:
            row["flags"].append("exif_capture_time_without_utc_offset")
        if info["gps_present"]:
            row["flags"].append("gps_in_original_restricted")
        row["flags"].sort()
        rows.append(row)
    rows.sort(key=lambda r: r["image_id"])
    return rows, errors


def render(rows: list[dict]) -> str:
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--capture-log", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--field-root", default=None)
    a = ap.parse_args(argv)
    root = fl.field_root(a.field_root)
    fl.refuse_public(root)
    with a.capture_log.open(encoding="utf-8-sig", newline="") as f:
        log_rows = list(csv.DictReader(f))
    rows, errors = build_rows(log_rows, root / "original" / "images")
    if errors:
        print(json.dumps({"built": False, "errors": errors}, indent=1))
        return 2
    fl.write_new(a.out, render(rows))
    record = {"tool": "field/build_manifest.py", "manifest_format": fl.MANIFEST_FORMAT, "rows": len(rows),
              "manifest_sha256": fl.sha256_file(a.out), "capture_log_sha256": fl.sha256_file(a.capture_log)}
    fl.write_new(a.out.with_suffix(".build.json"), json.dumps(record, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"built": True, **record}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
