"""Authentication service: signed guest/session cookies, OTP verification, Bearer API keys, and CSRF."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlparse

from fastapi import HTTPException, Request, Response

from server.config import Settings
from server.db import Database
from server.mailer import verify_otp_hash

GUEST_COOKIE = "stk_guest_id"
SESSION_COOKIE = "stk_session"
SESSION_TTL_SECONDS = 30 * 24 * 3600


@dataclass
class Identity:
    tier: Literal["guest", "user"]
    subject_key: str
    auth_via: Literal["cookie", "bearer", "new_guest"]
    user_id: int | None = None
    email: str | None = None
    guest_id: str | None = None


class AuthService:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db

    def _sign_token(self, payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig = hmac.new(self.settings.secret_key.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{b64}.{sig}"

    def _verify_token(self, token: str) -> dict[str, Any] | None:
        if not token or "." not in token:
            return None
        b64, sig = token.rsplit(".", 1)
        expected = hmac.new(self.settings.secret_key.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            pad = "=" * ((4 - len(b64) % 4) % 4)
            data = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        except Exception:
            return None
        if data.get("exp") and int(data["exp"]) < int(time.time()):
            return None
        return data

    def hash_api_key(self, raw_key: str) -> str:
        return hmac.new(
            self.settings.secret_key.encode("utf-8"),
            raw_key.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def extract_client_ip(self, request: Request) -> str:
        if self.settings.trust_proxy_headers:
            real_ip = request.headers.get("x-real-ip", "").strip()
            if real_ip:
                return real_ip
            xff = request.headers.get("x-forwarded-for", "").strip()
            if xff:
                # Take the right-most proxy-appended hop to prevent left-side client spoofing
                hops = [h.strip() for h in xff.split(",") if h.strip()]
                if hops:
                    return hops[-1]
        return request.client.host if request.client else "127.0.0.1"

    def is_https_request(self, request: Request) -> bool:
        if request.url.scheme == "https":
            return True
        if self.settings.trust_proxy_headers:
            proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
            return proto == "https"
        return False

    def verify_otp(self, email: str, code: str) -> dict[str, Any] | None:
        norm = email.strip().lower()
        row = self.db.get_active_otp(norm)
        if not row:
            return None
        if not verify_otp_hash(code.strip(), row["code_hash"], self.settings.secret_key):
            self.db.increment_otp_attempt(int(row["id"]), max_attempts=5)
            return None
        self.db.mark_otp_used(int(row["id"]))
        user_id = self.db.get_or_create_user(norm)
        return {"user_id": user_id, "email": norm}

    def issue_api_key(self, user_id: int, name: str) -> tuple[str, dict[str, Any]]:
        clean_name = name.strip()[:40] or "default-key"
        active = self.db.count_active_api_keys(user_id)
        if active >= self.settings.max_api_keys_per_user:
            raise ValueError(f"每个账号最多创建 {self.settings.max_api_keys_per_user} 个有效 API Key，请先吊销旧密钥")
        raw_key = f"stk_live_{secrets.token_urlsafe(32)}"
        prefix = raw_key[:16]
        key_hash = self.hash_api_key(raw_key)
        meta = self.db.create_api_key(user_id, clean_name, prefix, key_hash)
        return raw_key, meta

    def authenticate_bearer(self, token: str) -> Identity | None:
        if not token or not token.startswith("stk_live_"):
            return None
        row = self.db.lookup_api_key_by_hash(self.hash_api_key(token))
        if not row:
            return None
        return Identity(
            tier="user",
            subject_key=f"user:{row['user_id']}",
            auth_via="bearer",
            user_id=int(row["user_id"]),
            email=str(row["email"]),
        )

    def create_session_cookie_value(self, user_id: int, email: str) -> str:
        return self._sign_token(
            {"uid": int(user_id), "email": email, "exp": int(time.time()) + SESSION_TTL_SECONDS}
        )

    def create_guest_cookie_value(self, guest_id: str | None = None) -> tuple[str, str]:
        gid = guest_id or secrets.token_hex(12)
        return gid, self._sign_token({"gid": gid})

    def set_session_cookie(self, response: Response, user_id: int, email: str, secure: bool = False) -> None:
        response.set_cookie(
            key=SESSION_COOKIE,
            value=self.create_session_cookie_value(user_id, email),
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=secure,
            path="/",
        )

    def set_guest_cookie(self, response: Response, guest_id: str, secure: bool = False) -> None:
        _, token = self.create_guest_cookie_value(guest_id)
        response.set_cookie(
            key=GUEST_COOKIE,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=secure,
            path="/",
        )

    def resolve_identity(self, request: Request) -> Identity:
        auth_header = request.headers.get("authorization", "").strip()
        if auth_header:
            if not auth_header.lower().startswith("bearer "):
                raise HTTPException(
                    status_code=401,
                    detail={"code": "invalid_api_key", "message": "Authorization 请求头需使用 Bearer 格式"},
                )
            token = auth_header[7:].strip()
            ident = self.authenticate_bearer(token)
            if ident is None:
                raise HTTPException(
                    status_code=401,
                    detail={"code": "invalid_api_key", "message": "无效或已吊销的 API Key"},
                )
            return ident

        sess_raw = request.cookies.get(SESSION_COOKIE, "")
        sess = self._verify_token(sess_raw)
        if sess and "uid" in sess:
            user = self.db.get_user_by_id(int(sess["uid"]))
            if user:
                return Identity(
                    tier="user",
                    subject_key=f"user:{user['id']}",
                    auth_via="cookie",
                    user_id=int(user["id"]),
                    email=str(user["email"]),
                )

        guest_raw = request.cookies.get(GUEST_COOKIE, "")
        guest = self._verify_token(guest_raw)
        if guest and guest.get("gid"):
            gid = str(guest["gid"])
            return Identity(
                tier="guest",
                subject_key=f"guest:{gid}",
                auth_via="cookie",
                guest_id=gid,
            )

        gid = secrets.token_hex(12)
        return Identity(
            tier="guest",
            subject_key=f"guest:{gid}",
            auth_via="new_guest",
            guest_id=gid,
        )

    def enforce_csrf_if_cookie(self, request: Request, identity: Identity) -> None:
        """Require same-origin Origin/Referer for Cookie-authenticated state-changing requests."""
        if identity.auth_via == "bearer":
            return
        origin = request.headers.get("origin") or request.headers.get("referer")
        if not origin:
            return
        cleaned = origin.strip()
        if cleaned.lower() == "null":
            raise HTTPException(
                status_code=403,
                detail={"code": "csrf_rejected", "message": "不接受 Origin: null 的跨源 Cookie 请求"},
            )
        parsed = urlparse(cleaned)
        req_host = request.headers.get("host") or request.url.netloc
        if not parsed.netloc or (req_host and parsed.netloc.lower() != req_host.lower()):
            raise HTTPException(
                status_code=403,
                detail={"code": "csrf_rejected", "message": "跨源 Cookie 写请求被 CSRF 策略拒绝，外部程序请使用 Bearer API Key"},
            )
