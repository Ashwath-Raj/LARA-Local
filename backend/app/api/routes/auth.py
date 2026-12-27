from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field

from backend.app.core.config import settings
from backend.app.core.dependencies import get_current_principal
from backend.app.core.errors import AuthenticationError
from backend.app.core.security import hash_password, verify_password
from backend.app.domain.models import Principal
from backend.app.repositories.base import get_repository
from backend.app.schemas.api import DemoLoginRequest, DemoLoginResponse, PrincipalResponse
from backend.app.services.audit import AuditService
from backend.app.services.identity import IdentityService

router = APIRouter(prefix="/auth", tags=["auth"])
repo = get_repository()
identity_svc = IdentityService(repo=repo)
audit_svc = AuditService(repo=repo)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)


def _perform_login(req: DemoLoginRequest, response: Response) -> DemoLoginResponse:
    session = identity_svc.authenticate_demo_principal(req.principal_id, req.password)
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=session.session_id,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
    )
    principal = identity_svc.get_principal(req.principal_id)
    audit_svc.record_event(
        event_type="AUTH_LOGIN",
        principal_id=principal.principal_id,
        tenant_id=principal.tenant_id,
        action="auth.login",
        resource_id=f"session:{session.session_id}",
        policy_decision="ALLOW",
        reason_code="AUTHENTICATED_LOCAL_SESSION",
        details={"roles": principal.roles},
    )
    princ_resp = PrincipalResponse(
        principal_id=principal.principal_id,
        display_name=principal.display_name,
        roles=principal.roles,
        attributes=principal.attributes,
    )
    return DemoLoginResponse(
        principal=princ_resp,
        session_expires_at=session.expires_at,
        principal_id=principal.principal_id,
        display_name=principal.display_name,
        roles=principal.roles,
        attributes=principal.attributes,
    )


@router.post("/login", response_model=DemoLoginResponse)
def login(req: DemoLoginRequest, response: Response):
    return _perform_login(req, response)


@router.post("/demo-login", response_model=DemoLoginResponse)
def demo_login(req: DemoLoginRequest, response: Response):
    return _perform_login(req, response)


@router.get("/me", response_model=PrincipalResponse)
def get_me(principal: Principal = Depends(get_current_principal)):
    return PrincipalResponse(
        principal_id=principal.principal_id,
        display_name=principal.display_name,
        roles=principal.roles,
        attributes=principal.attributes,
    )


@router.post("/change-password", status_code=status.HTTP_200_OK)
def change_password(
    req: ChangePasswordRequest,
    principal: Principal = Depends(get_current_principal),
):
    p_data = repo.get("principals", principal.principal_id)
    if not p_data or not verify_password(req.current_password, p_data.get("password_hash")):
        raise AuthenticationError("Current password is incorrect")
    repo.update(
        "principals",
        principal.principal_id,
        {
            "password_hash": hash_password(req.new_password),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    audit_svc.record_event(
        event_type="AUTH_PASSWORD_CHANGED",
        principal_id=principal.principal_id,
        tenant_id=principal.tenant_id,
        action="auth.change_password",
        resource_id=f"principal:{principal.principal_id}",
        policy_decision="ALLOW",
    )
    return {"status": "updated", "principal_id": principal.principal_id}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, principal: Principal = Depends(get_current_principal)):
    if hasattr(principal, "_session_id") and principal._session_id:
        identity_svc.invalidate_session(principal._session_id)
    audit_svc.record_event(
        event_type="AUTH_LOGOUT",
        principal_id=principal.principal_id,
        tenant_id=principal.tenant_id,
        action="auth.logout",
        policy_decision="ALLOW",
        reason_code="SESSION_INVALIDATED",
    )
    response.delete_cookie(key=settings.SESSION_COOKIE_NAME)
    return None
