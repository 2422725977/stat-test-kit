import numpy as np
from scipy import stats
from stat_test_kit.core.bootstrap import run_bootstrap_ci
from stat_test_kit.types import to_clean_dict


def test_bootstrap_mean_bca_matches_scipy_and_is_reproducible():
    rng = np.random.default_rng(101)
    x = rng.exponential(scale=2.0, size=40)
    r1 = run_bootstrap_ci(x, statistic="mean", ci_method="bca", n_boot=2000, seed=42)
    r2 = run_bootstrap_ci(x, statistic="mean", ci_method="bca", n_boot=2000, seed=42)
    assert r1.ci_low == r2.ci_low and r1.ci_high == r2.ci_high
    assert r1.analytical_ci_low is not None and r1.analytical_ci_high is not None

    sp = stats.bootstrap((x,), np.mean, n_resamples=2000, method="BCa", random_state=42)
    assert abs(r1.ci_low - sp.confidence_interval.low) < 0.15
    assert abs(r1.ci_high - sp.confidence_interval.high) < 0.15
    assert len(to_clean_dict(r1)["histogram"]["counts"]) >= 10


def test_bootstrap_mean_diff_and_proportion_wilson():
    r_diff = run_bootstrap_ci([10, 12, 11, 13, 14], data2=[8, 7, 9, 8, 10], statistic="mean_diff", n_boot=1000, seed=7)
    assert r_diff.observed > 0 and r_diff.ci_low < r_diff.observed < r_diff.ci_high

    r_prop = run_bootstrap_ci([], statistic="proportion", successes=38, trials=50, n_boot=1000, seed=7)
    assert np.isclose(r_prop.observed, 0.76)
    assert 0.60 < r_prop.analytical_ci_low < 0.76 < r_prop.analytical_ci_high < 0.90


def test_bootstrap_zero_variance_does_not_crash():
    res = run_bootstrap_ci([5.0, 5.0, 5.0, 5.0, 5.0], statistic="mean", ci_method="bca", n_boot=500, seed=1)
    assert res.ci_low == 5.0 and res.ci_high == 5.0 and res.boot_se == 0.0
    assert to_clean_dict(res)["ci_method_used"] == "percentile"
