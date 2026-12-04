"""Apply the preregistered decision rule (E3_RESOLUTION_ABLATION_PROTOCOL.md §5, and §7 for E4) mechanically.

    python scripts/ai/decide_experiment.py --kind E3|E4 --ref-exp e2 --ref RUN... --new-exp e3 --new RUN...
           --compare COMPARE_JSON [--ref-infer-seconds X --new-infer-seconds Y]

Reads run records (validation results only) and the paired group-bootstrap comparison; prints and
writes a decision JSON next to the comparison file. Seeds are paired by seed value.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from pathlib import Path


def load(exp: str, rid: str) -> dict:
    return json.loads((Path(os.environ["CORE_DATA_ROOT"]) / "runs" / exp / rid / "run.json").read_text("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", required=True, choices=["E3", "E4"])
    ap.add_argument("--ref-exp", required=True)
    ap.add_argument("--ref", nargs="+", required=True)
    ap.add_argument("--new-exp", required=True)
    ap.add_argument("--new", nargs="+", required=True)
    ap.add_argument("--compare", required=True)
    ap.add_argument("--ref-infer-seconds", type=float, default=None)
    ap.add_argument("--new-infer-seconds", type=float, default=None)
    a = ap.parse_args()
    ref = {r["training"]["seed"]: r for r in (load(a.ref_exp, x) for x in a.ref)}
    new = {r["training"]["seed"]: r for r in (load(a.new_exp, x) for x in a.new)}
    seeds = sorted(ref)
    assert seeds == sorted(new), "seed sets differ"
    for r in [*ref.values(), *new.values()]:
        assert r["status"] == "completed" and r["test_split_accessed"] is False
    codes = {json.dumps(r["code_hashes"], sort_keys=True) for r in new.values()}
    assert len(codes) == 1, "new runs have different code hashes"
    cmp = json.loads(Path(a.compare).read_text("utf-8"))

    def m(r, *k):
        x = r["metrics"]["linear_head_val_selected"]
        for kk in k:
            x = x[kk]
        return x

    sel_ref = {s: ref[s]["selection"]["selected_score"] for s in seeds}
    sel_new = {s: new[s]["selection"]["selected_score"] for s in seeds}
    mean = statistics.fmean
    d_sel = mean(sel_new.values()) - mean(sel_ref.values())
    improved = sum(sel_new[s] > sel_ref[s] for s in seeds)
    d_all = mean(m(new[s], "summary", "miou_material_present") for s in seeds) - mean(m(ref[s], "summary", "miou_material_present") for s in seeds)
    tvd = lambda r: m(r, "composition", "image_macro", "tvd", "mean")  # noqa: E731
    d_tvd = mean(tvd(new[s]) for s in seeds) - mean(tvd(ref[s]) for s in seeds)
    big = [c for c, v in m(ref[seeds[0]], "per_class").items() if v["role"] == "material" and v["gt_pixels"] >= 1_000_000]
    class_drop = {c: round(mean(m(new[s], "per_class", c)["iou"] for s in seeds) - mean(m(ref[s], "per_class", c)["iou"] for s in seeds), 6) for c in big}
    peak = max(r.get("resources", {}).get("peak_working_set_mib", 0) for r in new.values())
    crit = {
        "1_selection_gain_ge_0.010": {"value": round(d_sel, 6), "pass": d_sel >= 0.010},
        "2_seed_pairs_improved_ge_2": {"value": improved, "pass": improved >= 2},
        "3_all8_miou_drop_le_0.010": {"value": round(d_all, 6), "pass": d_all >= -0.010},
        "4_tvd_worsening_le_0.010": {"value": round(d_tvd, 6), "pass": d_tvd <= 0.010},
        "5_no_big_material_class_loses_gt_0.05_iou": {"value": class_drop, "pass": all(v >= -0.05 for v in class_drop.values())},
        "6_cost_peak_ws_le_4GB": {"value_mib": peak, "pass": peak <= 4096},
    }
    if a.ref_infer_seconds and a.new_infer_seconds:
        ratio = a.new_infer_seconds / a.ref_infer_seconds
        crit["6b_inference_time_ratio_le_2"] = {"value": round(ratio, 3), "pass": ratio <= 2}
    if a.kind == "E4":
        rec_c = mean(m(new[s], "per_class", "concrete")["recall"] for s in seeds) - mean(m(ref[s], "per_class", "concrete")["recall"] for s in seeds)
        iou_p = mean(m(new[s], "per_class", "plastic_rigid")["iou"] for s in seeds) - mean(m(ref[s], "per_class", "plastic_rigid")["iou"] for s in seeds)
        tim = mean(m(new[s], "per_class", "timber")["iou"] for s in seeds) - mean(m(ref[s], "per_class", "timber")["iou"] for s in seeds)
        crit["7_target_gain_ge_0.05"] = {"concrete_recall_diff": round(rec_c, 6), "plastic_rigid_iou_diff": round(iou_p, 6),
                                         "pass": rec_c >= 0.05 or iou_p >= 0.05}
        crit["8_timber_iou_drop_le_0.05"] = {"value": round(tim, 6), "pass": tim >= -0.05}
    adopt = all(v["pass"] for v in crit.values())
    out = {"kind": a.kind, "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "seeds": seeds,
           "ref_selection_scores": sel_ref, "new_selection_scores": sel_new, "criteria": crit,
           "adopt_new_over_ref": adopt,
           "bootstrap_context": {k: v["paired_diff_new_minus_ref"] for k, v in cmp["metrics"].items()},
           "note": "operational preregistered criteria on VALIDATION; bootstrap CIs give context, not the decision"}
    p = Path(a.compare).with_name(f"decision-{a.kind}-{out['utc'].replace(':', '').replace('-', '')}.json")
    with p.open("x", encoding="utf-8") as fh:
        fh.write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"adopt": adopt, "decision_file": str(p), "criteria": {k: v["pass"] for k, v in crit.items()}}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
