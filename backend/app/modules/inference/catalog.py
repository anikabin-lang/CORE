"""What can be asked of the inference adapter: contexts, tasks, models, taxonomies.

Creating a model run needs no network call. The model's declarations come from
``contracts/inference/v1`` (``models.json`` and ``taxonomy.json``, D-046). CORE
supports only ``incoming_load`` (after-demolition) inspections for active
inference.

=================  ===========================  ======================
Inspection         Inference context            Tasks
=================  ===========================  ======================
incoming_load      incoming_load_materials      region, composition
=================  ===========================  ======================
"""

from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from pathlib import Path

from app.modules.inference.contract import ModelSelector, TaskName

CONTRACT = Path(__file__).resolve().parents[4] / "contracts" / "inference" / "v1"


@dataclass(frozen=True, slots=True)
class ContextSpec:
    context: str
    inspection_context: str
    tasks: tuple[TaskName, ...]
    model: ModelSelector
    taxonomy_id: str
    taxonomy_version: str
    labels: frozenset[str]


@functools.cache
def live_catalog() -> dict[str, ContextSpec]:
    """Inspection context → what the real inference service declares."""
    declared = json.loads((CONTRACT / "models.json").read_text(encoding="utf-8"))["models"]
    taxonomy = json.loads((CONTRACT / "taxonomy.json").read_text(encoding="utf-8"))
    out = {}
    for m in declared:
        if (m["taxonomy"]["id"], m["taxonomy"]["version"]) != (taxonomy["id"], taxonomy["version"]):
            raise ValueError("models.json names a taxonomy that taxonomy.json does not define")
        out[m["inspection_context"]] = ContextSpec(
            context=m["context"],
            inspection_context=m["inspection_context"],
            tasks=tuple(m["tasks"]),
            model=ModelSelector(name=m["model"]["name"], version=m["model"]["version"]),
            taxonomy_id=taxonomy["id"],
            taxonomy_version=taxonomy["version"],
            labels=frozenset(c["code"] for c in taxonomy["classes"]),
        )
    return out


_LEGACY_COMPONENT_SPEC = ContextSpec(
    context="pre_demolition_components",
    inspection_context="pre_demolition",
    tasks=("instance",),
    model=ModelSelector(name="manual", version="1"),
    taxonomy_id="component-categories",
    taxonomy_version="1",
    labels=frozenset(
        {"door", "window", "steel_beam", "timber_beam", "radiator", "sanitary_ware", "staircase"}
    ),
)


def for_legacy_components() -> ContextSpec:
    """Read-only taxonomy lookup for historical pre-demolition records."""
    return _LEGACY_COMPONENT_SPEC


def for_inspection(inspection_context: str) -> ContextSpec | None:
    """What a new run uses. None: no active model supports this inspection context."""
    if inspection_context != "incoming_load":
        return None
    return live_catalog().get(inspection_context)


def for_taxonomy(taxonomy_id: str, taxonomy_version: str) -> ContextSpec | None:
    for spec in (*live_catalog().values(), _LEGACY_COMPONENT_SPEC):
        if (spec.taxonomy_id, spec.taxonomy_version) == (taxonomy_id, taxonomy_version):
            return spec
    return None


def for_context(context: str) -> ContextSpec | None:
    for spec in live_catalog().values():
        if spec.context == context:
            return spec
    return None
