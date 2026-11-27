"""FastAPI application factory, exception handlers, security headers, and static frontend mount."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from server.auth import AuthService
from server.config import Settings
from server.db import Database
from server.guard import (
    BurstRateLimitError,
    ComputeTimeoutError,
    QuotaExceededError,
    ResourceGuard,
    ServerBusyError,
)
from server.mailer import MailRateLimitError, Mailer
from server.routers import auth as auth_router
from server.routers import export as export_router
from server.routers import meta as meta_router
from server.routers import simulation as sim_router
from server.routers import tests as tests_router


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or Settings()
    cfg.validate_startup()

    app = FastAPI(
        title="stat-test-kit API",
        version="0.1.0",
        description="轻量学术统计检验工具箱与蒙特卡洛推断实验室（2C4G 限流保护 + 邮箱 OTP + Bearer API Key）",
    )

    db = Database(cfg.db_path)
    auth_svc = AuthService(cfg, db)
    mailer_svc = Mailer(cfg, db)
    guard_svc = ResourceGuard(cfg, db)

    app.state.settings = cfg
    app.state.db = db
    app.state.auth = auth_svc
    app.state.mailer = mailer_svc
    app.state.guard = guard_svc

    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    @app.exception_handler(QuotaExceededError)
    async def _quota_handler(_request: Request, exc: QuotaExceededError):
        return JSONResponse(
            status_code=429,
            content={"code": exc.code, "message": str(exc), "tier": exc.tier},
        )

    @app.exception_handler(BurstRateLimitError)
    async def _burst_handler(_request: Request, exc: BurstRateLimitError):
        return JSONResponse(
            status_code=429,
            content={"code": "rate_limited", "message": str(exc)},
        )

    @app.exception_handler(MailRateLimitError)
    async def _mail_limit_handler(_request: Request, exc: MailRateLimitError):
        return JSONResponse(
            status_code=429,
            content={"code": "mail_rate_limited", "message": str(exc)},
        )

    @app.exception_handler(ServerBusyError)
    async def _busy_handler(_request: Request, exc: ServerBusyError):
        return JSONResponse(
            status_code=503,
            content={"code": "server_busy", "message": str(exc)},
        )

    @app.exception_handler(ComputeTimeoutError)
    async def _timeout_handler(_request: Request, exc: ComputeTimeoutError):
        return JSONResponse(
            status_code=504,
            content={"code": "compute_timeout", "message": str(exc)},
        )

    @app.exception_handler(RequestValidationError)
    async def _req_val_handler(_request: Request, exc: RequestValidationError):
        msgs = []
        for err in exc.errors()[:5]:
            loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
            msg = err.get("msg", "参数格式错误")
            msgs.append(f"{loc}: {msg}" if loc else msg)
        return JSONResponse(
            status_code=422,
            content={
                "code": "validation_error",
                "message": "输入参数校验失败：" + "；".join(msgs),
                "detail": exc.errors(),
            },
        )

    @app.exception_handler(ValueError)
    async def _value_error_handler(_request: Request, exc: ValueError):
        return JSONResponse(
            status_code=422,
            content={"code": "validation_error", "message": str(exc)},
        )

    @app.exception_handler(HTTPException)
    async def _http_exc_handler(_request: Request, exc: HTTPException):
        if isinstance(exc.detail, dict):
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": "http_error", "message": str(exc.detail)},
        )

    app.include_router(meta_router.router)
    app.include_router(auth_router.router)
    app.include_router(tests_router.router)
    app.include_router(sim_router.router)
    app.include_router(export_router.router)

    web_dir = Path(__file__).resolve().parent.parent / "web"
    if web_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="web")

    return app


app = create_app()
