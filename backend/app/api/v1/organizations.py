"""Organisation, members and invitations: /api/v1/orgs/{org_id}/…

Each endpoint declares one permission. ``require`` resolves the caller's
active membership (404 if none) and checks the permission (403) before any
tenant transaction is opened.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from app.api.deps import Identity, require
from app.core.request_context import request_id_from_scope
from app.core.tenancy import TenantContext
from app.modules.identity.permissions import Permission
from app.modules.identity.schemas import (
    InvitationCreate,
    InvitationOut,
    MemberOut,
    MemberUpdate,
    OrganizationOut,
)

router = APIRouter(prefix="/orgs/{org_id}", tags=["organizations"])

CanRead = Annotated[TenantContext, Depends(require(Permission.ORG_READ))]
CanManageMembers = Annotated[TenantContext, Depends(require(Permission.MEMBERS_MANAGE))]


@router.get("", summary="The organisation")
async def get_organization(ctx: CanRead, identity: Identity) -> OrganizationOut:
    return await identity.get_organization(ctx)


@router.get("/members", summary="Members of the organisation")
async def list_members(ctx: CanRead, identity: Identity) -> list[MemberOut]:
    return await identity.list_members(ctx)


@router.patch(
    "/members/{membership_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Change role"
)
async def change_member_role(
    membership_id: uuid.UUID,
    body: MemberUpdate,
    ctx: CanManageMembers,
    identity: Identity,
    request: Request,
) -> None:
    await identity.change_role(ctx, membership_id, body.role, request_id_from_scope(request.scope))


@router.delete(
    "/members/{membership_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Revoke member"
)
async def revoke_member(
    membership_id: uuid.UUID, ctx: CanManageMembers, identity: Identity, request: Request
) -> None:
    await identity.revoke_member(ctx, membership_id, request_id_from_scope(request.scope))


@router.get("/invitations", summary="Invitations of the organisation")
async def list_invitations(ctx: CanManageMembers, identity: Identity) -> list[InvitationOut]:
    return await identity.list_invitations(ctx)


@router.post("/invitations", status_code=status.HTTP_201_CREATED, summary="Invite someone by email")
async def create_invitation(
    body: InvitationCreate, ctx: CanManageMembers, identity: Identity, request: Request
) -> InvitationOut:
    return await identity.create_invitation(
        ctx,
        email=body.email,
        role=body.role,
        display_name=body.display_name,
        request_id=request_id_from_scope(request.scope),
    )


@router.post(
    "/invitations/{invitation_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke an open invitation",
)
async def revoke_invitation(
    invitation_id: uuid.UUID, ctx: CanManageMembers, identity: Identity, request: Request
) -> None:
    await identity.revoke_invitation(ctx, invitation_id, request_id_from_scope(request.scope))
