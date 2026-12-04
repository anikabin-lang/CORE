"""Blind inference of the frozen model package on the locked field-evaluation images (protocol §11, step 5).

    python scripts/ai/run_field_inference.py --dataset-freeze DS.json [--package DIR] [--out-dir DIR]

- Reads only the dataset-freeze record, the manifest and the split file it names. It never opens annotation files.
- Verifies the freeze still matches before running; verifies the package hashes (the predictor does this too).
- Runs the existing predictor with its defaults and NO ROI on every `locked_eval` image, sequentially, writing to
  <out-dir>/<image_id>/ (default <field-root>/derived/inference/field-<UTC>/), then writes <out-dir>/run.json.
- Does not modify the package, the taxonomy, thresholds or preprocessing. Outputs are never overwritten.
Freeze the outputs afterwards with: python datasets/tools/field/freeze.py predictions ...
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))
sys.path.insert(0, str(REPO / "datasets" / "tools" / "field"))
import fieldlib as fl  # noqa: E402
import freeze as fz  # noqa: E402


def select_images(ds: dict) -> tuple[list[dict], Path]:
    # verify only the files this step reads; annotation files are neither opened nor hashed here
    probs = fz.verify_record({"files": {k: v for k, v in ds["files"].items() if not k.startswith("annotations/")}})
    if probs:
        raise SystemExit(f"dataset freeze does not verify: {probs[:5]}")
    f = {k: Path(v["path"]) for k, v in ds["files"].items() if not k.startswith("annotations/")}
    split = {s["image_id"]: s["split"] for s in fl.read_jsonl(f["split"])}
    rows = [r for r in fl.read_jsonl(f["manifest"]) if split.get(r["image_id"]) == "locked_eval"]
    return sorted(rows, key=lambda r: r["image_id"]), f["manifest"]


def run(ds_path: Path, out_dir: Path, field_root: Path, predictor) -> dict:
    ds = json.loads(ds_path.read_text(encoding="utf-8"))
    rows, _ = select_images(ds)
    images_root = field_root / "original" / "images"
    out_dir.mkdir(parents=True, exist_ok=False)
    t0 = time.perf_counter()
    done = []
    for r in rows:
        rep = predictor.predict_file(images_root / r["relative_path"], out_dir / r["image_id"])
        if rep["input"]["sha256"] != r["checksum_sha256"]:
            raise SystemExit(f"{r['image_id']}: image bytes changed since the freeze")
        done.append(r["image_id"])
    record = {"kind": "field_blind_inference", "dataset_freeze": str(ds_path.resolve()),
              "dataset_freeze_digest": ds["digest"], "split_id": ds.get("split_id"), "images": done,
              "roi_used": False, "annotations_opened": False, "model": predictor.meta.get("version"),
              "package_dir": str(predictor.pkg), "seconds": round(time.perf_counter() - t0, 1),
              "python": platform.python_version(), "test_split_accessed": False,
              "note": "package defaults unchanged; no threshold, taxonomy or preprocessing change"}
    fl.write_new(out_dir / "run.json", json.dumps(record, indent=1, sort_keys=True) + "\n")
    return record


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-freeze", required=True, type=Path)
    ap.add_argument("--package", type=Path)
    ap.add_argument("--field-root")
    ap.add_argument("--out-dir", type=Path)
    a = ap.parse_args(argv)
    from inference.predictor import Predictor
    root = fl.field_root(a.field_root)
    out = a.out_dir or root / "derived" / "inference" / f"field-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
    rec = run(a.dataset_freeze, out, root, Predictor(a.package))
    print(json.dumps({"out_dir": str(out), "images": len(rec["images"])}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
