"""Analytical confidence intervals and chunked vectorized Bootstrap (Percentile & BCa)."""

from __future__ import annotations

import math
from typing import Literal, Sequence

import numpy as np
from scipy import stats

from stat_test_kit.parsing import validate_numeric_array
from stat_test_kit.reporting.latex import build_three_line_table, make_step
from stat_test_kit.types import BootstrapResult

BootStat = Literal["mean", "median", "mean_diff", "proportion"]


def _wilson_ci(successes: int, trials: int, confidence_level: float) -> tuple[float, float]:
    z = float(stats.norm.ppf(0.5 + confidence_level / 2.0))
    p_hat = successes / trials
    z2 = z * z
    denom = 1.0 + z2 / trials
    center = (p_hat + z2 / (2.0 * trials)) / denom
    half = (z / denom) * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * trials)) / trials)
    return max(0.0, center - half), min(1.0, center + half)


def _jackknife_median(arr: np.ndarray) -> np.ndarray:
    """Exact O(n log n) leave-one-out medians using sorted order statistics."""
    n = arr.size
    order = np.argsort(arr)
    sorted_vals = arr[order]
    m = n - 1
    jk_sorted = np.empty(n, dtype=np.float64)
    if m % 2 == 1:
        k = m // 2
        # Removing index <= k shifts median right to sorted_vals[k+1]; removing > k keeps sorted_vals[k]
        jk_sorted[: k + 1] = sorted_vals[k + 1]
        jk_sorted[k + 1 :] = sorted_vals[k]
    else:
        k1, k2 = m // 2 - 1, m // 2
        # Removing i <= k1 -> (k1+1, k2+1); removing i == k2 -> (k1, k2+1); removing i > k2 -> (k1, k2)
        jk_sorted[: k1 + 1] = 0.5 * (sorted_vals[k1 + 1] + sorted_vals[k2 + 1])
        jk_sorted[k2] = 0.5 * (sorted_vals[k1] + sorted_vals[k2 + 1])
        jk_sorted[k2 + 1 :] = 0.5 * (sorted_vals[k1] + sorted_vals[k2])
    return jk_sorted


def _bca_interval(
    boot_stats: np.ndarray,
    observed: float,
    jackknife_vals: np.ndarray,
    confidence_level: float,
) -> tuple[float, float, str, str | None]:
    alpha = 1.0 - confidence_level
    prop_less = float(np.mean(boot_stats < observed))
    if prop_less <= 0.0 or prop_less >= 1.0 or float(np.ptp(boot_stats)) == 0.0:
        low, high = np.percentile(boot_stats, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
        return (
            float(low),
            float(high),
            "percentile",
            "重抽样分布退化或观测值位于边界，BCa 偏差修正不可用，已自动回退为 Percentile 百分位法。",
        )

    z0 = float(stats.norm.ppf(prop_less))
    jk_mean = float(np.mean(jackknife_vals))
    jk_diff = jk_mean - jackknife_vals
    denom = float(6.0 * (np.sum(jk_diff ** 2) ** 1.5))
    if denom == 0.0 or not math.isfinite(denom):
        low, high = np.percentile(boot_stats, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
        return (
            float(low),
            float(high),
            "percentile",
            "Jackknife 加速项分母为 0（零方差或离散平台），已自动回退为 Percentile 百分位法。",
        )

    acc = float(np.sum(jk_diff ** 3) / denom)
    z_low = float(stats.norm.ppf(alpha / 2.0))
    z_high = float(stats.norm.ppf(1.0 - alpha / 2.0))

    def _adj(z_a: float) -> float:
        d = 1.0 - acc * (z0 + z_a)
        if abs(d) < 1e-12:
            return float("nan")
        return float(stats.norm.cdf(z0 + (z0 + z_a) / d))

    a1, a2 = _adj(z_low), _adj(z_high)
    if not (math.isfinite(a1) and math.isfinite(a2)) or a1 <= 0.0 or a2 >= 1.0 or a1 >= a2:
        low, high = np.percentile(boot_stats, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
        return (
            float(low),
            float(high),
            "percentile",
            "BCa 分位点超出有效区间，已自动回退为 Percentile 百分位法。",
        )

    low, high = np.percentile(boot_stats, [100.0 * a1, 100.0 * a2])
    return float(low), float(high), "bca", None


def run_bootstrap_ci(
    data: Sequence[float],
    *,
    data2: Sequence[float] | None = None,
    statistic: BootStat = "mean",
    ci_method: Literal["bca", "percentile"] = "bca",
    confidence_level: float = 0.95,
    n_boot: int = 2000,
    seed: int | None = 42,
    successes: int | None = None,
    trials: int | None = None,
) -> BootstrapResult:
    """Compute analytical CI (when defined) and chunked vectorized Bootstrap CI."""
    if not (0.5 <= confidence_level < 0.999):
        raise ValueError("置信水平必须在 [0.5, 0.999) 之间")
    if not (100 <= n_boot <= 5000):
        raise ValueError("Bootstrap 重抽样次数必须在 100 到 5000 之间")
    if ci_method not in {"bca", "percentile"}:
        raise ValueError("ci_method 仅支持 'bca' 或 'percentile'")

    rng = np.random.default_rng(seed)
    chunk_size = 500
    boot_stats = np.empty(n_boot, dtype=np.float64)
    analytical_name: str | None = None
    analytical_low: float | None = None
    analytical_high: float | None = None
    alpha = 1.0 - confidence_level

    if statistic == "proportion":
        if successes is not None and trials is not None:
            if trials < 2 or trials > 20000 or successes < 0 or successes > trials:
                raise ValueError("比例估计要求 2 ≤ trials ≤ 20000 且 0 ≤ successes ≤ trials")
            k_succ, n_tr = int(successes), int(trials)
        else:
            arr = validate_numeric_array(data, name="比例样本", min_len=2, max_len=5000)
            if not np.all((arr == 0.0) | (arr == 1.0)):
                raise ValueError("比例估计原始样本仅接受 0/1 编码数据（或直接输入成功次数 successes 与总次数 trials）")
            k_succ, n_tr = int(np.sum(arr == 1.0)), int(arr.size)

        observed = k_succ / n_tr
        stat_label = "总体比例 (Proportion)"
        # Vectorized binomial resampling is exact and O(n_boot) memory
        boot_stats = rng.binomial(n_tr, observed, size=n_boot).astype(np.float64) / n_tr
        # Exact leave-one-out jackknife for k successes in n trials
        jk = np.empty(n_tr, dtype=np.float64)
        jk[:k_succ] = (k_succ - 1) / (n_tr - 1)
        jk[k_succ:] = k_succ / (n_tr - 1)
        analytical_name = "Wilson Score 解析置信区间"
        analytical_low, analytical_high = _wilson_ci(k_succ, n_tr, confidence_level)
        n_summary = f"{k_succ}/{n_tr}"
    elif statistic in {"mean", "median"}:
        x = validate_numeric_array(data, name="样本", min_len=2, max_len=5000)
        n = x.size
        n_summary = f"n = {n}"
        if statistic == "mean":
            observed = float(np.mean(x))
            stat_label = "总体均值 (Mean)"
            total_sum = float(np.sum(x))
            jk = (total_sum - x) / (n - 1)
            sd = float(np.std(x, ddof=1))
            if sd > 0:
                se = sd / math.sqrt(n)
                t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, n - 1))
                analytical_name = "经典 t 分布解析置信区间"
                analytical_low = observed - t_crit * se
                analytical_high = observed + t_crit * se
            else:
                analytical_name = "经典 t 分布解析置信区间"
                analytical_low = observed
                analytical_high = observed
        else:
            observed = float(np.median(x))
            stat_label = "总体中位数 (Median)"
            jk = _jackknife_median(x)

        for start in range(0, n_boot, chunk_size):
            end = min(n_boot, start + chunk_size)
            idx = rng.integers(0, n, size=(end - start, n))
            samples = x[idx]
            boot_stats[start:end] = (
                np.mean(samples, axis=1) if statistic == "mean" else np.median(samples, axis=1)
            )
    elif statistic == "mean_diff":
        if data2 is None:
            raise ValueError("双组均值差 Bootstrap 必须提供 data2")
        x = validate_numeric_array(data, name="组 A", min_len=2, max_len=5000)
        y = validate_numeric_array(data2, name="组 B", min_len=2, max_len=5000)
        n1, n2 = x.size, y.size
        n_summary = f"n₁={n1}, n₂={n2}"
        m1, m2 = float(np.mean(x)), float(np.mean(y))
        observed = m1 - m2
        stat_label = "双组均值差 (Mean Difference)"

        # Stratified two-sample jackknife
        sum1, sum2 = float(np.sum(x)), float(np.sum(y))
        jk1 = (sum1 - x) / (n1 - 1) - m2
        jk2 = m1 - (sum2 - y) / (n2 - 1)
        jk = np.concatenate([jk1, jk2])

        v1, v2 = float(np.var(x, ddof=1)), float(np.var(y, ddof=1))
        se = math.sqrt(v1 / n1 + v2 / n2)
        analytical_name = "Welch t 解析置信区间"
        if se > 0:
            a, b = v1 / n1, v2 / n2
            df = ((a + b) ** 2) / ((a ** 2) / (n1 - 1) + (b ** 2) / (n2 - 1))
            t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
            analytical_low, analytical_high = observed - t_crit * se, observed + t_crit * se
        else:
            analytical_low, analytical_high = observed, observed

        for start in range(0, n_boot, chunk_size):
            end = min(n_boot, start + chunk_size)
            c = end - start
            idx1 = rng.integers(0, n1, size=(c, n1))
            idx2 = rng.integers(0, n2, size=(c, n2))
            boot_stats[start:end] = np.mean(x[idx1], axis=1) - np.mean(y[idx2], axis=1)
    else:
        raise ValueError(f"不支持的统计量类型: {statistic}")

    boot_mean = float(np.mean(boot_stats))
    boot_se = float(np.std(boot_stats, ddof=1))
    bias = boot_mean - observed
    fallback_note: str | None = None

    if ci_method == "bca":
        ci_low, ci_high, used_method, fallback_note = _bca_interval(
            boot_stats, observed, jk, confidence_level
        )
    else:
        low, high = np.percentile(boot_stats, [100.0 * alpha / 2.0, 100.0 * (1.0 - alpha / 2.0)])
        ci_low, ci_high, used_method = float(low), float(high), "percentile"

    # Build histogram bins (degenerate constant case handled cleanly)
    if float(np.ptp(boot_stats)) == 0.0:
        edges = np.linspace(observed - 0.5, observed + 0.5, 11)
        counts = np.zeros(10, dtype=int)
        counts[5] = n_boot
    else:
        counts, edges = np.histogram(boot_stats, bins=30)

    centers = (0.5 * (edges[:-1] + edges[1:])).tolist()
    hist_dict = {
        "bin_edges": edges.tolist(),
        "bin_centers": centers,
        "counts": [int(c) for c in counts.tolist()],
    }

    pct = int(round(confidence_level * 100))
    method_label = "BCa (偏差校正与加速法)" if used_method == "bca" else "Percentile (百分位法)"
    apa_zh = (
        f"基于 B = {n_boot} 次 Bootstrap 重抽样（{method_label}），{stat_label}的点估计为 "
        f"{observed:.4f}（Bootstrap SE = {boot_se:.4f}, 偏差 = {bias:.4f}），"
        f"{pct}% 置信区间为 [{ci_low:.4f}, {ci_high:.4f}]。"
    )
    apa_en = (
        f"Bootstrap estimation (B = {n_boot}, {used_method.upper()}) for {statistic} yielded "
        f"estimate = {observed:.4f} (SE = {boot_se:.4f}, bias = {bias:.4f}), "
        f"{pct}% CI [{ci_low:.4f}, {ci_high:.4f}]."
    )

    warnings = [
        f"【置信区间正确解读】{pct}% 置信区间表示在相同抽样机制下重复构造大量区间时，约有 {pct}% 会覆盖总体真值，而非“真值落入当前区间的概率为 {pct}%”。"
    ]
    if fallback_note:
        warnings.insert(0, f"【BCa 回退提示】{fallback_note}")
    if analytical_low is not None and analytical_high is not None:
        w_boot = ci_high - ci_low
        w_ana = analytical_high - analytical_low
        if w_ana > 0 and abs(w_boot - w_ana) / w_ana > 0.25:
            warnings.append(
                "【解析法 vs Bootstrap 差异提醒】Bootstrap 置信区间宽度与参数解析法相差超过 25%，提示样本可能存在明显偏态、重尾或离群值，建议重点参考 BCa Bootstrap 结果。"
            )

    derivations = [
        make_step(
            "1. 有放回重抽样构造经验抽样分布",
            r"\hat{\theta}^{*(b)} = T(X^{*(b)}),\quad b = 1, 2, \dots, B",
            rf"\hat{{\theta}} = {observed:.4f},\quad B = {n_boot},\quad \overline{{\theta}}^* = {boot_mean:.4f}",
        ),
        make_step(
            "2. 估计 Bootstrap 标准误与偏差",
            r"SE_{\text{boot}} = \sqrt{\frac{1}{B-1}\sum_{b=1}^{B}(\hat{\theta}^{*(b)} - \overline{\theta}^*)^2},\quad \widehat{\text{Bias}} = \overline{\theta}^* - \hat{\theta}",
            rf"SE_{{\text{{boot}}}} = {boot_se:.4f},\quad \widehat{{\text{{Bias}}}} = {bias:.4f}",
        ),
        make_step(
            f"3. 计算 {pct}% 置信区间 ({used_method.upper()})",
            r"CI_{\text{BCa}} = \left[\hat{\theta}^*_{(\alpha_1)},\, \hat{\theta}^*_{(\alpha_2)}\right]"
            if used_method == "bca"
            else r"CI_{\text{perc}} = \left[\hat{\theta}^*_{(\alpha/2)},\, \hat{\theta}^*_{(1-\alpha/2)}\right]",
            rf"CI_{{{pct}\%}} = [{ci_low:.4f},\, {ci_high:.4f}]",
        ),
    ]

    table_rows = [
        [
            f"Bootstrap ({used_method.upper()})",
            f"{observed:.4f}",
            f"{boot_se:.4f}",
            f"[{ci_low:.4f}, {ci_high:.4f}]",
        ]
    ]
    if analytical_low is not None and analytical_high is not None:
        table_rows.append(
            [
                analytical_name or "解析置信区间",
                f"{observed:.4f}",
                "-",
                f"[{analytical_low:.4f}, {analytical_high:.4f}]",
            ]
        )
    latex_table = build_three_line_table(
        f"{stat_label} {pct}% 置信区间估计对照 ({n_summary})",
        ["估计方法", "点估计", "标准误 SE", f"{pct}% 置信区间"],
        table_rows,
    )

    return BootstrapResult(
        statistic_name=stat_label,
        observed=observed,
        boot_mean=boot_mean,
        boot_se=boot_se,
        bias=bias,
        confidence_level=confidence_level,
        ci_method_requested=ci_method,
        ci_method_used=used_method,
        ci_low=ci_low,
        ci_high=ci_high,
        n_boot=n_boot,
        seed=seed,
        analytical_ci_name=analytical_name,
        analytical_ci_low=analytical_low,
        analytical_ci_high=analytical_high,
        histogram=hist_dict,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "bootstrap",
            "statistic_name": stat_label,
            "observed": observed,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "analytical_ci_low": analytical_low,
            "analytical_ci_high": analytical_high,
            "histogram": hist_dict,
            "confidence_level": confidence_level,
        },
    )
