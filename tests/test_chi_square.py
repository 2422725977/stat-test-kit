import numpy as np
import pytest
from scipy import stats
from stat_test_kit.core.chi_square import run_chi_square_independence, run_chi_square_gof


def test_chi2_independence_matches_scipy_and_cramers_v():
    obs = np.array([[30, 10, 20], [15, 25, 20]])
    res = run_chi_square_independence(obs, method="chi2")
    chi2_sp, p_sp, dof_sp, exp_sp = stats.chi2_contingency(obs, correction=False)
    assert np.isclose(res.statistic, chi2_sp, rtol=1e-10)
    assert np.isclose(res.p_value, p_sp, rtol=1e-10)
    assert res.df == dof_sp
    expected_v = np.sqrt(chi2_sp / (obs.sum() * (min(obs.shape) - 1)))
    assert np.isclose(res.effect_size, expected_v, rtol=1e-10)
    assert np.allclose(res.plot_data["expected"], exp_sp)
    assert "std_residuals" in res.plot_data


def test_sparse_2x2_auto_triggers_fisher_exact():
    obs = np.array([[1, 6], [7, 2]])
    res = run_chi_square_independence(obs, method="auto")
    assert res.method_id == "fisher"
    _, p_fisher = stats.fisher_exact(obs)
    assert np.isclose(res.p_value, p_fisher, rtol=1e-10)
    assert res.assumptions.checks[0].passed is False


def test_chi2_gof_matches_scipy_and_validates_probs():
    obs = [48, 52, 65, 35]
    res = run_chi_square_gof(obs)
    sp = stats.chisquare(obs)
    assert np.isclose(res.statistic, sp.statistic, rtol=1e-10)
    assert np.isclose(res.p_value, sp.pvalue, rtol=1e-10)

    with pytest.raises(ValueError, match="和为 1|sum to 1"):
        run_chi_square_gof(obs, expected_probs=[0.2, 0.2, 0.2, 0.2])
