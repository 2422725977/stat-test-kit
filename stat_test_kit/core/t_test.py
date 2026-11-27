"""Hand-implemented t-test family with assumption routing, non-parametric fallbacks, and robustness checks."""

from __future__ import annotations

import math
from typing import Any, Literal, Sequence

import numpy as np
from scipy import stats

from stat_test_kit.assumptions import (
    check_homoscedasticity,
    check_normality,
    detect_iqr_outliers,
    recommend_two_sample_method,
)
from stat_test_kit.parsing import validate_numeric_array
from stat_test_kit.reporting.apa import (
    classify_effect_size,
    format_apa_sentences,
    generate_pitfall_warnings,
)
from stat_test_kit.reporting.latex import build_three_line_table, make_step
from stat_test_kit.types import (
    AssumptionReport,
    DerivationStep,
    RobustnessReport,
    RobustnessRow,
    TestResult,
)

Alternative = Literal["two-sided", "greater", "less"]


def _validate_alpha_alt(alpha: float, alternative: Alternative) -> None:
    if not (0.0 < alpha < 0.5):
        raise ValueError("显著性水平 α 必须在 (0, 0.5) 之间")
    if alternative not in {"two-sided", "greater", "less"}:
        raise ValueError("alternative 仅支持 'two-sided', 'greater', 'less'")


def _t_p_value(t_stat: float, df: float, alternative: Alternative) -> float:
    if alternative == "two-sided":
        return float(2.0 * stats.t.sf(abs(t_stat), df))
    if alternative == "greater":
        return float(stats.t.sf(t_stat, df))
    return float(stats.t.cdf(t_stat, df))


def _t_rejection_curve(t_stat: float, df: float, alpha: float, alternative: Alternative) -> dict[str, Any]:
    bound = max(4.2, min(12.0, abs(t_stat) + 1.5))
    xs = np.linspace(-bound, bound, 240)
    ys = stats.t.pdf(xs, df)
    if alternative == "two-sided":
        crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        crit_low, crit_high = -crit, crit
    elif alternative == "greater":
        crit_low, crit_high = None, float(stats.t.ppf(1.0 - alpha, df))
    else:
        crit_low, crit_high = float(stats.t.ppf(alpha, df)), None
    return {
        "dist": "t",
        "df": float(df),
        "x": xs.tolist(),
        "y": ys.tolist(),
        "observed": float(t_stat),
        "crit_low": crit_low,
        "crit_high": crit_high,
        "alternative": alternative,
        "alpha": float(alpha),
    }


def _hedges_j(df: float) -> float:
    if df <= 1.0:
        return 1.0
    return float(1.0 - 3.0 / (4.0 * df - 1.0))


def _compute_two_sample_parametric(
    x: np.ndarray,
    y: np.ndarray,
    *,
    equal_var: bool,
    alpha: float,
    alternative: Alternative,
) -> dict[str, Any]:
    n1, n2 = x.size, y.size
    m1, m2 = float(np.mean(x)), float(np.mean(y))
    v1, v2 = float(np.var(x, ddof=1)), float(np.var(y, ddof=1))
    s1, s2 = math.sqrt(v1), math.sqrt(v2)
    diff = m1 - m2

    if equal_var:
        df = float(n1 + n2 - 2)
        sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / df
        se = math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
        s_pooled = math.sqrt(sp2)
    else:
        a = v1 / n1
        b = v2 / n2
        se = math.sqrt(a + b)
        if se == 0.0:
            raise ValueError("两组样本方差均为 0 (zero variance)，无法计算 t 统计量")
        num = (a + b) ** 2
        den = (a ** 2) / (n1 - 1) + (b ** 2) / (n2 - 1)
        df = float(num / den)
        s_pooled = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))

    if se == 0.0:
        raise ValueError("合并标准误为 0（零方差 / zero variance），无法计算 t 统计量")

    t_stat = diff / se
    p_val = _t_p_value(t_stat, df, alternative)
    t_crit_two = float(stats.t.ppf(1.0 - alpha / 2.0, df))
    ci_low = diff - t_crit_two * se
    ci_high = diff + t_crit_two * se
    cohens_d = diff / s_pooled if s_pooled > 0 else 0.0
    hedges_g = cohens_d * _hedges_j(n1 + n2 - 2)

    return {
        "n1": n1, "n2": n2, "m1": m1, "m2": m2, "s1": s1, "s2": s2, "v1": v1, "v2": v2,
        "diff": diff, "se": se, "df": df, "t_stat": t_stat, "p_val": p_val,
        "t_crit_two": t_crit_two, "ci_low": ci_low, "ci_high": ci_high,
        "cohens_d": cohens_d, "hedges_g": hedges_g, "s_pooled": s_pooled,
    }


def _run_mann_whitney_core(
    x: np.ndarray,
    y: np.ndarray,
    *,
    alpha: float,
    alternative: Alternative,
) -> dict[str, Any]:
    if float(np.ptp(np.concatenate([x, y]))) == 0.0:
        raise ValueError("两组所有观测值完全相同（零方差 / zero variance），无法运行 Mann-Whitney U 秩检验")
    mw = stats.mannwhitneyu(x, y, alternative=alternative)
    u_stat = float(mw.statistic)
    p_val = float(mw.pvalue)
    if not (math.isfinite(u_stat) and math.isfinite(p_val)):
        raise ValueError("样本数据退化（零方差），Mann-Whitney U 检验无法计算有效 p 值")
    # Rank-biserial correlation r = 2U/(n1*n2) - 1
    r_rb = float(2.0 * u_stat / (x.size * y.size) - 1.0)
    return {
        "u_stat": u_stat,
        "p_val": p_val,
        "rank_biserial": r_rb,
        "reject_null": p_val < alpha,
    }


def _run_wilcoxon_core(
    diff: np.ndarray,
    *,
    alpha: float,
    alternative: Alternative,
) -> dict[str, Any]:
    nonzero = diff[diff != 0.0]
    if nonzero.size < 2:
        raise ValueError("非零差值样本不足 2 个，无法运行 Wilcoxon 符号秩检验")
    res = stats.wilcoxon(nonzero, alternative=alternative)
    w_stat = float(res.statistic)
    p_val = float(res.pvalue)
    n_nz = nonzero.size
    total_rank = n_nz * (n_nz + 1) / 2.0
    # Matched-pairs rank-biserial correlation
    pos_sum = float(np.sum(stats.rankdata(np.abs(nonzero))[nonzero > 0]))
    neg_sum = total_rank - pos_sum
    r_rb = (pos_sum - neg_sum) / total_rank if total_rank > 0 else 0.0
    return {
        "w_stat": w_stat,
        "p_val": p_val,
        "rank_biserial": float(r_rb),
        "reject_null": p_val < alpha,
        "n_nonzero": int(n_nz),
    }


def run_one_sample_t(
    data: Sequence[float],
    mu0: float = 0.0,
    *,
    alpha: float = 0.05,
    alternative: Alternative = "two-sided",
    method: Literal["auto", "student_t", "wilcoxon"] = "auto",
    group_name: str = "样本",
) -> TestResult:
    """Run one-sample t-test (or Wilcoxon signed-rank) with assumption checks and robustness."""
    _validate_alpha_alt(alpha, alternative)
    x = validate_numeric_array(data, name=group_name, min_len=2, max_len=5000)
    n = x.size
    mean = float(np.mean(x))
    var = float(np.var(x, ddof=1))
    sd = math.sqrt(var)

    norm_chk, qq = check_normality(x, group_name, alpha=alpha)
    if norm_chk.passed is False and n < 30:
        rec_method = "wilcoxon"
        rec_reason = "样本偏离正态且 n < 30，自动推荐单样本 Wilcoxon 符号秩检验。"
    else:
        rec_method = "student_t"
        rec_reason = "满足单样本 t 检验前提（正态或 n ≥ 30），推荐使用单样本 t 检验。"

    chosen = rec_method if method == "auto" else method
    assumptions = AssumptionReport(
        checks=[norm_chk],
        recommended_method=rec_method,
        recommendation_reason=rec_reason,
        qq_data=[qq],
    )

    out_info = detect_iqr_outliers(x)
    keep_mask = np.ones(n, dtype=bool)
    keep_mask[out_info["indices"]] = False
    x_clean = x[keep_mask]

    if chosen == "student_t":
        if sd == 0.0:
            raise ValueError("样本方差为 0 (zero variance)，无法计算单样本 t 统计量")
        se = sd / math.sqrt(n)
        df = float(n - 1)
        t_stat = (mean - mu0) / se
        p_val = _t_p_value(t_stat, df, alternative)
        t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        ci_low, ci_high = mean - t_crit * se, mean + t_crit * se
        d_val = (mean - mu0) / sd
        es_mag = classify_effect_size("cohens_d", d_val)
        reject = p_val < alpha
        test_name = "单样本 t 检验 (One-Sample t-test)"
        stat_name, stat_val, df_val = "t", t_stat, df
        es_name, es_val, es_kind = "Cohen's d", d_val, "cohens_d"
        derivations = [
            make_step(
                "1. 计算样本均值与无偏标准差",
                r"\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i,\quad s = \sqrt{\frac{1}{n-1}\sum_{i=1}^{n}(x_i - \bar{x})^2}",
                rf"\bar{{x}} = {mean:.4f},\quad s = {sd:.4f},\quad n = {n}",
            ),
            make_step(
                "2. 计算均值标准误 (SE)",
                r"SE = \frac{s}{\sqrt{n}}",
                rf"SE = \frac{{{sd:.4f}}}{{\sqrt{{{n}}}}} = {se:.4f}",
            ),
            make_step(
                "3. 计算 t 统计量与自由度",
                r"t = \frac{\bar{x} - \mu_0}{SE},\quad df = n - 1",
                rf"t = \frac{{{mean:.4f} - ({mu0:.4f})}}{{{se:.4f}}} = {t_stat:.4f},\quad df = {int(df)}",
            ),
            make_step(
                f"4. 计算 {int(round((1 - alpha) * 100))}% 置信区间与效应量",
                r"CI = \bar{x} \pm t_{\alpha/2,\,df}\cdot SE,\quad d = \frac{\bar{x}-\mu_0}{s}",
                rf"CI = [{ci_low:.4f},\, {ci_high:.4f}],\quad d = {d_val:.4f}",
            ),
        ]
        rejection_curve = _t_rejection_curve(t_stat, df, alpha, alternative)
    else:
        wc = _run_wilcoxon_core(x - mu0, alpha=alpha, alternative=alternative)
        stat_name, stat_val, df_val = "W", wc["w_stat"], None
        p_val, reject = wc["p_val"], wc["reject_null"]
        ci_low, ci_high = None, None
        es_name, es_val, es_kind = "Rank-biserial r", wc["rank_biserial"], "rank_biserial"
        es_mag = classify_effect_size("rank_biserial", es_val)
        test_name = "单样本 Wilcoxon 符号秩检验 (Wilcoxon Signed-Rank)"
        derivations = [
            make_step(
                "1. 计算与检验基准的差值并排序绝对值秩",
                r"d_i = x_i - \mu_0,\quad R_i = \text{rank}(|d_i|)",
                rf"\text{{非零差值数 }} n_{{nz}} = {wc['n_nonzero']},\quad \text{{中位数}} = {float(np.median(x)):.4f}",
            ),
            make_step(
                "2. 计算符号秩统计量 W 与 p 值",
                r"W = \min(W^+, W^-)",
                rf"W = {stat_val:.4f},\quad p = {p_val:.4f},\quad r_{{rb}} = {es_val:.4f}",
            ),
        ]
        rejection_curve = None

    # Robustness comparison
    rows = [
        RobustnessRow(
            variant="full",
            label="原始全样本",
            method_name=test_name,
            available=True,
            statistic=stat_val,
            p_value=p_val,
            reject_null=reject,
            effect_size=es_val,
            n_summary=f"n = {n}",
        )
    ]
    if out_info["count"] == 0:
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="单样本 t 检验",
                available=False,
                note="未检测到 IQR 疑似离群点，与原始样本一致。",
                n_summary=f"n = {n}",
            )
        )
    elif x_clean.size < 2 or float(np.ptp(x_clean)) == 0.0:
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="单样本 t 检验",
                available=False,
                note="剔除离群值后样本量不足 2 或退化为零方差，无法运行参数检验。",
                n_summary=f"n = {x_clean.size}",
            )
        )
    else:
        m_c = float(np.mean(x_clean))
        s_c = float(np.std(x_clean, ddof=1))
        t_c = (m_c - mu0) / (s_c / math.sqrt(x_clean.size))
        p_c = _t_p_value(t_c, float(x_clean.size - 1), alternative)
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="单样本 t 检验",
                available=True,
                statistic=t_c,
                p_value=p_c,
                reject_null=p_c < alpha,
                effect_size=(m_c - mu0) / s_c,
                n_summary=f"n = {x_clean.size} (剔除 {out_info['count']} 点)",
            )
        )

    # Cross-check with alternative method (non-parametric or parametric)
    if chosen == "student_t":
        try:
            wc_alt = _run_wilcoxon_core(x - mu0, alpha=alpha, alternative=alternative)
            rows.append(
                RobustnessRow(
                    variant="nonparametric",
                    label="非参数稳健对照",
                    method_name="Wilcoxon 符号秩检验",
                    available=True,
                    statistic=wc_alt["w_stat"],
                    p_value=wc_alt["p_val"],
                    reject_null=wc_alt["reject_null"],
                    effect_size=wc_alt["rank_biserial"],
                    n_summary=f"n = {wc_alt['n_nonzero']}",
                )
            )
        except ValueError as exc:
            rows.append(
                RobustnessRow(
                    variant="nonparametric",
                    label="非参数稳健对照",
                    method_name="Wilcoxon 符号秩检验",
                    available=False,
                    note=str(exc),
                )
            )

    valid_decisions = {r.reject_null for r in rows if r.available and r.reject_null is not None}
    flipped = len(valid_decisions) > 1
    robustness = RobustnessReport(
        outliers={group_name: out_info},
        rows=rows,
        conclusion_flipped=flipped,
        summary_note=(
            "不同稳健性方案下显著性结论一致，结果较为稳健。"
            if not flipped
            else "注意：剔除离群值或切换非参数检验后结论发生翻转，请谨慎核查异常观测点！"
        ),
    )

    apa_zh, apa_en = format_apa_sentences(
        {
            "test_name": test_name,
            "statistic_name": stat_name,
            "statistic": stat_val,
            "df": df_val,
            "p_value": p_val,
            "alpha": alpha,
            "reject_null": reject,
            "effect_size_name": es_name,
            "effect_size": es_val,
            "effect_size_magnitude": es_mag,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "ci_level": 1.0 - alpha,
        }
    )
    warnings = generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=es_val,
        effect_kind=es_kind,
        total_n=n,
        robustness_flipped=flipped,
        ci_level=1.0 - alpha,
        has_ci=ci_low is not None,
    )
    latex_table = build_three_line_table(
        f"{group_name} 单样本检验汇总",
        ["组别", "n", "均值", "标准差", "中位数", "检验基准 μ0"],
        [[group_name, str(n), f"{mean:.3f}", f"{sd:.3f}", f"{float(np.median(x)):.3f}", f"{mu0:.3f}"]],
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
        effect_size_name=es_name,
        effect_size=es_val,
        effect_size_magnitude=es_mag,
        ci_level=1.0 - alpha,
        ci_low=ci_low,
        ci_high=ci_high,
        ci_target="总体均值 μ",
        summary_stats={
            "mode": "one_sample",
            "mu0": float(mu0),
            "groups": [
                {
                    "name": group_name,
                    "n": n,
                    "mean": mean,
                    "sd": sd,
                    "median": float(np.median(x)),
                    "iqr": float(np.percentile(x, 75) - np.percentile(x, 25)),
                }
            ],
        },
        assumptions=assumptions,
        robustness=robustness,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "t_test",
            "mode": "one_sample",
            "mu0": float(mu0),
            "groups": [{"name": group_name, "values": x.tolist(), "mean": mean, "sd": sd}],
            "rejection": rejection_curve,
            "qq": [qq],
        },
    )


def run_two_sample_t(
    group1: Sequence[float],
    group2: Sequence[float],
    *,
    alpha: float = 0.05,
    alternative: Alternative = "two-sided",
    method: Literal["auto", "student_t", "welch_t", "mann_whitney"] = "auto",
    names: tuple[str, str] = ("组 A", "组 B"),
) -> TestResult:
    """Run independent two-sample t-test (Student/Welch) or Mann-Whitney U with full diagnostics."""
    _validate_alpha_alt(alpha, alternative)
    x = validate_numeric_array(group1, name=names[0], min_len=2, max_len=5000)
    y = validate_numeric_array(group2, name=names[1], min_len=2, max_len=5000)

    n1_chk, qq1 = check_normality(x, names[0], alpha=alpha)
    n2_chk, qq2 = check_normality(y, names[1], alpha=alpha)
    veq_chk = check_homoscedasticity([x, y], alpha=alpha)
    rec_method, rec_reason = recommend_two_sample_method(n1_chk, n2_chk, veq_chk, x.size, y.size)
    chosen = rec_method if method == "auto" else method

    assumptions = AssumptionReport(
        checks=[n1_chk, n2_chk, veq_chk],
        recommended_method=rec_method,
        recommendation_reason=rec_reason,
        qq_data=[qq1, qq2],
    )

    if chosen in {"student_t", "welch_t"}:
        equal_var = chosen == "student_t"
        calc = _compute_two_sample_parametric(x, y, equal_var=equal_var, alpha=alpha, alternative=alternative)
        stat_name = "t"
        stat_val = calc["t_stat"]
        df_val = calc["df"]
        p_val = calc["p_val"]
        reject = p_val < alpha
        ci_low, ci_high = calc["ci_low"], calc["ci_high"]
        es_name, es_val, es_kind = "Cohen's d", calc["cohens_d"], "cohens_d"
        es_mag = classify_effect_size("cohens_d", es_val)
        test_name = (
            "独立样本 Student's t 检验" if equal_var else "独立样本 Welch's t 检验"
        )
        se_step = (
            make_step(
                "2. 计算合并方差与标准误 (Student's t)",
                r"s_p^2 = \frac{(n_1-1)s_1^2 + (n_2-1)s_2^2}{n_1+n_2-2},\quad SE = s_p\sqrt{\frac{1}{n_1}+\frac{1}{n_2}}",
                rf"s_p = {calc['s_pooled']:.4f},\quad SE = {calc['se']:.4f},\quad df = {int(df_val)}",
            )
            if equal_var
            else make_step(
                "2. 计算 Welch 标准误与 Welch-Satterthwaite 自由度",
                r"SE = \sqrt{\frac{s_1^2}{n_1}+\frac{s_2^2}{n_2}},\quad df = \frac{\left(\frac{s_1^2}{n_1}+\frac{s_2^2}{n_2}\right)^2}{\frac{(s_1^2/n_1)^2}{n_1-1}+\frac{(s_2^2/n_2)^2}{n_2-1}}",
                rf"SE = {calc['se']:.4f},\quad df = {df_val:.2f}",
            )
        )
        derivations = [
            make_step(
                "1. 计算两组描述统计量",
                r"\bar{x}_1, s_1, n_1 \quad \text{与} \quad \bar{x}_2, s_2, n_2",
                rf"\bar{{x}}_1 = {calc['m1']:.4f},\ s_1 = {calc['s1']:.4f}\ (n_1={calc['n1']});\quad \bar{{x}}_2 = {calc['m2']:.4f},\ s_2 = {calc['s2']:.4f}\ (n_2={calc['n2']})",
            ),
            se_step,
            make_step(
                "3. 计算 t 统计量与双侧/单侧 p 值",
                r"t = \frac{\bar{x}_1 - \bar{x}_2}{SE}",
                rf"t = \frac{{{calc['m1']:.4f} - {calc['m2']:.4f}}}{{{calc['se']:.4f}}} = {stat_val:.4f},\quad p = {p_val:.4f}",
            ),
            make_step(
                f"4. 计算均值差 {int(round((1 - alpha) * 100))}% 置信区间与效应量",
                r"CI = (\bar{x}_1-\bar{x}_2) \pm t_{\alpha/2,\,df}\cdot SE,\quad d = \frac{\bar{x}_1-\bar{x}_2}{s_p}",
                rf"CI = [{ci_low:.4f},\, {ci_high:.4f}],\quad d = {es_val:.4f},\quad \text{{Hedges' }} g = {calc['hedges_g']:.4f}",
            ),
        ]
        rejection_curve = _t_rejection_curve(stat_val, df_val, alpha, alternative)
        extra_summary = {"mean_diff": calc["diff"], "se": calc["se"], "hedges_g": calc["hedges_g"]}
    else:
        mw = _run_mann_whitney_core(x, y, alpha=alpha, alternative=alternative)
        stat_name, stat_val, df_val = "U", mw["u_stat"], None
        p_val, reject = mw["p_val"], mw["reject_null"]
        ci_low, ci_high = None, None
        es_name, es_val, es_kind = "Rank-biserial r", mw["rank_biserial"], "rank_biserial"
        es_mag = classify_effect_size("rank_biserial", es_val)
        test_name = "Mann-Whitney U 非参数检验"
        derivations = [
            make_step(
                "1. 合并两组观测值求秩和",
                r"U_1 = R_1 - \frac{n_1(n_1+1)}{2}",
                rf"n_1 = {x.size},\ n_2 = {y.size},\ U = {stat_val:.4f}",
            ),
            make_step(
                "2. 计算精确/渐近 p 值与秩双列相关效应量",
                r"r_{rb} = \frac{2U}{n_1 n_2} - 1",
                rf"p = {p_val:.4f},\quad r_{{rb}} = {es_val:.4f}",
            ),
        ]
        rejection_curve = None
        extra_summary = {"median_diff": float(np.median(x) - np.median(y))}

    # Robustness comparison
    out1 = detect_iqr_outliers(x)
    out2 = detect_iqr_outliers(y)
    m1_keep = np.ones(x.size, dtype=bool)
    m1_keep[out1["indices"]] = False
    m2_keep = np.ones(y.size, dtype=bool)
    m2_keep[out2["indices"]] = False
    x_trim, y_trim = x[m1_keep], y[m2_keep]
    total_out = out1["count"] + out2["count"]

    rows = [
        RobustnessRow(
            variant="full",
            label="原始全样本",
            method_name=test_name,
            available=True,
            statistic=stat_val,
            p_value=p_val,
            reject_null=reject,
            effect_size=es_val,
            n_summary=f"n₁={x.size}, n₂={y.size}",
        )
    ]
    if total_out == 0:
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="Welch's t 检验",
                available=False,
                note="两组均未检测到 IQR 疑似离群点，与原始样本一致。",
                n_summary=f"n₁={x.size}, n₂={y.size}",
            )
        )
    elif x_trim.size < 2 or y_trim.size < 2 or float(np.ptp(x_trim)) == 0.0 or float(np.ptp(y_trim)) == 0.0:
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="Welch's t 检验",
                available=False,
                note="剔除疑似离群值后存在分组样本量不足 2 或退化为零方差，无法稳定运行参数检验对照。",
                n_summary=f"n₁={x_trim.size}, n₂={y_trim.size}",
            )
        )
    else:
        c_trim = _compute_two_sample_parametric(
            x_trim, y_trim, equal_var=(chosen == "student_t"), alpha=alpha, alternative=alternative
        )
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="Student's t" if chosen == "student_t" else "Welch's t",
                available=True,
                statistic=c_trim["t_stat"],
                p_value=c_trim["p_val"],
                reject_null=c_trim["p_val"] < alpha,
                effect_size=c_trim["cohens_d"],
                n_summary=f"n₁={x_trim.size}, n₂={y_trim.size} (剔除 {total_out} 点)",
            )
        )

    if chosen in {"student_t", "welch_t"}:
        mw_alt = _run_mann_whitney_core(x, y, alpha=alpha, alternative=alternative)
        rows.append(
            RobustnessRow(
                variant="nonparametric",
                label="非参数稳健对照",
                method_name="Mann-Whitney U",
                available=True,
                statistic=mw_alt["u_stat"],
                p_value=mw_alt["p_val"],
                reject_null=mw_alt["reject_null"],
                effect_size=mw_alt["rank_biserial"],
                n_summary=f"n₁={x.size}, n₂={y.size}",
            )
        )
    else:
        try:
            w_alt = _compute_two_sample_parametric(x, y, equal_var=False, alpha=alpha, alternative=alternative)
            rows.append(
                RobustnessRow(
                    variant="parametric",
                    label="参数法对照",
                    method_name="Welch's t",
                    available=True,
                    statistic=w_alt["t_stat"],
                    p_value=w_alt["p_val"],
                    reject_null=w_alt["p_val"] < alpha,
                    effect_size=w_alt["cohens_d"],
                    n_summary=f"n₁={x.size}, n₂={y.size}",
                )
            )
        except ValueError as exc:
            rows.append(
                RobustnessRow(
                    variant="parametric",
                    label="参数法对照",
                    method_name="Welch's t",
                    available=False,
                    note=str(exc),
                )
            )

    valid_decisions = {r.reject_null for r in rows if r.available and r.reject_null is not None}
    flipped = len(valid_decisions) > 1
    robustness = RobustnessReport(
        outliers={names[0]: out1, names[1]: out2},
        rows=rows,
        conclusion_flipped=flipped,
        summary_note=(
            "原始样本、剔除离群值与非参数对照结论一致，推断结果稳健。"
            if not flipped
            else "警告：不同稳健性对照下显著性结论发生翻转，请仔细检查疑似离群点来源！"
        ),
    )

    apa_zh, apa_en = format_apa_sentences(
        {
            "test_name": test_name,
            "statistic_name": stat_name,
            "statistic": stat_val,
            "df": df_val,
            "p_value": p_val,
            "alpha": alpha,
            "reject_null": reject,
            "effect_size_name": es_name,
            "effect_size": es_val,
            "effect_size_magnitude": es_mag,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "ci_level": 1.0 - alpha,
        }
    )
    warnings = generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=es_val,
        effect_kind=es_kind,
        total_n=int(x.size + y.size),
        robustness_flipped=flipped,
        ci_level=1.0 - alpha,
        has_ci=ci_low is not None,
    )

    m1, s1 = float(np.mean(x)), float(np.std(x, ddof=1))
    m2, s2 = float(np.mean(y)), float(np.std(y, ddof=1))
    latex_table = build_three_line_table(
        f"{names[0]} 与 {names[1]} 独立样本对比汇总",
        ["组别", "n", "均值", "标准差", "中位数", "IQR"],
        [
            [names[0], str(x.size), f"{m1:.3f}", f"{s1:.3f}", f"{float(np.median(x)):.3f}", f"{float(np.percentile(x, 75) - np.percentile(x, 25)):.3f}"],
            [names[1], str(y.size), f"{m2:.3f}", f"{s2:.3f}", f"{float(np.median(y)):.3f}", f"{float(np.percentile(y, 75) - np.percentile(y, 25)):.3f}"],
        ],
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
        effect_size_name=es_name,
        effect_size=es_val,
        effect_size_magnitude=es_mag,
        ci_level=1.0 - alpha,
        ci_low=ci_low,
        ci_high=ci_high,
        ci_target=f"均值差 ({names[0]} - {names[1]})",
        summary_stats={
            "mode": "two_sample",
            **extra_summary,
            "groups": [
                {"name": names[0], "n": int(x.size), "mean": m1, "sd": s1, "median": float(np.median(x))},
                {"name": names[1], "n": int(y.size), "mean": m2, "sd": s2, "median": float(np.median(y))},
            ],
        },
        assumptions=assumptions,
        robustness=robustness,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "t_test",
            "mode": "two_sample",
            "groups": [
                {"name": names[0], "values": x.tolist(), "mean": m1, "sd": s1},
                {"name": names[1], "values": y.tolist(), "mean": m2, "sd": s2},
            ],
            "rejection": rejection_curve,
            "qq": [qq1, qq2],
        },
    )


def run_paired_t(
    before: Sequence[float],
    after: Sequence[float],
    *,
    alpha: float = 0.05,
    alternative: Alternative = "two-sided",
    method: Literal["auto", "paired_t", "wilcoxon"] = "auto",
    names: tuple[str, str] = ("前测", "后测"),
) -> TestResult:
    """Run paired-samples t-test (or Wilcoxon signed-rank on differences)."""
    _validate_alpha_alt(alpha, alternative)
    x = validate_numeric_array(before, name=names[0], min_len=2, max_len=5000)
    y = validate_numeric_array(after, name=names[1], min_len=2, max_len=5000)
    if x.size != y.size:
        raise ValueError(f"配对样本长度必须一致（{names[0]}={x.size}, {names[1]}={y.size}）")

    diff = x - y
    n = diff.size
    norm_chk, qq = check_normality(diff, f"差值 ({names[0]}-{names[1]})", alpha=alpha)
    if norm_chk.passed is False and n < 30:
        rec_method = "wilcoxon"
        rec_reason = "配对差值显著偏离正态且对数 n < 30，自动推荐配对 Wilcoxon 符号秩检验。"
    else:
        rec_method = "paired_t"
        rec_reason = "配对差值满足正态假设（或 n ≥ 30），推荐使用配对样本 t 检验。"

    chosen = rec_method if method == "auto" else method
    assumptions = AssumptionReport(
        checks=[norm_chk],
        recommended_method=rec_method,
        recommendation_reason=rec_reason,
        qq_data=[qq],
    )

    md = float(np.mean(diff))
    sd = float(np.std(diff, ddof=1))

    if chosen == "paired_t":
        if sd == 0.0:
            raise ValueError("配对差值方差为 0 (zero variance)，无法计算配对 t 统计量")
        se = sd / math.sqrt(n)
        df = float(n - 1)
        t_stat = md / se
        p_val = _t_p_value(t_stat, df, alternative)
        t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        ci_low, ci_high = md - t_crit * se, md + t_crit * se
        dz = md / sd
        es_name, es_val, es_kind = "Cohen's dz", dz, "cohens_d"
        es_mag = classify_effect_size("cohens_d", dz)
        reject = p_val < alpha
        test_name = "配对样本 t 检验 (Paired t-test)"
        stat_name, stat_val, df_val = "t", t_stat, df
        derivations = [
            make_step(
                "1. 计算逐对差值及其均值与标准差",
                r"d_i = x_i - y_i,\quad \bar{d} = \frac{1}{n}\sum d_i,\quad s_d = \sqrt{\frac{1}{n-1}\sum(d_i-\bar{d})^2}",
                rf"\bar{{d}} = {md:.4f},\quad s_d = {sd:.4f},\quad n = {n}",
            ),
            make_step(
                "2. 计算配对差值标准误与 t 统计量",
                r"SE_d = \frac{s_d}{\sqrt{n}},\quad t = \frac{\bar{d}}{SE_d},\quad df = n - 1",
                rf"SE_d = {se:.4f},\quad t = {t_stat:.4f},\quad df = {int(df)}",
            ),
            make_step(
                f"3. 计算差值均值 {int(round((1 - alpha) * 100))}% 置信区间与效应量",
                r"CI = \bar{d} \pm t_{\alpha/2,\,df}\cdot SE_d,\quad d_z = \frac{\bar{d}}{s_d}",
                rf"CI = [{ci_low:.4f},\, {ci_high:.4f}],\quad d_z = {dz:.4f}",
            ),
        ]
        rejection_curve = _t_rejection_curve(t_stat, df, alpha, alternative)
    else:
        wc = _run_wilcoxon_core(diff, alpha=alpha, alternative=alternative)
        stat_name, stat_val, df_val = "W", wc["w_stat"], None
        p_val, reject = wc["p_val"], wc["reject_null"]
        ci_low, ci_high = None, None
        es_name, es_val, es_kind = "Rank-biserial r", wc["rank_biserial"], "rank_biserial"
        es_mag = classify_effect_size("rank_biserial", es_val)
        test_name = "配对 Wilcoxon 符号秩检验"
        derivations = [
            make_step(
                "1. 计算配对差值并剔除零差值",
                r"d_i = x_i - y_i",
                rf"\text{{非零配对数 }} n_{{nz}} = {wc['n_nonzero']},\quad \text{{差值中位数}} = {float(np.median(diff)):.4f}",
            ),
            make_step(
                "2. 计算符号秩统计量 W 与效应量",
                r"W = \min(W^+, W^-)",
                rf"W = {stat_val:.4f},\quad p = {p_val:.4f},\quad r_{{rb}} = {es_val:.4f}",
            ),
        ]
        rejection_curve = None

    out_d = detect_iqr_outliers(diff)
    keep = np.ones(n, dtype=bool)
    keep[out_d["indices"]] = False
    d_trim = diff[keep]
    rows = [
        RobustnessRow(
            variant="full",
            label="原始全部配对",
            method_name=test_name,
            available=True,
            statistic=stat_val,
            p_value=p_val,
            reject_null=reject,
            effect_size=es_val,
            n_summary=f"n = {n} 对",
        )
    ]
    if out_d["count"] == 0:
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除差值 IQR 离群对",
                method_name="配对样本 t 检验",
                available=False,
                note="配对差值中未检测到 IQR 疑似离群点。",
            )
        )
    elif d_trim.size < 2 or float(np.ptp(d_trim)) == 0.0:
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除差值 IQR 离群对",
                method_name="配对样本 t 检验",
                available=False,
                note="剔除离群对后剩余配对不足 2 或方差为 0。",
            )
        )
    else:
        md_t, sd_t = float(np.mean(d_trim)), float(np.std(d_trim, ddof=1))
        t_t = md_t / (sd_t / math.sqrt(d_trim.size))
        p_t = _t_p_value(t_t, float(d_trim.size - 1), alternative)
        rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除差值 IQR 离群对",
                method_name="配对样本 t 检验",
                available=True,
                statistic=t_t,
                p_value=p_t,
                reject_null=p_t < alpha,
                effect_size=md_t / sd_t,
                n_summary=f"n = {d_trim.size} 对 (剔除 {out_d['count']} 对)",
            )
        )

    if chosen == "paired_t":
        try:
            wc_alt = _run_wilcoxon_core(diff, alpha=alpha, alternative=alternative)
            rows.append(
                RobustnessRow(
                    variant="nonparametric",
                    label="非参数稳健对照",
                    method_name="Wilcoxon 符号秩检验",
                    available=True,
                    statistic=wc_alt["w_stat"],
                    p_value=wc_alt["p_val"],
                    reject_null=wc_alt["reject_null"],
                    effect_size=wc_alt["rank_biserial"],
                    n_summary=f"n = {wc_alt['n_nonzero']} 对",
                )
            )
        except ValueError as exc:
            rows.append(
                RobustnessRow(variant="nonparametric", label="非参数稳健对照", method_name="Wilcoxon", available=False, note=str(exc))
            )

    valid_decisions = {r.reject_null for r in rows if r.available and r.reject_null is not None}
    flipped = len(valid_decisions) > 1
    robustness = RobustnessReport(
        outliers={"配对差值": out_d},
        rows=rows,
        conclusion_flipped=flipped,
        summary_note="各稳健性对照结论一致。" if not flipped else "注意：稳健性对照中结论发生翻转，请核查极端差值对！",
    )

    apa_zh, apa_en = format_apa_sentences(
        {
            "test_name": test_name,
            "statistic_name": stat_name,
            "statistic": stat_val,
            "df": df_val,
            "p_value": p_val,
            "alpha": alpha,
            "reject_null": reject,
            "effect_size_name": es_name,
            "effect_size": es_val,
            "effect_size_magnitude": es_mag,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "ci_level": 1.0 - alpha,
        }
    )
    warnings = generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=es_val,
        effect_kind=es_kind,
        total_n=n,
        robustness_flipped=flipped,
        ci_level=1.0 - alpha,
        has_ci=ci_low is not None,
    )
    latex_table = build_three_line_table(
        f"{names[0]} 与 {names[1]} 配对样本汇总",
        ["阶段", "n", "均值", "标准差", "中位数"],
        [
            [names[0], str(n), f"{float(np.mean(x)):.3f}", f"{float(np.std(x, ddof=1)):.3f}", f"{float(np.median(x)):.3f}"],
            [names[1], str(n), f"{float(np.mean(y)):.3f}", f"{float(np.std(y, ddof=1)):.3f}", f"{float(np.median(y)):.3f}"],
            [f"差值 ({names[0]}-{names[1]})", str(n), f"{md:.3f}", f"{sd:.3f}", f"{float(np.median(diff)):.3f}"],
        ],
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
        effect_size_name=es_name,
        effect_size=es_val,
        effect_size_magnitude=es_mag,
        ci_level=1.0 - alpha,
        ci_low=ci_low,
        ci_high=ci_high,
        ci_target=f"配对均值差 ({names[0]} - {names[1]})",
        summary_stats={
            "mode": "paired",
            "n_pairs": n,
            "mean_diff": md,
            "sd_diff": sd,
            "groups": [
                {"name": names[0], "n": n, "mean": float(np.mean(x)), "sd": float(np.std(x, ddof=1))},
                {"name": names[1], "n": n, "mean": float(np.mean(y)), "sd": float(np.std(y, ddof=1))},
            ],
        },
        assumptions=assumptions,
        robustness=robustness,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "t_test",
            "mode": "paired",
            "groups": [
                {"name": names[0], "values": x.tolist(), "mean": float(np.mean(x)), "sd": float(np.std(x, ddof=1))},
                {"name": names[1], "values": y.tolist(), "mean": float(np.mean(y)), "sd": float(np.std(y, ddof=1))},
            ],
            "differences": diff.tolist(),
            "rejection": rejection_curve,
            "qq": [qq],
        },
    )


def run_summary_t(
    *,
    mode: Literal["one_sample", "two_sample"],
    n1: int,
    mean1: float,
    sd1: float,
    mu0: float = 0.0,
    n2: int | None = None,
    mean2: float | None = None,
    sd2: float | None = None,
    equal_var: bool = False,
    alpha: float = 0.05,
    alternative: Alternative = "two-sided",
    names: tuple[str, str] = ("组 A", "组 B"),
) -> TestResult:
    """Run one-sample or two-sample t-test directly from summary statistics (n, mean, sd)."""
    _validate_alpha_alt(alpha, alternative)
    if n1 < 2 or not (math.isfinite(mean1) and math.isfinite(sd1)) or sd1 < 0:
        raise ValueError("第 1 组汇总统计量非法：要求 n1 ≥ 2 且均值有限、标准差 ≥ 0")

    if mode == "one_sample":
        if sd1 == 0.0:
            raise ValueError("标准差为 0 (zero variance)，无法计算单样本 t 统计量")
        se = sd1 / math.sqrt(n1)
        df = float(n1 - 1)
        t_stat = (mean1 - mu0) / se
        p_val = _t_p_value(t_stat, df, alternative)
        t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        ci_low, ci_high = mean1 - t_crit * se, mean1 + t_crit * se
        d_val = (mean1 - mu0) / sd1
        test_name = "汇总统计量单样本 t 检验"
        method_id = "summary_one_sample_t"
        total_n = n1
        derivations = [
            make_step(
                "1. 由汇总统计量计算标准误与 t 统计量",
                r"SE = \frac{s}{\sqrt{n}},\quad t = \frac{\bar{x}-\mu_0}{SE},\quad df = n - 1",
                rf"SE = \frac{{{sd1:.4f}}}{{\sqrt{{{n1}}}}} = {se:.4f},\quad t = {t_stat:.4f},\quad df = {int(df)}",
            ),
            make_step(
                f"2. 计算 {int(round((1 - alpha) * 100))}% 置信区间与 Cohen's d",
                r"CI = \bar{x} \pm t_{\alpha/2,\,df}\cdot SE,\quad d = \frac{\bar{x}-\mu_0}{s}",
                rf"CI = [{ci_low:.4f},\, {ci_high:.4f}],\quad d = {d_val:.4f}",
            ),
        ]
        groups_meta = [{"name": names[0], "n": n1, "mean": mean1, "sd": sd1}]
        ci_target = "总体均值 μ"
        latex_table = build_three_line_table(
            "汇总统计量单样本 t 检验",
            ["组别", "n", "均值", "标准差", "μ0"],
            [[names[0], str(n1), f"{mean1:.3f}", f"{sd1:.3f}", f"{mu0:.3f}"]],
        )
    else:
        if n2 is None or mean2 is None or sd2 is None:
            raise ValueError("双样本汇总检验必须提供 n2, mean2, sd2")
        if n2 < 2 or not (math.isfinite(mean2) and math.isfinite(sd2)) or sd2 < 0:
            raise ValueError("第 2 组汇总统计量非法：要求 n2 ≥ 2 且均值有限、标准差 ≥ 0")
        v1, v2 = sd1 ** 2, sd2 ** 2
        diff = mean1 - mean2
        s_pooled = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
        if equal_var:
            df = float(n1 + n2 - 2)
            se = s_pooled * math.sqrt(1.0 / n1 + 1.0 / n2)
        else:
            a, b = v1 / n1, v2 / n2
            se = math.sqrt(a + b)
            if se == 0.0:
                raise ValueError("两组标准差均为 0 (zero variance)，无法计算 t 统计量")
            df = float(((a + b) ** 2) / ((a ** 2) / (n1 - 1) + (b ** 2) / (n2 - 1)))
        if se == 0.0:
            raise ValueError("合并标准误为 0 (zero variance)，无法计算 t 统计量")
        t_stat = diff / se
        p_val = _t_p_value(t_stat, df, alternative)
        t_crit = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        ci_low, ci_high = diff - t_crit * se, diff + t_crit * se
        d_val = diff / s_pooled if s_pooled > 0 else 0.0
        test_name = "汇总统计量独立样本 Student's t 检验" if equal_var else "汇总统计量独立样本 Welch's t 检验"
        method_id = "summary_student_t" if equal_var else "summary_welch_t"
        total_n = n1 + n2
        derivations = [
            make_step(
                "1. 计算标准误与自由度",
                r"SE = \sqrt{\frac{s_1^2}{n_1}+\frac{s_2^2}{n_2}}" if not equal_var else r"SE = s_p\sqrt{\frac{1}{n_1}+\frac{1}{n_2}}",
                rf"SE = {se:.4f},\quad df = {df:.2f}",
            ),
            make_step(
                "2. 计算 t 统计量、置信区间与效应量",
                r"t = \frac{\bar{x}_1-\bar{x}_2}{SE},\quad CI = (\bar{x}_1-\bar{x}_2) \pm t_{\alpha/2,\,df}\cdot SE",
                rf"t = {t_stat:.4f},\quad p = {p_val:.4f},\quad CI = [{ci_low:.4f},\, {ci_high:.4f}],\quad d = {d_val:.4f}",
            ),
        ]
        groups_meta = [
            {"name": names[0], "n": n1, "mean": mean1, "sd": sd1},
            {"name": names[1], "n": n2, "mean": mean2, "sd": sd2},
        ]
        ci_target = f"均值差 ({names[0]} - {names[1]})"
        latex_table = build_three_line_table(
            "汇总统计量双样本 t 检验",
            ["组别", "n", "均值", "标准差"],
            [
                [names[0], str(n1), f"{mean1:.3f}", f"{sd1:.3f}"],
                [names[1], str(n2), f"{mean2:.3f}", f"{sd2:.3f}"],
            ],
        )

    es_mag = classify_effect_size("cohens_d", d_val)
    reject = p_val < alpha
    apa_zh, apa_en = format_apa_sentences(
        {
            "test_name": test_name,
            "statistic_name": "t",
            "statistic": t_stat,
            "df": df,
            "p_value": p_val,
            "alpha": alpha,
            "reject_null": reject,
            "effect_size_name": "Cohen's d",
            "effect_size": d_val,
            "effect_size_magnitude": es_mag,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "ci_level": 1.0 - alpha,
        }
    )
    warnings = [
        "【汇总统计量模式提示】仅输入 (n, 均值, 标准差) 时无法核验原始数据的正态性与离群点；若怀疑方差不齐建议优先使用 Welch 修正。"
    ] + generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=d_val,
        effect_kind="cohens_d",
        total_n=total_n,
        ci_level=1.0 - alpha,
    )

    return TestResult(
        test_name=test_name,
        method_id=method_id,
        statistic_name="t",
        statistic=t_stat,
        df=df,
        p_value=p_val,
        alpha=alpha,
        reject_null=reject,
        effect_size_name="Cohen's d",
        effect_size=d_val,
        effect_size_magnitude=es_mag,
        ci_level=1.0 - alpha,
        ci_low=ci_low,
        ci_high=ci_high,
        ci_target=ci_target,
        summary_stats={"mode": f"summary_{mode}", "groups": groups_meta},
        assumptions=None,
        robustness=None,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "t_test",
            "mode": f"summary_{mode}",
            "groups": groups_meta,
            "rejection": _t_rejection_curve(t_stat, df, alpha, alternative),
            "qq": [],
        },
    )
