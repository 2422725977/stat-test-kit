"""Statistical testing and Bootstrap REST endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field

from stat_test_kit.core.anova import run_oneway_anova
from stat_test_kit.core.bootstrap import run_bootstrap_ci
from stat_test_kit.core.chi_square import run_chi_square_gof, run_chi_square_independence
from stat_test_kit.core.t_test import (
    run_one_sample_t,
    run_paired_t,
    run_summary_t,
    run_two_sample_t,
)
from stat_test_kit.parsing import parse_groups_from_columns, parse_numeric_text
from stat_test_kit.types import to_clean_dict
from server.auth import AuthService
from server.guard import QuotaExceededError
from server.routers import run_quota_guarded

router = APIRouter(prefix="/api/v1/tests", tags=["tests"])


class ParsePreviewRequest(BaseModel):
    text: str = Field(max_length=200_000)
    multi_column: bool = False


class TTestRequest(BaseModel):
    mode: Literal["one_sample", "two_sample", "paired", "summary_one_sample", "summary_two_sample"]
    group1: list[float] | None = None
    group2: list[float] | None = None
    text1: str | None = Field(default=None, max_length=200_000)
    text2: str | None = Field(default=None, max_length=200_000)
    name1: str = Field(default="组 A", max_length=40)
    name2: str = Field(default="组 B", max_length=40)
    mu0: float = 0.0
    n1: int | None = None
    mean1: float | None = None
    sd1: float | None = None
    n2: int | None = None
    mean2: float | None = None
    sd2: float | None = None
    equal_var: bool = False
    alpha: float = Field(default=0.05, gt=0.0, lt=0.5)
    alternative: Literal["two-sided", "greater", "less"] = "two-sided"
    method: Literal["auto", "student_t", "welch_t", "paired_t", "mann_whitney", "wilcoxon"] = "auto"


class ChiSquareRequest(BaseModel):
    mode: Literal["independence", "gof"] = "independence"
    observed: list[list[float]] | list[float] | str | None = None
    row_labels: list[str] | None = None
    col_labels: list[str] | None = None
    expected_probs: list[float] | None = None
    category_labels: list[str] | None = None
    alpha: float = Field(default=0.05, gt=0.0, lt=0.5)
    yates: bool = False
    method: Literal["auto", "chi2", "fisher"] = "auto"


class AnovaRequest(BaseModel):
    groups: dict[str, list[float]] | None = None
    groups_text: dict[str, str] | None = None
    pasted_columns: str | None = Field(default=None, max_length=250_000)
    alpha: float = Field(default=0.05, gt=0.0, lt=0.5)
    method: Literal["auto", "oneway_anova", "welch_anova", "kruskal_wallis"] = "auto"
    run_post_hoc: Literal["auto", "always", "never"] = "auto"


class BootstrapRequest(BaseModel):
    statistic: Literal["mean", "median", "mean_diff", "proportion"] = "mean"
    data: list[float] | None = None
    data2: list[float] | None = None
    text1: str | None = Field(default=None, max_length=200_000)
    text2: str | None = Field(default=None, max_length=200_000)
    successes: int | None = None
    trials: int | None = None
    ci_method: Literal["bca", "percentile"] = "bca"
    confidence_level: float = Field(default=0.95, ge=0.5, lt=0.999)
    n_boot: int = Field(default=2000, ge=100, le=5000)
    seed: int | None = 42


def _extract_series(arr: list[float] | None, text: str | None, max_len: int) -> list[float]:
    if arr is not None:
        return arr
    if text is not None:
        parsed = parse_numeric_text(text, max_len=max_len)
        return parsed.values.tolist()
    raise ValueError("请提供有效样本数据")


@router.post("/parse-preview")
def parse_preview(body: ParsePreviewRequest, request: Request) -> dict:
    """Preview parsed counts & ignored tokens without consuming daily quota."""
    settings = request.app.state.settings
    if body.multi_column:
        groups = parse_groups_from_columns(
            body.text,
            max_groups=settings.max_anova_groups,
            max_per_group=settings.max_group_size,
            max_total=settings.max_total_obs,
        )
        return {
            "groups": {
                k: {"n": v.n, "ignored_count": len(v.ignored_tokens), "ignored_sample": v.ignored_tokens[:5]}
                for k, v in groups.items()
            }
        }
    parsed = parse_numeric_text(body.text, max_len=settings.max_group_size)
    return {
        "n": parsed.n,
        "ignored_count": len(parsed.ignored_tokens),
        "ignored_sample": parsed.ignored_tokens[:8],
    }


@router.post("/t-test")
async def api_t_test(body: TTestRequest, request: Request, response: Response) -> dict:
    settings = request.app.state.settings

    def _compute() -> dict:
        if body.mode == "one_sample":
            x = _extract_series(body.group1, body.text1, settings.max_group_size)
            m = body.method if body.method in {"auto", "student_t", "wilcoxon"} else "auto"
            res = run_one_sample_t(
                x, mu0=body.mu0, alpha=body.alpha, alternative=body.alternative, method=m, group_name=body.name1
            )
        elif body.mode == "two_sample":
            x = _extract_series(body.group1, body.text1, settings.max_group_size)
            y = _extract_series(body.group2, body.text2, settings.max_group_size)
            m = body.method if body.method in {"auto", "student_t", "welch_t", "mann_whitney"} else "auto"
            res = run_two_sample_t(
                x, y, alpha=body.alpha, alternative=body.alternative, method=m, names=(body.name1, body.name2)
            )
        elif body.mode == "paired":
            x = _extract_series(body.group1, body.text1, settings.max_group_size)
            y = _extract_series(body.group2, body.text2, settings.max_group_size)
            m = body.method if body.method in {"auto", "paired_t", "wilcoxon"} else "auto"
            res = run_paired_t(
                x, y, alpha=body.alpha, alternative=body.alternative, method=m, names=(body.name1, body.name2)
            )
        elif body.mode == "summary_one_sample":
            if body.n1 is None or body.mean1 is None or body.sd1 is None:
                raise ValueError("单样本汇总模式必须提供 n1, mean1, sd1")
            res = run_summary_t(
                mode="one_sample",
                n1=body.n1,
                mean1=body.mean1,
                sd1=body.sd1,
                mu0=body.mu0,
                alpha=body.alpha,
                alternative=body.alternative,
                names=(body.name1, body.name2),
            )
        else:
            if body.n1 is None or body.mean1 is None or body.sd1 is None:
                raise ValueError("双样本汇总模式必须提供完整的两组 (n, mean, sd)")
            res = run_summary_t(
                mode="two_sample",
                n1=body.n1,
                mean1=body.mean1,
                sd1=body.sd1,
                n2=body.n2,
                mean2=body.mean2,
                sd2=body.sd2,
                equal_var=body.equal_var,
                alpha=body.alpha,
                alternative=body.alternative,
                names=(body.name1, body.name2),
            )
        return to_clean_dict(res)

    return await run_quota_guarded(request, response, kind="light", fn=_compute)


@router.post("/chi-square")
async def api_chi_square(body: ChiSquareRequest, request: Request, response: Response) -> dict:
    def _compute() -> dict:
        if body.observed is None:
            raise ValueError("请提供观测频数数据")
        if body.mode == "gof":
            if isinstance(body.observed, str):
                obs = parse_numeric_text(body.observed, max_len=20).values.tolist()
            else:
                obs = body.observed  # type: ignore[assignment]
            res = run_chi_square_gof(
                obs,
                expected_probs=body.expected_probs,
                category_labels=body.category_labels,
                alpha=body.alpha,
            )
        else:
            res = run_chi_square_independence(
                body.observed,  # type: ignore[arg-type]
                row_labels=body.row_labels,
                col_labels=body.col_labels,
                alpha=body.alpha,
                yates=body.yates,
                method=body.method,
            )
        return to_clean_dict(res)

    return await run_quota_guarded(request, response, kind="light", fn=_compute)


@router.post("/anova")
async def api_anova(body: AnovaRequest, request: Request, response: Response) -> dict:
    settings = request.app.state.settings

    def _compute() -> dict:
        if body.groups is not None:
            groups_data = body.groups
        elif body.groups_text is not None:
            groups_data = {
                k: parse_numeric_text(v, max_len=settings.max_group_size).values.tolist()
                for k, v in body.groups_text.items()
            }
        elif body.pasted_columns is not None:
            parsed = parse_groups_from_columns(
                body.pasted_columns,
                max_groups=settings.max_anova_groups,
                max_per_group=settings.max_group_size,
                max_total=settings.max_total_obs,
            )
            groups_data = {k: v.values.tolist() for k, v in parsed.items()}
        else:
            raise ValueError("请提供至少 3 组样本数据")

        res = run_oneway_anova(
            groups_data, alpha=body.alpha, method=body.method, run_post_hoc=body.run_post_hoc
        )
        return to_clean_dict(res)

    return await run_quota_guarded(request, response, kind="light", fn=_compute)


@router.post("/bootstrap")
async def api_bootstrap(body: BootstrapRequest, request: Request, response: Response) -> dict:
    settings = request.app.state.settings
    auth: AuthService = request.app.state.auth
    identity = auth.resolve_identity(request)
    max_boot = settings.user_max_boot if identity.tier == "user" else settings.guest_max_boot
    if body.n_boot > max_boot:
        raise QuotaExceededError(
            f"当前身份单次 Bootstrap 重抽样上限为 {max_boot} 次；登录邮箱账号可解锁最高 {settings.user_max_boot} 次。",
            code="tier_limit_exceeded",
            tier=identity.tier,
        )

    def _compute() -> dict:
        if body.statistic == "proportion" and body.successes is not None and body.trials is not None:
            x: list[float] = []
            y: list[float] | None = None
        else:
            x = _extract_series(body.data, body.text1, settings.max_group_size)
            y = (
                _extract_series(body.data2, body.text2, settings.max_group_size)
                if body.statistic == "mean_diff"
                else None
            )
        res = run_bootstrap_ci(
            x,
            data2=y,
            statistic=body.statistic,
            ci_method=body.ci_method,
            confidence_level=body.confidence_level,
            n_boot=body.n_boot,
            seed=body.seed,
            successes=body.successes,
            trials=body.trials,
        )
        return to_clean_dict(res)

    return await run_quota_guarded(request, response, kind="heavy", fn=_compute)
