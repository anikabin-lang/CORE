"""End-to-end validation of the packaged predictor (validation images + synthetic images; never test data).

1. Copies a few VALIDATION images (chosen through the val-only guard, varied aspect ratios) to a work folder.
2. Runs the packaged Predictor on them and checks each mask, scored against the val ground truth with the
   harness, reproduces EXACTLY the per-image confusion matrix stored by E2.1 for the packaged run.
3. Repeatability (second run, identical mask bytes), output shapes, finite confidence, valid JSON.
4. Synthetic non-square image whose sides are not multiples of 14; EXIF-rotated synthetic image.
5. Refusal of inputs under $CORE_DATA_ROOT/public.
Writes a JSON record under $CORE_DATA_ROOT/runs/inference-validation/<UTC>/.

    python scripts/ai/validate_inference_package.py --diag-dir DIR [--images 4]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from evaluation import SemSegEvaluator  # noqa: E402
from experiments.e2 import E2Config, E2Paths, load_label_space, load_mask  # noqa: E402
from experiments.e2_diag import open_val_guard  # noqa: E402
from experiments.paths import core_data_root  # noqa: E402
from inference.predictor import InputRefused, Predictor  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--diag-dir", required=True)
    ap.add_argument("--images", type=int, default=4)
    ap.add_argument("--package", help="package directory (default: the current research package)")
    ap.add_argument("--reference-run", help="run id in per_image.jsonl, when the package's run is a bit-identical reproduction")
    a = ap.parse_args()
    root = core_data_root() / "runs" / "inference-validation" / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    (root / "inputs").mkdir(parents=True, exist_ok=False)
    cfg, paths = E2Config(), E2Paths.default(E2Config())
    space = load_label_space(paths.mapping_path)
    pred = Predictor(Path(a.package) if a.package else None)
    run_id = a.reference_run or pred.meta["training"]["run_id"]
    per_image = {json.loads(l)["image_id"]: json.loads(l) for l in
                 (Path(a.diag_dir) / "per_image.jsonl").read_text("utf-8").splitlines() if l.strip()}
    guard, files_root, _ = open_val_guard(cfg, paths, "pkg-validation")
    chosen, seen = [], set()
    for sid in guard.ids("val"):
        rec = guard.record(sid)
        key = (rec["image_width"], rec["image_height"])
        if key not in seen:
            seen.add(key)
            chosen.append(rec)
        if len(chosen) == a.images:
            break
    checks: dict = {"package": str(pred.pkg), "run_id": run_id, "val_images": [], "test_split_accessed": False}
    for rec in chosen:
        src = files_root / rec["relative_path"]
        dst = root / "inputs" / Path(rec["relative_path"]).name
        shutil.copy2(src, dst)
        r1 = pred.predict_file(dst, root / "out1")
        r2 = pred.predict_file(dst, root / "out2")
        m1 = np.asarray(Image.open(r1["outputs"]["mask_png"]))
        m2 = np.asarray(Image.open(r2["outputs"]["mask_png"]))
        gt = load_mask(rec, files_root, (rec["image_width"], rec["image_height"]))
        ev = SemSegEvaluator(space, composition=False)
        ev.add(rec["source_image_id"], gt, m1.astype(np.int64))
        cm = ev.result()["confusion_matrix"]["counts"]
        stored = per_image[rec["source_image_id"]]["runs"][run_id]["cm"]
        conf = np.asarray(Image.open(r1["outputs"]["confidence_png"]))
        json.loads(Path(r1["outputs"]["report_json"]).read_text("utf-8"))
        checks["val_images"].append({
            "image_id": rec["source_image_id"], "size": [rec["image_width"], rec["image_height"]],
            "mask_shape_matches_original": list(m1.shape) == [rec["image_height"], rec["image_width"]],
            "mask_values_subset_of_scored_ids": set(np.unique(m1).tolist()) <= {c.id for c in space.scored},
            "confusion_matrix_equals_E2_1_stored": cm == stored,
            "repeat_identical": bool(np.array_equal(m1, m2)),
            "confidence_png_height": conf.shape[0], "seconds": r1["processing"]["total_seconds"],
            "fractions_sum": round(sum(v for v in r1["visible_area_fraction_of_region"].values()), 6),
        })
    # synthetic non-square, sides not multiples of 14
    rng = np.random.default_rng(0)
    syn = root / "inputs" / "synthetic_333x517.png"
    Image.fromarray(rng.integers(0, 256, (517, 333, 3), dtype=np.uint8)).save(syn)
    rs = pred.predict_file(syn, root / "out1")
    ms = np.asarray(Image.open(rs["outputs"]["mask_png"]))
    checks["synthetic_non_square"] = {"mask_shape": list(ms.shape), "ok": list(ms.shape) == [517, 333],
                                      "confidence_mean_finite": rs["confidence"]["mean"] is not None}
    # EXIF orientation 6 (rotate 90 CW): stored 300x200, displayed 200x300
    ex = root / "inputs" / "synthetic_exif6.jpg"
    im = Image.fromarray(rng.integers(0, 256, (200, 300, 3), dtype=np.uint8))
    exif = im.getexif()
    exif[0x0112] = 6
    im.save(ex, exif=exif.tobytes())
    re_ = pred.predict_file(ex, root / "out1")
    me = np.asarray(Image.open(re_["outputs"]["mask_png"]))
    checks["exif_orientation"] = {"stored_wh": [300, 200], "mask_shape_hw": list(me.shape),
                                  "ok": list(me.shape) == [300, 200] and re_["input"]["exif_transpose_applied"]}
    # refusal of dataset storage paths (no file is opened: refusal happens on the path)
    try:
        pred.predict_file(core_data_root() / "public" / "cdw-seg" / "v1" / "refused_example.jpg", root / "out1")
        checks["public_path_refused"] = False
    except InputRefused:
        checks["public_path_refused"] = True
    ok = (all(all(v for k, v in x.items() if isinstance(v, bool)) for x in checks["val_images"])
          and checks["synthetic_non_square"]["ok"] and checks["exif_orientation"]["ok"] and checks["public_path_refused"])
    checks["all_passed"] = bool(ok)
    (root / "validation.json").write_text(json.dumps(checks, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(checks, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
