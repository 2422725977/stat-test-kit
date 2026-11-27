"""Monte Carlo classroom lab and t-test family sample-size/power endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from stat_test_kit.simulation.monte_carlo import (
    simulate_ci_coverage,
    simulate_t_power,
    simulate_type1_error,
)
from stat_test_kit.simulation.power import calculate_t_power, calculate_t_sample_size
from stat_test_kit.types import to_clean_dict
from server.auth import AuthService
from server.guard import QuotaExceededError, build_cache_key
from server.routers import run_quota_guarded

router = APIRouter(prefix="/api/v1/sim", tags=["simulation"])


class Type1SimRequest(BaseModel):
    n: int = Field(default=30, ge=3, le=500)
    alpha: float = Field(default=0.05, ge=0.001, lt=0.5)
    n_sim: int = Field(default=2000, ge=100, le=10000)
    test_type: Literal["one_sample", "two_sample"] = "two_sample"
    distribution: Literal["normal", "exponential", "uniform"] = "normal"
    seed: int = 42


class CICoverageSimRequest(BaseModel):
    n: int = Field(default=25, ge=3, le=500)
    true_mean: float = 0.0
    true_sd: float = Field(default=1.0, gt=0.0, le=1000.0)
    confidence_level: float = Field(default=0.95, ge=0.5, le=0.99)
    n_sim: int = Field(default=1000, ge=100, le=10000)
    show_intervals: int = Field(default=100, ge=20, le=150)
    seed: int = 42


class PowerSimRequest(BaseModel):
    mode: Literal["one_sample", "two_sample", "paired"] = "two_sample"
    effect_size_d: float = Field(default=0.5, ge=-10.0, le=10.0)
    n: int = Field(default=30, ge=3, le=500)
    alpha: float = Field(default=0.05, ge=0.001, lt=0.5)
    alternative: Literal["two-sided", "greater", "less"] = "two-sided"
    run_mc: bool = True
    n_sim: int = Field(default=2000, ge=100, le=10000)
    seed: int = 42


class SampleSizeRequest(BaseModel):
    mode: Literal["one_sample", "two_sample", "paired"] = "two_sample"
    effect_size_d: float = Field(default=0.5, ge=-10.0, le=10.0)
    target_power: float = Field(default=0.80, ge=0.1, le=0.999)
    alpha: float = Field(default=0.05, ge=0.001, lt=0.5)
    alternative: Literal["two-sided", "greater", "less"] = "two-sided"
    ratio: float = Field(default=1.0, ge=0.1, le=10.0)


def _make_sim_ceiling_check(request: Request, n_sim: int):
    settings = request.app.state.settings

    def _check(identity) -> None:
        max_sim = settings.user_max_sim if identity.tier == "user" else settings.guest_max_sim
        if n_sim > max_sim:
            raise QuotaExceededError(
                f"游客单次蒙特卡洛模拟上限为 {max_sim} 次；验证邮箱登录即可免费解锁最高 {settings.user_max_sim} 次！",
                code="tier_limit_exceeded",
                tier=identity.tier,
            )

    return _check


@router.post("/type1-error")
async def api_type1_error(body: Type1SimRequest, request: Request, response: Response) -> dict:
    ck = build_cache_key("type1", body.model_dump())

    def _compute() -> dict:
        return to_clean_dict(simulate_type1_error(**body.model_dump()))

    return await run_quota_guarded(
        request,
        response,
        kind="heavy",
        fn=_compute,
        cache_key=ck,
        pre_compute_check=_make_sim_ceiling_check(request, body.n_sim),
    )


@router.post("/ci-coverage")
async def api_ci_coverage(body: CICoverageSimRequest, request: Request, response: Response) -> dict:
    ck = build_cache_key("ci_cov", body.model_dump())

    def _compute() -> dict:
        return to_clean_dict(simulate_ci_coverage(**body.model_dump()))

    return await run_quota_guarded(
        request,
        response,
        kind="heavy",
        fn=_compute,
        cache_key=ck,
        pre_compute_check=_make_sim_ceiling_check(request, body.n_sim),
    )


@router.post("/power")
async def api_power(body: PowerSimRequest, request: Request, response: Response) -> dict:
    if body.run_mc:
        ck = build_cache_key("power_mc", body.model_dump())

        def _compute() -> dict:
            return to_clean_dict(
                simulate_t_power(
                    mode=body.mode,
                    effect_size_d=body.effect_size_d,
                    n=body.n,
                    alpha=body.alpha,
                    alternative=body.alternative,
                    n_sim=body.n_sim,
                    seed=body.seed,
                )
            )

        return await run_quota_guarded(
            request,
            response,
            kind="heavy",
            fn=_compute,
            cache_key=ck,
            pre_compute_check=_make_sim_ceiling_check(request, body.n_sim),
        )

    def _compute_ana() -> dict:
        p = calculate_t_power(
            mode=body.mode,
            effect_size_d=body.effect_size_d,
            n=body.n,
            alpha=body.alpha,
            alternative=body.alternative,
        )
        return {"analytical_power": p, "type2_error_beta": 1.0 - p, "params": body.model_dump()}

    return await run_quota_guarded(request, response, kind="light", fn=_compute_ana)


@router.post("/sample-size")
async def api_sample_size(body: SampleSizeRequest, request: Request, response: Response) -> dict:
    ck = build_cache_key("sample_size", body.model_dump())

    def _compute() -> dict:
        return to_clean_dict(calculate_t_sample_size(**body.model_dump()))

    return await run_quota_guarded(request, response, kind="light", fn=_compute, cache_key=ck)
