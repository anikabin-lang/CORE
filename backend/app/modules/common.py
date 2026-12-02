"""Shapes shared by the operational modules."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.errors import ValidationFailed


class Strict(BaseModel):
    """Request bodies reject unknown fields."""

    model_config = ConfigDict(extra="forbid")


def _text(max_length: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


# Trimmed, non-empty text up to the given length.
Name = Annotated[str, _text(200)]
ShortText = Annotated[str, _text(100)]
MediumText = Annotated[str, _text(300)]
LongText = Annotated[str, _text(1000)]
Notes = Annotated[str, _text(4000)]

# D-019: where a reported value came from.
ValueBasis = Literal["predicted", "reviewed", "measured", "declared"]


def unknown_reference(field: str, what: str) -> ValidationFailed:
    """A referenced id that does not exist in this organisation (422, not 404:
    the URL itself was found)."""
    return ValidationFailed(
        f"The {what} was not found in this organisation.",
        errors=[{"field": field, "message": f"unknown {what}"}],
    )
