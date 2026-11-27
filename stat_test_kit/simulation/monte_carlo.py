"""Chunked vectorized Monte Carlo simulations for classroom inference labs."""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from scipy import stats

from stat_test_kit.simulation.power import calculate_t_power
from stat_test_kit.types import SimulationResult


def _draw_zero_mean_unit_sd(
    rng: np.random.Generator,
    distribution: Literal["normal", "exponential", "uniform"],
    shape: tuple[int, int],
) -> np.ndarray:
    if distribution == "normal":
        return rng.standard_normal(size=shape)
    if distribution == "exponential":
        # Exp(1) - 1 has exact mean 0 and variance 1 (strong right skew)
        return rng.exponential(scale=1.0, size=shape) - 1.0
    if distribution == "uniform":
        # Uniform(-sqrt(3), sqrt(3)) has exact mean 0 and variance 1
        half = math.sqrt(3.0)
        return rng.uniform(-half, half, size=shape)
    raise ValueError("distribution 仅支持 'normal', 'exponential', 'uniform'")


def simulate_type1_error(
    *,
    n: int = 30,
    alpha: float = 0.05,
    n_sim: int = 2000,
    test_type: Literal["one_sample", "two_sample"] = "two_sample",
    distribution: Literal["normal", "exponential", "uniform"] = "normal",
    seed: int = 42,
) -> SimulationResult:
    """Simulate p-value distribution and empirical false-positive rate under H0."""
    if not (3 <= n <= 500):
        raise ValueError("模拟样本量 n 必须在 3 到 500 之间")
    if not (0.001 <= alpha < 0.5):
        raise ValueError("显著性水平 α 必须在 [0.001, 0.5) 之间")
    if not (100 <= n_sim <= 10000):
        raise ValueError("模拟次数 n_sim 必须在 100 到 10000 之间")

    rng = np.random.default_rng(seed)
    chunk_size = 1000
    p_values = np.empty(n_sim, dtype=np.float64)

    for start in range(0, n_sim, chunk_size):
        end = min(n_sim, start + chunk_size)
        c = end - start
        if test_type == "one_sample":
            x = _draw_zero_mean_unit_sd(rng, distribution, (c, n))
            means = np.mean(x, axis=1)
            sds = np.std(x, axis=1, ddof=1)
            t_vals = np.where(sds > 0, means / (sds / math.sqrt(n)), 0.0)
            p_values[start:end] = 2.0 * stats.t.sf(np.abs(t_vals), df=n - 1)
        else:
            x = _draw_zero_mean_unit_sd(rng, distribution, (c, n))
            y = _draw_zero_mean_unit_sd(rng, distribution, (c, n))
            m1, m2 = np.mean(x, axis=1), np.mean(y, axis=1)
            v1, v2 = np.var(x, axis=1, ddof=1), np.var(y, axis=1, ddof=1)
            sp = np.sqrt(0.5 * (v1 + v2))
            se = sp * math.sqrt(2.0 / n)
            t_vals = np.where(se > 0, (m1 - m2) / se, 0.0)
            p_values[start:end] = 2.0 * stats.t.sf(np.abs(t_vals), df=2 * n - 2)

    rejected = int(np.sum(p_values < alpha))
    emp_rate = rejected / float(n_sim)
    counts, edges = np.histogram(p_values, bins=20, range=(0.0, 1.0))
    centers = (0.5 * (edges[:-1] + edges[1:])).tolist()

    interp = (
        f"在原假设 H₀ 为真（真实差异 = 0，总体分布：{distribution}，每组 n = {n}）下重复检验 {n_sim} 次，"
        f"共出现 {rejected} 次“假阳性”（经验第一类错误率 = {emp_rate * 100:.2f}%，名义 α = {alpha * 100:.2f}%）。"
        "正态假设成立时，H₀ 下的 p 值服从 [0, 1] 均匀分布。"
    )
    warnings = [
        "【p-hacking 教学提醒】即使两组完全没有真实差异，只要反复换指标或多次偷看数据做 20 次检验，至少出现一次 p < 0.05 假阳性的概率就会飙升至 1 - 0.95²⁰ ≈ 64.2%。"
    ]
    if distribution == "exponential" and n < 15:
        warnings.append(
            "【偏态小样本提示】当总体严重右偏（指数分布）且样本量较小时，单样本 t 检验的实际第一类错误率可能偏离名义 α，可调大 n 观察中心极限定理的缓冲效应。"
        )

    return SimulationResult(
        sim_kind="type1_error",
        title="第一类错误与 H₀ 下 p 值分布模拟",
        params={
            "n": n,
            "alpha": alpha,
            "n_sim": n_sim,
            "test_type": test_type,
            "distribution": distribution,
        },
        metrics={
            "nominal_alpha": float(alpha),
            "empirical_type1_rate": float(emp_rate),
            "false_positives": rejected,
            "n_sim": n_sim,
            "median_p": float(np.median(p_values)),
        },
        seed=int(seed),
        interpretation=interp,
        warnings=warnings,
        plot_data={
            "kind": "type1_error",
            "bin_centers": centers,
            "bin_edges": edges.tolist(),
            "counts": [int(c) for c in counts.tolist()],
            "expected_uniform_count": float(n_sim / 20.0),
            "alpha": float(alpha),
            "empirical_rate": float(emp_rate),
        },
    )


def simulate_ci_coverage(
    *,
    n: int = 25,
    true_mean: float = 0.0,
    true_sd: float = 1.0,
    confidence_level: float = 0.95,
    n_sim: int = 1000,
    show_intervals: int = 100,
    seed: int = 42,
) -> SimulationResult:
    """Demonstrate frequentist confidence interval coverage rate over repeated samples."""
    if not (3 <= n <= 500):
        raise ValueError("样本量 n 必须在 3 到 500 之间")
    if true_sd <= 0:
        raise ValueError("总体标准差 true_sd 必须大于 0")
    if not (0.5 <= confidence_level <= 0.99):
        raise ValueError("置信水平必须在 [0.5, 0.99] 之间")
    if not (100 <= n_sim <= 10000):
        raise ValueError("模拟次数 n_sim 必须在 100 到 10000 之间")

    rng = np.random.default_rng(seed)
    chunk_size = 1000
    t_crit = float(stats.t.ppf(0.5 + confidence_level / 2.0, df=n - 1))
    show_k = min(max(20, show_intervals), min(n_sim, 150))

    covered_total = 0
    width_sum = 0.0
    intervals_preview: list[dict[str, float | bool | int]] = []

    for start in range(0, n_sim, chunk_size):
        end = min(n_sim, start + chunk_size)
        c = end - start
        draws = rng.normal(loc=true_mean, scale=true_sd, size=(c, n))
        means = np.mean(draws, axis=1)
        sds = np.std(draws, axis=1, ddof=1)
        half = t_crit * (sds / math.sqrt(n))
        lows = means - half
        highs = means + half
        hit = (lows <= true_mean) & (true_mean <= highs)
        covered_total += int(np.sum(hit))
        width_sum += float(np.sum(2.0 * half))

        if len(intervals_preview) < show_k:
            take = min(c, show_k - len(intervals_preview))
            for i in range(take):
                idx = start + i + 1
                intervals_preview.append(
                    {
                        "index": idx,
                        "mean": float(means[i]),
                        "low": float(lows[i]),
                        "high": float(highs[i]),
                        "covered": bool(hit[i]),
                    }
                )

    coverage_rate = covered_total / float(n_sim)
    avg_width = width_sum / float(n_sim)
    pct = int(round(confidence_level * 100))

    interp = (
        f"重复抽取 {n_sim} 组样本（每组 n = {n}，总体真值 μ = {true_mean}）并构造 {pct}% t 置信区间，"
        f"共有 {covered_total} 条区间成功盖住真值（经验覆盖率 = {coverage_rate * 100:.2f}%，理论目标 {pct}%），"
        f"平均区间宽度 = {avg_width:.3f}。下图直观展示前 {len(intervals_preview)} 条区间（蓝色命中、红色漏失）。"
    )
    return SimulationResult(
        sim_kind="ci_coverage",
        title="置信区间频率派覆盖率模拟",
        params={
            "n": n,
            "true_mean": true_mean,
            "true_sd": true_sd,
            "confidence_level": confidence_level,
            "n_sim": n_sim,
            "show_intervals": len(intervals_preview),
        },
        metrics={
            "nominal_confidence": float(confidence_level),
            "coverage_rate": float(coverage_rate),
            "covered_count": covered_total,
            "missed_count": n_sim - covered_total,
            "avg_width": float(avg_width),
        },
        seed=int(seed),
        interpretation=interp,
        warnings=[
            f"【常见误解纠偏】图中每条区间要么盖住了真值 μ = {true_mean}，要么没有盖住；“{pct}%”描述的是这套构造方法的长期命中比例，而非单条固定区间的概率。"
        ],
        plot_data={
            "kind": "ci_coverage",
            "true_mean": float(true_mean),
            "intervals": intervals_preview,
            "coverage_rate": float(coverage_rate),
            "confidence_level": float(confidence_level),
        },
    )


def simulate_t_power(
    *,
    mode: Literal["one_sample", "two_sample", "paired"] = "two_sample",
    effect_size_d: float = 0.5,
    n: int = 30,
    alpha: float = 0.05,
    alternative: Literal["two-sided", "greater", "less"] = "two-sided",
    n_sim: int = 2000,
    seed: int = 42,
) -> SimulationResult:
    """Monte Carlo empirical power simulation for the t-test family cross-checked with exact power."""
    if not (3 <= n <= 500):
        raise ValueError("模拟样本量 n 必须在 3 到 500 之间")
    if not (100 <= n_sim <= 10000):
        raise ValueError("模拟次数 n_sim 必须在 100 到 10000 之间")
    analytical_power = calculate_t_power(
        mode=mode, effect_size_d=effect_size_d, n=n, alpha=alpha, alternative=alternative
    )

    rng = np.random.default_rng(seed)
    chunk_size = 1000
    t_stats = np.empty(n_sim, dtype=np.float64)
    p_values = np.empty(n_sim, dtype=np.float64)
    df = (n - 1) if mode in {"one_sample", "paired"} else (2 * n - 2)

    for start in range(0, n_sim, chunk_size):
        end = min(n_sim, start + chunk_size)
        c = end - start
        if mode in {"one_sample", "paired"}:
            x = rng.normal(loc=effect_size_d, scale=1.0, size=(c, n))
            means = np.mean(x, axis=1)
            sds = np.std(x, axis=1, ddof=1)
            t_chunk = np.where(sds > 0, means / (sds / math.sqrt(n)), 0.0)
        else:
            x = rng.normal(loc=effect_size_d, scale=1.0, size=(c, n))
            y = rng.normal(loc=0.0, scale=1.0, size=(c, n))
            m1, m2 = np.mean(x, axis=1), np.mean(y, axis=1)
            v1, v2 = np.var(x, axis=1, ddof=1), np.var(y, axis=1, ddof=1)
            se = np.sqrt(0.5 * (v1 + v2)) * math.sqrt(2.0 / n)
            t_chunk = np.where(se > 0, (m1 - m2) / se, 0.0)

        t_stats[start:end] = t_chunk
        if alternative == "two-sided":
            p_values[start:end] = 2.0 * stats.t.sf(np.abs(t_chunk), df=df)
        elif alternative == "greater":
            p_values[start:end] = stats.t.sf(t_chunk, df=df)
        else:
            p_values[start:end] = stats.t.cdf(t_chunk, df=df)

    rejected = int(np.sum(p_values < alpha))
    emp_power = rejected / float(n_sim)
    type2_rate = 1.0 - emp_power
    counts, edges = np.histogram(t_stats, bins=30)
    centers = (0.5 * (edges[:-1] + edges[1:])).tolist()

    crit = float(stats.t.ppf(1.0 - alpha / 2.0, df)) if alternative == "two-sided" else (
        float(stats.t.ppf(1.0 - alpha, df)) if alternative == "greater" else float(stats.t.ppf(alpha, df))
    )

    interp = (
        f"在真实效应量 d = {effect_size_d:.2f}、每组 n = {n}、α = {alpha} 条件下模拟 {n_sim} 次实验，"
        f"成功检出显著差异 {rejected} 次：经验检验效能 = {emp_power * 100:.2f}%（非中心 t 解析值 = {analytical_power * 100:.2f}%），"
        f"经验第二类错误率 β = {type2_rate * 100:.2f}%。"
    )
    return SimulationResult(
        sim_kind="empirical_power",
        title="t 检验效能 (Power) 蒙特卡洛交叉验证",
        params={
            "mode": mode,
            "effect_size_d": effect_size_d,
            "n": n,
            "alpha": alpha,
            "alternative": alternative,
            "n_sim": n_sim,
        },
        metrics={
            "empirical_power": float(emp_power),
            "analytical_power": float(analytical_power),
            "type2_error_beta": float(type2_rate),
            "detected_count": rejected,
            "n_sim": n_sim,
        },
        seed=int(seed),
        interpretation=interp,
        warnings=[
            "【效能实践建议】科研与教学实验通常要求检验效能 Power ≥ 80%（即漏检真差异的概率 β ≤ 20%）。"
        ],
        plot_data={
            "kind": "empirical_power",
            "t_bin_centers": centers,
            "t_counts": [int(c) for c in counts.tolist()],
            "crit": crit,
            "alternative": alternative,
            "empirical_power": float(emp_power),
            "analytical_power": float(analytical_power),
        },
    )
