import uuid

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.modules.identity import service
from app.modules.identity.deps import AuthContext, get_context, require
from app.modules.identity.models import Organization
from app.modules.identity.schemas import (
    AcceptInvitationRequest,
    ForgotPasswordRequest,
    InvitationOut,
    InvitationPreview,
    InviteRequest,
    LoginRequest,
    MemberOut,
    MemberUpdate,
    MeResponse,
    OrganizationOut,
    OrganizationUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    SwitchOrganizationRequest,
    TokenResponse,
)

REFRESH_COOKIE = "specruby_refresh"
COOKIE_PATH = "/api/v1/auth"

auth_router = APIRouter(prefix="/auth", tags=["auth"])
org_router = APIRouter(tags=["organization"])


def _set_refresh_cookie(response: Response, raw: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE,
        raw,
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
        path=COOKIE_PATH,
        max_age=settings.refresh_token_days * 86400,
    )


def _token_response(db: Session, response: Response, user, org_id, request: Request, family=None) -> TokenResponse:
    access, expires_in, raw = service.issue_tokens(db, user, org_id, request.headers.get("user-agent", ""), family)
    db.commit()
    _set_refresh_cookie(response, raw)
    return TokenResponse(access_token=access, expires_in=expires_in)


@auth_router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("register"))],
)
def register(data: RegisterRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user, org = service.register(db, data)
    return _token_response(db, response, user, org.id, request)


@auth_router.post("/login", response_model=TokenResponse, dependencies=[Depends(rate_limit("login"))])
def login(data: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    user, org_id = service.login(db, data.email, data.password, data.organization_id)
    return _token_response(db, response, user, org_id, request)


# No IP rate limit: SPAs refresh on every page load, and refresh tokens are 256-bit random values (not guessable).
@auth_router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    specruby_refresh: str | None = Cookie(default=None),
):
    access, expires_in, raw = service.rotate_refresh_token(db, specruby_refresh, request.headers.get("user-agent", ""))
    db.commit()
    _set_refresh_cookie(response, raw)
    return TokenResponse(access_token=access, expires_in=expires_in)


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, db: Session = Depends(get_db), specruby_refresh: str | None = Cookie(default=None)):
    service.logout(db, specruby_refresh)
    db.commit()
    response.delete_cookie(REFRESH_COOKIE, path=COOKIE_PATH)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@auth_router.get("/me", response_model=MeResponse)
def me(ctx: AuthContext = Depends(get_context), db: Session = Depends(get_db)):
    return service.me(db, ctx)


@auth_router.post("/switch-organization", response_model=TokenResponse)
def switch_organization(
    data: SwitchOrganizationRequest,
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(get_context),
    db: Session = Depends(get_db),
):
    org_id = service.switch_organization(db, ctx, data.organization_id)
    return _token_response(db, response, ctx.user, org_id, request)


@auth_router.post(
    "/password/forgot", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(rate_limit("forgot"))]
)
def forgot_password(data: ForgotPasswordRequest, db: Session = Depends(get_db)):
    service.request_password_reset(db, data.email)
    db.commit()
    # The same wording for every address, so it can't be used to discover accounts.
    if get_settings().is_production:
        return {"message": "Password reset by email isn't available yet. Contact SpecRuby support."}
    return {"message": "Development mode: if the account exists, its reset link is in the API server log."}


@auth_router.post(
    "/password/reset", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit("reset"))]
)
def reset_password(data: ResetPasswordRequest, db: Session = Depends(get_db)):
    service.reset_password(db, data.token, data.password)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@auth_router.get("/invitations/{token}", response_model=InvitationPreview, dependencies=[Depends(rate_limit("invite"))])
def preview_invitation(token: str, db: Session = Depends(get_db)):
    return service.preview_invitation(db, token)


@auth_router.post("/invitations/accept", response_model=TokenResponse, dependencies=[Depends(rate_limit("invite"))])
def accept_invitation(
    data: AcceptInvitationRequest, request: Request, response: Response, db: Session = Depends(get_db)
):
    user, org_id = service.accept_invitation(db, data.token, data.password, data.full_name)
    return _token_response(db, response, user, org_id, request)


# ── Organisation & members ──────────────────────────────────────────────────
@org_router.get("/organization", response_model=OrganizationOut)
def get_organization(ctx: AuthContext = Depends(require("rfq:read")), db: Session = Depends(get_db)):
    return service.organization_out(db.get(Organization, ctx.org_id))  # type: ignore[arg-type]


@org_router.patch("/organization", response_model=OrganizationOut)
def update_organization(
    data: OrganizationUpdate, ctx: AuthContext = Depends(require("org:manage")), db: Session = Depends(get_db)
):
    org = service.update_organization(db, ctx, data)
    db.commit()
    return service.organization_out(org)


@org_router.get("/users", response_model=list[MemberOut])
def list_users(ctx: AuthContext = Depends(require("users:manage")), db: Session = Depends(get_db)):
    return service.list_members(db, ctx)


@org_router.patch("/users/{user_id}", response_model=MemberOut)
def update_user(
    user_id: uuid.UUID,
    data: MemberUpdate,
    ctx: AuthContext = Depends(require("users:manage")),
    db: Session = Depends(get_db),
):
    member = service.update_member(db, ctx, user_id, data)
    db.commit()
    return member


@org_router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(ctx: AuthContext = Depends(require("users:manage")), db: Session = Depends(get_db)):
    return [InvitationOut.model_validate(i, from_attributes=True) for i in service.list_invitations(db, ctx)]


@org_router.post("/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def create_invitation(
    data: InviteRequest, ctx: AuthContext = Depends(require("users:manage")), db: Session = Depends(get_db)
):
    invitation = service.create_invitation(db, ctx, data)
    db.commit()
    return invitation


@org_router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    invitation_id: uuid.UUID, ctx: AuthContext = Depends(require("users:manage")), db: Session = Depends(get_db)
):
    service.revoke_invitation(db, ctx, invitation_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
