"""Predict construction-material segmentation for one image or a directory (CPU, FP32, research prototype).

    python scripts/ai/predict_materials.py --input IMAGE_OR_DIR --output OUT_DIR
        [--package PKG_DIR] [--alpha 0.5] [--low-confidence-threshold 0.5] [--roi ROI_MASK.png]

Outputs per image: <stem>_mask.png (class source ids, lossless), <stem>_overlay.png (with legend),
<stem>_confidence.png (uncalibrated max softmax with scale), <stem>_prediction.json.
Directories are processed sequentially (non-recursive); a batch_summary-<UTC>.json is written.
Fractions are PREDICTED VISIBLE IMAGE AREA only (never mass). The model has no background class:
non-debris scene content is forced into a trained class; use --roi to restrict the analysed region.
Requires CORE_DATA_ROOT (package location). Do not run with `python -I`.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "ml"))

from inference.predictor import SUPPORTED, InputRefused, Predictor  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--package", default=None, help="package directory (default: CURRENT.json under $CORE_DATA_ROOT/models/core-material-segmentation)")
    ap.add_argument("--alpha", type=float, default=0.5, help="overlay opacity 0..1")
    ap.add_argument("--low-confidence-threshold", type=float, default=0.5,
                    help="report the share of pixels whose uncalibrated max softmax is below this (no relabelling)")
    ap.add_argument("--roi", default=None, help="optional mask image (nonzero = analyse); single-image mode only")
    a = ap.parse_args(argv)
    inp, out = Path(a.input), Path(a.output)
    files = [inp] if inp.is_file() else sorted(p for p in inp.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED)
    if not files:
        print(f"no supported images found in {inp}", file=sys.stderr)
        return 2
    if a.roi and len(files) > 1:
        print("--roi is only supported for a single input image", file=sys.stderr)
        return 2
    pred = Predictor(Path(a.package) if a.package else None)
    results = []
    for f in files:
        t0 = time.perf_counter()
        try:
            r = pred.predict_file(f, out, alpha=a.alpha, low_conf=a.low_confidence_threshold, roi=Path(a.roi) if a.roi else None)
            results.append({"file": f.name, "status": "ok", "report": r["outputs"]["report_json"],
                            "seconds": round(time.perf_counter() - t0, 2)})
            print(f"ok   {f.name}  ({results[-1]['seconds']} s)  -> {r['outputs']['overlay_png']}", file=sys.stderr)
        except (InputRefused, FileExistsError, OSError, ValueError) as e:
            results.append({"file": f.name, "status": "error", "error": f"{type(e).__name__}: {e}"})
            print(f"FAIL {f.name}: {e}", file=sys.stderr)
    if len(files) > 1 or inp.is_dir():
        out.mkdir(parents=True, exist_ok=True)
        p = out / f"batch_summary-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
        p.write_text(json.dumps({"package": str(pred.pkg), "results": results}, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"processed": len(results), "ok": sum(r["status"] == "ok" for r in results), "package": str(pred.pkg)}))
    return 0 if all(r["status"] == "ok" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
