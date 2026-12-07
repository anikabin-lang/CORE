"""Authentication: CSRF bootstrap, login, logout, current user, invitation acceptance."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import (
    CurrentUser,
    Identity,
    OptionalUser,
    clear_session_cookies,
    client_info,
    csrf_cookie_name,
    get_settings,
    new_anonymous_csrf,
    presented_session_token,
    set_csrf_cookie,
    set_session_cookies,
)
from app.core.config import Settings
from app.core.security import csrf_token_for_session, is_csrf_shaped
from app.modules.identity.schemas import (
    AuthOptionsResponse,
    CsrfResponse,
    InvitationAccept,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    SessionResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/csrf", summary="Get a CSRF token (sets the CSRF cookie)")
async def csrf(
    request: Request, response: Response, settings: SettingsDep, user: OptionalUser
) -> CsrfResponse:
    """Signed in: the session-bound token. Otherwise the token already in the
    cookie, or a new one."""
    existing = request.cookies.get(csrf_cookie_name(settings), "")
    if user is not None:
        token = csrf_token_for_session(user.session_token)
    elif is_csrf_shaped(existing):
        token = existing
    else:
        token = new_anonymous_csrf()
    set_csrf_cookie(response, settings, token)
    response.headers["Cache-Control"] = "no-store"
    return CsrfResponse(csrf_token=token)


@router.get("/options", summary="Public authentication capabilities")
async def auth_options(response: Response, settings: SettingsDep) -> AuthOptionsResponse:
    response.headers["Cache-Control"] = "no-store"
    return AuthOptionsResponse(public_registration_enabled=settings.public_registration_enabled)


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user and organisation",
)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    identity: Identity,
    settings: SettingsDep,
) -> SessionResponse:
    issued = await identity.register(
        full_name=body.full_name,
        email=body.email,
        password=body.password,
        organization_name=body.organization_name,
        organization_kind=body.organization_kind,
        client=client_info(request),
        presented_token=presented_session_token(request),
    )
    csrf_token = set_session_cookies(response, settings, issued.token)
    me = await identity.me(issued.user_id)
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(**me.model_dump(), csrf_token=csrf_token)


@router.post("/login", summary="Sign in with email and password")
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    identity: Identity,
    settings: SettingsDep,
) -> SessionResponse:
    issued = await identity.login(
        body.email, body.password, client_info(request), presented_session_token(request)
    )
    csrf_token = set_session_cookies(response, settings, issued.token)
    me = await identity.me(issued.user_id)
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(**me.model_dump(), csrf_token=csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Sign out")
async def logout(
    request: Request,
    response: Response,
    identity: Identity,
    settings: SettingsDep,
    _user: OptionalUser,  # when signed in, also enforces the session-bound CSRF token
) -> None:
    await identity.logout(presented_session_token(request), client_info(request))
    clear_session_cookies(response, settings)


@router.get("/session", summary="The signed-in user, or null when nobody is signed in")
async def session(user: OptionalUser, identity: Identity, response: Response) -> MeResponse | None:
    """Like ``/me`` but answers 200 either way, so a signed-out visitor's first page load does
    not log a failed request (D-055). A session that is presented but expired reads as null."""
    response.headers["Cache-Control"] = "no-store"
    return None if user is None else await identity.me(user.user_id)


@router.get("/me", summary="The signed-in user and their active memberships")
async def me(user: CurrentUser, identity: Identity, response: Response) -> MeResponse:
    response.headers["Cache-Control"] = "no-store"
    return await identity.me(user.user_id)


@router.post("/invitations/accept", summary="Accept an invitation")
async def accept_invitation(
    body: InvitationAccept,
    request: Request,
    response: Response,
    identity: Identity,
    settings: SettingsDep,
    user: OptionalUser,
) -> SessionResponse:
    issued = await identity.accept_invitation(
        token=body.token,
        password=body.password,
        display_name=body.display_name,
        current_user=user,
        client=client_info(request),
        presented_token=presented_session_token(request),
    )
    csrf_token = set_session_cookies(response, settings, issued.token)
    me = await identity.me(issued.user_id)
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(**me.model_dump(), csrf_token=csrf_token)
