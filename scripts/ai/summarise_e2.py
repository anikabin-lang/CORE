"""Aggregate E2 seed runs into one summary (reads run records only; never overwrites).

    python scripts/ai/summarise_e2.py [--experiment E2|E3|E4] RUN_ID [RUN_ID ...]

Before aggregating it asserts that the runs are comparable: identical CORE code hashes, input hashes,
model checkpoint, configuration (seed aside), and `test_split_accessed: false` with completed status.
Writes $CORE_DATA_ROOT/runs/e2/aggregate-<UTC>.json. Spread across seeds is reported as the sample
standard deviation (ddof=1, n=number of runs); it is NOT a confidence interval (features are fixed,
seeds only change head initialisation and shuffle order).
"""
from __future__ import annotations

import json
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path


def load(run_dir: Path) -> dict:
    return json.loads((run_dir / "run.json").read_text("utf-8"))


def stat(xs: list[float | None]) -> dict:
    vals = [x for x in xs if x is not None]
    out = {"values": xs, "n": len(vals)}
    if vals:
        out["mean"] = round(statistics.fmean(vals), 6)
        out["sd_ddof1"] = round(statistics.stdev(vals), 6) if len(vals) > 1 else None
        out["min"], out["max"] = round(min(vals), 6), round(max(vals), 6)
    return out


def main(argv: list[str]) -> int:
    exp = "e2"
    if argv and argv[0] == "--experiment":
        exp, argv = argv[1].lower(), argv[2:]
    root = Path(os.environ["CORE_DATA_ROOT"]) / "runs" / exp
    runs = [load(root / rid) for rid in argv]
    problems = []
    for r in runs:
        if r.get("status") != "completed":
            problems.append(f"{r['run_id']}: status {r.get('status')}")
        if r.get("test_split_accessed") is not False:
            problems.append(f"{r['run_id']}: test_split_accessed is not false")
    completed = [r for r in runs if r.get("status") == "completed"]
    ref = completed[0] if completed else None
    if ref:
        def cfg_wo_seed(r: dict) -> dict:
            t = {k: v for k, v in r["training"].items() if k not in ("seed", "train_log", "ignored_target_fraction")}
            return {"training": t, "pre": r["preprocessing"], "ext": r["extraction"], "tgt": r["targets"],
                    "sel": r["selection_rule"]}
        for r in completed[1:]:
            for key, a, b in (("code_hashes", r["code_hashes"], ref["code_hashes"]),
                              ("input_hashes", r["input_hashes"], ref["input_hashes"]),
                              ("checkpoint", r["model"]["checkpoint_sha256"], ref["model"]["checkpoint_sha256"]),
                              ("model_revision", r["model"]["revision"], ref["model"]["revision"]),
                              ("config", cfg_wo_seed(r), cfg_wo_seed(ref))):
                if a != b:
                    problems.append(f"{r['run_id']}: {key} differs from {ref['run_id']}")
    if problems:
        print(json.dumps({"comparable": False, "problems": problems}, indent=1))
        return 2

    def m(r: dict, *path: str):
        x = r["metrics"]
        for p in path:
            x = x.get(p) if isinstance(x, dict) else None
        return x

    classes = sorted(ref["metrics"]["linear_head_val_selected"]["per_class"])
    per_class = {}
    for c in classes:
        per_class[c] = {k: stat([m(r, "linear_head_val_selected", "per_class", c, k) for r in completed])
                        for k in ("iou", "dice_f1", "precision", "recall")}
        per_class[c]["status"] = sorted({m(r, "linear_head_val_selected", "per_class", c, "status") for r in completed})
        per_class[c]["gt_pixels"] = m(ref, "linear_head_val_selected", "per_class", c, "gt_pixels")
    out = {
        "experiment_id": exp.upper(), "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "basis": "VALIDATION results (cdw-seg-v1-inferred-groups-v0 val, 65 images); not test; visible-area only",
        "runs": [{"run_id": r["run_id"], "seed": r["training"]["seed"], "selected_epoch": r["selection"]["selected_epoch"],
                  "selected_score": r["selection"]["selected_score"], "duration_seconds": r["duration_seconds"],
                  "timings_seconds": r.get("timings_seconds"), "resources": r.get("resources"),
                  "feature_cache": {k: r["feature_cache"][k] for k in ("hits", "misses", "invalid_entries")}}
                 for r in completed],
        "comparability_checks": "passed: identical code_hashes, input_hashes, checkpoint, revision, config (seed aside)",
        "selection_score": stat([r["selection"]["selected_score"] for r in completed]),
        "miou_material_present": stat([m(r, "linear_head_val_selected", "summary", "miou_material_present") for r in completed]),
        "mdice_material_present": stat([m(r, "linear_head_val_selected", "summary", "mdice_material_present") for r in completed]),
        "pixel_accuracy_scored": stat([m(r, "linear_head_val_selected", "summary", "pixel_accuracy_scored") for r in completed]),
        "composition_tvd_mean": stat([m(r, "linear_head_val_selected", "composition", "image_macro", "tvd", "mean") for r in completed]),
        "composition_mae_mean": stat([m(r, "linear_head_val_selected", "composition", "image_macro", "mae", "mean") for r in completed]),
        "per_class": per_class,
        "baselines": {"majority": ref["metrics"]["baseline_majority_val"],
                      "training_average_composition": ref["metrics"]["baseline_composition_val"]},
        "spread_note": "sample SD with ddof=1 over seeds; not a confidence interval; bootstrap CIs not implemented",
    }
    root.mkdir(parents=True, exist_ok=True)
    p = root / f"aggregate-{out['created_utc'].replace(':', '').replace('-', '')}.json"
    with p.open("x", encoding="utf-8") as f:  # 'x': never overwrite
        f.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"comparable": True, "aggregate": str(p)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
