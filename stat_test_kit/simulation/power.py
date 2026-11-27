"""Analytical noncentral-t power and sample-size calculator for the t-test family."""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from scipy import stats

from stat_test_kit.types import PowerCurveResult

TMode = Literal["one_sample", "two_sample", "paired"]
Alternative = Literal["two-sided", "greater", "less"]


def _validate_power_inputs(
    mode: TMode,
    effect_size_d: float,
    alpha: float,
    alternative: Alternative,
    ratio: float,
) -> None:
    if mode not in {"one_sample", "two_sample", "paired"}:
        raise ValueError("mode 仅支持 'one_sample', 'two_sample', 'paired'")
    if not (0.0 < alpha < 0.5):
        raise ValueError("显著性水平 α 必须在 (0, 0.5) 之间")
    if alternative not in {"two-sided", "greater", "less"}:
        raise ValueError("alternative 仅支持 'two-sided', 'greater', 'less'")
    if not math.isfinite(effect_size_d) or abs(effect_size_d) < 1e-4 or abs(effect_size_d) > 10.0:
        raise ValueError("效应量 |d| 需在 [0.0001, 10] 之间")
    if not (0.1 <= ratio <= 10.0):
        raise ValueError("样本量比例 ratio 需在 [0.1, 10] 之间")


def calculate_t_power(
    *,
    mode: TMode,
    effect_size_d: float,
    n: int,
    alpha: float = 0.05,
    alternative: Alternative = "two-sided",
    ratio: float = 1.0,
) -> float:
    """Exact analytical power via noncentral t-distribution for 1-sample, 2-sample, or paired t-tests."""
    _validate_power_inputs(mode, effect_size_d, alpha, alternative, ratio)
    if n < 2:
        raise ValueError("每组样本量 n 至少为 2")

    if mode in {"one_sample", "paired"}:
        df = float(n - 1)
        ncp = effect_size_d * math.sqrt(n)
    else:
        n2 = max(2, int(round(n * ratio)))
        df = float(n + n2 - 2)
        ncp = effect_size_d * math.sqrt((n * n2) / (n + n2))

    if alternative == "two-sided":
        crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        if df > 1000 or abs(ncp) > 25.0:
            sd_approx = math.sqrt(1.0 + (ncp * ncp) / (2.0 * df))
            power = float(
                stats.norm.sf((crit - ncp) / sd_approx)
                + stats.norm.cdf((-crit - ncp) / sd_approx)
            )
        else:
            power = float(stats.nct.sf(crit, df, ncp) + stats.nct.cdf(-crit, df, ncp))
    elif alternative == "greater":
        crit = float(stats.t.ppf(1.0 - alpha, df))
        if df > 1000 or abs(ncp) > 25.0:
            sd_approx = math.sqrt(1.0 + (ncp * ncp) / (2.0 * df))
            power = float(stats.norm.sf((crit - ncp) / sd_approx))
        else:
            power = float(stats.nct.sf(crit, df, ncp))
    else:
        crit = float(stats.t.ppf(alpha, df))
        if df > 1000 or abs(ncp) > 25.0:
            sd_approx = math.sqrt(1.0 + (ncp * ncp) / (2.0 * df))
            power = float(stats.norm.cdf((crit - ncp) / sd_approx))
        else:
            power = float(stats.nct.cdf(crit, df, ncp))

    if not math.isfinite(power):
        sd_approx = math.sqrt(1.0 + (ncp * ncp) / (2.0 * df))
        power = float(stats.norm.sf((abs(crit) - abs(ncp)) / sd_approx))

    return float(min(1.0, max(0.0, power)))


def calculate_t_sample_size(
    *,
    mode: TMode,
    effect_size_d: float,
    target_power: float = 0.80,
    alpha: float = 0.05,
    alternative: Alternative = "two-sided",
    ratio: float = 1.0,
) -> PowerCurveResult:
    """Solve minimum integer sample size n achieving target_power and build a Power vs n curve."""
    _validate_power_inputs(mode, effect_size_d, alpha, alternative, ratio)
    if not (0.1 <= target_power <= 0.999):
        raise ValueError("目标检验效能 target_power 必须在 [0.1, 0.999] 之间")

    # Handle direction for one-sided tests cleanly
    d_eff = abs(effect_size_d) if alternative != "less" else -abs(effect_size_d)

    # Exponential bracketing followed by binary search
    max_n = 50000
    lo, hi = 2, 4
    while hi < max_n and calculate_t_power(
        mode=mode, effect_size_d=d_eff, n=hi, alpha=alpha, alternative=alternative, ratio=ratio
    ) < target_power:
        lo = hi
        hi = min(max_n, hi * 2)

    if calculate_t_power(mode=mode, effect_size_d=d_eff, n=hi, alpha=alpha, alternative=alternative, ratio=ratio) < target_power:
        raise ValueError("效应量过小或目标效能过高，所需每组样本量超过 50,000 上限")

    while lo < hi:
        mid = (lo + hi) // 2
        p_mid = calculate_t_power(
            mode=mode, effect_size_d=d_eff, n=mid, alpha=alpha, alternative=alternative, ratio=ratio
        )
        if p_mid >= target_power:
            hi = mid
        else:
            lo = mid + 1

    req_n = lo
    achieved = calculate_t_power(
        mode=mode, effect_size_d=d_eff, n=req_n, alpha=alpha, alternative=alternative, ratio=ratio
    )
    req_n2 = max(2, int(round(req_n * ratio))) if mode == "two_sample" else None
    total_n = req_n + req_n2 if req_n2 is not None else req_n

    max_plot_n = max(30, int(round(req_n * 1.8)))
    raw_ns = np.unique(np.round(np.linspace(3, max_plot_n, 28)).astype(int))
    if req_n not in raw_ns:
        raw_ns = np.sort(np.append(raw_ns, req_n))
    curve_n = [int(v) for v in raw_ns.tolist()]
    curve_power = [
        calculate_t_power(
            mode=mode, effect_size_d=d_eff, n=nv, alpha=alpha, alternative=alternative, ratio=ratio
        )
        for nv in curve_n
    ]

    if mode == "two_sample":
        formula = (
            r"\delta = d\sqrt{\frac{n_1 n_2}{n_1 + n_2}},\quad df = n_1 + n_2 - 2,\quad "
            r"\text{Power} = P(|T_{df,\delta}| > t_{1-\alpha/2,\,df})"
        )
        mode_zh = "独立双样本 t 检验"
        interp = (
            f"在 {mode_zh}（α = {alpha}, 效应量 d = {abs(effect_size_d):.2f}, 目标效能 = {target_power:.0%}）下，"
            f"第一组至少需 n₁ = {req_n}、第二组需 n₂ = {req_n2}（总样本量 N = {total_n}），"
            f"此时实际检验效能为 {achieved * 100:.2f}%。"
        )
    else:
        formula = (
            r"\delta = d\sqrt{n},\quad df = n - 1,\quad "
            r"\text{Power} = P(|T_{df,\delta}| > t_{1-\alpha/2,\,df})"
        )
        mode_zh = "单样本 t 检验" if mode == "one_sample" else "配对样本 t 检验"
        unit = "对配对样本" if mode == "paired" else "个观测样本"
        interp = (
            f"在 {mode_zh}（α = {alpha}, 效应量 d = {abs(effect_size_d):.2f}, 目标效能 = {target_power:.0%}）下，"
            f"至少需要 n = {req_n} {unit}，此时实际检验效能为 {achieved * 100:.2f}%。"
        )

    return PowerCurveResult(
        mode=mode,
        effect_size_d=float(effect_size_d),
        alpha=float(alpha),
        alternative=alternative,
        target_power=float(target_power),
        ratio=float(ratio),
        required_n=req_n,
        required_n_group2=req_n2,
        total_n=total_n,
        achieved_power=achieved,
        curve_n=curve_n,
        curve_power=curve_power,
        formula_latex=formula,
        interpretation=interp,
        plot_data={
            "kind": "power",
            "mode": mode,
            "curve_n": curve_n,
            "curve_power": curve_power,
            "required_n": req_n,
            "target_power": float(target_power),
            "achieved_power": achieved,
        },
    )
