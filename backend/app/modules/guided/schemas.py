"""API shapes for guided project and inspection creation (UX-2)."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.modules.common import LongText, Name, ShortText, Strict
from app.modules.inspections.schemas import InspectionContext, InspectionOut
from app.modules.loads.schemas import WeighbridgeCreate

WorkflowType = Literal["before_demolition", "after_demolition"]


class GuidedInspectionCreate(Strict):
    """Minimal onboarding payload: creates a project/hierarchy or attaches to an existing one."""

    workflow_type: WorkflowType
    project_id: uuid.UUID | None = None
    project_name: Name | None = None
    location: LongText | None = None
    site_id: uuid.UUID | None = None
    building_name: Name | None = None
    load_reference: ShortText | None = None
    vehicle_registration: Annotated[str, Field(min_length=1, max_length=50)] | None = None
    weighbridge: WeighbridgeCreate | None = None
    level: ShortText | None = None
    zone_or_room: Name | None = None
    location_note: LongText | None = None

    @model_validator(mode="after")
    def _validate_workflow(self) -> Self:
        if self.project_id is None:
            if self.project_name is None:
                raise ValueError("project_name is required when creating a new project")
            if self.site_id is None and self.location is None:
                raise ValueError("location is required when creating a new site")
        if self.workflow_type == "before_demolition":
            if (
                self.weighbridge is not None
                or self.load_reference is not None
                or self.vehicle_registration is not None
            ):
                raise ValueError("load and weighbridge fields apply only to after_demolition")
        else:
            if self.building_name is not None:
                raise ValueError("building_name applies only to before_demolition")
            if self.weighbridge is not None and self.weighbridge.supersedes_id is not None:
                raise ValueError("a new load's ticket cannot supersede anything")
        return self


class GuidedInspectionOut(BaseModel):
    inspection_id: uuid.UUID
    workflow_type: WorkflowType
    context: InspectionContext
    site_id: uuid.UUID
    project_id: uuid.UUID
    building_id: uuid.UUID | None
    survey_id: uuid.UUID | None
    load_id: uuid.UUID | None
    weighbridge_id: uuid.UUID | None
    inspection: InspectionOut
