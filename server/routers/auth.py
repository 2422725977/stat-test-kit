"""Authentication and personal Bearer API key management routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field

from server.auth import SESSION_COOKIE, AuthService
from server.guard import ResourceGuard
from server.mailer import Mailer

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class SendCodeRequest(BaseModel):
    email: EmailStr


class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class CreateApiKeyRequest(BaseModel):
    name: str = Field(default="my-script", min_length=1, max_length=40)


@router.post("/send-code")
def send_code(body: SendCodeRequest, request: Request) -> dict:
    auth: AuthService = request.app.state.auth
    mailer: Mailer = request.app.state.mailer
    settings = request.app.state.settings

    identity = auth.resolve_identity(request)
    auth.enforce_csrf_if_cookie(request, identity)
    ip = auth.extract_client_ip(request)
    mailer.send_otp(str(body.email), ip)

    resp: dict = {
        "ok": True,
        "message": "验证码已发送，10 分钟内有效",
        "mail_mode": settings.mail_mode,
    }
    if settings.mail_mode == "console":
        resp["message"] = "当前为本地演示模式 (MAIL_MODE=console)，验证码已打印到服务端终端日志"
    return resp


@router.post("/verify-code")
def verify_code(body: VerifyCodeRequest, request: Request, response: Response) -> dict:
    auth: AuthService = request.app.state.auth
    guard: ResourceGuard = request.app.state.guard

    identity = auth.resolve_identity(request)
    auth.enforce_csrf_if_cookie(request, identity)

    user = auth.verify_otp(str(body.email), body.code)
    if not user:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_otp", "message": "验证码错误、已过期或尝试次数过多，请重新获取"},
        )

    is_https = auth.is_https_request(request)
    auth.set_session_cookie(response, user["user_id"], user["email"], secure=is_https)

    # Return updated registered quota snapshot immediately
    from server.auth import Identity

    new_ident = Identity(
        tier="user",
        subject_key=f"user:{user['user_id']}",
        auth_via="cookie",
        user_id=user["user_id"],
        email=user["email"],
    )
    snap = guard.snapshot_quota(new_ident)
    return {
        "ok": True,
        "email": user["email"],
        "quota": snap.to_dict(),
    }


@router.post("/logout")
def logout(request: Request, response: Response) -> dict:
    auth: AuthService = request.app.state.auth
    identity = auth.resolve_identity(request)
    auth.enforce_csrf_if_cookie(request, identity)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(request: Request) -> dict:
    auth: AuthService = request.app.state.auth
    guard: ResourceGuard = request.app.state.guard
    identity = auth.resolve_identity(request)
    snap = guard.snapshot_quota(identity)
    return {
        "authenticated": identity.tier == "user",
        "email": identity.email,
        "auth_via": identity.auth_via,
        "quota": snap.to_dict(),
    }


@router.get("/api-keys")
def list_api_keys(request: Request) -> dict:
    auth: AuthService = request.app.state.auth
    identity = auth.resolve_identity(request)
    if identity.tier != "user" or identity.user_id is None:
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "请先通过邮箱登录"})
    return {"keys": auth.db.list_api_keys(identity.user_id)}


@router.post("/api-keys", status_code=status.HTTP_201_CREATED)
def create_api_key(body: CreateApiKeyRequest, request: Request) -> dict:
    auth: AuthService = request.app.state.auth
    identity = auth.resolve_identity(request)
    if identity.tier != "user" or identity.user_id is None:
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "请先通过邮箱登录"})
    auth.enforce_csrf_if_cookie(request, identity)
    raw_key, meta = auth.issue_api_key(identity.user_id, body.name)
    return {
        "api_key": raw_key,
        "key": meta,
        "notice": "密钥明文仅此一次展示，请妥善保存；服务端仅保存不可逆哈希。",
    }


@router.delete("/api-keys/{key_id}")
def revoke_api_key(key_id: int, request: Request) -> dict:
    auth: AuthService = request.app.state.auth
    identity = auth.resolve_identity(request)
    if identity.tier != "user" or identity.user_id is None:
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "请先通过邮箱登录"})
    auth.enforce_csrf_if_cookie(request, identity)
    ok = auth.db.revoke_api_key(identity.user_id, key_id)
    if not ok:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "密钥不存在或已吊销"})
    return {"ok": True}
