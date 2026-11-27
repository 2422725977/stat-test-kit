import numpy as np
from statsmodels.stats.power import TTestIndPower, TTestPower
from stat_test_kit.simulation.monte_carlo import (
    simulate_type1_error,
    simulate_ci_coverage,
    simulate_t_power,
)
from stat_test_kit.simulation.power import calculate_t_power, calculate_t_sample_size


def test_analytical_t_power_and_sample_size_match_statsmodels():
    p_ind = calculate_t_power(mode="two_sample", effect_size_d=0.5, n=64, alpha=0.05)
    p_sm = float(TTestIndPower().power(effect_size=0.5, nobs1=64, alpha=0.05, ratio=1.0))
    assert np.isclose(p_ind, p_sm, atol=1e-4)

    ss = calculate_t_sample_size(mode="two_sample", effect_size_d=0.5, target_power=0.80, alpha=0.05)
    ss_sm = int(np.ceil(TTestIndPower().solve_power(effect_size=0.5, power=0.80, alpha=0.05, ratio=1.0)))
    assert ss.required_n == ss_sm == 64
    assert len(ss.curve_n) >= 15 and ss.achieved_power >= 0.80

    ss1 = calculate_t_sample_size(mode="one_sample", effect_size_d=0.5, target_power=0.80, alpha=0.05)
    ss1_sm = int(np.ceil(TTestPower().solve_power(effect_size=0.5, power=0.80, alpha=0.05)))
    assert ss1.required_n == ss1_sm == 34


def test_monte_carlo_type1_ci_coverage_and_power_convergence():
    t1 = simulate_type1_error(n=30, alpha=0.05, n_sim=4000, seed=42)
    assert abs(t1.metrics["empirical_type1_rate"] - 0.05) < 0.015
    assert t1.seed == 42

    ci = simulate_ci_coverage(n=25, confidence_level=0.95, n_sim=2000, show_intervals=100, seed=42)
    assert abs(ci.metrics["coverage_rate"] - 0.95) < 0.02
    assert len(ci.plot_data["intervals"]) == 100

    emp = simulate_t_power(mode="two_sample", effect_size_d=0.5, n=64, alpha=0.05, n_sim=3000, seed=42)
    ana = calculate_t_power(mode="two_sample", effect_size_d=0.5, n=64, alpha=0.05)
    assert abs(emp.metrics["empirical_power"] - ana) < 0.03
