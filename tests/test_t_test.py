import numpy as np
import pytest
from scipy import stats
from stat_test_kit.core.t_test import (
    run_one_sample_t,
    run_two_sample_t,
    run_paired_t,
    run_summary_t,
)
from stat_test_kit.types import to_clean_dict


def test_two_sample_welch_and_student_match_scipy():
    rng = np.random.default_rng(7)
    x = rng.normal(75, 5, 25)
    y = rng.normal(81, 11, 28)

    res_w = run_two_sample_t(x, y, method="welch_t")
    sp_w = stats.ttest_ind(x, y, equal_var=False)
    assert np.isclose(res_w.statistic, sp_w.statistic, rtol=1e-10)
    assert np.isclose(res_w.p_value, sp_w.pvalue, rtol=1e-10)
    assert np.isclose(res_w.df, sp_w.df, rtol=1e-10)
    assert res_w.effect_size_name == "Cohen's d"
    assert len(res_w.derivations) >= 4
    assert to_clean_dict(res_w)["method_id"] == "welch_t"

    res_s = run_two_sample_t(x, y, method="student_t")
    sp_s = stats.ttest_ind(x, y, equal_var=True)
    assert np.isclose(res_s.statistic, sp_s.statistic, rtol=1e-10)
    assert np.isclose(res_s.p_value, sp_s.pvalue, rtol=1e-10)


def test_one_sample_and_paired_and_summary_match_scipy():
    x = np.array([10.2, 9.8, 11.1, 10.5, 9.9, 10.8, 10.4])
    res1 = run_one_sample_t(x, mu0=10.0, method="student_t")
    sp1 = stats.ttest_1samp(x, 10.0)
    assert np.isclose(res1.statistic, sp1.statistic, rtol=1e-10)
    assert np.isclose(res1.p_value, sp1.pvalue, rtol=1e-10)

    y = x + np.array([0.8, 1.2, 0.5, 1.1, 0.9, 0.7, 1.0])
    resp = run_paired_t(x, y, method="paired_t")
    spp = stats.ttest_rel(x, y)
    assert np.isclose(resp.statistic, spp.statistic, rtol=1e-10)
    assert np.isclose(resp.p_value, spp.pvalue, rtol=1e-10)

    res_sum = run_summary_t(
        mode="two_sample",
        n1=len(x),
        mean1=float(np.mean(x)),
        sd1=float(np.std(x, ddof=1)),
        n2=len(y),
        mean2=float(np.mean(y)),
        sd2=float(np.std(y, ddof=1)),
        equal_var=False,
    )
    sp_sum = stats.ttest_ind_from_stats(
        np.mean(x),
        np.std(x, ddof=1),
        len(x),
        np.mean(y),
        np.std(y, ddof=1),
        len(y),
        equal_var=False,
    )
    assert np.isclose(res_sum.statistic, sp_sum.statistic, rtol=1e-10)
    assert np.isclose(res_sum.p_value, sp_sum.pvalue, rtol=1e-10)


def test_t_test_zero_variance_and_outlier_underflow_handled_cleanly():
    with pytest.raises(ValueError, match="方差为 0|zero variance"):
        run_one_sample_t([5.0, 5.0, 5.0, 5.0], mu0=5.0, method="student_t")

    res = run_two_sample_t([10.0, 10.0, 10.0, 50.0], [12.0, 13.0, 14.0, 15.0], method="welch_t")
    assert res.robustness is not None
    trimmed = [r for r in res.robustness.rows if r.variant == "outlier_removed"][0]
    assert trimmed.available is False and trimmed.note
