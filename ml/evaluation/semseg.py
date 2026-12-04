"""Semantic-segmentation and visible-area composition evaluation (numpy only).

Conventions (see docs/03-ai-and-data/EVALUATION_HARNESS.md):

Pixels
    A pixel is scored iff  valid[pixel] is True  AND  gt[pixel] is a scored id (material or
    non_material_scored). gt values with role `ignore` are counted as `ignored_pixels`; gt values not
    declared in the label space are counted as `unmapped_pixels`. Neither is scored.
Confusion matrix
    Rows = scored ground-truth classes (sorted by id); columns = the same classes + `out_of_set`.
    A prediction of any non-scored id on a scored pixel lands in `out_of_set` (an error for that row).
Absent classes (class has no scored GT pixels in the evaluated set)
    IoU / Dice = 0.0 if the class was predicted anywhere on scored pixels (false positives), else None.
    Recall = None.  Precision = 0.0 if predicted, else None.  `status` names which case applies.
    Means are taken only over classes PRESENT in GT; absent-class false positives are reported
    separately and are also visible as reduced precision / IoU of the true classes.
Composition (visible-area only; never mass)
    Domain D_i = scored pixels of image i whose GT role is `material`. Images with |D_i| = 0 are
    excluded and counted. Fractions are shares of D_i; predictions inside D_i that are not a material
    class go to the `other_pred` bin, so predicted fractions over (materials + other_pred) sum to 1.
    Per-image MAE is over the B = K_material + 1 bins; TVD = 0.5 * sum |p - q| = (B / 2) * MAE.
    Aggregation is image-macro (each image weight 1). Pixel-weighted (micro) values are reported only
    as a labelled diagnostic.
"""
from __future__ import annotations

import json
import math
from typing import Any, Mapping

import numpy as np

from .labels import LabelSpace

OTHER_PRED = "other_pred"
OUT_OF_SET = "out_of_set"


class ShapeMismatchError(ValueError):
    pass


def _check(gt: np.ndarray, pred: np.ndarray | None, valid: np.ndarray | None) -> tuple[np.ndarray, np.ndarray | None, np.ndarray]:
    gt = np.asarray(gt)
    if gt.ndim != 2:
        raise ShapeMismatchError(f"ground truth must be 2-D, got shape {gt.shape}")
    if not np.issubdtype(gt.dtype, np.integer):
        raise TypeError("ground truth must be an integer class map")
    if np.any(gt < 0):
        raise ValueError("ground truth contains negative ids")
    if pred is not None:
        pred = np.asarray(pred)
        if pred.shape != gt.shape:
            raise ShapeMismatchError(f"prediction shape {pred.shape} != ground truth shape {gt.shape}; resize before evaluation")
        if not np.issubdtype(pred.dtype, np.integer):
            raise TypeError("prediction must be an integer class map")
    if valid is None:
        valid = np.ones(gt.shape, dtype=bool)
    else:
        valid = np.asarray(valid)
        if valid.shape != gt.shape:
            raise ShapeMismatchError(f"valid mask shape {valid.shape} != ground truth shape {gt.shape}")
        if valid.dtype != bool:
            raise TypeError("valid mask must be boolean")
    return gt, pred, valid


def map_to_scored(space: LabelSpace, arr: np.ndarray) -> np.ndarray:
    """Map raw ids to scored indices 0..K-1; anything else (ignore, undeclared, negative, too large) -> K.

    The lookup table is sized by the label space, never by the data, so garbage values cannot
    allocate huge tables or wrap around through negative indexing.
    """
    max_id = max(c.id for c in space.classes)
    lut = space.index_lut(max_id)
    k = len(space.scored)
    arr = np.asarray(arr)
    out_of_range = (arr < 0) | (arr > max_id)
    return np.where(out_of_range, k, lut[np.clip(arr, 0, max_id)])


def _ratio(n: int, d: int) -> float | None:
    return None if d == 0 else n / d


def _r(x: float | None, nd: int = 6) -> float | None:
    return None if x is None else round(float(x), nd)


class SemSegEvaluator:
    """Accumulates per-image results; call `result()` once all images are added."""

    def __init__(self, space: LabelSpace, *, composition: bool = True) -> None:
        self.space = space
        self.scored = space.scored
        self.k = len(self.scored)
        self.material_idx = [i for i, c in enumerate(self.scored) if c.role == "material"]
        self.cm = np.zeros((self.k, self.k + 1), dtype=np.int64)
        self.ignored_px: dict[str, int] = {c.name: 0 for c in space.ignored}
        self.unmapped_px: dict[int, int] = {}
        self.invalid_px = 0
        self.images: list[str] = []
        self.do_comp = composition
        self.comp_rows: list[dict[str, Any]] = []
        self.comp_excluded: list[str] = []
        self._comp_gt_px = np.zeros(len(self.material_idx) + 1, dtype=np.int64)
        self._comp_pred_px = np.zeros(len(self.material_idx) + 1, dtype=np.int64)

    # ------------------------------------------------------------------ per image
    def add(self, image_id: str, gt: np.ndarray, pred: np.ndarray, valid: np.ndarray | None = None) -> None:
        if image_id in self.images:
            raise ValueError(f"image {image_id!r} added twice")
        gt, pred, valid = _check(gt, pred, valid)
        assert pred is not None
        self.images.append(image_id)
        g = map_to_scored(self.space, gt)
        p = map_to_scored(self.space, pred)  # negative or undeclared prediction ids -> out_of_set
        scored = valid & (g < self.k)
        self.invalid_px += int((~valid).sum())
        # ignore / unmapped accounting (only for valid pixels)
        rest = valid & (g == self.k)
        if rest.any():
            vals, cnt = np.unique(gt[rest], return_counts=True)
            for v, n in zip(vals.tolist(), cnt.tolist()):
                spec = self.space.get(v)
                if spec is not None and spec.role == "ignore":
                    self.ignored_px[spec.name] += n
                else:
                    self.unmapped_px[v] = self.unmapped_px.get(v, 0) + n
        idx = g[scored] * (self.k + 1) + p[scored]
        self.cm += np.bincount(idx, minlength=self.k * (self.k + 1)).reshape(self.k, self.k + 1)
        if self.do_comp:
            self._composition(image_id, g, p, scored)

    def _composition(self, image_id: str, g: np.ndarray, p: np.ndarray, scored: np.ndarray) -> None:
        mats = np.array(self.material_idx, dtype=np.int64)
        in_dom = scored & np.isin(g, mats)
        n = int(in_dom.sum())
        if n == 0:
            self.comp_excluded.append(image_id)
            return
        b = len(mats) + 1
        pos = np.full(self.k + 1, b - 1, dtype=np.int64)  # scored index -> composition bin (other by default)
        pos[mats] = np.arange(len(mats))
        q_cnt = np.bincount(pos[g[in_dom]], minlength=b)
        p_cnt = np.bincount(pos[p[in_dom]], minlength=b)
        self._comp_gt_px += q_cnt
        self._comp_pred_px += p_cnt
        self.comp_rows.append(composition_errors(q_cnt / n, p_cnt / n, self._bin_names(), image_id, n))

    def _bin_names(self) -> list[str]:
        return [self.scored[i].name for i in self.material_idx] + [OTHER_PRED]

    # ------------------------------------------------------------------ aggregate
    def result(self) -> dict[str, Any]:
        cm = self.cm
        tp = np.diag(cm[:, : self.k]).astype(np.int64)
        gt_px = cm.sum(axis=1)
        pred_px = cm[:, : self.k].sum(axis=0)
        fn = gt_px - tp
        fp = pred_px - tp
        per_class: dict[str, dict[str, Any]] = {}
        for i, c in enumerate(self.scored):
            present = gt_px[i] > 0
            predicted = pred_px[i] > 0
            if present:
                status = "present"
                iou = _ratio(tp[i], tp[i] + fp[i] + fn[i])
                dice = _ratio(2 * tp[i], 2 * tp[i] + fp[i] + fn[i])
            elif predicted:
                status = "absent_with_false_positives"
                iou, dice = 0.0, 0.0
            else:
                status = "absent_not_predicted"
                iou, dice = None, None
            per_class[c.name] = {
                "id": c.id, "role": c.role, "status": status,
                "gt_pixels": int(gt_px[i]), "pred_pixels": int(pred_px[i]),
                "tp": int(tp[i]), "fp": int(fp[i]), "fn": int(fn[i]),
                "out_of_set_pixels": int(cm[i, self.k]),
                "iou": _r(iou), "dice_f1": _r(dice),
                "precision": _r(_ratio(tp[i], pred_px[i])) if predicted else None,
                "recall": _r(_ratio(tp[i], gt_px[i])) if present else None,
            }

        def mean_over(role_filter: tuple[str, ...]) -> tuple[float | None, list[str]]:
            names = [n for n, v in per_class.items() if v["role"] in role_filter and v["status"] == "present"]
            vals = [per_class[n]["iou"] for n in names]
            return (_r(sum(vals) / len(vals)) if vals else None), names

        miou_mat, mat_present = mean_over(("material",))
        miou_all, all_present = mean_over(("material", "non_material_scored"))
        dice_vals = [per_class[n]["dice_f1"] for n in mat_present]
        total = int(cm.sum())
        mat_rows = [i for i, c in enumerate(self.scored) if c.role == "material"]
        mat_total = int(cm[mat_rows].sum())
        res: dict[str, Any] = {
            "label_space": self.space.describe(),
            "images": len(self.images),
            "pixels": {"scored": total, "invalid_mask": self.invalid_px,
                       "ignored_by_label": dict(sorted(self.ignored_px.items())),
                       "unmapped_by_value": {str(k): v for k, v in sorted(self.unmapped_px.items())},
                       "predicted_out_of_set": int(cm[:, self.k].sum())},
            "confusion_matrix": {"rows_gt": [c.name for c in self.scored],
                                 "cols_pred": [c.name for c in self.scored] + [OUT_OF_SET],
                                 "counts": cm.tolist()},
            "per_class": per_class,
            "summary": {
                "miou_material_present": miou_mat, "material_classes_in_mean": mat_present,
                "mdice_material_present": _r(sum(dice_vals) / len(dice_vals)) if dice_vals else None,
                "miou_scored_present": miou_all, "scored_classes_in_mean": all_present,
                "pixel_accuracy_scored": _r(_ratio(int(tp.sum()), total)),
                "pixel_accuracy_material_rows": _r(_ratio(int(tp[mat_rows].sum()), mat_total)),
                "classes_absent_from_gt": sorted(n for n, v in per_class.items() if v["status"] != "present"),
                "absent_class_false_positive_pixels": {n: v["pred_pixels"] for n, v in sorted(per_class.items())
                                                       if v["status"] == "absent_with_false_positives"},
            },
        }
        if self.do_comp:
            res["composition"] = aggregate_composition(self.comp_rows, self._bin_names(), self.comp_excluded,
                                                       self._comp_gt_px, self._comp_pred_px)
        return res


# ---------------------------------------------------------------------- composition helpers

def composition_errors(q: np.ndarray, p: np.ndarray, bins: list[str], image_id: str, domain_px: int) -> dict[str, Any]:
    q = np.asarray(q, dtype=np.float64)
    p = np.asarray(p, dtype=np.float64)
    if q.shape != p.shape or q.shape[0] != len(bins):
        raise ValueError("fraction vectors must match the bin list")
    for name, v in (("gt", q), ("pred", p)):
        if np.any(v < -1e-12) or abs(v.sum() - 1.0) > 1e-9:
            raise ValueError(f"{name} fractions must be non-negative and sum to 1 (sum={v.sum()})")
    err = np.abs(p - q)
    return {"image_id": image_id, "domain_pixels": int(domain_px),
            "gt_fraction": {b: _r(x) for b, x in zip(bins, q)},
            "pred_fraction": {b: _r(x) for b, x in zip(bins, p)},
            "abs_error": {b: _r(x) for b, x in zip(bins, err)},
            "mae": _r(err.mean()), "tvd": _r(0.5 * err.sum())}


def _stats(xs: list[float]) -> dict[str, float | None]:
    if not xs:
        return {"n": 0, "mean": None, "median": None, "p90": None, "max": None}
    a = np.sort(np.asarray(xs, dtype=np.float64))
    return {"n": int(a.size), "mean": _r(a.mean()), "median": _r(float(np.median(a))),
            "p90": _r(float(np.quantile(a, 0.9, method="linear"))), "max": _r(a.max())}


def aggregate_composition(rows: list[dict[str, Any]], bins: list[str], excluded: list[str],
                          gt_px: np.ndarray | None = None, pred_px: np.ndarray | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "basis": "visible_area_fraction",
        "note": "Visible-area fractions of annotated material pixels only. Not mass, volume or density.",
        "bins": bins,
        "images_scored": len(rows),
        "images_excluded_empty_domain": sorted(excluded),
        "image_macro": {
            "tvd": _stats([r["tvd"] for r in rows]),
            "mae": _stats([r["mae"] for r in rows]),
            "per_class_abs_error_mean": {b: _stats([r["abs_error"][b] for r in rows])["mean"] for b in bins},
        },
        "per_image": sorted(rows, key=lambda r: r["image_id"]),
    }
    if gt_px is not None and pred_px is not None and gt_px.sum() > 0:
        q = gt_px / gt_px.sum()
        p = pred_px / pred_px.sum()
        out["pixel_weighted_diagnostic"] = {
            "note": "Pooled over all domain pixels; large images dominate. Diagnostic only, not for selection.",
            "tvd": _r(0.5 * np.abs(p - q).sum())}
    return out


def evaluate_fraction_predictions(space: LabelSpace, items: list[tuple[str, np.ndarray, np.ndarray | None]],
                                  fractions: Mapping[str, float]) -> dict[str, Any]:
    """Composition-only evaluation for predictors that output fractions, not masks
    (e.g. the training-set average composition baseline). `items` = (image_id, gt, valid)."""
    ev = SemSegEvaluator(space, composition=True)
    bins = ev._bin_names()
    unknown = set(fractions) - set(bins)
    if unknown:
        raise ValueError(f"fractions for unknown bins: {sorted(unknown)}")
    p = np.array([float(fractions.get(b, 0.0)) for b in bins])
    rows, excluded = [], []
    mats = np.array(ev.material_idx, dtype=np.int64)
    for image_id, gt, valid in items:
        gt, _, valid = _check(gt, None, valid)
        g = map_to_scored(space, gt)
        dom = valid & np.isin(g, mats)
        n = int(dom.sum())
        if n == 0:
            excluded.append(image_id)
            continue
        pos = np.full(ev.k + 1, len(bins) - 1, dtype=np.int64)
        pos[mats] = np.arange(len(mats))
        q = np.bincount(pos[g[dom]], minlength=len(bins)) / n
        rows.append(composition_errors(q, p, bins, image_id, n))
    return {"composition": aggregate_composition(rows, bins, excluded),
            "semantic_metrics": "not_applicable (predictor outputs fractions, not masks)"}


def to_json(result: dict[str, Any]) -> str:
    def default(o: Any) -> Any:
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if math.isnan(o) else float(o)
        raise TypeError(type(o))
    return json.dumps(result, indent=1, sort_keys=True, default=default) + "\n"
