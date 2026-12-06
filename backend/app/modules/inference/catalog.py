"""What can be asked of the inference adapter: contexts, tasks, models, taxonomies.

Creating a model run needs no network call. The mock's declarations come from
the labelled mock fixture (D-027); the real model's come from
``contracts/inference/v1`` (``models.json`` and ``taxonomy.json``, D-046) and
are used by the ``http`` adapter. CORE supports only ``incoming_load``
(after-demolition) inspections for active inference.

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
from typing import Any

from app.modules.inference.contract import ItemResult, ModelSelector, TaskName

FIXTURES = Path(__file__).with_name("mock_fixtures")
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
    samples: tuple[dict[str, Any], ...]  # mock results (fixtures), without media ids


def _load(path: Path) -> ContextSpec:
    raw = json.loads(path.read_text(encoding="utf-8"))
    spec = ContextSpec(
        context=raw["context"],
        inspection_context=raw["inspection_context"],
        tasks=tuple(raw["tasks"]),
        model=ModelSelector(name=raw["model"]["name"], version=raw["model"]["version"]),
        taxonomy_id=raw["taxonomy"]["id"],
        taxonomy_version=raw["taxonomy"]["version"],
        labels=frozenset(raw["taxonomy"]["labels"]),
        samples=tuple(raw["samples"]),
    )
    for sample in spec.samples:  # every fixture must be a valid result in its own taxonomy
        item = ItemResult.model_validate(
            {"media_id": "00000000-0000-0000-0000-000000000000", "status": "ok", **sample}
        )
        labels = {i.label for i in item.instances} | {r.label for r in item.regions}
        if item.composition is not None:
            labels |= {c.label for c in item.composition.components}
        if not labels <= spec.labels:
            raise ValueError(f"{path.name}: labels outside the taxonomy: {labels - spec.labels}")
    return spec


@functools.cache
def mock_catalog() -> dict[str, ContextSpec]:
    """Inspection context → its inference context (mock fixtures)."""
    specs = [_load(p) for p in sorted(FIXTURES.glob("*.json"))]
    return {s.inspection_context: s for s in specs}


def for_inspection(inspection_context: str) -> ContextSpec:
    return mock_catalog()[inspection_context]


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
            samples=(),
        )
    return out


_LEGACY_COMPONENT_SPEC = ContextSpec(
    context="pre_demolition_components",
    inspection_context="pre_demolition",
    tasks=("instance",),
    model=ModelSelector(name="mock", version="mock-components-1"),
    taxonomy_id="mock-components",
    taxonomy_version="mock-0",
    labels=frozenset(
        {"door", "window", "steel_beam", "timber_beam", "radiator", "sanitary_ware", "staircase"}
    ),
    samples=(),
)


def for_legacy_components() -> ContextSpec:
    """Read-only taxonomy lookup for historical pre-demolition records."""
    return _LEGACY_COMPONENT_SPEC


def for_adapter(inspection_context: str, adapter: str) -> ContextSpec | None:
    """What a new run uses. None: no active model supports this inspection context."""
    if inspection_context != "incoming_load":
        return None
    if adapter == "http":
        return live_catalog().get(inspection_context)
    return for_inspection(inspection_context)


def for_taxonomy(taxonomy_id: str, taxonomy_version: str) -> ContextSpec | None:
    for spec in (*mock_catalog().values(), *live_catalog().values(), _LEGACY_COMPONENT_SPEC):
        if (spec.taxonomy_id, spec.taxonomy_version) == (taxonomy_id, taxonomy_version):
            return spec
    return None


def for_context(context: str, source: str = "mock") -> ContextSpec | None:
    specs = live_catalog() if source == "live" else mock_catalog()
    for spec in specs.values():
        if spec.context == context:
            return spec
    return None
