"""Meta routes: health check, built-in examples, and live quota status."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from server.auth import AuthService
from server.examples import EXAMPLES
from server.guard import ResourceGuard
from server.routers import attach_headers_and_guest_cookie

router = APIRouter(prefix="/api/v1", tags=["meta"])


@router.get("/health")
def health(request: Request) -> dict:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "mail_mode": settings.mail_mode,
        "limits": {
            "max_concurrent_light": settings.max_concurrent_light,
            "max_concurrent_heavy": settings.max_concurrent_heavy,
            "guest_max_boot": settings.guest_max_boot,
            "user_max_boot": settings.user_max_boot,
            "guest_max_sim": settings.guest_max_sim,
            "user_max_sim": settings.user_max_sim,
        },
    }


@router.get("/examples")
def list_examples() -> list[dict]:
    return EXAMPLES


@router.get("/quota")
def get_quota(request: Request, response: Response) -> dict:
    auth: AuthService = request.app.state.auth
    guard: ResourceGuard = request.app.state.guard
    settings = request.app.state.settings
    identity = auth.resolve_identity(request)
    snap = guard.snapshot_quota(identity)
    attach_headers_and_guest_cookie(request, response, auth, identity, snap)
    return {
        "authenticated": identity.tier == "user",
        "email": identity.email,
        "auth_via": identity.auth_via,
        "mail_mode": settings.mail_mode,
        "quota": snap.to_dict(),
        "ceilings": {
            "max_boot": settings.user_max_boot if identity.tier == "user" else settings.guest_max_boot,
            "max_sim": settings.user_max_sim if identity.tier == "user" else settings.guest_max_sim,
        },
    }
