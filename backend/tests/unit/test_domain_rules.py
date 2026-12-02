"""State machines (every from -> to pair) and weighbridge input rules."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from itertools import product
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.errors import Conflict
from app.modules import lifecycle
from app.modules.loads.schemas import LoadCreate, OriginIn, WeighbridgeCreate

# The documented machines (DATA_FLOW.md §4.6), written out independently.
EXPECTED: dict[str, tuple[dict[str, frozenset[str]], set[tuple[str, str]]]] = {
    "project": (
        dict(lifecycle.PROJECT),
        {
            ("planned", "active"),
            ("planned", "archived"),
            ("active", "completed"),
            ("active", "archived"),
            ("completed", "archived"),
        },
    ),
    "survey": (
        dict(lifecycle.SURVEY),
        {("draft", "in_progress"), ("in_progress", "completed")},
    ),
    "load": (
        dict(lifecycle.LOAD),
        {
            ("received", "inspecting"),
            ("received", "accepted"),
            ("received", "rejected"),
            ("inspecting", "reviewed"),
            ("inspecting", "accepted"),
            ("inspecting", "rejected"),
            ("reviewed", "inspecting"),
            ("reviewed", "accepted"),
            ("reviewed", "rejected"),
        },
    ),
    "inspection": (
        dict(lifecycle.INSPECTION),
        {("open", "completed"), ("open", "void")},
    ),
}
STATES = {
    "project": ["planned", "active", "completed", "archived"],
    "survey": ["draft", "in_progress", "completed"],
    "load": ["received", "inspecting", "reviewed", "accepted", "rejected"],
    "inspection": ["open", "completed", "void"],
}
CASES = [
    (name, current, target)
    for name, states in STATES.items()
    for current, target in product(states, states)
]


@pytest.mark.parametrize(("machine", "current", "target"), CASES)
def test_every_transition_pair(machine: str, current: str, target: str) -> None:
    table, allowed = EXPECTED[machine]
    assert set(table) == set(STATES[machine])
    expected = (current, target) in allowed
    assert lifecycle.can_move(table, current, target) is expected
    if expected:
        lifecycle.check_move(table, machine, current, target)
    else:
        with pytest.raises(Conflict):
            lifecycle.check_move(table, machine, current, target)


def test_parent_states_that_accept_children() -> None:
    assert {"planned", "active"} == lifecycle.PROJECT_ACCEPTS_CHILDREN
    assert {"draft", "in_progress"} == lifecycle.SURVEY_ACCEPTS_INSPECTIONS
    assert {"received", "inspecting", "reviewed"} == lifecycle.LOAD_ACCEPTS_INSPECTIONS
    assert {"open"} == lifecycle.INSPECTION_ACCEPTS_MEDIA


NOW = datetime(2026, 12, 3, 10, 0, tzinfo=UTC)


def ticket(**values: Any) -> WeighbridgeCreate:
    return WeighbridgeCreate.model_validate({"measured_at": NOW, "unit": "kg", **values})


def test_net_only_ticket() -> None:
    assert ticket(net="8200").kilograms() == (None, None, Decimal(8200))


def test_gross_and_tare_compute_net() -> None:
    assert ticket(gross="20000", tare="11800").kilograms() == (
        Decimal(20000),
        Decimal(11800),
        Decimal(8200),
    )


def test_tonnes_convert_to_kilograms() -> None:
    gross, tare, net = ticket(unit="t", gross="20.05", tare="11.8").kilograms()
    assert (gross, tare, net) == (Decimal("20050"), Decimal("11800"), Decimal("8250"))


@pytest.mark.parametrize(
    "values",
    [
        {},  # nothing weighed
        {"gross": "20000"},  # gross without tare
        {"tare": "11800", "net": "8200"},  # tare without gross
        {"gross": "11800", "tare": "20000"},  # tare above gross
        {"gross": "20000", "tare": "11800", "net": "8000"},  # inconsistent net
        {"net": "0"},
        {"net": "-5"},
        {"net": "1.0001"},  # more than gram precision in kg
        {"net": "1000000000"},  # beyond numeric(12,3)
        {"unit": "lb", "net": "10"},
        {"net": "10", "supersedes_id": "01938c3e-0000-7000-8000-000000000000"},  # no reason
        {"net": "10", "correction_reason": "no target"},
        {"net": "10", "measured_at": "2026-12-03T10:00:00"},  # no time zone
    ],
)
def test_invalid_tickets(values: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        ticket(**values)


def test_weights_serialise_as_strings() -> None:
    """Decimals keep their precision in JSON (D-024)."""
    from app.modules.loads.schemas import WeighbridgeOut

    out = WeighbridgeOut.model_validate(
        {
            "id": "01938c3e-0000-7000-8000-000000000001",
            "load_id": "01938c3e-0000-7000-8000-000000000002",
            "gross_kg": None,
            "tare_kg": None,
            "net_kg": Decimal("8200.125"),
            "entered_unit": "kg",
            "ticket_reference": None,
            "measured_at": NOW,
            "source": "manual",
            "supersedes_id": None,
            "superseded_by_id": None,
            "is_current": True,
            "correction_reason": None,
            "recorded_by": None,
            "created_at": NOW,
        }
    )
    body = out.model_dump(mode="json")
    assert body["net_kg"] == "8200.125"
    assert body["value_basis"] == "measured"


@pytest.mark.parametrize(
    ("kind", "project"), [("own_project", False), ("external", True), ("unknown", True)]
)
def test_origin_project_only_for_own_project(kind: str, project: bool) -> None:
    with pytest.raises(ValidationError):
        OriginIn.model_validate(
            {
                "kind": kind,
                "project_id": "01938c3e-0000-7000-8000-000000000003" if project else None,
            }
        )


def test_new_load_ticket_cannot_be_a_correction() -> None:
    with pytest.raises(ValidationError):
        LoadCreate.model_validate(
            {
                "site_id": "01938c3e-0000-7000-8000-000000000004",
                "reference": "T-1",
                "weighbridge": {
                    "unit": "kg",
                    "net": "1",
                    "measured_at": NOW.isoformat(),
                    "supersedes_id": "01938c3e-0000-7000-8000-000000000005",
                    "correction_reason": "x",
                },
            }
        )


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        LoadCreate.model_validate(
            {
                "site_id": "01938c3e-0000-7000-8000-000000000004",
                "reference": "T-1",
                "organization_id": "x",
            }
        )
