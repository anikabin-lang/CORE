"""Descriptive diagnostics for pixels EXCLUDED from scoring (numpy only).

`ignored_region_predictions` counts what a model predicts inside ground-truth regions whose label has
role `ignore` (e.g. CDW-Seg `_background_` = 0, which also contains the unresolved GL polygons, and
`CP` = 9, unresolved). These regions have no reliable material ground truth, so the counts are
DESCRIPTIVE ONLY: they are never false positives/negatives, never assigned a material meaning, and
never enter the primary metrics or the composition denominator.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from .labels import LabelSpace
from .semseg import OUT_OF_SET, _check, map_to_scored


def ignored_region_predictions(space: LabelSpace, gt: np.ndarray, pred: np.ndarray,
                               valid: np.ndarray | None = None) -> dict[str, dict[str, Any]]:
    gt, pred, valid = _check(gt, pred, valid)
    k = len(space.scored)
    names = [c.name for c in space.scored] + [OUT_OF_SET]
    p = map_to_scored(space, pred)
    out: dict[str, dict[str, Any]] = {}
    for spec in space.ignored:
        region = valid & (gt == spec.id)
        n = int(region.sum())
        counts = np.bincount(p[region], minlength=k + 1)
        out[spec.name] = {
            "source_id": spec.id, "reason": spec.reason, "pixels": n,
            "predicted_counts": {nm: int(c) for nm, c in zip(names, counts)},
            "predicted_fraction": {nm: (round(float(c) / n, 6) if n else None) for nm, c in zip(names, counts)},
        }
    return out


def summarise_ignored(per_image: list[dict[str, dict[str, Any]]], space: LabelSpace) -> dict[str, Any]:
    """Dataset-level summary: pixel-pooled fractions and image-macro mean fractions per ignored label."""
    names = [c.name for c in space.scored] + [OUT_OF_SET]
    roles = {c.name: c.role for c in space.scored}
    out: dict[str, Any] = {}
    for spec in space.ignored:
        rows = [r[spec.name] for r in per_image if r.get(spec.name, {}).get("pixels", 0) > 0]
        tot = sum(r["pixels"] for r in rows)
        pooled = {nm: (round(sum(r["predicted_counts"][nm] for r in rows) / tot, 6) if tot else None) for nm in names}
        macro = {nm: (round(float(np.mean([r["predicted_fraction"][nm] for r in rows])), 6) if rows else None) for nm in names}
        mat = [nm for nm in names if roles.get(nm) == "material"]
        out[spec.name] = {
            "reason": spec.reason, "images_with_region": len(rows), "pixels": int(tot),
            "pooled_fraction": pooled, "image_macro_fraction": macro,
            "pooled_fraction_any_material": round(sum(pooled[m] for m in mat), 6) if tot else None,
            "pooled_fraction_non_material_scored": round(sum(pooled[nm] for nm in names if roles.get(nm) == "non_material_scored"), 6) if tot else None,
            "pooled_fraction_out_of_set": pooled[OUT_OF_SET],
            "interpretation": "descriptive only; no ground truth for these pixels; not false positives",
        }
    return out
