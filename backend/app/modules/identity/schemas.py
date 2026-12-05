"""API shapes for authentication, the current user, members and invitations.

No schema carries a password hash, a token hash, a session ID or
``is_platform_admin``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.security import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH, validate_new_password
from app.modules.identity.permissions import Role

EmailInput = Annotated[str, StringConstraints(min_length=3, max_length=320)]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
OrganizationKind = Literal["recovery_facility", "contractor", "developer", "other"]
# Login accepts any length up to the maximum (old passwords must keep working);
# new passwords must meet the minimum and cannot be whitespace only.
LoginPassword = Annotated[str, StringConstraints(min_length=1, max_length=PASSWORD_MAX_LENGTH)]
NewPassword = Annotated[
    str,
    StringConstraints(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH),
    AfterValidator(validate_new_password),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(_Strict):
    email: EmailInput
    password: LoginPassword


class RegisterRequest(_Strict):
    full_name: DisplayName
    email: EmailInput
    password: NewPassword
    organization_name: DisplayName
    organization_kind: OrganizationKind = "recovery_facility"


class AuthOptionsResponse(BaseModel):
    public_registration_enabled: bool


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str


class MembershipOut(BaseModel):
    membership_id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    organization_slug: str
    role: Role


class MeResponse(BaseModel):
    user: UserOut
    memberships: list[MembershipOut]


class SessionResponse(MeResponse):
    """Returned by login and invitation acceptance. ``csrf_token`` goes in
    ``X-CSRF-Token`` on every unsafe request (it is also in the CSRF cookie)."""

    csrf_token: str


class CsrfResponse(BaseModel):
    csrf_token: str


class OrganizationOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    kind: str
    created_at: datetime


class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role
    status: str
    created_at: datetime


class MemberUpdate(_Strict):
    role: Role


class InvitationCreate(_Strict):
    email: EmailInput
    role: Role
    display_name: DisplayName | None = None


class InvitationOut(BaseModel):
    """An invitation as the inviting organisation sees it. Never includes the token."""

    id: uuid.UUID
    membership_id: uuid.UUID
    email: str
    role: Role
    created_at: datetime
    expires_at: datetime
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None


class InvitationAccept(_Strict):
    token: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    # Required when the invited user has no password yet; ignored otherwise.
    password: NewPassword | None = None
    display_name: DisplayName | None = None


class Problem(BaseModel):
    """RFC 9457 Problem Details (documentation only)."""

    type: str
    title: str
    status: int
    detail: str | None = None
    code: str | None = None
    request_id: str | None = Field(default=None)
