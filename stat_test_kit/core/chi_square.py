"""Hand-implemented Chi-Square independence, Goodness-of-Fit, and 2x2 Fisher exact fallback."""

from __future__ import annotations

import math
from typing import Any, Literal, Sequence

import numpy as np
from scipy import stats

from stat_test_kit.assumptions import check_contingency_expected
from stat_test_kit.parsing import parse_contingency_table
from stat_test_kit.reporting.apa import (
    classify_effect_size,
    format_apa_sentences,
    generate_pitfall_warnings,
)
from stat_test_kit.reporting.latex import build_three_line_table, make_step
from stat_test_kit.types import AssumptionReport, TestResult


def _chi2_rejection_curve(stat: float, df: int, alpha: float) -> dict[str, Any]:
    crit = float(stats.chi2.ppf(1.0 - alpha, df))
    upper = max(crit * 2.2, stat * 1.35, float(df) + 8.0)
    upper = min(upper, max(crit * 4.0, stat * 1.25, 40.0))
    xs = np.linspace(max(1e-3, 0.01), upper, 240)
    ys = stats.chi2.pdf(xs, df)
    # Guard any infinite density near 0 for df == 1
    ys = np.where(np.isfinite(ys), ys, 0.0)
    return {
        "dist": "chi2",
        "df": int(df),
        "x": xs.tolist(),
        "y": ys.tolist(),
        "observed": float(stat),
        "crit_low": None,
        "crit_high": crit,
        "alternative": "greater",
        "alpha": float(alpha),
    }


def run_chi_square_independence(
    observed: str | Sequence[Sequence[int | float]],
    *,
    row_labels: list[str] | None = None,
    col_labels: list[str] | None = None,
    alpha: float = 0.05,
    yates: bool = False,
    method: Literal["auto", "chi2", "fisher"] = "auto",
) -> TestResult:
    """Run R x C Pearson chi-square test of independence with 2x2 Fisher exact auto-fallback."""
    if not (0.0 < alpha < 0.5):
        raise ValueError("显著性水平 α 必须在 (0, 0.5) 之间")

    obs, r_names, c_names = parse_contingency_table(
        observed, max_dim=10, row_labels=row_labels, col_labels=col_labels
    )
    r_cnt, c_cnt = obs.shape
    row_totals = obs.sum(axis=1, keepdims=True)
    col_totals = obs.sum(axis=0, keepdims=True)
    total_n = int(obs.sum())
    expected = (row_totals @ col_totals) / float(total_n)

    exp_chk = check_contingency_expected(expected)
    is_2x2 = (r_cnt == 2) and (c_cnt == 2)

    if exp_chk.passed is False:
        if is_2x2:
            rec_method = "fisher"
            rec_reason = "2×2 列联表不满足期望频数大样本条件（Cochran 准则），自动切换为 Fisher 精确检验。"
        else:
            rec_method = "chi2"
            rec_reason = "存在期望频数偏小的单元格（R×C 表不支持 2×2 Fisher 精确检验），结果仅供参考，建议适当合并稀疏类别。"
    else:
        rec_method = "chi2"
        rec_reason = "所有单元格满足 Cochran 期望频数条件，推荐使用皮尔逊卡方独立性检验。"

    if method == "fisher" and not is_2x2:
        raise ValueError("Fisher 精确检验仅支持 2×2 列联表")
    chosen = rec_method if method == "auto" else method

    assumptions = AssumptionReport(
        checks=[exp_chk],
        recommended_method=rec_method,
        recommendation_reason=rec_reason,
    )

    df = int((r_cnt - 1) * (c_cnt - 1))
    diff = np.abs(obs - expected)
    if yates and is_2x2:
        diff_corr = np.maximum(0.0, diff - 0.5)
        chi2_stat = float(np.sum((diff_corr ** 2) / expected))
    else:
        chi2_stat = float(np.sum(((obs - expected) ** 2) / expected))

    # Adjusted standardized residuals: (O - E) / sqrt(E * (1 - R/N) * (1 - C/N))
    r_prop = row_totals / float(total_n)
    c_prop = col_totals / float(total_n)
    denom = np.sqrt(expected * (1.0 - r_prop) * (1.0 - c_prop))
    std_residuals = np.where(denom > 0, (obs - expected) / denom, 0.0)

    cramers_v = float(math.sqrt(chi2_stat / (total_n * min(r_cnt - 1, c_cnt - 1))))
    es_mag = classify_effect_size("cramers_v", cramers_v)

    if chosen == "fisher":
        odds_ratio, p_fisher = stats.fisher_exact(obs)
        p_val = float(p_fisher)
        or_finite = math.isfinite(float(odds_ratio))
        stat_name = "OR" if or_finite else "χ²"
        stat_val = float(odds_ratio) if or_finite else chi2_stat
        df_val: float | None = None
        test_name = "2×2 Fisher 精确检验 (Fisher's Exact Test)"
        reject = p_val < alpha
        derivations = [
            make_step(
                "1. 计算期望频数并核验 Cochran 条件",
                r"E_{ij} = \frac{R_i \cdot C_j}{N}",
                rf"N = {total_n},\quad \min(E_{{ij}}) = {float(np.min(expected)):.2f}\ (< 5\text{{ 或稀疏，启用精确检验}})",
            ),
            make_step(
                "2. 基于超几何分布计算精确双侧 p 值与比值比 (OR)",
                r"P = \frac{\binom{R_1}{O_{11}}\binom{R_2}{O_{21}}}{\binom{N}{C_1}},\quad OR = \frac{O_{11} O_{22}}{O_{12} O_{21}}",
                rf"p = {p_val:.4f},\quad " + (rf"OR = {float(odds_ratio):.4f}" if or_finite else r"OR \to \infty\ (\text{含 0 单元格})") + rf",\quad \text{{Cramér's }} V = {cramers_v:.4f}",
            ),
        ]
        rejection_curve = None
        odds_summary = float(odds_ratio) if or_finite else None
    else:
        p_val = float(stats.chi2.sf(chi2_stat, df))
        stat_name = "χ²"
        stat_val = chi2_stat
        df_val = float(df)
        test_name = (
            "皮尔逊卡方独立性检验 (Yates 连续性校正)"
            if (yates and is_2x2)
            else "皮尔逊卡方独立性检验 (Pearson's Chi-Square)"
        )
        reject = p_val < alpha
        derivations = [
            make_step(
                "1. 计算各单元格理论期望频数",
                r"E_{ij} = \frac{R_i \cdot C_j}{N}",
                rf"N = {total_n},\quad \min(E_{{ij}}) = {float(np.min(expected)):.2f},\quad \max(E_{{ij}}) = {float(np.max(expected)):.2f}",
            ),
            make_step(
                "2. 计算卡方统计量与自由度",
                r"\chi^2 = \sum_{i=1}^{R}\sum_{j=1}^{C}\frac{(O_{ij} - E_{ij})^2}{E_{ij}},\quad df = (R-1)(C-1)",
                rf"\chi^2 = {chi2_stat:.4f},\quad df = ({r_cnt}-1)({c_cnt}-1) = {df},\quad p = {p_val:.4f}",
            ),
            make_step(
                "3. 计算效应量 Cramér's V",
                r"V = \sqrt{\frac{\chi^2}{N \cdot \min(R-1,\, C-1)}}",
                rf"V = \sqrt{{\frac{{{chi2_stat:.4f}}}{{{total_n} \times {min(r_cnt - 1, c_cnt - 1)}}}}} = {cramers_v:.4f}",
            ),
        ]
        rejection_curve = _chi2_rejection_curve(chi2_stat, df, alpha)
        odds_summary = None

    apa_zh, apa_en = format_apa_sentences(
        {
            "test_name": test_name,
            "statistic_name": stat_name,
            "statistic": stat_val,
            "df": df_val,
            "p_value": p_val,
            "alpha": alpha,
            "reject_null": reject,
            "effect_size_name": "Cramér's V",
            "effect_size": cramers_v,
            "effect_size_magnitude": es_mag,
        }
    )
    warnings = generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=cramers_v,
        effect_kind="cramers_v",
        total_n=total_n,
        has_ci=False,
    )
    if exp_chk.passed is False and chosen == "chi2":
        warnings.insert(
            0,
            "【期望频数偏小提醒】当前存在期望频数 < 5 占比过高或 < 1 的单元格，卡方渐近 p 值可能失真，建议合并稀疏类别或改用精确检验。",
        )

    table_rows = []
    for i, rn in enumerate(r_names):
        row_cells = [rn] + [f"{int(obs[i, j])} ({expected[i, j]:.1f})" for j in range(c_cnt)] + [str(int(row_totals[i, 0]))]
        table_rows.append(row_cells)
    table_rows.append(["合计"] + [str(int(col_totals[0, j])) for j in range(c_cnt)] + [str(total_n)])
    latex_table = build_three_line_table(
        "列联表观测频数（括号内为期望频数）",
        ["行\\列", *c_names, "行合计"],
        table_rows,
    )

    return TestResult(
        test_name=test_name,
        method_id=chosen,
        statistic_name=stat_name,
        statistic=stat_val,
        df=df_val,
        p_value=p_val,
        alpha=alpha,
        reject_null=reject,
        effect_size_name="Cramér's V",
        effect_size=cramers_v,
        effect_size_magnitude=es_mag,
        summary_stats={
            "mode": "independence",
            "total_n": total_n,
            "shape": [r_cnt, c_cnt],
            "chi2_reference": chi2_stat,
            "odds_ratio": odds_summary,
            "row_labels": r_names,
            "col_labels": c_names,
            "observed": obs.tolist(),
            "expected": expected.tolist(),
            "std_residuals": std_residuals.tolist(),
        },
        assumptions=assumptions,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "chi_square",
            "mode": "independence",
            "row_labels": r_names,
            "col_labels": c_names,
            "observed": obs.tolist(),
            "expected": expected.tolist(),
            "std_residuals": std_residuals.tolist(),
            "rejection": rejection_curve,
        },
    )


def run_chi_square_gof(
    observed: Sequence[int | float],
    expected_probs: Sequence[float] | None = None,
    *,
    category_labels: list[str] | None = None,
    alpha: float = 0.05,
) -> TestResult:
    """Run one-dimensional Chi-Square Goodness-of-Fit test."""
    if not (0.0 < alpha < 0.5):
        raise ValueError("显著性水平 α 必须在 (0, 0.5) 之间")

    obs = np.asarray(observed, dtype=np.float64).ravel()
    if obs.size < 2 or obs.size > 20:
        raise ValueError("拟合优度检验类别数需在 2 到 20 之间")
    if not np.all(np.isfinite(obs)) or np.any(obs < 0):
        raise ValueError("观测频数必须为有限非负数")
    total_n = float(obs.sum())
    if total_n <= 0:
        raise ValueError("观测频数总和必须大于 0")

    k = obs.size
    if expected_probs is None:
        probs = np.full(k, 1.0 / k, dtype=np.float64)
    else:
        probs = np.asarray(expected_probs, dtype=np.float64).ravel()
        if probs.size != k:
            raise ValueError("理论概率个数必须与观测类别数一致")
        if not np.all(np.isfinite(probs)) or np.any(probs <= 0):
            raise ValueError("每个类别的理论概率必须大于 0")
        if not math.isclose(float(probs.sum()), 1.0, rel_tol=1e-4, abs_tol=1e-4):
            raise ValueError(f"理论概率之和必须和为 1 (sum to 1)，当前为 {float(probs.sum()):.4f}")
        probs = probs / float(probs.sum())

    expected = total_n * probs
    exp_chk = check_contingency_expected(expected)
    df = k - 1
    chi2_stat = float(np.sum(((obs - expected) ** 2) / expected))
    p_val = float(stats.chi2.sf(chi2_stat, df))
    cohens_w = float(math.sqrt(chi2_stat / total_n))
    es_mag = classify_effect_size("cramers_v", cohens_w)
    reject = p_val < alpha

    labels = (
        category_labels
        if category_labels and len(category_labels) == k
        else [f"类别 {i + 1}" for i in range(k)]
    )
    test_name = "卡方拟合优度检验 (Chi-Square Goodness-of-Fit)"
    derivations = [
        make_step(
            "1. 计算各类别期望频数",
            r"E_i = N \cdot p_i",
            rf"N = {total_n:.0f},\quad \min(E_i) = {float(np.min(expected)):.2f}",
        ),
        make_step(
            "2. 计算皮尔逊卡方统计量与 p 值",
            r"\chi^2 = \sum_{i=1}^{k}\frac{(O_i - E_i)^2}{E_i},\quad df = k - 1",
            rf"\chi^2 = {chi2_stat:.4f},\quad df = {df},\quad p = {p_val:.4f},\quad w = {cohens_w:.4f}",
        ),
    ]
    apa_zh, apa_en = format_apa_sentences(
        {
            "test_name": test_name,
            "statistic_name": "χ²",
            "statistic": chi2_stat,
            "df": float(df),
            "p_value": p_val,
            "alpha": alpha,
            "reject_null": reject,
            "effect_size_name": "Cohen's w",
            "effect_size": cohens_w,
            "effect_size_magnitude": es_mag,
        }
    )
    warnings = generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=cohens_w,
        effect_kind="cramers_v",
        total_n=int(round(total_n)),
        has_ci=False,
    )
    latex_table = build_three_line_table(
        "卡方拟合优度观测与期望频数对照",
        ["类别", "观测频数 O", "理论概率 p", "期望频数 E", "标准化残差"],
        [
            [
                labels[i],
                f"{obs[i]:.0f}",
                f"{probs[i]:.3f}",
                f"{expected[i]:.2f}",
                f"{(obs[i] - expected[i]) / math.sqrt(expected[i]):.2f}",
            ]
            for i in range(k)
        ],
    )

    return TestResult(
        test_name=test_name,
        method_id="chi2_gof",
        statistic_name="χ²",
        statistic=chi2_stat,
        df=float(df),
        p_value=p_val,
        alpha=alpha,
        reject_null=reject,
        effect_size_name="Cohen's w",
        effect_size=cohens_w,
        effect_size_magnitude=es_mag,
        summary_stats={
            "mode": "gof",
            "total_n": int(round(total_n)),
            "categories": labels,
            "observed": obs.tolist(),
            "expected": expected.tolist(),
            "expected_probs": probs.tolist(),
        },
        assumptions=AssumptionReport(
            checks=[exp_chk],
            recommended_method="chi2_gof",
            recommendation_reason="拟合优度检验用于比较观测分布与理论分布的一致性。",
        ),
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "chi_square",
            "mode": "gof",
            "categories": labels,
            "observed": obs.tolist(),
            "expected": expected.tolist(),
            "rejection": _chi2_rejection_curve(chi2_stat, df, alpha),
        },
    )
