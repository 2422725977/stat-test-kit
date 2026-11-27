"""Core structured result dataclasses and JSON-safe serialization for stat-test-kit."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Any

import numpy as np


@dataclass
class ParsedSeries:
    values: np.ndarray
    ignored_tokens: list[str] = field(default_factory=list)
    label: str = ""

    @property
    def n(self) -> int:
        return int(self.values.size)


@dataclass
class AssumptionCheck:
    name: str
    statistic: float | None
    p_value: float | None
    passed: bool | None
    detail: str


@dataclass
class AssumptionReport:
    checks: list[AssumptionCheck] = field(default_factory=list)
    recommended_method: str = ""
    recommendation_reason: str = ""
    qq_data: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class DerivationStep:
    title: str
    formula_latex: str
    substituted_latex: str
    note: str = ""


@dataclass
class RobustnessRow:
    variant: str
    label: str
    method_name: str
    available: bool = True
    statistic: float | None = None
    p_value: float | None = None
    reject_null: bool | None = None
    effect_size: float | None = None
    n_summary: str = ""
    note: str = ""


@dataclass
class RobustnessReport:
    outliers: dict[str, dict[str, Any]] = field(default_factory=dict)
    rows: list[RobustnessRow] = field(default_factory=list)
    conclusion_flipped: bool = False
    summary_note: str = ""


@dataclass
class PostHocComparison:
    group1: str
    group2: str
    method: str
    diff: float
    statistic: float
    p_adj: float
    reject_null: bool
    ci_low: float | None = None
    ci_high: float | None = None
    stars: str = "ns"


@dataclass
class TestResult:
    __test__ = False
    test_name: str
    method_id: str
    statistic_name: str
    statistic: float
    df: float | list[float] | None
    p_value: float
    alpha: float
    reject_null: bool
    effect_size_name: str | None = None
    effect_size: float | None = None
    effect_size_magnitude: str | None = None
    ci_level: float = 0.95
    ci_low: float | None = None
    ci_high: float | None = None
    ci_target: str | None = None
    summary_stats: dict[str, Any] = field(default_factory=dict)
    assumptions: AssumptionReport | None = None
    robustness: RobustnessReport | None = None
    post_hoc: list[PostHocComparison] = field(default_factory=list)
    apa_zh: str = ""
    apa_en: str = ""
    warnings: list[str] = field(default_factory=list)
    derivations: list[DerivationStep] = field(default_factory=list)
    latex_table: str = ""
    plot_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class BootstrapResult:
    statistic_name: str
    observed: float
    boot_mean: float
    boot_se: float
    bias: float
    confidence_level: float
    ci_method_requested: str
    ci_method_used: str
    ci_low: float
    ci_high: float
    n_boot: int
    seed: int | None
    analytical_ci_name: str | None = None
    analytical_ci_low: float | None = None
    analytical_ci_high: float | None = None
    histogram: dict[str, Any] = field(default_factory=dict)
    apa_zh: str = ""
    apa_en: str = ""
    warnings: list[str] = field(default_factory=list)
    derivations: list[DerivationStep] = field(default_factory=list)
    latex_table: str = ""
    plot_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class SimulationResult:
    sim_kind: str
    title: str
    params: dict[str, Any]
    metrics: dict[str, Any]
    seed: int
    interpretation: str = ""
    warnings: list[str] = field(default_factory=list)
    plot_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class PowerCurveResult:
    mode: str
    effect_size_d: float
    alpha: float
    alternative: str
    target_power: float
    ratio: float
    required_n: int
    required_n_group2: int | None
    total_n: int
    achieved_power: float
    curve_n: list[int]
    curve_power: list[float]
    formula_latex: str = ""
    interpretation: str = ""
    empirical_power: float | None = None
    plot_data: dict[str, Any] = field(default_factory=dict)


def _clean_value(val: Any) -> Any:
    if val is None or isinstance(val, (bool, str)):
        return val
    if isinstance(val, np.bool_):
        return bool(val)
    if isinstance(val, (int, np.integer)):
        return int(val)
    if isinstance(val, (float, np.floating)):
        fval = float(val)
        if not math.isfinite(fval):
            raise ValueError(f"检测到非有限浮点数值 (non-finite float): {fval!r}")
        return fval
    if isinstance(val, np.ndarray):
        return [_clean_value(item) for item in val.tolist()]
    if is_dataclass(val) and not isinstance(val, type):
        return _clean_value(asdict(val))
    if isinstance(val, dict):
        return {str(k): _clean_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_clean_value(v) for v in val]
    return val


def to_clean_dict(obj: Any) -> dict[str, Any]:
    """Convert dataclasses / NumPy objects into strictly JSON-safe finite dicts."""
    cleaned = _clean_value(obj)
    if not isinstance(cleaned, dict):
        raise TypeError(f"Expected dict or dataclass, got {type(obj).__name__}")
    return cleaned
