"""Label space for semantic-segmentation evaluation.

Every integer id that can appear in a ground-truth map is declared with a role:

    material              scored; included in material mIoU and in visible-area composition
    non_material_scored   scored in the confusion matrix (so painting it as a material is penalised)
                          but excluded from material mIoU and from the composition denominator
    ignore                never scored (e.g. unlabelled pixels, unresolved source labels); `reason` says why

Any ground-truth value NOT declared is "unmapped": excluded from scoring and counted, never dropped
silently. Any predicted value that is not a scored id is counted in an `out_of_set` column, i.e. it is
an error for the ground-truth class of that pixel.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Literal

import numpy as np

Role = Literal["material", "non_material_scored", "ignore"]
ROLES = ("material", "non_material_scored", "ignore")


@dataclass(frozen=True)
class ClassSpec:
    id: int
    name: str
    role: Role
    reason: str = ""  # e.g. "unlabelled", "unresolved mapping"

    def __post_init__(self) -> None:
        if self.role not in ROLES:
            raise ValueError(f"unknown role {self.role!r} for class {self.name!r}")
        if self.id < 0:
            raise ValueError("class ids must be non-negative integers")


@dataclass(frozen=True)
class LabelSpace:
    classes: tuple[ClassSpec, ...]
    version: str = "unversioned"
    _by_id: dict = field(default=None, init=False, repr=False, compare=False)  # type: ignore[assignment]

    def __post_init__(self) -> None:
        ids = [c.id for c in self.classes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate class ids in label space")
        names = [c.name for c in self.classes]
        if len(names) != len(set(names)):
            raise ValueError("duplicate class names in label space")
        if not any(c.role == "material" for c in self.classes):
            raise ValueError("label space needs at least one material class")
        object.__setattr__(self, "_by_id", {c.id: c for c in self.classes})

    @classmethod
    def from_specs(cls, specs: Iterable[tuple[int, str, Role] | tuple[int, str, Role, str]], version: str = "unversioned") -> "LabelSpace":
        return cls(tuple(ClassSpec(*s) for s in specs), version)

    # --- views (sorted by id for determinism)
    @property
    def scored(self) -> tuple[ClassSpec, ...]:
        return tuple(sorted((c for c in self.classes if c.role != "ignore"), key=lambda c: c.id))

    @property
    def materials(self) -> tuple[ClassSpec, ...]:
        return tuple(sorted((c for c in self.classes if c.role == "material"), key=lambda c: c.id))

    @property
    def ignored(self) -> tuple[ClassSpec, ...]:
        return tuple(sorted((c for c in self.classes if c.role == "ignore"), key=lambda c: c.id))

    def get(self, class_id: int) -> ClassSpec | None:
        return self._by_id.get(int(class_id))

    def index_lut(self, max_value: int) -> np.ndarray:
        """Lookup table: raw id -> scored index (0..K-1), K for not-scored (ignore/unmapped)."""
        k = len(self.scored)
        lut = np.full(max_value + 1, k, dtype=np.int64)
        for i, c in enumerate(self.scored):
            if c.id <= max_value:
                lut[c.id] = i
        return lut

    def describe(self) -> dict:
        return {
            "version": self.version,
            "material": [c.name for c in self.materials],
            "non_material_scored": [c.name for c in self.scored if c.role == "non_material_scored"],
            "ignored": {c.name: c.reason or "ignore" for c in self.ignored},
        }


def label_space_from_mapping(mapping: dict, source_index: dict[str, int], version: str | None = None) -> LabelSpace:
    """Build a label space from a datasets/mappings/*.yaml dict without reinterpreting labels.

    source_index: source label -> integer id used in the ground-truth maps (e.g. VOC palette index).
    Rules: one_to_one / lossy -> material (named by core_candidate); ignore with ignore_container ->
    non_material_scored; ignore with any other candidate -> ignore; unresolved -> ignore (reason kept).
    Source labels present in `source_index` but absent from the mapping raise an error.
    """
    by_label = {l["source_label"]: l for l in mapping.get("labels", [])}
    specs: list[ClassSpec] = []
    for label, idx in sorted(source_index.items(), key=lambda kv: kv[1]):
        m = by_label.get(label)
        if m is None:
            raise ValueError(f"source label {label!r} has no entry in the mapping file")
        mt, cand = m.get("mapping_type"), m.get("core_candidate")
        if mt == "unresolved" or not cand:
            specs.append(ClassSpec(idx, label, "ignore", "unresolved mapping"))
        elif mt == "ignore":
            role: Role = "non_material_scored" if cand == "ignore_container" else "ignore"
            specs.append(ClassSpec(idx, cand if role != "ignore" else label, role, "" if role != "ignore" else cand))
        else:
            specs.append(ClassSpec(idx, cand, "material"))
    return LabelSpace(tuple(specs), version or mapping.get("candidates_version", "unversioned"))
