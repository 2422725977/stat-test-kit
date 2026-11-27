import numpy as np
import pytest
from scipy import stats
from statsmodels.stats.multicomp import pairwise_tukeyhsd
from statsmodels.stats.oneway import anova_oneway
from stat_test_kit.core.anova import run_oneway_anova


def test_classic_anova_and_tukey_hsd_match_scipy_and_statsmodels():
    g = {
        "班A": [72, 75, 78, 74, 76, 73, 77, 75],
        "班B": [82, 85, 84, 86, 83, 88, 84, 85],
        "班C": [73, 76, 74, 75, 77, 72, 76, 74],
    }
    res = run_oneway_anova(g, method="oneway_anova", run_post_hoc="auto")
    f_sp, p_sp = stats.f_oneway(*g.values())
    assert np.isclose(res.statistic, f_sp, rtol=1e-10)
    assert np.isclose(res.p_value, p_sp, rtol=1e-10)
    assert res.effect_size_name == "η²"
    assert "omega_sq" in res.summary_stats
    assert len(res.post_hoc) == 3

    vals = np.concatenate(list(g.values()))
    labels = np.concatenate([[k] * len(v) for k, v in g.items()])
    tukey = pairwise_tukeyhsd(vals, labels, alpha=0.05)
    sm_pvals = {
        frozenset((str(row[0]), str(row[1]))): float(row[3])
        for row in tukey._results_table.data[1:]
    }
    ab = [c for c in res.post_hoc if {c.group1, c.group2} == {"班A", "班B"}][0]
    assert ab.reject_null is True
    assert np.isclose(ab.p_adj, sm_pvals[frozenset(("班A", "班B"))], rtol=1e-4)


def test_welch_anova_and_games_howell_and_kruskal_fallback():
    rng = np.random.default_rng(12)
    g = {
        "低剂量": rng.normal(10, 1.0, 20),
        "中剂量": rng.normal(12, 5.5, 20),
        "高剂量": rng.normal(18, 2.0, 20),
    }
    res_w = run_oneway_anova(g, method="welch_anova", run_post_hoc="always")
    sm_w = anova_oneway(list(g.values()), use_var="unequal")
    assert np.isclose(res_w.statistic, float(sm_w.statistic), rtol=1e-6)
    assert np.isclose(res_w.p_value, float(sm_w.pvalue), rtol=1e-5)
    assert len(res_w.post_hoc) == 3 and all(c.method == "Games-Howell" for c in res_w.post_hoc)

    res_k = run_oneway_anova(g, method="kruskal_wallis", run_post_hoc="always")
    kw_sp = stats.kruskal(*g.values())
    assert np.isclose(res_k.statistic, kw_sp.statistic, rtol=1e-10)
    assert all(c.method == "Dunn-Bonferroni" for c in res_k.post_hoc)


def test_anova_rejects_fewer_than_3_or_more_than_10_groups_and_handles_outlier_underflow():
    with pytest.raises(ValueError, match="3"):
        run_oneway_anova({"A": [1, 2, 3], "B": [4, 5, 6]})
    with pytest.raises(ValueError, match="10"):
        run_oneway_anova({f"G{i}": [1.0, 2.0, 3.0] for i in range(11)})

    res = run_oneway_anova(
        {"A": [10, 10, 10, 90], "B": [12, 13, 14, 15], "C": [16, 17, 18, 19]},
        method="oneway_anova",
    )
    trimmed = [r for r in res.robustness.rows if r.variant == "outlier_removed"][0]
    assert trimmed.available is False
