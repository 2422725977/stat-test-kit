"""Statistical assumption checks, IQR outlier detection, and automatic method routing."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import stats

from stat_test_kit.types import AssumptionCheck


def _qq_quantiles(values: np.ndarray, label: str) -> dict[str, Any]:
    arr = np.sort(np.asarray(values, dtype=np.float64))
    n = arr.size
    probs = (np.arange(1, n + 1) - 0.5) / n
    theoretical = stats.norm.ppf(probs)
    mean = float(np.mean(arr))
    sd = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    line_y = (mean + sd * theoretical).tolist()
    return {
        "label": label,
        "theoretical": theoretical.tolist(),
        "observed": arr.tolist(),
        "line_y": line_y,
    }


def check_normality(
    values: np.ndarray,
    label: str,
    alpha: float = 0.05,
) -> tuple[AssumptionCheck, dict[str, Any]]:
    """Run Shapiro-Wilk normality check with safe handling of n < 3 and zero variance."""
    arr = np.asarray(values, dtype=np.float64)
    qq = _qq_quantiles(arr, label)
    n = arr.size

    if n < 3:
        return (
            AssumptionCheck(
                name=f"正态性检验 ({label})",
                statistic=None,
                p_value=None,
                passed=None,
                detail=f"样本量 n = {n} < 3，无法运行 Shapiro-Wilk 正态性检验，已跳过。",
            ),
            qq,
        )

    if float(np.ptp(arr)) == 0.0:
        return (
            AssumptionCheck(
                name=f"正态性检验 ({label})",
                statistic=None,
                p_value=None,
                passed=False,
                detail=f"样本「{label}」所有观测值完全相同（零方差），不满足连续正态分布假设。",
            ),
            qq,
        )

    w_stat, p_val = stats.shapiro(arr)
    w_f = float(w_stat)
    p_f = float(p_val)
    passed = p_f >= alpha
    detail = (
        f"Shapiro-Wilk W = {w_f:.4f}, p = {p_f:.4f} "
        + ("≥ α，未见明显偏离正态。" if passed else "< α，样本分布显著偏离正态。")
    )
    return (
        AssumptionCheck(
            name=f"正态性检验 ({label})",
            statistic=w_f,
            p_value=p_f,
            passed=passed,
            detail=detail,
        ),
        qq,
    )


def check_homoscedasticity(
    groups: list[np.ndarray],
    alpha: float = 0.05,
) -> AssumptionCheck:
    """Run Brown-Forsythe robust Levene test (center='median') across two or more groups."""
    if len(groups) < 2:
        return AssumptionCheck(
            name="方差齐性检验 (Levene)",
            statistic=None,
            p_value=None,
            passed=None,
            detail="组数不足 2，跳过方差齐性检验。",
        )

    if all(float(np.ptp(g)) == 0.0 for g in groups):
        return AssumptionCheck(
            name="方差齐性检验 (Levene)",
            statistic=None,
            p_value=None,
            passed=False,
            detail="各组均为零方差，无法评估方差齐性。",
        )

    stat, p_val = stats.levene(*groups, center="median")
    if not (np.isfinite(stat) and np.isfinite(p_val)):
        return AssumptionCheck(
            name="方差齐性检验 (Levene)",
            statistic=None,
            p_value=None,
            passed=None,
            detail="组内离散度退化，Levene 检验不可计算。",
        )
    s_f, p_f = float(stat), float(p_val)
    passed = p_f >= alpha
    detail = (
        f"Levene (Brown-Forsythe) F = {s_f:.4f}, p = {p_f:.4f} "
        + ("≥ α，满足方差齐性假设。" if passed else "< α，各组方差显著不齐。")
    )
    return AssumptionCheck(
        name="方差齐性检验 (Levene)",
        statistic=s_f,
        p_value=p_f,
        passed=passed,
        detail=detail,
    )


def detect_iqr_outliers(values: np.ndarray) -> dict[str, Any]:
    """Flag potential outliers outside [Q1 - 1.5*IQR, Q3 + 1.5*IQR]."""
    arr = np.asarray(values, dtype=np.float64)
    q1, q3 = np.percentile(arr, [25.0, 75.0])
    iqr = float(q3 - q1)
    lower = float(q1 - 1.5 * iqr)
    upper = float(q3 + 1.5 * iqr)
    mask = (arr < lower) | (arr > upper)
    indices = [int(i) for i in np.where(mask)[0]]
    vals = [float(arr[i]) for i in indices]
    return {
        "indices": indices,
        "values": vals,
        "lower_fence": lower,
        "upper_fence": upper,
        "count": len(indices),
    }


def check_contingency_expected(expected: np.ndarray) -> AssumptionCheck:
    """Check Cochran's rule: <= 20% cells with expected < 5 and zero cells with expected < 1."""
    exp = np.asarray(expected, dtype=np.float64)
    min_exp = float(np.min(exp))
    lt5_count = int(np.sum(exp < 5.0))
    lt5_ratio = lt5_count / exp.size
    passed = (min_exp >= 1.0) and (lt5_ratio <= 0.20)
    detail = (
        f"最小期望频数 = {min_exp:.2f}，期望频数 < 5 的单元格占比 {lt5_ratio * 100:.1f}% "
        f"({lt5_count}/{exp.size})；"
        + (
            "满足皮尔逊卡方大样本近似条件。"
            if passed
            else "不满足大样本近似条件（存在 < 1 或 < 5 占比超过 20%）。"
        )
    )
    return AssumptionCheck(
        name="期望频数条件 (Cochran 准则)",
        statistic=min_exp,
        p_value=None,
        passed=passed,
        detail=detail,
    )


def recommend_two_sample_method(
    norm1: AssumptionCheck,
    norm2: AssumptionCheck,
    var_eq: AssumptionCheck,
    n1: int,
    n2: int,
) -> tuple[str, str]:
    """Recommend Student's t, Welch's t, or Mann-Whitney U based on assumptions and sample sizes."""
    non_normal = (norm1.passed is False) or (norm2.passed is False)
    if non_normal and min(n1, n2) < 30:
        return (
            "mann_whitney",
            "至少一组显著偏离正态且样本量较小（min n < 30），自动推荐非参数 Mann-Whitney U 检验。",
        )
    if var_eq.passed is False:
        return (
            "welch_t",
            "Levene 检验提示两组方差不齐，自动切换为不假设等方差的 Welch's t 检验。",
        )
    if non_normal:
        return (
            "welch_t",
            "虽然正态性未通过，但两组样本量均 ≥ 30（中心极限定理缓冲），推荐稳健的 Welch's t 检验并可对照非参数结果。",
        )
    return (
        "student_t",
        "两组均满足正态性与方差齐性假设，推荐经典等方差 Student's t 检验。",
    )


def recommend_anova_method(
    norms: list[AssumptionCheck],
    var_eq: AssumptionCheck,
    ns: list[int],
) -> tuple[str, str]:
    """Recommend Classic ANOVA, Welch ANOVA, or Kruskal-Wallis based on assumptions."""
    has_zero_var = any("零方差" in c.detail for c in norms)
    if has_zero_var:
        return (
            "kruskal_wallis",
            "存在零方差分组（无法计算 Welch 方差倒数权重），自动切换为非参数 Kruskal-Wallis 检验。",
        )
    non_normal = any(c.passed is False for c in norms)
    if non_normal and min(ns) < 30:
        return (
            "kruskal_wallis",
            "存在分组显著偏离正态且最小组样本量 < 30，自动推荐非参数 Kruskal-Wallis 检验。",
        )
    if var_eq.passed is False:
        return (
            "welch_anova",
            "Levene 检验显示各组方差不齐，自动切换为 Welch 方差分析（搭配 Games-Howell 事后比较）。",
        )
    if non_normal:
        return (
            "welch_anova",
            "存在偏态但各组样本量均 ≥ 30，推荐更稳健的 Welch 方差分析，并可参考 Kruskal-Wallis 结果。",
        )
    return (
        "oneway_anova",
        "各组满足正态性与方差齐性假设，推荐经典单因素方差分析（搭配 Tukey HSD 事后比较）。",
    )
