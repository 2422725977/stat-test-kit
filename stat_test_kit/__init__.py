"""stat-test-kit: Lightweight academic statistical testing toolkit and Monte Carlo lab."""

from stat_test_kit.core.anova import run_oneway_anova
from stat_test_kit.core.bootstrap import run_bootstrap_ci
from stat_test_kit.core.chi_square import run_chi_square_gof, run_chi_square_independence
from stat_test_kit.core.t_test import (
    run_one_sample_t,
    run_paired_t,
    run_summary_t,
    run_two_sample_t,
)
from stat_test_kit.parsing import (
    parse_contingency_table,
    parse_groups_from_columns,
    parse_numeric_text,
)
from stat_test_kit.reporting.exporter import export_html_card, export_markdown_card
from stat_test_kit.reporting.plotter import render_plot_bytes
from stat_test_kit.simulation.monte_carlo import (
    simulate_ci_coverage,
    simulate_t_power,
    simulate_type1_error,
)
from stat_test_kit.simulation.power import calculate_t_power, calculate_t_sample_size
from stat_test_kit.types import to_clean_dict

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "to_clean_dict",
    "parse_numeric_text",
    "parse_groups_from_columns",
    "parse_contingency_table",
    "run_one_sample_t",
    "run_two_sample_t",
    "run_paired_t",
    "run_summary_t",
    "run_chi_square_independence",
    "run_chi_square_gof",
    "run_oneway_anova",
    "run_bootstrap_ci",
    "simulate_type1_error",
    "simulate_ci_coverage",
    "simulate_t_power",
    "calculate_t_power",
    "calculate_t_sample_size",
    "render_plot_bytes",
    "export_html_card",
    "export_markdown_card",
]
