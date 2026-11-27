import numpy as np
from stat_test_kit.assumptions import (
    check_normality,
    check_homoscedasticity,
    detect_iqr_outliers,
    check_contingency_expected,
    recommend_two_sample_method,
    recommend_anova_method,
)
from stat_test_kit.reporting.apa import format_p_apa, generate_pitfall_warnings
from stat_test_kit.reporting.latex import build_three_line_table


def test_normality_tiny_and_constant_samples_do_not_crash():
    chk_tiny, qq_tiny = check_normality(np.array([1.0, 2.0]), "A")
    assert chk_tiny.passed is None and "3" in chk_tiny.detail
    assert len(qq_tiny["observed"]) == 2

    chk_const, _ = check_normality(np.array([5.0, 5.0, 5.0, 5.0]), "Const")
    assert chk_const.passed is False and "零方差" in chk_const.detail


def test_iqr_outlier_detection_flags_extreme_point():
    out = detect_iqr_outliers(np.array([10, 11, 12, 11, 10, 12, 95], dtype=float))
    assert out["count"] == 1
    assert out["values"] == [95.0]
    assert out["indices"] == [6]


def test_method_routing_welch_and_nonparametric():
    rng = np.random.default_rng(42)
    g1 = rng.normal(10, 1, 20)
    g2 = rng.normal(12, 6, 20)
    n1, _ = check_normality(g1, "G1")
    n2, _ = check_normality(g2, "G2")
    veq = check_homoscedasticity([g1, g2])
    method, reason = recommend_two_sample_method(n1, n2, veq, len(g1), len(g2))
    assert method == "welch_t" and "Welch" in reason

    method_a, reason_a = recommend_anova_method([n1, n2, n1], veq, [20, 20, 20])
    assert method_a == "welch_anova" and "Welch" in reason_a


def test_contingency_expected_warning():
    chk = check_contingency_expected(np.array([[2.0, 8.0], [8.0, 32.0]]))
    assert chk.passed is False


def test_apa_p_formatting_and_anti_pitfall_warnings():
    assert format_p_apa(0.0002) == "< .001"
    assert format_p_apa(0.0214) == "= .021"

    w_large_n = generate_pitfall_warnings(
        p_value=0.002, alpha=0.05, effect_size=0.12, effect_kind="cohens_d", total_n=600
    )
    assert any("效应量" in w and "实际" in w for w in w_large_n)

    w_nonsig = generate_pitfall_warnings(
        p_value=0.18, alpha=0.05, effect_size=0.3, effect_kind="cohens_d", total_n=20, robustness_flipped=True
    )
    assert any("不等于证明" in w for w in w_nonsig)
    assert any("离群" in w for w in w_nonsig)


def test_latex_three_line_table_escapes_special_chars():
    tex = build_three_line_table("成绩_对比", ["组别", "均值%"], [["A_1", "85.2"]])
    assert "\\toprule" in tex and "\\midrule" in tex and "\\bottomrule" in tex
    assert "A\\_1" in tex and "均值\\%" in tex
