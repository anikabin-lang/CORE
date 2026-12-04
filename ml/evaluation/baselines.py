"""No-learning baselines for semantic segmentation / visible-area composition.

Both baselines are FIT ON TRAINING DATA ONLY:
- `fit()` accepts only `Sample`s whose partition is exactly "train"; anything else raises
  `PartitionLeakageError` before any label is read.
- `predict*()` never receives labels: the majority baseline needs only an output shape, the
  composition baseline returns fixed fractions.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np

from .labels import LabelSpace
from .semseg import OTHER_PRED, _check

TRAIN = "train"


class PartitionLeakageError(RuntimeError):
    pass


@dataclass(frozen=True)
class Sample:
    image_id: str
    partition: str
    gt: np.ndarray
    valid: np.ndarray | None = None


def _train_only(samples: Iterable[Sample]) -> Iterable[Sample]:
    for s in samples:
        if s.partition != TRAIN:
            raise PartitionLeakageError(f"baseline fitting received {s.image_id!r} from partition {s.partition!r}; only 'train' is allowed")
        yield s


def _material_counts(space: LabelSpace, s: Sample) -> np.ndarray:
    gt, _, valid = _check(s.gt, None, s.valid)
    mats = space.materials
    max_id = max(c.id for c in space.classes)
    lut = np.full(max_id + 1, len(mats), dtype=np.int64)
    for i, c in enumerate(mats):
        lut[c.id] = i
    m = np.where(gt > max_id, len(mats), lut[np.clip(gt, 0, max_id)])[valid]
    return np.bincount(m[m < len(mats)], minlength=len(mats)).astype(np.int64)


def _fingerprint(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:16]


class MajorityClassBaseline:
    """Predicts the single most frequent MATERIAL class (by training pixels) everywhere.

    Restricted to material classes: in CDW-Seg the skip bin (non-material) is the largest scored
    class, and predicting `container` everywhere would be a meaningless baseline. Ties -> lowest id.
    """

    def __init__(self, space: LabelSpace) -> None:
        self.space = space
        self.class_id: int | None = None
        self.provenance: dict[str, Any] = {}

    def fit(self, samples: Iterable[Sample]) -> "MajorityClassBaseline":
        total = np.zeros(len(self.space.materials), dtype=np.int64)
        ids = []
        for s in _train_only(samples):
            total += _material_counts(self.space, s)
            ids.append(s.image_id)
        if total.sum() == 0:
            raise ValueError("no material pixels in training samples")
        best = int(np.argmax(total))  # argmax returns the first (lowest id) on ties
        self.class_id = self.space.materials[best].id
        self.provenance = {"fit_partition": TRAIN, "train_images": len(ids), "train_ids_sha256_16": _fingerprint(ids),
                           "material_pixel_counts": {c.name: int(n) for c, n in zip(self.space.materials, total)},
                           "chosen": self.space.materials[best].name}
        return self

    def predict(self, shape: tuple[int, int]) -> np.ndarray:
        if self.class_id is None:
            raise RuntimeError("fit() first")
        return np.full(shape, self.class_id, dtype=np.int64)


class TrainingCompositionBaseline:
    """Predicts the image-macro mean of per-image material visible-area fractions on training data.

    Training images with no material pixels are skipped (counted). `other_pred` is always 0.
    Produces fractions only; it has no mask, so semantic metrics are not applicable.
    """

    def __init__(self, space: LabelSpace) -> None:
        self.space = space
        self.fractions: dict[str, float] | None = None
        self.provenance: dict[str, Any] = {}

    def fit(self, samples: Iterable[Sample]) -> "TrainingCompositionBaseline":
        per_image = []
        ids, skipped = [], []
        for s in _train_only(samples):
            c = _material_counts(self.space, s)
            if c.sum() == 0:
                skipped.append(s.image_id)
                continue
            per_image.append(c / c.sum())
            ids.append(s.image_id)
        if not per_image:
            raise ValueError("no training image has material pixels")
        mean = np.mean(np.stack(per_image), axis=0)
        mean = mean / mean.sum()
        self.fractions = {c.name: float(v) for c, v in zip(self.space.materials, mean)}
        self.fractions[OTHER_PRED] = 0.0
        self.provenance = {"fit_partition": TRAIN, "train_images_used": len(ids), "train_images_skipped_no_material": len(skipped),
                           "train_ids_sha256_16": _fingerprint(ids), "aggregation": "image_macro_mean"}
        return self

    def predict_fractions(self) -> dict[str, float]:
        if self.fractions is None:
            raise RuntimeError("fit() first")
        return dict(self.fractions)
