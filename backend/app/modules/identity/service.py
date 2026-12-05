"""Identity services: login, sessions, membership resolution, members, invitations.

Authentication answers *who* the caller is (a valid, unexpired session).
Authorisation answers *what* they may do (an active membership whose role
grants the permission), and is resolved on every request.

Security properties kept here (AUTH_AND_ACCESS_CONTROL.md §4, D-023):

* Login does exactly one Argon2id verification on every path and answers every
  failure the same way (``invalid_credentials``), including unknown e-mail,
  no password yet and disabled accounts.
* Attempts are counted before verification, in their own committed
  transaction, per account and per client IP. Over the limit: 429 for
  everyone, whatever the password.
* Sessions: 256-bit random tokens; only their SHA-256 is stored. Idle and
  absolute expiry are checked in SQL. Login and invitation acceptance always
  issue a fresh session (the presented one is deleted).
* Invitations: tokens reach the invitee only through the e-mail adapter.
  Acceptance finds the invitation through a token-scoped RLS policy, takes the
  organisation from that row, locks it, and re-checks it before changing
  anything. A password can only be set when the account has none.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.db import Database
from app.core.db_errors import constraint_name
from app.core.email import EmailDeliveryUnavailable, EmailMessage, EmailSender
from app.core.errors import (
    AppError,
    Conflict,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    ValidationFailed,
)
from app.core.logging import get_logger
from app.core.security import (
    InvalidEmailError,
    PasswordHashing,
    is_token_shaped,
    new_token,
    normalize_email,
    organization_slug_from_name,
    token_hash,
)
from app.core.tenancy import (
    TenantContext,
    global_session,
    identity_session,
    invitation_token_session,
    set_tenant_context,
    tenant_session,
)
from app.modules.identity import repository as repo
from app.modules.identity.permissions import Permission, Role, has_permission
from app.modules.identity.schemas import (
    InvitationOut,
    MemberOut,
    MembershipOut,
    MeResponse,
    OrganizationOut,
    UserOut,
)

log = get_logger("app.identity")


# ------------------------------------------------------------------ errors


class InvalidCredentials(NotAuthenticated):
    code = "invalid_credentials"


class TooManyAttempts(AppError):
    status = 429
    code = "too_many_attempts"
    title = "Too Many Requests"


class InvitationInvalid(AppError):
    status = 400
    code = "invitation_invalid"
    title = "Bad Request"


class InvitationRequiresLogin(NotAuthenticated):
    code = "invitation_requires_login"


class EmailUnavailable(AppError):
    status = 503
    code = "email_unavailable"
    title = "Service Unavailable"


INVALID_CREDENTIALS_DETAIL = "The email address or password is incorrect."
REGISTRATION_CONFLICT_DETAIL = (
    "Registration could not be completed. If you already have an account, please sign in."
)
INVITATION_INVALID_DETAIL = "This invitation is invalid, has expired or has already been used."
# Membership is resolved before any tenant context; every failure looks the same.
ORG_NOT_FOUND_DETAIL = "Organization not found."
_MAX_SLUG_ATTEMPTS = 5


# --------------------------------------------------------------- values


@dataclass(frozen=True)
class ClientInfo:
    ip: str | None
    user_agent: str | None
    request_id: str | None


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: uuid.UUID
    email: str
    display_name: str
    session_id: uuid.UUID
    session_token: str  # in memory only; needed to derive the CSRF token


@dataclass(frozen=True)
class IssuedSession:
    token: str
    user_id: uuid.UUID


def token_hash_text(value: str) -> bytes:
    """SHA-256 of an arbitrary string (throttle keys: no raw e-mail or IP stored)."""
    return hashlib.sha256(value.encode("utf-8")).digest()


def _changes(**values: Any) -> str:
    return json.dumps({k: v for k, v in values.items() if v is not None}, default=str)


# --------------------------------------------------------------- service


class IdentityService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        passwords: PasswordHashing,
        email: EmailSender,
    ) -> None:
        self.db = db
        self.settings = settings
        self.passwords = passwords
        self.email = email

    # ------------------------------------------------------------- login

    async def _check_throttle(
        self,
        keys: list[tuple[bytes, str, int]],
        *,
        window_s: int,
        event: str,
        detail: str,
        client: ClientInfo,
    ) -> None:
        """Count an attempt in its own committed transaction; raise 429 if over a limit."""
        retry_after = 0.0
        async with global_session(self.db) as session:
            for key, scope, limit in keys:
                attempts, remaining = await repo.throttle_hit(
                    session, key_hash=key, scope=scope, window_s=window_s
                )
                if attempts > limit:
                    retry_after = max(retry_after, remaining)
            await repo.throttle_cleanup(session, window_s)
        if retry_after > 0:
            await self._auth_event(event, None, client)
            raise TooManyAttempts(
                detail,
                headers={"Retry-After": str(max(1, int(retry_after + 0.999)))},
            )

    async def _count_attempt(self, email_key: str, client: ClientInfo) -> None:
        s = self.settings
        keys = [
            (token_hash_text(f"account:{email_key}"), "account", s.login_max_attempts_per_account)
        ]
        if client.ip is not None:
            keys.append((token_hash_text(f"ip:{client.ip}"), "ip", s.login_max_attempts_per_ip))
        await self._check_throttle(
            keys,
            window_s=s.login_window_s,
            event="login_throttled",
            detail="Too many sign-in attempts. Try again later.",
            client=client,
        )

    async def _count_register_attempt(self, email_key: str, client: ClientInfo) -> None:
        s = self.settings
        keys = [
            (
                token_hash_text(f"register_email:{email_key}"),
                "register_email",
                s.register_max_attempts_per_email,
            )
        ]
        if client.ip is not None:
            keys.append(
                (
                    token_hash_text(f"register_ip:{client.ip}"),
                    "register_ip",
                    s.register_max_attempts_per_ip,
                )
            )
        await self._check_throttle(
            keys,
            window_s=s.register_window_s,
            event="register_throttled",
            detail="Too many registration attempts. Try again later.",
            client=client,
        )

    async def _auth_event(self, event: str, user_id: uuid.UUID | None, client: ClientInfo) -> None:
        async with global_session(self.db) as session:
            await repo.insert_auth_event(
                session,
                event=event,
                user_id=user_id,
                ip=client.ip,
                user_agent=client.user_agent,
                request_id=client.request_id,
            )

    async def register(
        self,
        *,
        full_name: str,
        email: str,
        password: str,
        organization_name: str,
        organization_kind: str,
        client: ClientInfo,
        presented_token: str | None,
    ) -> IssuedSession:
        """Register a user, new organisation, active org_admin membership and session."""
        if not self.settings.public_registration_enabled:
            raise NotFound("Not found.")
        try:
            normalized = normalize_email(email)
        except InvalidEmailError:
            raise ValidationFailed(
                "Enter a valid email address.",
                errors=[{"field": "email", "message": "Enter a valid email address."}],
            ) from None

        await self._count_register_attempt(normalized, client)
        password_hash = await self.passwords.hash(password)

        for _ in range(_MAX_SLUG_ATTEMPTS):
            org_id = uuid.uuid7()
            slug = organization_slug_from_name(organization_name)
            try:
                async with tenant_session(self.db, TenantContext(org_id=org_id)) as session:
                    user_id = await repo.insert_registered_user(
                        session,
                        email=normalized,
                        display_name=full_name,
                        password_hash=password_hash,
                    )
                    await repo.insert_organization(
                        session,
                        org_id=org_id,
                        name=organization_name,
                        slug=slug,
                        kind=organization_kind,
                    )
                    await set_tenant_context(
                        session, TenantContext(org_id=org_id, user_id=user_id, role=Role.ORG_ADMIN)
                    )
                    membership_id = await repo.insert_membership(
                        session,
                        org_id=org_id,
                        user_id=user_id,
                        role=Role.ORG_ADMIN,
                        status="active",
                        invited_by=None,
                    )
                    await repo.insert_audit_event(
                        session,
                        org_id=org_id,
                        actor_user_id=user_id,
                        action="organization.created",
                        entity_type="organization",
                        entity_id=org_id,
                        changes=_changes(
                            slug=slug, kind=organization_kind, source="self_registration"
                        ),
                        request_id=client.request_id,
                    )
                    await repo.insert_audit_event(
                        session,
                        org_id=org_id,
                        actor_user_id=user_id,
                        action="membership.activated",
                        entity_type="membership",
                        entity_id=membership_id,
                        changes=_changes(role=str(Role.ORG_ADMIN), source="self_registration"),
                        request_id=client.request_id,
                    )
                    issued = await self._issue_session(session, user_id, client, presented_token)
                    await repo.insert_auth_event(
                        session,
                        event="register_succeeded",
                        user_id=user_id,
                        ip=client.ip,
                        user_agent=client.user_agent,
                        request_id=client.request_id,
                    )
                log.info("auth.register_succeeded", user_id=str(user_id), org_id=str(org_id))
                return issued
            except IntegrityError as exc:
                cname = constraint_name(exc)
                if cname == "organization_slug_key":
                    continue
                if cname == "user_email_key":
                    await self._auth_event("register_failed", None, client)
                    raise Conflict(REGISTRATION_CONFLICT_DETAIL) from None
                raise

        raise Conflict("Could not allocate a unique organisation identifier. Try again.")

    async def login(
        self, email: str, password: str, client: ClientInfo, presented_token: str | None
    ) -> IssuedSession:
        try:
            normalized: str | None = normalize_email(email)
        except InvalidEmailError:
            normalized = None
        # Unparseable addresses are throttled under their raw (lower-cased) form.
        await self._count_attempt(normalized or email.strip().lower(), client)

        user = None
        if normalized is not None:
            async with global_session(self.db) as session:
                user = await repo.find_user_by_email(session, normalized)
        password_hash = user.password_hash if user is not None else None
        verified = await self.passwords.verify(password_hash, password)
        if user is None or not verified or user.disabled_at is not None:
            await self._auth_event("login_failed", user.id if user is not None else None, client)
            raise InvalidCredentials(INVALID_CREDENTIALS_DETAIL)

        new_hash = (
            await self.passwords.hash(password)
            if self.passwords.needs_rehash(user.password_hash)
            else None
        )
        assert normalized is not None
        async with global_session(self.db) as session:
            if new_hash is not None:
                await repo.replace_password_hash(session, user.id, new_hash)
            await repo.record_login(session, user.id)
            await repo.throttle_reset(session, token_hash_text(f"account:{normalized}"))
            issued = await self._issue_session(session, user.id, client, presented_token)
            await repo.insert_auth_event(
                session,
                event="login_succeeded",
                user_id=user.id,
                ip=client.ip,
                user_agent=client.user_agent,
                request_id=client.request_id,
            )
        log.info("auth.login_succeeded", user_id=str(user.id))
        return issued

    async def _issue_session(
        self,
        session: Any,
        user_id: uuid.UUID,
        client: ClientInfo,
        presented_token: str | None,
    ) -> IssuedSession:
        """Create a fresh session; delete the presented one (no session fixation)."""
        if presented_token is not None and is_token_shaped(presented_token):
            await repo.delete_session_by_hash(session, token_hash(presented_token))
        token = new_token()
        await repo.insert_session(
            session,
            user_id=user_id,
            token_hash=token_hash(token),
            absolute_timeout_s=self.settings.session_absolute_timeout_s,
            ip=client.ip,
            user_agent=client.user_agent,
        )
        return IssuedSession(token=token, user_id=user_id)

    # ---------------------------------------------------------- sessions

    async def authenticate(self, token: str | None) -> AuthenticatedUser | None:
        """The user behind a session token, or None. Expired sessions are deleted."""
        if token is None or not is_token_shaped(token):
            return None
        hashed = token_hash(token)
        async with global_session(self.db) as session:
            row = await repo.find_session(session, hashed, self.settings.session_idle_timeout_s)
            if row is None:
                return None
            if not row.valid:
                await repo.delete_session_by_hash(session, hashed)
                return None
            if row.stale_touch:
                await repo.touch_session(session, row.session_id)
        return AuthenticatedUser(
            user_id=row.user_id,
            email=row.email,
            display_name=row.display_name,
            session_id=row.session_id,
            session_token=token,
        )

    async def logout(self, token: str | None, client: ClientInfo) -> None:
        if token is None or not is_token_shaped(token):
            return
        async with global_session(self.db) as session:
            user_id = await repo.delete_session_by_hash(session, token_hash(token))
            if user_id is not None:
                await repo.insert_auth_event(
                    session,
                    event="logout",
                    user_id=user_id,
                    ip=client.ip,
                    user_agent=client.user_agent,
                    request_id=client.request_id,
                )

    async def me(self, user_id: uuid.UUID) -> MeResponse:
        async with identity_session(self.db, user_id) as session:
            user = await repo.get_user(session, user_id)
            rows = await repo.my_active_memberships(session, user_id)
        if user is None:
            raise NotAuthenticated()
        return MeResponse(
            user=UserOut(id=user.id, email=user.email, display_name=user.display_name),
            memberships=[
                MembershipOut(
                    membership_id=r.membership_id,
                    organization_id=r.organization_id,
                    organization_name=r.name,
                    organization_slug=r.slug,
                    role=Role(r.role),
                )
                for r in rows
            ],
        )

    # ---------------------------------------------------- authorisation

    async def resolve_membership(
        self, user_id: uuid.UUID, org_id: uuid.UUID, permission: Permission
    ) -> TenantContext:
        """Active membership first (identity context only), then the permission.

        A non-member, an invited or revoked member and a non-existent
        organisation all get the same 404. A member without the permission
        gets 403.
        """
        async with identity_session(self.db, user_id) as session:
            role = await repo.active_membership_role(session, org_id, user_id)
        if role is None:
            raise NotFound(ORG_NOT_FOUND_DETAIL)
        if not has_permission(role, permission):
            raise PermissionDenied("Your role does not allow this action.")
        return TenantContext(org_id=org_id, user_id=user_id, role=role)

    # --------------------------------------------------- organisations

    async def get_organization(self, ctx: TenantContext) -> OrganizationOut:
        async with tenant_session(self.db, ctx) as session:
            row = await repo.get_organization(session, ctx.org_id)
        if row is None:
            raise NotFound(ORG_NOT_FOUND_DETAIL)
        return OrganizationOut(
            id=row.id, name=row.name, slug=row.slug, kind=row.kind, created_at=row.created_at
        )

    async def list_members(self, ctx: TenantContext) -> list[MemberOut]:
        async with tenant_session(self.db, ctx) as session:
            rows = await repo.list_members(session, ctx.org_id)
        return [
            MemberOut(
                membership_id=r.id,
                user_id=r.user_id,
                email=r.email,
                display_name=r.display_name,
                role=Role(r.role),
                status=r.status,
                created_at=r.created_at,
            )
            for r in rows
        ]

    async def _ensure_other_admin_remains(
        self, session: Any, ctx: TenantContext, membership_id: uuid.UUID
    ) -> None:
        admins = await repo.lock_active_admins(session, ctx.org_id)
        if membership_id in admins and len(admins) <= 1:
            raise Conflict("An organisation must keep at least one active org_admin.")

    async def change_role(
        self, ctx: TenantContext, membership_id: uuid.UUID, role: Role, request_id: str | None
    ) -> None:
        async with tenant_session(self.db, ctx) as session:
            member = await repo.get_membership_for_update(session, ctx.org_id, membership_id)
            if member is None or member.status == "revoked":
                raise NotFound("Member not found.")
            if member.role == role:
                return
            if member.role == Role.ORG_ADMIN and member.status == "active":
                await self._ensure_other_admin_remains(session, ctx, membership_id)
            await repo.update_membership(session, ctx.org_id, membership_id, role=role)
            await repo.insert_audit_event(
                session,
                org_id=ctx.org_id,
                actor_user_id=ctx.user_id,
                action="membership.role_changed",
                entity_type="membership",
                entity_id=membership_id,
                changes=_changes(role_from=member.role, role_to=str(role)),
                request_id=request_id,
            )

    async def revoke_member(
        self, ctx: TenantContext, membership_id: uuid.UUID, request_id: str | None
    ) -> None:
        async with tenant_session(self.db, ctx) as session:
            member = await repo.get_membership_for_update(session, ctx.org_id, membership_id)
            if member is None or member.status == "revoked":
                raise NotFound("Member not found.")
            if member.role == Role.ORG_ADMIN and member.status == "active":
                await self._ensure_other_admin_remains(session, ctx, membership_id)
            await repo.update_membership(session, ctx.org_id, membership_id, status="revoked")
            revoked = await repo.revoke_open_invitations(session, ctx.org_id, membership_id)
            await repo.insert_audit_event(
                session,
                org_id=ctx.org_id,
                actor_user_id=ctx.user_id,
                action="membership.revoked",
                entity_type="membership",
                entity_id=membership_id,
                changes=_changes(status_from=member.status, invitations_revoked=len(revoked)),
                request_id=request_id,
            )

    # ------------------------------------------------------ invitations

    async def create_invitation(
        self,
        ctx: TenantContext,
        *,
        email: str,
        role: Role,
        display_name: str | None,
        request_id: str | None,
    ) -> InvitationOut:
        """Invite ``email`` to ``ctx``'s organisation and send the link by e-mail."""
        out, token, org_name = await self._create_invitation(
            ctx, email=email, role=role, display_name=display_name, request_id=request_id
        )
        await self._send_invitation(out.email, token, org_name)
        return out

    async def _create_invitation(
        self,
        ctx: TenantContext,
        *,
        email: str,
        role: Role,
        display_name: str | None,
        request_id: str | None,
        session: Any | None = None,
        system_actor: bool = False,
    ) -> tuple[InvitationOut, str, str]:
        try:
            normalized = normalize_email(email)
        except InvalidEmailError:
            raise ValidationFailed("Enter a valid email address.") from None
        if ctx.user_id is None:
            raise PermissionDenied()
        token = new_token()

        async def work(s: Any) -> tuple[InvitationOut, str]:
            user = await repo.find_user_by_email(s, normalized)
            user_id = (
                user.id
                if user is not None
                else await repo.insert_user(
                    s, normalized, display_name or normalized.split("@", 1)[0]
                )
            )
            member = await repo.get_membership_by_user_for_update(s, ctx.org_id, user_id)
            if member is not None and member.status == "active":
                raise Conflict("This person is already a member of the organisation.")
            if member is None:
                membership_id = await repo.insert_membership(
                    s,
                    org_id=ctx.org_id,
                    user_id=user_id,
                    role=role,
                    status="invited",
                    invited_by=ctx.user_id,
                )
            else:
                membership_id = member.id
                await repo.revoke_open_invitations(s, ctx.org_id, membership_id)
                await repo.update_membership(
                    s,
                    ctx.org_id,
                    membership_id,
                    role=role,
                    status="invited",
                    invited_by=ctx.user_id,
                )
            assert ctx.user_id is not None
            row = await repo.insert_invitation(
                s,
                org_id=ctx.org_id,
                membership_id=membership_id,
                email=normalized,
                token_hash=token_hash(token),
                invited_by=ctx.user_id,
                ttl_s=self.settings.invitation_ttl_s,
            )
            await repo.insert_audit_event(
                s,
                org_id=ctx.org_id,
                action="invitation.created",
                entity_type="invitation",
                entity_id=row.id,
                actor_user_id=None if system_actor else ctx.user_id,
                # No e-mail address or token in the audit record.
                changes=_changes(membership_id=membership_id, role=str(role)),
                request_id=request_id,
            )
            org = await repo.get_organization(s, ctx.org_id)
            out = InvitationOut(
                id=row.id,
                membership_id=membership_id,
                email=normalized,
                role=role,
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
            return out, org.name if org is not None else "CORE"

        if session is not None:
            out, org_name = await work(session)
        else:
            async with tenant_session(self.db, ctx) as s:
                out, org_name = await work(s)
        return out, token, org_name

    def invitation_link(self, token: str) -> str:
        # The token is in the fragment: browsers never send it to a server, so it
        # stays out of access logs and Referer headers.
        return f"{self.settings.public_app_url.rstrip('/')}/invitations/accept#token={token}"

    async def _send_invitation(self, email: str, token: str, org_name: str) -> None:
        message = EmailMessage(
            to=email,
            subject=f"You have been invited to {org_name} on CORE",
            body=(
                f"You have been invited to join {org_name} on CORE.\n\n"
                f"Accept the invitation: {self.invitation_link(token)}\n\n"
                "The link is personal and works once. If you did not expect it, ignore it."
            ),
        )
        try:
            await self.email.send(message)
        except EmailDeliveryUnavailable:
            raise EmailUnavailable(
                "The invitation was created but e-mail delivery is not configured."
            ) from None

    async def list_invitations(self, ctx: TenantContext) -> list[InvitationOut]:
        async with tenant_session(self.db, ctx) as session:
            rows = await repo.list_invitations(session, ctx.org_id)
        return [
            InvitationOut(
                id=r.id,
                membership_id=r.membership_id,
                email=r.email,
                role=Role(r.role),
                created_at=r.created_at,
                expires_at=r.expires_at,
                accepted_at=r.accepted_at,
                revoked_at=r.revoked_at,
            )
            for r in rows
        ]

    async def revoke_invitation(
        self, ctx: TenantContext, invitation_id: uuid.UUID, request_id: str | None
    ) -> None:
        async with tenant_session(self.db, ctx) as session:
            inv = await repo.get_invitation_for_update(session, ctx.org_id, invitation_id)
            if inv is None:
                raise NotFound("Invitation not found.")
            if inv.accepted_at is not None or inv.revoked_at is not None:
                raise Conflict("The invitation has already been accepted or revoked.")
            await repo.mark_invitation(session, ctx.org_id, invitation_id, accepted=False)
            member = await repo.get_membership_for_update(session, ctx.org_id, inv.membership_id)
            if member is not None and member.status == "invited":
                await repo.update_membership(
                    session, ctx.org_id, inv.membership_id, status="revoked"
                )
            await repo.insert_audit_event(
                session,
                org_id=ctx.org_id,
                actor_user_id=ctx.user_id,
                action="invitation.revoked",
                entity_type="invitation",
                entity_id=invitation_id,
                changes=_changes(membership_id=inv.membership_id),
                request_id=request_id,
            )

    async def accept_invitation(
        self,
        *,
        token: str,
        password: str | None,
        display_name: str | None,
        current_user: AuthenticatedUser | None,
        client: ClientInfo,
        presented_token: str | None,
    ) -> IssuedSession:
        if not is_token_shaped(token):
            raise InvitationInvalid(INVITATION_INVALID_DETAIL)
        hashed = token_hash(token)
        # Hash before the transaction so the row locks are held briefly.
        new_password_hash = await self.passwords.hash(password) if password else None

        async with invitation_token_session(self.db, hashed) as session:
            # 1. Only the invitation with this token hash is visible (RLS).
            found = await repo.find_invitation_by_token(session, hashed)
            if found is None:
                raise InvitationInvalid(INVITATION_INVALID_DETAIL)
            # 2. The organisation comes from the row, never from the request.
            org_id = found.organization_id
            await set_tenant_context(session, TenantContext(org_id=org_id))
            # 3. Lock, then re-check: concurrent acceptances serialise here.
            inv = await repo.get_invitation_for_update(session, org_id, found.id)
            if (
                inv is None
                or inv.token_hash != hashed
                or inv.accepted_at is not None
                or inv.revoked_at is not None
                or not inv.unexpired
            ):
                raise InvitationInvalid(INVITATION_INVALID_DETAIL)
            member = await repo.get_membership_for_update(session, org_id, inv.membership_id)
            if member is None or member.status != "invited":
                raise InvitationInvalid(INVITATION_INVALID_DETAIL)
            user = await repo.get_user_for_update(session, member.user_id)
            if user is None or user.email != inv.email or user.disabled_at is not None:
                raise InvitationInvalid(INVITATION_INVALID_DETAIL)

            if user.password_hash is None:
                # New account: possession of the e-mailed token proves the address.
                if new_password_hash is None:
                    raise ValidationFailed(
                        "Choose a password to finish setting up your account.",
                        errors=[{"field": "password", "message": "required"}],
                    )
                if not await repo.set_initial_password(
                    session, user.id, new_password_hash, display_name
                ):
                    raise InvitationInvalid(INVITATION_INVALID_DETAIL)
            elif current_user is None or current_user.user_id != user.id:
                # Existing account: the token alone must never grant it. Sign in first.
                raise InvitationRequiresLogin(
                    "Sign in as the invited account, then accept the invitation."
                )

            await set_tenant_context(session, TenantContext(org_id=org_id, user_id=user.id))
            await repo.update_membership(session, org_id, member.id, status="active")
            await repo.mark_invitation(session, org_id, inv.id, accepted=True)
            await repo.insert_audit_event(
                session,
                org_id=org_id,
                actor_user_id=user.id,
                action="invitation.accepted",
                entity_type="invitation",
                entity_id=inv.id,
                changes=_changes(membership_id=member.id, role=member.role),
                request_id=client.request_id,
            )
            # Membership changed: issue a fresh session (the old one is deleted).
            issued = await self._issue_session(session, user.id, client, presented_token)
        return issued

    # ------------------------------------------------ organisation bootstrap

    async def create_organization(
        self,
        *,
        name: str,
        slug: str,
        kind: str,
        admin_email: str,
        admin_display_name: str | None,
    ) -> tuple[uuid.UUID, InvitationOut, str]:
        """Create an organisation and invite its first org_admin (CLI only).

        Returns the organisation id, the invitation and the raw token, which the
        CLI shows to the operator once. Runs as core_app, inside the new
        organisation's tenant context.
        """
        org_id = uuid.uuid7()
        async with tenant_session(self.db, TenantContext(org_id=org_id)) as session:
            await repo.insert_organization(session, org_id=org_id, name=name, slug=slug, kind=kind)
            await repo.insert_audit_event(
                session,
                org_id=org_id,
                actor_user_id=None,
                action="organization.created",
                entity_type="organization",
                entity_id=org_id,
                changes=_changes(slug=slug, kind=kind, source="cli"),
                request_id=None,
            )
            normalized = normalize_email(admin_email)
            # The bootstrap invitation is "from" the invited admin's own account.
            existing = await repo.find_user_by_email(session, normalized)
            inviter = (
                existing.id
                if existing is not None
                else await repo.insert_user(
                    session, normalized, admin_display_name or normalized.split("@", 1)[0]
                )
            )
            ctx = TenantContext(org_id=org_id, user_id=inviter, role=Role.ORG_ADMIN)
            await set_tenant_context(session, ctx)
            out, token, _ = await self._create_invitation(
                ctx,
                email=normalized,
                role=Role.ORG_ADMIN,
                display_name=admin_display_name,
                request_id=None,
                session=session,
                system_actor=True,  # created by the CLI operator, not by the invitee
            )
        return org_id, out, token
