"""APA 7th bilingual statistical reporting and dynamic anti-pitfall warning engine."""

from __future__ import annotations

from typing import Any


def format_p_apa(p: float) -> str:
    """Format p-value per APA 7th style (drop leading zero; '< .001' below 0.001)."""
    if p < 0.001:
        return "< .001"
    if p > 0.999:
        return "> .999"
    formatted = f"{p:.3f}"
    if formatted.startswith("0."):
        formatted = formatted[1:]
    return f"= {formatted}"


def format_stars(p: float) -> str:
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


def classify_effect_size(kind: str, value: float) -> str:
    """Classify magnitude of standard effect size metrics into Chinese/English labels."""
    v = abs(float(value))
    if kind in {"cohens_d", "hedges_g"}:
        if v < 0.2:
            return "极小 (negligible)"
        if v < 0.5:
            return "小 (small)"
        if v < 0.8:
            return "中等 (medium)"
        return "大 (large)"
    if kind in {"cramers_v", "rank_biserial"}:
        if v < 0.1:
            return "极小 (negligible)"
        if v < 0.3:
            return "小 (small)"
        if v < 0.5:
            return "中等 (medium)"
        return "大 (large)"
    if kind in {"eta_sq", "omega_sq", "epsilon_sq"}:
        if v < 0.01:
            return "极小 (negligible)"
        if v < 0.06:
            return "小 (small)"
        if v < 0.14:
            return "中等 (medium)"
        return "大 (large)"
    return "未知"


def _is_negligible_effect(kind: str | None, value: float | None) -> bool:
    if kind is None or value is None:
        return False
    v = abs(float(value))
    if kind in {"cohens_d", "hedges_g"}:
        return v < 0.2
    if kind in {"cramers_v", "rank_biserial"}:
        return v < 0.1
    if kind in {"eta_sq", "omega_sq", "epsilon_sq"}:
        return v < 0.01
    return False


def format_apa_sentences(result_fields: dict[str, Any]) -> tuple[str, str]:
    """Build bilingual (ZH, EN) APA 7th reporting sentences from test metrics."""
    test_name = result_fields["test_name"]
    stat_name = result_fields["statistic_name"]
    stat = float(result_fields["statistic"])
    df = result_fields.get("df")
    p_val = float(result_fields["p_value"])
    alpha = float(result_fields.get("alpha", 0.05))
    reject = bool(result_fields["reject_null"])
    es_name = result_fields.get("effect_size_name")
    es_val = result_fields.get("effect_size")
    es_mag = result_fields.get("effect_size_magnitude")
    ci_low = result_fields.get("ci_low")
    ci_high = result_fields.get("ci_high")
    ci_level = float(result_fields.get("ci_level", 0.95))

    p_str = format_p_apa(p_val)
    if isinstance(df, (list, tuple)) and len(df) == 2:
        df_str = f"({df[0]:.0f}, {df[1]:.2f})" if df[1] % 1 else f"({df[0]:.0f}, {df[1]:.0f})"
    elif isinstance(df, (int, float)):
        df_str = f"({df:.2f})" if df % 1 else f"({int(df)})"
    else:
        df_str = ""

    stat_part = f"{stat_name}{df_str} = {stat:.3f}, p {p_str}"
    if es_name and es_val is not None:
        stat_part += f", {es_name} = {float(es_val):.3f}"
    if ci_low is not None and ci_high is not None:
        stat_part += f", {int(round(ci_level * 100))}% CI [{float(ci_low):.3f}, {float(ci_high):.3f}]"

    zh_verdict = (
        f"在显著性水平 α = {alpha} 下差异具有统计学意义（拒绝原假设 H₀）"
        if reject
        else f"在显著性水平 α = {alpha} 下未见统计学显著差异（未能拒绝原假设 H₀）"
    )
    es_zh_note = f"，效应量属于{es_mag}水平" if es_mag else ""
    apa_zh = f"{test_name}结果显示，{zh_verdict}（{stat_part}）{es_zh_note}。"

    en_verdict = (
        f"showed a statistically significant effect at α = {alpha}"
        if reject
        else f"did not show a statistically significant effect at α = {alpha}"
    )
    apa_en = f"The {test_name} {en_verdict}, {stat_part}."
    return apa_zh, apa_en


def generate_pitfall_warnings(
    *,
    p_value: float,
    alpha: float,
    effect_size: float | None,
    effect_kind: str | None,
    total_n: int,
    robustness_flipped: bool = False,
    ci_level: float = 0.95,
    has_ci: bool = True,
) -> list[str]:
    """Generate dynamic, data-aware anti-pitfall interpretations."""
    warnings: list[str] = []

    if p_value < alpha and _is_negligible_effect(effect_kind, effect_size):
        warnings.append(
            "【统计显著 ≠ 实际差异大】当前 p 值显著但效应量极小，很可能是较大样本量放大了微小差异；写论文或做决策时请结合专业实际意义判断，切勿只看 p 值。"
        )
    elif p_value >= alpha:
        warnings.append(
            "【未拒绝 H₀ 不等于证明无差异】p ≥ α 仅表示当前样本证据不足以推翻原假设，不能据此断言“两组绝对相等”。"
        )
        if total_n < 30:
            warnings.append(
                f"【小样本效能提醒】当前总样本量仅 n = {total_n}，检验效能（Power）可能偏低，存在较高第二类错误（假阴性）风险；可前往「蒙特卡洛与样本量」页估算所需样本量。"
            )

    if robustness_flipped:
        warnings.append(
            "【离群值敏感性预警】剔除 IQR 疑似离群点或切换非参数检验后，显著性结论发生翻转！请展开下方「离群值稳健性对照」核查异常值是否为录入错误，严禁无理由挑选性删点。"
        )

    if has_ci:
        pct = int(round(ci_level * 100))
        warnings.append(
            f"【置信区间正确解读】{pct}% 置信区间的频率派含义是“重复抽样构建大量区间时，约有 {pct}% 的区间会覆盖总体真值”，而非“总体真值落入当前这一条区间的概率是 {pct}%”。"
        )

    return warnings
