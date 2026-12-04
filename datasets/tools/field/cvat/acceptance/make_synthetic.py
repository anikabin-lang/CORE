"""Generate SYNTHETIC acceptance-test images and a test-only manifest + staging batch (never pilot data).
"""
import csv
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw

CORE = Path(__file__).resolve().parents[5]
WORK = Path(os.environ.get("CORE_CVAT_ACCEPT_DIR", r"C:\core-data\tools\cvat\acceptance"))
sys.path.insert(0, str(CORE / "datasets" / "tools" / "field"))
import build_manifest as bm  # noqa: E402
import cvat_export as ce  # noqa: E402
import fieldlib as fl  # noqa: E402

ROOT = WORK / "field-root"
IMG = ROOT / "original" / "images" / "site-SYNTH1"
IMG.mkdir(parents=True, exist_ok=True)


def scene(seed: int) -> Image.Image:
    im = Image.new("RGB", (1280, 960), (196, 180, 150))                       # "soil" background
    d = ImageDraw.Draw(im)
    d.rectangle([200, 200, 600, 500], fill=(150, 60, 40))                     # "brick" block
    d.rectangle([700, 150, 1100, 450], fill=(170, 170, 170))                  # "concrete" slab
    d.rectangle([450, 400, 800, 700], fill=(220, 220, 225))                   # "AAC" block, overlaps both
    d.ellipse([950, 600, 1150, 800], fill=(90, 120, 160))                     # "glass"
    d.text((20, 20), f"SYNTHETIC TEST IMAGE {seed} - NOT FIELD DATA", fill=(0, 0, 0))
    return im


a = scene(1)
a.save(IMG / "synth_a.png")
b = scene(2).rotate(90, expand=True)              # stored rotated: display after EXIF 6 (rotate 270 CW) is upright
exif = Image.Exif()
exif[0x0112] = 6
exif[0x010F] = "SYNTH-MAKE"
exif[0x0110] = "SYNTH-MODEL"
exif[0x8825] = {1: "N", 2: (0.0, 0.0, 0.0), 3: "E", 4: (0.0, 0.0, 0.0)}
b.save(IMG / "synth_b.jpg", quality=95, exif=exif.tobytes())

log = []
for k, rel in enumerate(["site-SYNTH1/synth_a.png", "site-SYNTH1/synth_b.jpg"]):
    log.append({"relative_path": rel, "stage": "post-demolition", "site_id": "site-SYNTH1",
                "site_kind": "recovery_facility", "project_id": "", "project_id_status": "not_applicable",
                "load_id": "load-SYNTH-1", "pile_id": "", "pile_id_status": "not_applicable",
                "capture_session_id": "sess-SYNTH-1", "sequence_index": str(k),
                "captured_at": "2026-12-03T10:00:00+05:30", "captured_at_source": "capture_log",
                "viewpoint": "tipping_floor_pile", "lighting": "overcast", "weather": "dry",
                "surface_condition": "dry", "permission_record_id": "perm-SYNTH-1",
                "permission_status": "granted", "privacy_review_status": "reviewed_none_visible"})
rows, errors = bm.build_rows(log, ROOT / "original" / "images")
assert not errors, errors
(ROOT / "manifests").mkdir(exist_ok=True)
(ROOT / "manifests" / "manifest.jsonl").write_text(bm.render(rows), encoding="utf-8")
reg, refused = ce.stage(rows, "s01", ROOT, None)
assert not refused, refused
fl.write_new(ROOT / "provenance" / "cvat" / "staging-s01.jsonl", "".join(json.dumps(x, sort_keys=True) + "\n" for x in reg))
for r in rows:
    print(r["image_id"], r["relative_path"], f"{r['image_width']}x{r['image_height']}", "exif", r["exif_orientation"],
          "oriented", f"{r['oriented_width']}x{r['oriented_height']}", "gps_in_original", r["gps_in_original"],
          "sensitive", r["sensitive_exif_tags"])
for x in reg:
    print("staged", x["staged_name"], x["width"], x["height"], x["staged_sha256"][:12])
