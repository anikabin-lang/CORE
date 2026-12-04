"""Acceptance comparison: expected fixture (what annotator A intended) vs canonical CORE annotation files imported
from the real CVAT UI export, plus image identity, alignment with the ORIGINAL images, source immutability and
metadata leakage. Usage: python compare.py <annotations-dir> [label]   (writes nothing; prints PASS/FAIL lines)
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageOps

CORE = Path(__file__).resolve().parents[5]
WORK = Path(os.environ.get("CORE_CVAT_ACCEPT_DIR", r"C:\core-data\tools\cvat\acceptance"))
sys.path.insert(0, str(CORE / "datasets" / "tools" / "field"))
import fieldlib as fl  # noqa: E402
import make_masks as mk  # noqa: E402

HERE = Path(__file__).parent
ROOT = WORK / "field-root"
ann_dir = Path(sys.argv[1])
SCALE_TOL = 1 / 0.91875 + 0.05          # one screen pixel at the zoom used, in image pixels
expected = json.loads(subprocess.run(["node", "-e", "import('./expected.mjs').then(m=>console.log(JSON.stringify(m.EXPECTED)))"],
                                     cwd=HERE / "ui", capture_output=True, text=True).stdout)
rows = {r["image_id"]: r for r in fl.read_jsonl(ROOT / "manifests" / "manifest.jsonl")}
fails = 0


def check(ok, msg):
    global fails
    print(("PASS " if ok else "FAIL ") + msg)
    fails += 0 if ok else 1


def latest(image_id, pass_="primary"):
    files = sorted((ann_dir / image_id).glob("*.json"))
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in files]
    docs = [d for d in docs if d["annotation_pass"] == pass_]
    return max(docs, key=lambda d: d["revision"]) if docs else None


def attr_view(rg):
    """Region fields expressed as the CVAT attribute names annotators set."""
    v = dict(rg.get("attributes") or {})
    if isinstance(v.get("mixed_components"), list):
        v["mixed_components"] = ", ".join(v["mixed_components"])
    v["object_type"] = "region" if rg.get("is_region", True) else "object"
    for k in ("occlusion", "surface_obscured", "label_confidence"):
        if k in rg:
            v[k] = rg[k]
    for k in ("truncated", "boundary_uncertain"):
        if k in rg:
            v[k] = "true" if rg[k] else "false"
    for f in fl.HAZARD_FLAGS:
        v[f"hz_{f}"] = "true" if f in (rg.get("hazard_flags") or []) else "false"
    return v


for name, plan in expected.items():
    iid = name[:-4]
    d = latest(iid)
    check(d is not None, f"{iid}: canonical primary annotation present")
    if d is None:
        continue
    r = rows[iid]
    check(d["image_sha256"] == r["checksum_sha256"], f"{iid}: image_sha256 = manifest checksum of the ORIGINAL")
    check((d["image_width"], d["image_height"]) == (r["oriented_width"], r["oriented_height"]) == (1280, 960),
          f"{iid}: dimensions {d['image_width']}x{d['image_height']} = manifest oriented = 1280x960")
    regs = d["regions"]
    check(sorted(rg["label"] for rg in regs) == sorted(s["label"] for s in plan["shapes"]),
          f"{iid}: labels preserved {sorted(rg['label'] for rg in regs)}")
    # match each expected shape to a region by label + nearest geometry
    used = set()
    order = []
    for s in plan["shapes"]:
        cands = [(i, rg) for i, rg in enumerate(regs) if rg["label"] == s["label"] and i not in used]
        best = None
        for i, rg in cands:
            for poly in rg["polygons"]:
                pts = poly["exterior"]
                if len(pts) != len(s["pts"]):
                    continue
                err = max(max(abs(a - x), abs(b - y)) for (a, b), (x, y) in zip(pts, s["pts"]))
                if best is None or err < best[0]:
                    best = (err, i, rg)
        check(best is not None and best[0] <= SCALE_TOL,
              f"{iid}: {s['label']} geometry within {SCALE_TOL:.2f} px of intended (max err {best[0]:.2f})" if best
              else f"{iid}: {s['label']} geometry found")
        if not best:
            continue
        used.add(best[1])
        rg = best[2]
        av = attr_view(rg)
        norm = lambda k, v: (sorted(x.strip() for x in v.split(",")) if k == "mixed_components" and isinstance(v, str) else v)
        bad = {k: (v, av.get(k)) for k, v in s["attrs"].items() if norm(k, av.get(k)) != norm(k, v)}
        if "mixed_components" in s["attrs"] and av.get("mixed_components") != s["attrs"]["mixed_components"]:
            print(f"NOTE {iid}: mixed_components order normalised to taxonomy order: "
                  f"typed {s['attrs']['mixed_components']!r} -> stored {av.get('mixed_components')!r} (set semantics)")
        check(not bad, f"{iid}: {s['label']} attributes preserved {sorted(s['attrs'])}" + (f" MISMATCH {bad}" if bad else ""))
        order.append(rg.get("z_order", 0))
    fronts = [o for o, s in zip(order, plan["shapes"]) if s.get("front")]
    check(all(b > a for a, b in zip(order, order[1:])) or not fronts,
          f"{iid}: layer order follows drawing/foreground order {order}")
    il = d["image_level"]
    check(il["segmentation_status"] == plan["tag"]["segmentation_status"], f"{iid}: image_level segmentation_status")
    if plan["tag"].get("extra_materials_present"):
        check(plan["tag"]["extra_materials_present"] in il["materials_present"], f"{iid}: extra material kept in materials_present")
    groups = [s for s in plan["shapes"] if s.get("group")]
    if groups:
        inst = {rg.get("instance_id") for rg in regs if rg["label"] == groups[0]["label"]}
        check(len(inst) == 1 and None not in inst, f"{iid}: grouped parts share one instance_id {inst}")
    # alignment with the ORIGINAL image (EXIF applied): sample pixels where only one label is visible
    m, counts = mk.mask_for(d)
    with Image.open(ROOT / "original" / "images" / r["relative_path"]) as im:
        orig = ImageOps.exif_transpose(im).convert("RGB")
    inv = {v: k for k, v in mk.MASK_CLASSES.items()}
    probes = {(400, 300): "masonry_brick", (900, 300): "concrete", (620, 600): "masonry_block_other",
              (1050, 700): "unknown", (100, 800): "soil_fines"} if "15c7" in iid else \
             {(290, 350): "plastic_rigid", (510, 350): "plastic_rigid", (100, 800): "mixed"}
    colour = {"masonry_brick": (150, 60, 40), "concrete": (170, 170, 170), "masonry_block_other": (220, 220, 225),
              "unknown": (90, 120, 160), "soil_fines": (196, 180, 150), "mixed": (196, 180, 150),
              "plastic_rigid": (150, 60, 40)}
    for (x, y), lab in probes.items():
        got = inv[int(m[y, x])]
        px = orig.getpixel((x, y))
        ok_col = max(abs(a - b) for a, b in zip(px, colour[lab])) <= 12
        check(got == lab and ok_col, f"{iid}: pixel ({x},{y}) mask={got} original colour {px} -> {lab}")

# source immutability
before = {}
for line in (WORK / "evidence" / "source-hashes-before.txt").read_text().splitlines():
    h, p = line.split(" *", 1) if " *" in line else line.split("  ", 1)
    before[p.strip()] = h
for p, h in before.items():
    q = Path(p.replace("/c/", "C:/", 1))
    check(hashlib.sha256(q.read_bytes()).hexdigest() == h, f"unchanged: {q.name}")
# identifying metadata never in canonical files
text = "".join(p.read_text(encoding="utf-8") for p in ann_dir.rglob("*.json"))
for leak in ("@", "core-admin", "localhost", "SYNTH-MAKE", "SYNTH-MODEL", "GPS", "email", "http"):
    check(leak not in text, f"canonical files do not contain {leak!r}")
print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILURE(S)'}")
sys.exit(1 if fails else 0)
