"""E5 metrics, paired group bootstrap and the preregistered adoption rule. Pure functions (numpy only),
frozen before training: E5_NONLINEAR_HEAD_EXPERIMENT_v0.1 §7."""
from __future__ import annotations

import numpy as np

from evaluation import bootstrap as bs

MATERIALS = ("concrete", "soil_fines", "timber", "plastic_rigid", "plastic_film", "metal_ferrous", "textile",
             "gypsum_plasterboard")
SIX = tuple(m for m in MATERIALS if m not in ("soil_fines", "gypsum_plasterboard"))
REPLICATES, BOOT_SEED = 10_000, 20261204
MIN_GROUPS = 10
LIMIT_MIB = 4096.0


def pooled_metrics(cms: np.ndarray, tvd: np.ndarray, space) -> dict:
    """cms (N, K, K+1) per image; tvd (N,) with NaN where an image has no material pixel."""
    total = cms.sum(axis=0)
    m = bs.metrics_from_confusion(total, space)
    ok = tvd[~np.isnan(tvd)]
    pc = m["per_class"]
    return {"miou_six": float(np.mean([pc[c]["iou"] for c in SIX])),
            "miou_materials8": float(m["summary"]["miou_material_present"]),
            "mdice_materials8": float(m["summary"]["mdice_material_present"]),
            "pixel_accuracy_scored": float(m["summary"]["pixel_accuracy_scored"]),
            "pixel_accuracy_material": float(m["summary"]["pixel_accuracy_material_rows"]),
            "tvd_mean": float(ok.mean()), "tvd_median": float(np.median(ok)),
            "tvd_p90": float(np.quantile(ok, 0.9, method="linear")), "tvd_images": int(ok.size),
            "per_class": {c: {k: pc[c][k] for k in ("iou", "dice_f1", "precision", "recall")} for c in pc}}


def patch_recall(patch_cm: np.ndarray, names: list[str]) -> dict:
    """Rows true, columns predicted, over non-ignored patches. `material_only` drops from the denominator
    the true-material patches predicted as the container (descriptive only)."""
    cm = np.asarray(patch_cm, dtype=np.int64)
    container = names.index("ignore_container")
    out = {}
    for c in MATERIALS:
        i = names.index(c)
        total = int(cm[i].sum())
        material = total - int(cm[i, container])
        out[c] = {"recall": cm[i, i] / total if total else None,
                  "material_only_recall": cm[i, i] / material if material else None}
    return out


def mean_over_seeds(values: dict) -> float:
    return float(np.mean([values[s] for s in sorted(values)]))


def _replicates(cms: np.ndarray, w: np.ndarray, names: list[str]) -> dict[str, np.ndarray]:
    st = bs.replicate_class_stats(cms, w)
    six = [names.index(c) for c in SIX]
    m8 = [names.index(c) for c in MATERIALS]
    out = {"miou_six": bs.class_set_metric(st, six, "iou")[0], "miou_materials8": bs.class_set_metric(st, m8, "iou")[0],
           "pixel_accuracy_material": bs.pixel_accuracy(st, m8)}
    for i, n in enumerate(names):
        out[f"iou_{n}"] = bs.class_set_metric(st, [i], "iou")[0]
    return out


def paired_bootstrap(cms_a: dict, cms_b: dict, tvd_a: dict, tvd_b: dict, w: np.ndarray, space) -> dict:
    """b minus a. cms_*: seed -> (N, K, K+1); tvd_*: seed -> (N,). One index matrix for every arm and seed;
    replicate arrays are averaged over seeds before differencing. Not a measure of seed variation."""
    names = [c.name for c in space.scored]
    seeds = sorted(cms_a)
    if sorted(cms_b) != seeds:
        raise ValueError("arms have different seeds")

    def average(cms: dict, tvd: dict) -> dict[str, np.ndarray]:
        per_seed = [_replicates(cms[s], w, names) for s in seeds]
        out = {k: np.mean([p[k] for p in per_seed], axis=0) for k in per_seed[0]}  # NaN stays NaN
        out["tvd_mean"] = bs.weighted_image_mean(np.mean([tvd[s] for s in seeds], axis=0), w)
        return out

    def point(cms: dict, tvd: dict) -> dict[str, float]:
        full = np.ones((1, cms[seeds[0]].shape[0]), dtype=np.int64)
        per_seed = [_replicates(cms[s], full, names) for s in seeds]
        out = {k: float(np.mean([p[k][0] for p in per_seed])) for k in per_seed[0]}
        out["tvd_mean"] = float(np.mean([np.nanmean(tvd[s]) for s in seeds]))
        return out

    ra, rb, pa, pb = average(cms_a, tvd_a), average(cms_b, tvd_b), point(cms_a, tvd_a), point(cms_b, tvd_b)
    out = {}
    for k in ra:
        d = rb[k] - ra[k]
        ok = d[~np.isnan(d)]
        out[k] = {"difference": pb[k] - pa[k], "a": pa[k], "b": pb[k],
                  "ci95": [float(np.percentile(ok, 2.5)), float(np.percentile(ok, 97.5))] if ok.size else None,
                  "share_positive": float((ok > 0).mean()) if ok.size else None,
                  "replicates_used": int(ok.size), "replicates_excluded": int(d.size - ok.size)}
    return out


def versus(base: dict, new: dict, boot: dict, groups_per_class: dict) -> dict:
    """The shared comparisons of one arm against E2. `base` and `new` hold seed-averaged values."""
    classes = [c for c in MATERIALS if groups_per_class[c] >= MIN_GROUPS]
    drops = {c: base["iou"][c] - new["iou"][c] for c in classes}
    worst = max(drops, key=drops.get)
    return {"six_gain": new["miou_six"] - base["miou_six"], "share_positive": boot["miou_six"]["share_positive"],
            "rigid_iou_gain": new["iou"]["plastic_rigid"] - base["iou"]["plastic_rigid"],
            "rigid_train_recall_gain": new["rigid_train_recall"] - base["rigid_train_recall"],
            "rigid_held_recall_gain": new["rigid_held_recall"] - base["rigid_held_recall"],
            "worst_class": worst, "worst_class_loss": drops[worst], "guarded_classes": classes,
            "tvd_worsening": new["tvd_mean"] - base["tvd_mean"]}


def decide(e2_arm: dict, e5_arm: dict, control: dict, boot_e5: dict, boot_control: dict, groups_per_class: dict,
           e5_peak_mib: float) -> dict:
    a = versus(e2_arm, e5_arm, boot_e5, groups_per_class)
    c = versus(e2_arm, control, boot_control, groups_per_class)
    over_control = e5_arm["miou_six"] - control["miou_six"]

    def row(n, text, value, threshold, passed):
        return {"criterion": n, "text": text, "value": value, "threshold": threshold, "passed": bool(passed)}

    rows = [
        row(1, "six-material mIoU gain over E2", a["six_gain"], ">= 0.010", a["six_gain"] >= 0.010),
        row(2, "share of paired replicates with a positive difference", a["share_positive"], ">= 0.95",
            a["share_positive"] >= 0.95),
        row(3, "rigid-plastic IoU gain", a["rigid_iou_gain"], ">= 0.05", a["rigid_iou_gain"] >= 0.05),
        row(4, "rigid-plastic patch recall: training gain >= 0.10 and held-out gain > 0",
            [a["rigid_train_recall_gain"], a["rigid_held_recall_gain"]], "[>= 0.10, > 0]",
            a["rigid_train_recall_gain"] >= 0.10 and a["rigid_held_recall_gain"] > 0),
        row(5, f"largest IoU loss in a guarded material class ({a['worst_class']})", a["worst_class_loss"], "<= 0.03",
            a["worst_class_loss"] <= 0.03),
        row(6, "mean composition TVD worsening", a["tvd_worsening"], "<= 0.010", a["tvd_worsening"] <= 0.010),
        row(7, "six-material mIoU over the 90-epoch control", over_control, ">= 0.005", over_control >= 0.005),
        row(8, "E5 peak process working set (MiB)", e5_peak_mib, "<= 4096", e5_peak_mib <= LIMIT_MIB),
    ]
    control_checks = {"1": c["six_gain"] >= 0.010, "2": c["share_positive"] >= 0.95, "3": c["rigid_iou_gain"] >= 0.05,
                      "5": c["worst_class_loss"] <= 0.03, "6": c["tvd_worsening"] <= 0.010}
    return {"criteria": rows, "e5_candidate": all(r["passed"] for r in rows),
            "e5_vs_e2": a, "control_vs_e2": c,
            "under_training_finding": all(control_checks.values()), "control_checks_by_criterion": control_checks,
            "neither_raises_held_out_rigid_recall": a["rigid_held_recall_gain"] <= 0 and c["rigid_held_recall_gain"] <= 0}
