"""Group-aware (cluster) bootstrap for semantic-segmentation and composition metrics (numpy only).

Inputs are per-image sufficient statistics, so the bootstrap never touches images:
  - confusion matrices  cms[n]  shape (K, K+1)   rows = scored GT classes, cols = scored preds + out_of_set
  - per-image composition errors tvd[n], mae[n]   (NaN where the image has no composition domain)
  - group[n]  the inferred group of each image

Resampling: draw G groups with replacement from the G unique groups, once per replicate, from a seeded
PCG64 generator. Each image is weighted by the multiplicity of its group in the replicate; every image
of a drawn group is included. The SAME index matrix is used for every predictor, so comparisons are paired.

Pixel metrics pool the weighted confusion matrices (pixel-weighted, as in the harness). Composition
metrics are image-macro means weighted by multiplicity over images that have a domain.

Missing-class policy (fixed class sets, never silently changed): a class-set metric is computed only in
replicates where EVERY class of the set has GT support; other replicates are "class-incomplete" for that
metric, excluded from its interval and counted. A replicate is "invalid" if it has no scored material
pixels (pixel metrics) or no composition images (composition metrics); invalid replicates are counted
separately. Percentile 95% intervals.
"""
from __future__ import annotations

import hashlib
from typing import Any, Sequence

import numpy as np

from .labels import LabelSpace
from .semseg import OUT_OF_SET, _r


# --------------------------------------------------------------------- single-matrix metrics (harness-equivalent)

def metrics_from_confusion(cm: np.ndarray, space: LabelSpace) -> dict[str, Any]:
    """Per-class metrics and summary from one confusion matrix, with exactly the conventions of
    SemSegEvaluator.result() (absent-class statuses, means over present classes)."""
    cm = np.asarray(cm, dtype=np.int64)
    scored = space.scored
    k = len(scored)
    if cm.shape != (k, k + 1):
        raise ValueError(f"confusion matrix shape {cm.shape} != {(k, k + 1)}")
    tp = np.diag(cm[:, :k])
    gt = cm.sum(axis=1)
    pred = cm[:, :k].sum(axis=0)
    fp, fn = pred - tp, gt - tp
    per_class: dict[str, dict] = {}
    for i, c in enumerate(scored):
        present, predicted = gt[i] > 0, pred[i] > 0
        if present:
            status = "present"
            iou = tp[i] / (tp[i] + fp[i] + fn[i])
            dice = 2 * tp[i] / (2 * tp[i] + fp[i] + fn[i])
        elif predicted:
            status, iou, dice = "absent_with_false_positives", 0.0, 0.0
        else:
            status, iou, dice = "absent_not_predicted", None, None
        per_class[c.name] = {"role": c.role, "status": status, "gt_pixels": int(gt[i]), "pred_pixels": int(pred[i]),
                             "tp": int(tp[i]), "fp": int(fp[i]), "fn": int(fn[i]), "out_of_set_pixels": int(cm[i, k]),
                             "iou": _r(iou), "dice_f1": _r(dice),
                             "precision": _r(tp[i] / pred[i]) if predicted else None,
                             "recall": _r(tp[i] / gt[i]) if present else None}
    mat = [n for n, v in per_class.items() if v["role"] == "material" and v["status"] == "present"]
    allp = [n for n, v in per_class.items() if v["status"] == "present"]
    mean = lambda names, key: _r(sum(per_class[n][key] for n in names) / len(names)) if names else None  # noqa: E731
    mrows = [i for i, c in enumerate(scored) if c.role == "material"]
    total, mtotal = int(cm.sum()), int(cm[mrows].sum())
    return {"per_class": per_class, "summary": {
        "miou_material_present": mean(mat, "iou"), "material_classes_in_mean": mat,
        "mdice_material_present": mean(mat, "dice_f1"),
        "miou_scored_present": mean(allp, "iou"), "scored_classes_in_mean": allp,
        "pixel_accuracy_scored": _r(int(tp.sum()) / total) if total else None,
        "pixel_accuracy_material_rows": _r(int(tp[mrows].sum()) / mtotal) if mtotal else None,
        "classes_absent_from_gt": sorted(n for n, v in per_class.items() if v["status"] != "present"),
        "absent_class_false_positive_pixels": {n: v["pred_pixels"] for n, v in sorted(per_class.items())
                                               if v["status"] == "absent_with_false_positives"},
    }}


# --------------------------------------------------------------------- resampling

def group_index_matrix(n_groups: int, replicates: int, seed: int) -> np.ndarray:
    if n_groups < 2:
        raise ValueError("a cluster bootstrap needs at least 2 groups")
    rng = np.random.Generator(np.random.PCG64(seed))
    return rng.integers(0, n_groups, size=(replicates, n_groups), dtype=np.int64)


def index_matrix_sha256(idx: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(idx, dtype=np.int64).tobytes()).hexdigest()


def image_weights(idx: np.ndarray, image_group: Sequence[int], n_groups: int) -> np.ndarray:
    """(B, N) multiplicity of each image's group in each replicate."""
    mult = np.stack([np.bincount(row, minlength=n_groups) for row in idx])  # (B, G)
    return mult[:, np.asarray(image_group, dtype=np.int64)]


# --------------------------------------------------------------------- vectorised replicate metrics

def replicate_class_stats(cms: np.ndarray, w: np.ndarray) -> dict[str, np.ndarray]:
    """cms (N, K, K+1) int; w (B, N) -> tp, fp, fn, gt (B, K) and correct/total (B,)."""
    k = cms.shape[1]
    rep = np.tensordot(w.astype(np.float64), cms.astype(np.float64), axes=(1, 0))  # (B, K, K+1)
    tp = np.diagonal(rep[:, :, :k], axis1=1, axis2=2)
    gt = rep.sum(axis=2)
    pred = rep[:, :, :k].sum(axis=1)
    return {"tp": tp, "gt": gt, "fp": pred - tp, "fn": gt - tp, "pred": pred}


def class_set_metric(stats: dict[str, np.ndarray], cls_idx: Sequence[int], kind: str) -> tuple[np.ndarray, np.ndarray]:
    """Mean IoU or Dice over a FIXED class set; NaN in class-incomplete replicates. Returns (values, complete_mask)."""
    ci = np.asarray(cls_idx, dtype=np.int64)
    tp, fp, fn, gt = (stats[k][:, ci] for k in ("tp", "fp", "fn", "gt"))
    complete = (gt > 0).all(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        per = tp / (tp + fp + fn) if kind == "iou" else 2 * tp / (2 * tp + fp + fn)
    vals = np.where(complete, per.mean(axis=1), np.nan)
    return vals, complete


def pixel_accuracy(stats: dict[str, np.ndarray], rows: Sequence[int] | None = None) -> np.ndarray:
    r = slice(None) if rows is None else np.asarray(rows, dtype=np.int64)
    tp, gt = stats["tp"][:, r], stats["gt"][:, r]
    tot = gt.sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(tot > 0, tp.sum(axis=1) / tot, np.nan)


def weighted_image_mean(values: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Multiplicity-weighted mean of per-image values; images with NaN (no domain) are skipped.
    NaN for replicates with no contributing image (invalid)."""
    v = np.asarray(values, dtype=np.float64)
    ok = ~np.isnan(v)
    ww = w[:, ok].astype(np.float64)
    den = ww.sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(den > 0, (ww * v[ok]).sum(axis=1) / den, np.nan)


def interval(vals: np.ndarray, point: float | None, *, level: float = 0.95) -> dict[str, Any]:
    v = np.asarray(vals, dtype=np.float64)
    ok = v[~np.isnan(v)]
    lo, hi = (1 - level) / 2 * 100, (1 + level) / 2 * 100
    return {"point": None if point is None or (isinstance(point, float) and np.isnan(point)) else _r(point),
            "ci95": [_r(np.percentile(ok, lo)), _r(np.percentile(ok, hi))] if ok.size else None,
            "replicates_used": int(ok.size), "replicates_excluded": int(v.size - ok.size)}


def paired_interval(a: np.ndarray, b: np.ndarray, point_a: float, point_b: float) -> dict[str, Any]:
    """Difference a - b computed per replicate on the SAME resample."""
    d = np.asarray(a, dtype=np.float64) - np.asarray(b, dtype=np.float64)
    out = interval(d, point_a - point_b)
    ok = d[~np.isnan(d)]
    out["share_of_replicates_diff_ge_0"] = _r(float((ok >= 0).mean())) if ok.size else None
    return out


def _full(w_shape_n: int) -> np.ndarray:
    return np.ones((1, w_shape_n), dtype=np.int64)


def segmentation_bootstrap(cms: np.ndarray, w: np.ndarray, space: LabelSpace,
                           class_sets: dict[str, Sequence[str]]) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    """Per-metric replicate arrays + intervals for one predictor."""
    names = [c.name for c in space.scored]
    mat_rows = [i for i, c in enumerate(space.scored) if c.role == "material"]
    stats_b = replicate_class_stats(cms, w)
    stats_p = replicate_class_stats(cms, _full(cms.shape[0]))
    reps: dict[str, np.ndarray] = {}
    out: dict[str, Any] = {}
    for set_name, cls in class_sets.items():
        idx = [names.index(c) for c in cls]
        for kind in ("iou", "dice"):
            vb, comp = class_set_metric(stats_b, idx, kind)
            vp, _ = class_set_metric(stats_p, idx, kind)
            key = f"m{kind}_{set_name}"
            reps[key] = vb
            out[key] = {**interval(vb, float(vp[0])), "classes": list(cls),
                        "class_incomplete_replicates": int((~comp).sum())}
    invalid = stats_b["gt"][:, mat_rows].sum(axis=1) == 0
    for key, rows in (("pixel_accuracy_scored", None), ("pixel_accuracy_material_rows", mat_rows)):
        vb = pixel_accuracy(stats_b, rows)
        vb = np.where(invalid, np.nan, vb)
        reps[key] = vb
        out[key] = {**interval(vb, float(pixel_accuracy(stats_p, rows)[0])), "invalid_replicates": int(invalid.sum())}
    per_class = {}
    for i, n in enumerate(names):
        vb, comp = class_set_metric(stats_b, [i], "iou")
        vp, _ = class_set_metric(stats_p, [i], "iou")
        per_class[n] = {**interval(vb, float(vp[0])), "class_incomplete_replicates": int((~comp).sum())}
    out["per_class_iou"] = per_class
    return out, reps
