"""State machines of the operational records (DATA_FLOW.md §4.6).

Each machine is a table of allowed ``from -> to`` moves. Anything not listed
is refused with 409. Terminal states have no moves. Side effects (a first
inspection starting a survey or a load) are applied by the services and
documented in DATA_FLOW.md.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.core.errors import Conflict

PROJECT: Mapping[str, frozenset[str]] = {
    "planned": frozenset({"active", "archived"}),
    "active": frozenset({"completed", "archived"}),
    "completed": frozenset({"archived"}),
    "archived": frozenset(),
}

SURVEY: Mapping[str, frozenset[str]] = {
    "draft": frozenset({"in_progress"}),
    "in_progress": frozenset({"completed"}),
    "completed": frozenset(),
}

LOAD: Mapping[str, frozenset[str]] = {
    "received": frozenset({"inspecting", "accepted", "rejected"}),
    "inspecting": frozenset({"reviewed", "accepted", "rejected"}),
    "reviewed": frozenset({"inspecting", "accepted", "rejected"}),
    "accepted": frozenset(),
    "rejected": frozenset(),
}

INSPECTION: Mapping[str, frozenset[str]] = {
    "open": frozenset({"completed", "void"}),
    "completed": frozenset(),
    "void": frozenset(),
}

# Parent states that accept new children.
PROJECT_ACCEPTS_CHILDREN = frozenset({"planned", "active"})  # buildings, surveys
SURVEY_ACCEPTS_INSPECTIONS = frozenset({"draft", "in_progress"})
LOAD_ACCEPTS_INSPECTIONS = frozenset({"received", "inspecting", "reviewed"})
INSPECTION_ACCEPTS_MEDIA = frozenset({"open"})  # also enforced by a database trigger


def can_move(machine: Mapping[str, frozenset[str]], current: str, target: str) -> bool:
    return target in machine.get(current, frozenset())


def check_move(machine: Mapping[str, frozenset[str]], what: str, current: str, target: str) -> None:
    if not can_move(machine, current, target):
        raise Conflict(f"A {what} cannot move from '{current}' to '{target}'.")
