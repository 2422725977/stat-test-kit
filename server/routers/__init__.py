"""Shared guarded execution helpers for FastAPI routers."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import Request, Response

from server.auth import AuthService, Identity
from server.guard import QuotaKind, QuotaSnapshot, ResourceGuard


def attach_headers_and_guest_cookie(
    request: Request,
    response: Response,
    auth: AuthService,
    identity: Identity,
    snap: QuotaSnapshot,
    cache_hit: bool | None = None,
) -> None:
    if identity.auth_via == "new_guest" and identity.guest_id:
        is_https = auth.is_https_request(request)
        auth.set_guest_cookie(response, identity.guest_id, secure=is_https)
    response.headers["X-Quota-Remaining-Light"] = str(snap.light_remaining)
    response.headers["X-Quota-Remaining-Heavy"] = str(snap.heavy_remaining)
    response.headers["X-RateLimit-Reset"] = str(snap.reset_in_seconds)
    if cache_hit is not None:
        response.headers["X-Cache-Status"] = "HIT" if cache_hit else "MISS"


async def run_quota_guarded(
    request: Request,
    response: Response,
    *,
    kind: QuotaKind,
    fn: Callable[..., Any],
    cache_key: str | None = None,
    pre_compute_check: Callable[[Identity], None] | None = None,
) -> Any:
    auth: AuthService = request.app.state.auth
    guard: ResourceGuard = request.app.state.guard

    identity = auth.resolve_identity(request)
    auth.enforce_csrf_if_cookie(request, identity)
    ip = auth.extract_client_ip(request)
    guard.check_burst(ip)

    # Check deterministic cache BEFORE tier ceilings or quota deduction
    hit, cached_val = guard.check_cache(cache_key)
    if hit:
        snap = guard.snapshot_quota(identity)
        attach_headers_and_guest_cookie(request, response, auth, identity, snap, cache_hit=True)
        return cached_val

    if pre_compute_check is not None:
        pre_compute_check(identity)

    # Check quota (does not deduct yet — deduction happens only after successful compute)
    guard.check_quota(identity, ip, kind)

    result, was_cached = await guard.run_guarded(kind, fn, cache_key=cache_key)
    if was_cached:
        snap = guard.snapshot_quota(identity)
    else:
        snap = guard.consume_quota(identity, ip, kind)

    attach_headers_and_guest_cookie(
        request,
        response,
        auth,
        identity,
        snap,
        cache_hit=was_cached if cache_key is not None else None,
    )
    return result
