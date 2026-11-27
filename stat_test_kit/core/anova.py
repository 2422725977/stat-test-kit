"""Hand-implemented One-Way ANOVA, Welch ANOVA, Kruskal-Wallis, and Post-Hoc multiple comparisons."""

from __future__ import annotations

import math
from typing import Any, Literal, Sequence

import numpy as np
from scipy import stats

from stat_test_kit.assumptions import (
    check_homoscedasticity,
    check_normality,
    detect_iqr_outliers,
    recommend_anova_method,
)
from stat_test_kit.parsing import validate_numeric_array
from stat_test_kit.reporting.apa import (
    classify_effect_size,
    format_apa_sentences,
    format_stars,
    generate_pitfall_warnings,
)
from stat_test_kit.reporting.latex import build_three_line_table, make_step
from stat_test_kit.types import (
    AssumptionReport,
    PostHocComparison,
    RobustnessReport,
    RobustnessRow,
    TestResult,
)


def _f_rejection_curve(f_stat: float, df1: float, df2: float, alpha: float) -> dict[str, Any]:
    crit = float(stats.f.ppf(1.0 - alpha, df1, df2))
    upper = max(crit * 2.2, f_stat * 1.3, 6.0)
    upper = min(upper, max(crit * 4.0, f_stat * 1.25, 30.0))
    xs = np.linspace(0.01, upper, 240)
    ys = stats.f.pdf(xs, df1, df2)
    ys = np.where(np.isfinite(ys), ys, 0.0)
    return {
        "dist": "f",
        "df1": float(df1),
        "df2": float(df2),
        "x": xs.tolist(),
        "y": ys.tolist(),
        "observed": float(f_stat),
        "crit_low": None,
        "crit_high": crit,
        "alternative": "greater",
        "alpha": float(alpha),
    }


def _compute_classic_anova(arrays: list[np.ndarray]) -> dict[str, Any]:
    k = len(arrays)
    ns = [a.size for a in arrays]
    total_n = sum(ns)
    means = [float(np.mean(a)) for a in arrays]
    grand_mean = float(np.mean(np.concatenate(arrays)))

    ss_b = float(sum(n * (m - grand_mean) ** 2 for n, m in zip(ns, means)))
    ss_w = float(sum(np.sum((a - m) ** 2) for a, m in zip(arrays, means)))
    ss_t = ss_b + ss_w
    df1 = float(k - 1)
    df2 = float(total_n - k)
    if df2 <= 0:
        raise ValueError("总样本量必须大于分组数 k")
    ms_b = ss_b / df1
    ms_w = ss_w / df2
    if ms_w == 0.0:
        raise ValueError("组内均方 MS_W 为 0 (zero variance)，无法计算经典方差分析 F 值")

    f_stat = ms_b / ms_w
    p_val = float(stats.f.sf(f_stat, df1, df2))
    eta_sq = ss_b / ss_t if ss_t > 0 else 0.0
    omega_sq = max(0.0, (ss_b - df1 * ms_w) / (ss_t + ms_w)) if (ss_t + ms_w) > 0 else 0.0
    return {
        "f_stat": float(f_stat),
        "p_val": p_val,
        "df1": df1,
        "df2": df2,
        "ss_b": ss_b,
        "ss_w": ss_w,
        "ss_t": ss_t,
        "ms_b": ms_b,
        "ms_w": ms_w,
        "eta_sq": float(eta_sq),
        "omega_sq": float(omega_sq),
        "grand_mean": grand_mean,
    }


def _compute_welch_anova(arrays: list[np.ndarray]) -> dict[str, Any]:
    k = len(arrays)
    ns = np.array([a.size for a in arrays], dtype=np.float64)
    means = np.array([float(np.mean(a)) for a in arrays], dtype=np.float64)
    variances = np.array([float(np.var(a, ddof=1)) for a in arrays], dtype=np.float64)
    if np.any(variances == 0.0):
        raise ValueError("存在零方差分组 (zero variance)，无法计算 Welch 方差分析")

    weights = ns / variances
    w_sum = float(np.sum(weights))
    x_bar_w = float(np.sum(weights * means) / w_sum)

    lam_sum = float(np.sum(((1.0 - weights / w_sum) ** 2) / (ns - 1.0)))
    lam = (3.0 / (k * k - 1.0)) * lam_sum
    numerator = float(np.sum(weights * ((means - x_bar_w) ** 2)) / (k - 1.0))
    denominator = 1.0 + (2.0 * (k - 2.0) / 3.0) * lam
    f_stat = numerator / denominator
    df1 = float(k - 1)
    df2 = float(1.0 / lam) if lam > 0 else float(np.sum(ns) - k)
    p_val = float(stats.f.sf(f_stat, df1, df2))

    # Also compute eta_sq & omega_sq for consistent effect-size reporting
    classic_ss_b = float(sum(a.size * (float(np.mean(a)) - float(np.mean(np.concatenate(arrays)))) ** 2 for a in arrays))
    classic_ss_w = float(sum(np.sum((a - float(np.mean(a))) ** 2) for a in arrays))
    ss_t = classic_ss_b + classic_ss_w
    ms_w = classic_ss_w / (float(np.sum(ns)) - k)
    eta_sq = classic_ss_b / ss_t if ss_t > 0 else 0.0
    omega_sq = max(0.0, (classic_ss_b - df1 * ms_w) / (ss_t + ms_w)) if (ss_t + ms_w) > 0 else 0.0

    return {
        "f_stat": float(f_stat),
        "p_val": p_val,
        "df1": df1,
        "df2": df2,
        "eta_sq": float(eta_sq),
        "omega_sq": float(omega_sq),
        "weighted_mean": x_bar_w,
    }


def _tukey_hsd_posthoc(
    names: list[str],
    arrays: list[np.ndarray],
    ms_w: float,
    df_w: float,
    alpha: float,
) -> list[PostHocComparison]:
    k = len(arrays)
    q_crit = float(stats.studentized_range.ppf(1.0 - alpha, k, df_w))
    comps: list[PostHocComparison] = []
    for i in range(k):
        for j in range(i + 1, k):
            diff = float(np.mean(arrays[i]) - np.mean(arrays[j]))
            se = math.sqrt(0.5 * ms_w * (1.0 / arrays[i].size + 1.0 / arrays[j].size))
            q_stat = abs(diff) / se if se > 0 else 0.0
            p_adj = float(stats.studentized_range.sf(q_stat, k, df_w))
            ci_low = diff - q_crit * se
            ci_high = diff + q_crit * se
            comps.append(
                PostHocComparison(
                    group1=names[i],
                    group2=names[j],
                    method="Tukey HSD",
                    diff=diff,
                    statistic=q_stat,
                    p_adj=p_adj,
                    reject_null=p_adj < alpha,
                    ci_low=ci_low,
                    ci_high=ci_high,
                    stars=format_stars(p_adj),
                )
            )
    return comps


def _games_howell_posthoc(
    names: list[str],
    arrays: list[np.ndarray],
    alpha: float,
) -> list[PostHocComparison]:
    k = len(arrays)
    comps: list[PostHocComparison] = []
    for i in range(k):
        for j in range(i + 1, k):
            ni, nj = arrays[i].size, arrays[j].size
            vi = float(np.var(arrays[i], ddof=1)) / ni
            vj = float(np.var(arrays[j], ddof=1)) / nj
            diff = float(np.mean(arrays[i]) - np.mean(arrays[j]))
            se_q = math.sqrt(0.5 * (vi + vj))
            df_ij = ((vi + vj) ** 2) / ((vi ** 2) / (ni - 1) + (vj ** 2) / (nj - 1))
            q_stat = abs(diff) / se_q if se_q > 0 else 0.0
            p_adj = float(stats.studentized_range.sf(q_stat, k, df_ij))
            q_crit = float(stats.studentized_range.ppf(1.0 - alpha, k, df_ij))
            ci_low = diff - q_crit * se_q
            ci_high = diff + q_crit * se_q
            comps.append(
                PostHocComparison(
                    group1=names[i],
                    group2=names[j],
                    method="Games-Howell",
                    diff=diff,
                    statistic=q_stat,
                    p_adj=p_adj,
                    reject_null=p_adj < alpha,
                    ci_low=ci_low,
                    ci_high=ci_high,
                    stars=format_stars(p_adj),
                )
            )
    return comps


def _dunn_bonferroni_posthoc(
    names: list[str],
    arrays: list[np.ndarray],
    alpha: float,
) -> list[PostHocComparison]:
    k = len(arrays)
    all_vals = np.concatenate(arrays)
    n_total = all_vals.size
    ranks = stats.rankdata(all_vals)
    _, counts = np.unique(all_vals, return_counts=True)
    tie_corr = float(np.sum(counts ** 3 - counts) / (12.0 * (n_total - 1))) if n_total > 1 else 0.0

    # Mean rank per group
    mean_ranks: list[float] = []
    idx = 0
    for a in arrays:
        mean_ranks.append(float(np.mean(ranks[idx : idx + a.size])))
        idx += a.size

    m_pairs = k * (k - 1) // 2
    base_var = n_total * (n_total + 1) / 12.0 - tie_corr
    comps: list[PostHocComparison] = []
    for i in range(k):
        for j in range(i + 1, k):
            diff_r = mean_ranks[i] - mean_ranks[j]
            se = math.sqrt(max(1e-12, base_var * (1.0 / arrays[i].size + 1.0 / arrays[j].size)))
            z_stat = abs(diff_r) / se
            p_raw = float(2.0 * stats.norm.sf(z_stat))
            p_adj = min(1.0, p_raw * m_pairs)
            comps.append(
                PostHocComparison(
                    group1=names[i],
                    group2=names[j],
                    method="Dunn-Bonferroni",
                    diff=float(np.median(arrays[i]) - np.median(arrays[j])),
                    statistic=z_stat,
                    p_adj=p_adj,
                    reject_null=p_adj < alpha,
                    stars=format_stars(p_adj),
                )
            )
    return comps


def run_oneway_anova(
    groups: dict[str, Sequence[float]],
    *,
    alpha: float = 0.05,
    method: Literal["auto", "oneway_anova", "welch_anova", "kruskal_wallis"] = "auto",
    run_post_hoc: Literal["auto", "always", "never"] = "auto",
) -> TestResult:
    """Run one-way ANOVA / Welch ANOVA / Kruskal-Wallis with automatic post-hoc and robustness checks."""
    if not (0.0 < alpha < 0.5):
        raise ValueError("显著性水平 α 必须在 (0, 0.5) 之间")
    if len(groups) < 3:
        raise ValueError("单因素方差分析至少需要 3 个分组（两组对比请使用独立样本 t 检验）")
    if len(groups) > 10:
        raise ValueError("单因素方差分析分组数超过上限 10 组")

    names = list(groups.keys())
    arrays = [validate_numeric_array(groups[name], name=name, min_len=2, max_len=5000) for name in names]
    total_n = int(sum(a.size for a in arrays))
    if total_n > 20000:
        raise ValueError("总样本点数超过上限 20000")

    norms: list = []
    qq_list: list[dict[str, Any]] = []
    for name, arr in zip(names, arrays):
        chk, qq = check_normality(arr, name, alpha=alpha)
        norms.append(chk)
        qq_list.append(qq)

    veq_chk = check_homoscedasticity(arrays, alpha=alpha)
    rec_method, rec_reason = recommend_anova_method(norms, veq_chk, [a.size for a in arrays])
    chosen = rec_method if method == "auto" else method

    assumptions = AssumptionReport(
        checks=[*norms, veq_chk],
        recommended_method=rec_method,
        recommendation_reason=rec_reason,
        qq_data=qq_list,
    )

    post_hoc: list[PostHocComparison] = []
    omega_sq: float | None = None
    rejection_curve: dict[str, Any] | None = None

    if chosen == "oneway_anova":
        calc = _compute_classic_anova(arrays)
        stat_name, stat_val = "F", calc["f_stat"]
        df_val: float | list[float] | None = [calc["df1"], calc["df2"]]
        p_val, reject = calc["p_val"], calc["p_val"] < alpha
        es_name, es_val, es_kind = "η²", calc["eta_sq"], "eta_sq"
        omega_sq = calc["omega_sq"]
        test_name = "经典单因素方差分析 (One-Way ANOVA)"
        if run_post_hoc == "always" or (run_post_hoc == "auto" and reject):
            post_hoc = _tukey_hsd_posthoc(names, arrays, calc["ms_w"], calc["df2"], alpha)
        derivations = [
            make_step(
                "1. 分解总平方和为组间平方和与组内平方和",
                r"SS_B = \sum_{i=1}^{k} n_i(\bar{x}_i - \bar{x})^2,\quad SS_W = \sum_{i=1}^{k}\sum_{j=1}^{n_i}(x_{ij} - \bar{x}_i)^2",
                rf"SS_B = {calc['ss_b']:.4f},\quad SS_W = {calc['ss_w']:.4f},\quad SS_T = {calc['ss_t']:.4f}",
            ),
            make_step(
                "2. 计算组间均方、组内均方与 F 统计量",
                r"MS_B = \frac{SS_B}{k-1},\quad MS_W = \frac{SS_W}{N-k},\quad F = \frac{MS_B}{MS_W}",
                rf"MS_B = {calc['ms_b']:.4f},\quad MS_W = {calc['ms_w']:.4f},\quad F({int(calc['df1'])}, {int(calc['df2'])}) = {stat_val:.4f},\quad p = {p_val:.4f}",
            ),
            make_step(
                "3. 计算效应量 η² 与无偏修正 ω²",
                r"\eta^2 = \frac{SS_B}{SS_T},\quad \omega^2 = \frac{SS_B - (k-1)MS_W}{SS_T + MS_W}",
                rf"\eta^2 = {calc['eta_sq']:.4f},\quad \omega^2 = {calc['omega_sq']:.4f}",
            ),
        ]
        rejection_curve = _f_rejection_curve(stat_val, calc["df1"], calc["df2"], alpha)
        anova_table_rows = [
            ["组间 (Between)", f"{calc['ss_b']:.3f}", f"{int(calc['df1'])}", f"{calc['ms_b']:.3f}", f"{stat_val:.3f}", f"{p_val:.4f}"],
            ["组内 (Within)", f"{calc['ss_w']:.3f}", f"{int(calc['df2'])}", f"{calc['ms_w']:.3f}", "-", "-"],
            ["总计 (Total)", f"{calc['ss_t']:.3f}", f"{total_n - 1}", "-", "-", "-"],
        ]
    elif chosen == "welch_anova":
        calc = _compute_welch_anova(arrays)
        stat_name, stat_val = "F_Welch", calc["f_stat"]
        df_val = [calc["df1"], calc["df2"]]
        p_val, reject = calc["p_val"], calc["p_val"] < alpha
        es_name, es_val, es_kind = "η²", calc["eta_sq"], "eta_sq"
        omega_sq = calc["omega_sq"]
        test_name = "Welch 单因素方差分析 (Welch's ANOVA)"
        if run_post_hoc == "always" or (run_post_hoc == "auto" and reject):
            post_hoc = _games_howell_posthoc(names, arrays, alpha)
        derivations = [
            make_step(
                "1. 按各组样本方差倒数构造 Welch 权重",
                r"w_i = \frac{n_i}{s_i^2},\quad \bar{x}_w = \frac{\sum w_i \bar{x}_i}{\sum w_i}",
                rf"\bar{{x}}_w = {calc['weighted_mean']:.4f},\quad k = {len(arrays)},\quad N = {total_n}",
            ),
            make_step(
                "2. 计算 Welch F 统计量与修正自由度",
                r"F_{\text{Welch}} = \frac{\frac{1}{k-1}\sum w_i(\bar{x}_i - \bar{x}_w)^2}{1 + \frac{2(k-2)}{k^2-1}\sum \frac{(1-w_i/W)^2}{n_i-1}}",
                rf"F_{{\text{{Welch}}}}({int(calc['df1'])}, {calc['df2']:.2f}) = {stat_val:.4f},\quad p = {p_val:.4f}",
            ),
        ]
        rejection_curve = _f_rejection_curve(stat_val, calc["df1"], calc["df2"], alpha)
        anova_table_rows = [
            [n, str(a.size), f"{float(np.mean(a)):.3f}", f"{float(np.std(a, ddof=1)):.3f}", f"{float(np.median(a)):.3f}", "-"]
            for n, a in zip(names, arrays)
        ]
    else:
        if float(np.ptp(np.concatenate(arrays))) == 0.0:
            raise ValueError("所有分组观测值完全相同（零方差 / zero variance），无法运行 Kruskal-Wallis 检验")
        kw = stats.kruskal(*arrays)
        stat_name, stat_val = "H", float(kw.statistic)
        df_val = float(len(arrays) - 1)
        p_val, reject = float(kw.pvalue), float(kw.pvalue) < alpha
        if not (math.isfinite(stat_val) and math.isfinite(p_val)):
            raise ValueError("所有分组数据退化（零方差），无法运行 Kruskal-Wallis 检验")
        eps_sq = max(0.0, (stat_val - len(arrays) + 1) / (total_n - len(arrays))) if total_n > len(arrays) else 0.0
        es_name, es_val, es_kind = "ε²", float(eps_sq), "epsilon_sq"
        test_name = "Kruskal-Wallis 非参数秩和检验"
        if run_post_hoc == "always" or (run_post_hoc == "auto" and reject):
            post_hoc = _dunn_bonferroni_posthoc(names, arrays, alpha)
        derivations = [
            make_step(
                "1. 合并所有组求秩和并计算 Kruskal-Wallis H 统计量",
                r"H = \frac{12}{N(N+1)}\sum_{i=1}^{k}\frac{R_i^2}{n_i} - 3(N+1)",
                rf"H({int(df_val)}) = {stat_val:.4f},\quad p = {p_val:.4f},\quad \varepsilon^2 = {eps_sq:.4f}",
            ),
        ]
        anova_table_rows = [
            [n, str(a.size), f"{float(np.mean(a)):.3f}", f"{float(np.std(a, ddof=1)):.3f}", f"{float(np.median(a)):.3f}", "-"]
            for n, a in zip(names, arrays)
        ]

    es_mag = classify_effect_size(es_kind, es_val)

    # Robustness comparison (IQR outlier removal & non-parametric cross-check)
    outliers_map: dict[str, dict[str, Any]] = {}
    trimmed_arrays: list[np.ndarray] = []
    total_outliers = 0
    for name, arr in zip(names, arrays):
        out = detect_iqr_outliers(arr)
        outliers_map[name] = out
        total_outliers += out["count"]
        keep = np.ones(arr.size, dtype=bool)
        keep[out["indices"]] = False
        trimmed_arrays.append(arr[keep])

    rob_rows = [
        RobustnessRow(
            variant="full",
            label="原始全样本",
            method_name=test_name,
            available=True,
            statistic=stat_val,
            p_value=p_val,
            reject_null=reject,
            effect_size=es_val,
            n_summary=f"N = {total_n} ({len(arrays)} 组)",
        )
    ]
    if total_outliers == 0:
        rob_rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="单因素 ANOVA",
                available=False,
                note="各组均未检测到 IQR 疑似离群点。",
            )
        )
    elif any(a.size < 2 or float(np.ptp(a)) == 0.0 for a in trimmed_arrays):
        rob_rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="单因素 ANOVA",
                available=False,
                note="剔除离群值后至少一个分组样本量不足 2 或退化为零方差，无法稳定运行参数对照。",
            )
        )
    else:
        c_trim = (
            _compute_welch_anova(trimmed_arrays)
            if chosen == "welch_anova"
            else _compute_classic_anova(trimmed_arrays)
        )
        rob_rows.append(
            RobustnessRow(
                variant="outlier_removed",
                label="剔除 IQR 离群值",
                method_name="Welch ANOVA" if chosen == "welch_anova" else "经典 ANOVA",
                available=True,
                statistic=c_trim["f_stat"],
                p_value=c_trim["p_val"],
                reject_null=c_trim["p_val"] < alpha,
                effect_size=c_trim["eta_sq"],
                n_summary=f"N = {sum(a.size for a in trimmed_arrays)} (剔除 {total_outliers} 点)",
            )
        )

    if chosen != "kruskal_wallis":
        kw_alt = stats.kruskal(*arrays)
        rob_rows.append(
            RobustnessRow(
                variant="nonparametric",
                label="非参数稳健对照",
                method_name="Kruskal-Wallis",
                available=True,
                statistic=float(kw_alt.statistic),
                p_value=float(kw_alt.pvalue),
                reject_null=float(kw_alt.pvalue) < alpha,
                effect_size=max(0.0, (float(kw_alt.statistic) - len(arrays) + 1) / (total_n - len(arrays))),
                n_summary=f"N = {total_n}",
            )
        )

    valid_decisions = {r.reject_null for r in rob_rows if r.available and r.reject_null is not None}
    flipped = len(valid_decisions) > 1
    robustness = RobustnessReport(
        outliers=outliers_map,
        rows=rob_rows,
        conclusion_flipped=flipped,
        summary_note="各稳健性对照下整体显著性结论一致。" if not flipped else "警告：稳健性对照中整体结论发生翻转，请核查疑似离群值！",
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
        }
    )
    warnings = generate_pitfall_warnings(
        p_value=p_val,
        alpha=alpha,
        effect_size=es_val,
        effect_kind=es_kind,
        total_n=total_n,
        robustness_flipped=flipped,
        has_ci=False,
    )
    if reject and post_hoc:
        sig_pairs = [f"{c.group1} vs {c.group2} ({c.stars})" for c in post_hoc if c.reject_null]
        if sig_pairs:
            warnings.insert(
                0,
                f"【事后多重比较结论】整体差异显著，经 {post_hoc[0].method} 校正后显著差异组对为：{'；'.join(sig_pairs)}。",
            )

    if chosen == "oneway_anova":
        latex_table = build_three_line_table(
            "单因素方差分析表 (ANOVA)",
            ["变异来源", "SS", "df", "MS", "F", "p"],
            anova_table_rows,
        )
    else:
        latex_table = build_three_line_table(
            f"{test_name} 分组描述汇总",
            ["组别", "n", "均值", "标准差", "中位数", "备注"],
            anova_table_rows,
        )

    groups_summary = [
        {
            "name": name,
            "n": int(arr.size),
            "mean": float(np.mean(arr)),
            "sd": float(np.std(arr, ddof=1)),
            "median": float(np.median(arr)),
            "values": arr.tolist(),
        }
        for name, arr in zip(names, arrays)
    ]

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
        summary_stats={
            "mode": "oneway_anova",
            "k": len(arrays),
            "total_n": total_n,
            "omega_sq": omega_sq,
            "groups": [{k: v for k, v in g.items() if k != "values"} for g in groups_summary],
        },
        assumptions=assumptions,
        robustness=robustness,
        post_hoc=post_hoc,
        apa_zh=apa_zh,
        apa_en=apa_en,
        warnings=warnings,
        derivations=derivations,
        latex_table=latex_table,
        plot_data={
            "kind": "anova",
            "groups": groups_summary,
            "post_hoc": [
                {
                    "group1": c.group1,
                    "group2": c.group2,
                    "p_adj": c.p_adj,
                    "reject_null": c.reject_null,
                    "stars": c.stars,
                }
                for c in post_hoc
            ],
            "rejection": rejection_curve,
            "qq": qq_list,
        },
    )
