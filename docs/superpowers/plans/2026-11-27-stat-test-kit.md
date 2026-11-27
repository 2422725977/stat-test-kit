# `stat-test-kit` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `stat-test-kit`, a lightweight academic statistical testing toolkit and Monte Carlo classroom lab packaged as a pure Python library, a 2C4G-hardened FastAPI REST/auth service (with passwordless email OTP and personal Bearer API keys), and a zero-build offline-ready static web app.

**Architecture:** Three cleanly separated layers inside `/Users/xi/.gemini/antigravity/scratch/stat-test-kit`: (1) `stat_test_kit/` pure Python statistical engine using `numpy` + `scipy` math primitives while hand-implementing estimators, degrees of freedom, assumption routing, effect sizes, post-hoc tests, vectorized chunked Bootstrap/Monte Carlo, and LaTeX/APA reporting; (2) `server/` FastAPI service with SQLite WAL storage (users, OTPs, hashed API keys, daily usage — never user statistical data), concurrency semaphores, deterministic-seed LRU simulation cache, and NAT-safe rate/quota guards; (3) `web/` static HTML/CSS/ES modules with locally vendored Plotly.js and KaTeX so campus networks load offline with zero Node build step.

**Tech Stack:** Python 3.12 (`uv`), `numpy`, `scipy`, `matplotlib` (Agg), `fastapi`, `uvicorn`, `pydantic-settings`, `sqlite3` (WAL), `pytest` + `statsmodels` (dev-only cross-validation), `httpx`, vanilla HTML/CSS/ES modules + vendored `plotly-basic.min.js` & `katex`, Docker (`python:3.12-slim`) + Docker Compose.

**Spec:** `docs/superpowers/specs/2026-11-27-stat-test-kit-design.md`

## Global Constraints

- Python version: `>=3.12` (local `.venv` via `uv venv --python 3.12`, Docker `python:3.12-slim`).
- Runtime core deps: `numpy`, `scipy`; `statsmodels` is dev/test-only (`[project.optional-dependencies] dev`).
- No Node.js / React / Vite build pipeline; `plotly-basic.min.js` and `katex` (JS/CSS/woff2 fonts) are locally hosted under `web/vendor/` with zero external CDN requests.
- Privacy invariant: statistical inputs are processed strictly in memory; never persisted to SQLite or logged in full.
- 2C4G hard limits (`.env` configurable defaults): Docker `cpus: "1.5"`, `mem_limit: "1024m"`, `uvicorn --workers 1`, `MAX_CONCURRENT_LIGHT=4`, `MAX_CONCURRENT_HEAVY=1` (queue wait 3s → HTTP `503`), `COMPUTE_TIMEOUT_SECONDS=5`.
- Input ceilings: single group `<= 5000`, total observations `<= 20000`, ANOVA groups `<= 10`, contingency table `<= 10x10`; Bootstrap `n_boot <= 2000` (guest) / `5000` (registered); Monte Carlo `n_sim <= 2000` (guest) / `10000` (registered), per-sim `n <= 500`.
- Quotas (UTC+8 daily reset): guest `15` light + `5` heavy/day (NAT IP fallback `300`/`100`); registered user (cookie + Bearer API keys shared) `150` light + `40` heavy/day. Burst limit `60 req/min/IP`; OTP `60s` email cooldown, `5/hr/email`, `30/hr/IP`, global `MAX_DAILY_EMAILS=200`.
- Auth & security: passwordless 6-digit OTP (`10m` TTL, max `5` attempts, salted hash in SQLite), `30d` HMAC-signed `HttpOnly; SameSite=Lax` session cookie, `MAIL_MODE` in `{"console", "smtp"}`, `TRUST_PROXY_HEADERS=false` default; personal API keys `stk_live_<random>` (max `3` active/user, plaintext shown once, HMAC-SHA256 hash stored); CSRF same-origin `Origin`/`Referer` check on cookie-authenticated mutations while Bearer auth bypasses cookie CSRF.
- Power & Sample Size Calculator in v1 covers the **t-test family only** (1-sample, independent 2-sample, paired).
- Zero CSV/Excel upload or Word/PDF business reporting (orthogonal to `smart_data_analyzer`).

## Review Focus

1. **Zero-variance / tiny samples (`sd = 0` or `n = 2`)**: Pasting `[5, 5, 5, 5]` or 2-element groups into t-test, ANOVA, or Bootstrap BCa must not crash with `ZeroDivisionError` or emit non-JSON `NaN`/`Inf`; Shapiro-Wilk skips gracefully for `n < 3` with an explicit note, and invalid zero-variance inference returns a clean `ValueError` / HTTP `422`. *(Pinned in Tasks 1, 2, 3, 5, 6)*
2. **Outlier-removal underflow in robustness comparison**: When removing `1.5 * IQR` outliers leaves `< 2` points or zero variance in any group, the primary test must still succeed and mark the outlier-removed robustness row `available=False` with a clear reason. *(Pinned in Tasks 3, 5)*
3. **XSS & non-finite paste injection**: Malicious group labels (`<script>alert(1)</script>`) and pasted `NaN`/`Inf`/Chinese commas (`，`)/Excel tabs must be sanitized — `NaN`/`Inf` rejected cleanly, HTML card export and DOM rendering strictly escaped. *(Pinned in Tasks 1, 8, 11)*
4. **Auth, CSRF & proxy-spoofing boundaries**: Forged `X-Forwarded-For` when `TRUST_PROXY_HEADERS=false` must not bypass IP limits; cross-origin `Origin` on cookie-authenticated API-key creation must return `403`, whereas valid `Authorization: Bearer stk_live_...` works without cookie CSRF; revoked keys and >5 failed OTP attempts must fail with `401`/`429`. *(Pinned in Tasks 9, 10)*
5. **Quota & cache accounting integrity**: Deterministic-seed simulation cache hits must return `< 5ms` without acquiring `MAX_CONCURRENT_HEAVY` or deducting heavy quota; invalid (`422`) or rejected (`503`) compute requests must never deduct quota; guest exhaustion returns HTTP `429` with `code="quota_exceeded"`. *(Pinned in Tasks 9, 10)*

---

## File Structure Map

- `pyproject.toml`, `.gitignore`, `.env.example` — Packaging, dependencies, config template.
- `stat_test_kit/types.py` — Dataclasses for all statistical results, assumptions, robustness, derivations, simulations, and JSON-safe serialization.
- `stat_test_kit/parsing.py` — Tolerant numeric vector and 2D contingency-table parsers with size limits.
- `stat_test_kit/assumptions.py` — Shapiro-Wilk + Q-Q quantiles, Levene test, contingency expected-count check, IQR outlier detection, method router.
- `stat_test_kit/reporting/apa.py` — Bilingual (ZH/EN) APA 7th formatters and dynamic anti-pitfall warning engine.
- `stat_test_kit/reporting/latex.py` — Step-by-step substituted LaTeX derivation & three-line table builders.
- `stat_test_kit/core/t_test.py` — 1-sample, 2-sample (Student/Welch), paired, summary-stats t-tests + Mann-Whitney/Wilcoxon + robustness.
- `stat_test_kit/core/chi_square.py` — R×C independence, goodness-of-fit, 2×2 Fisher exact fallback, Cramér's V, standardized residuals.
- `stat_test_kit/core/anova.py` — Classic & Welch one-way ANOVA, Kruskal-Wallis, Tukey HSD / Games-Howell / Dunn-Bonferroni post-hoc, η²/ω², robustness.
- `stat_test_kit/core/bootstrap.py` — Analytical CIs + chunked vectorized Bootstrap (Percentile & BCa).
- `stat_test_kit/simulation/monte_carlo.py` — Seeded vectorized Type I Error, CI coverage, and empirical t-test power simulators.
- `stat_test_kit/simulation/power.py` — Analytical noncentral-t sample size & power curve engine for t-test family.
- `stat_test_kit/reporting/plotter.py` — Headless `Agg` Matplotlib PNG/SVG publication plot renderer with strict figure cleanup.
- `stat_test_kit/reporting/exporter.py` — Escaped standalone HTML test card and Markdown homework appendix generator.
- `stat_test_kit/__init__.py` — Clean public Python SDK exports.
- `server/{config,db,mailer,auth,guard,examples,main}.py` & `server/routers/{meta,auth,tests,simulation,export}.py` — FastAPI service, SQLite WAL, OTP/Bearer auth, 2C4G guardrails.
- `web/{index.html,css/style.css,js/{api,charts,render,app}.js,vendor/*}` — Zero-build offline-ready frontend.
- `Dockerfile`, `docker-compose.yml`, `README.md` — 2C4G container deployment and mini-paper documentation.
- `tests/` — `test_parsing_and_assumptions.py`, `test_accuracy_vs_scipy.py`, `test_edge_cases.py`, `test_simulation.py`, `test_reporting.py`, `test_server_guard_auth.py`.

---

### Task 1: Project Scaffolding, Core Types & Tolerant Parser

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `.env.example`
- Create: `stat_test_kit/__init__.py` (placeholder)
- Create: `stat_test_kit/types.py`
- Create: `stat_test_kit/parsing.py`
- Test: `tests/test_parsing_and_types.py`

**Interfaces:**
- Consumes: none.
- Produces:
  - `stat_test_kit/types.py`: dataclasses `ParsedSeries`, `AssumptionCheck`, `AssumptionReport`, `DerivationStep`, `RobustnessRow`, `RobustnessReport`, `PostHocComparison`, `TestResult`, `BootstrapResult`, `SimulationResult`, `PowerCurveResult`, and `to_clean_dict(obj) -> dict` (converts dataclasses/NumPy scalars/arrays to JSON-safe Python primitives, raising `ValueError` if any non-finite float leaks).
  - `stat_test_kit/parsing.py`:
    - `parse_numeric_text(text: str, max_len: int = 5000) -> ParsedSeries`
    - `parse_groups_from_columns(text: str, max_groups: int = 10, max_per_group: int = 5000, max_total: int = 20000) -> dict[str, ParsedSeries]`
    - `parse_contingency_table(text_or_matrix: str | list[list[int | float]], max_dim: int = 10) -> tuple[np.ndarray, list[str], list[str]]`
    - `validate_numeric_array(values: Sequence[float], name: str = "x", min_len: int = 2, max_len: int = 5000) -> np.ndarray`

- [ ] **Step 1: Initialize `pyproject.toml`, `.gitignore`, `.env.example`, and local `.venv`**

Create `pyproject.toml` targeting `requires-python = ">=3.12"` with core deps `["numpy>=1.26", "scipy>=1.13"]`, optional extras `plot = ["matplotlib>=3.9"]`, `server = ["fastapi>=0.115", "uvicorn[standard]>=0.32", "pydantic-settings>=2.6", "email-validator>=2.2", "matplotlib>=3.9"]`, `dev = ["pytest>=8.3", "httpx>=0.27", "statsmodels>=0.14"]`. Create `.gitignore` (ignoring `.venv/`, `__pycache__/`, `*.db*`, `.env`, `.pytest_cache/`, `dist/`) and `.env.example` containing every setting from Global Constraints. Bootstrap `.venv`:
```bash
uv venv --python 3.12 && uv pip install -e ".[server,dev]"
```
Expected: exit 0 and `.venv/bin/pytest --version` prints pytest 8.x.

- [ ] **Step 2: Write failing tests in `tests/test_parsing_and_types.py`**

```python
import math
import numpy as np
import pytest
from stat_test_kit.parsing import (
    parse_numeric_text,
    parse_contingency_table,
    validate_numeric_array,
)
from stat_test_kit.types import TestResult, to_clean_dict


def test_parse_numeric_text_mixed_delimiters_and_ignored_tokens():
    raw = " 12.5， 13.0\t14.2\n15.1; N/A \n 16.0  abc "
    parsed = parse_numeric_text(raw)
    assert np.allclose(parsed.values, [12.5, 13.0, 14.2, 15.1, 16.0])
    assert parsed.ignored_tokens == ["N/A", "abc"]
    assert parsed.n == 5


def test_parse_numeric_text_rejects_nan_inf_and_exceeds_limit():
    parsed = parse_numeric_text("1, 2, NaN, inf, -Infinity, 3")
    assert np.allclose(parsed.values, [1.0, 2.0, 3.0])
    assert len(parsed.ignored_tokens) == 3

    with pytest.raises(ValueError, match="上限|limit"):
        parse_numeric_text(" ".join(["1"] * 5001), max_len=5000)


def test_validate_numeric_array_rejects_non_finite():
    with pytest.raises(ValueError, match="有限|finite"):
        validate_numeric_array([1.0, float("nan"), 3.0])
    with pytest.raises(ValueError, match="有限|finite"):
        validate_numeric_array([1.0, float("inf"), 3.0])


def test_parse_contingency_table_tab_and_limits():
    mat, rows, cols = parse_contingency_table("12\t18\n25\t15")
    assert mat.shape == (2, 2)
    assert mat.tolist() == [[12, 18], [25, 15]]
    assert rows == ["行 1", "行 2"] and cols == ["列 1", "列 2"]

    with pytest.raises(ValueError, match="10"):
        parse_contingency_table([[1] * 11, [1] * 11], max_dim=10)
    with pytest.raises(ValueError, match="非负|non-negative"):
        parse_contingency_table([[10, -2], [5, 8]])


def test_to_clean_dict_rejects_non_finite_floats():
    with pytest.raises(ValueError, match="finite|非有限"):
        to_clean_dict({"stat": math.nan})
    assert to_clean_dict({"x": np.float64(1.5), "arr": np.array([1, 2])}) == {
        "x": 1.5,
        "arr": [1, 2],
    }
```

- [ ] **Step 3: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_parsing_and_types.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 4: Implement `stat_test_kit/types.py` and `stat_test_kit/parsing.py`**

Implement the dataclasses in `stat_test_kit/types.py` (covering every downstream task's fields: `test_name`, `method_id`, `statistic_name`, `statistic`, `df`, `p_value`, `alpha`, `reject_null`, `effect_size_name`, `effect_size`, `effect_size_magnitude`, `ci_level`, `ci_low`, `ci_high`, `summary_stats`, `assumptions`, `robustness`, `post_hoc`, `apa_zh`, `apa_en`, `warnings`, `derivations`, `latex_table`, `plot_data`) and `to_clean_dict`.
Implement `stat_test_kit/parsing.py`: split on whitespace, `,`, `，`, `;`, `；`, `\t`, `\n`; treat `nan`/`inf`/`-inf`/`infinity` and non-numeric strings as ignored tokens (never silently coerced into arrays); enforce `max_len=5000`, `max_total=20000`, `max_groups=10`, `max_dim=10`, and integer/non-negative counts for contingency tables.

- [ ] **Step 5: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_parsing_and_types.py -v`
Expected: PASS (all 5 tests).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml .gitignore .env.example stat_test_kit/__init__.py stat_test_kit/types.py stat_test_kit/parsing.py tests/test_parsing_and_types.py
git commit -m "feat: scaffold stat-test-kit package, core types, and tolerant parser"
```

---

### Task 2: Assumption Diagnostics, IQR Outliers, APA & LaTeX Reporting Engine

**Files:**
- Create: `stat_test_kit/assumptions.py`
- Create: `stat_test_kit/reporting/__init__.py`
- Create: `stat_test_kit/reporting/apa.py`
- Create: `stat_test_kit/reporting/latex.py`
- Test: `tests/test_assumptions_and_reporting.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py` (`AssumptionCheck`, `AssumptionReport`, `DerivationStep`).
- Produces:
  - `stat_test_kit/assumptions.py`:
    - `check_normality(values: np.ndarray, label: str, alpha: float = 0.05) -> tuple[AssumptionCheck, dict]` (Shapiro-Wilk via `scipy.stats.shapiro` when `3 <= n <= 5000`; graceful `passed=None` skip note for `n < 3` or zero variance; returns Q-Q `{"theoretical": [...], "observed": [...], "label": label}`)
    - `check_homoscedasticity(groups: list[np.ndarray], alpha: float = 0.05) -> AssumptionCheck` (Levene test via `scipy.stats.levene(center="median")` — Brown-Forsythe robust variant)
    - `detect_iqr_outliers(values: np.ndarray) -> dict` (`{"indices": list[int], "values": list[float], "lower_fence": float, "upper_fence": float, "count": int}`)
    - `check_contingency_expected(expected: np.ndarray) -> AssumptionCheck` (`< 5` share `> 20%` or any `< 1`)
    - `recommend_two_sample_method(norm1: AssumptionCheck, norm2: AssumptionCheck, var_eq: AssumptionCheck, n1: int, n2: int) -> tuple[str, str]` (returns `("student_t" | "welch_t" | "mann_whitney", reason_zh)`)
    - `recommend_anova_method(norms: list[AssumptionCheck], var_eq: AssumptionCheck, ns: list[int]) -> tuple[str, str]` (returns `("oneway_anova" | "welch_anova" | "kruskal_wallis", reason_zh)`)
  - `stat_test_kit/reporting/apa.py`:
    - `format_p_apa(p: float) -> str` (`.021` or `< .001`)
    - `classify_effect_size(kind: str, value: float) -> str` (Cohen's d/Hedges' g, Cramér's V, η²/ω²)
    - `format_apa_sentences(result_fields: dict) -> tuple[str, str]` (`(apa_zh, apa_en)`)
    - `generate_pitfall_warnings(*, p_value: float, alpha: float, effect_size: float | None, effect_kind: str | None, total_n: int, robustness_flipped: bool = False, ci_level: float = 0.95) -> list[str]`
  - `stat_test_kit/reporting/latex.py`:
    - `make_step(title: str, formula_latex: str, substituted_latex: str, note: str = "") -> DerivationStep`
    - `build_three_line_table(caption: str, headers: list[str], rows: list[list[str]]) -> str` (escaped LaTeX `booktabs` table)

- [ ] **Step 1: Write failing tests in `tests/test_assumptions_and_reporting.py`**

```python
import numpy as np
from stat_test_kit.assumptions import (
    check_normality,
    check_homoscedasticity,
    detect_iqr_outliers,
    check_contingency_expected,
    recommend_two_sample_method,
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_assumptions_and_reporting.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/assumptions.py`, `stat_test_kit/reporting/apa.py`, and `stat_test_kit/reporting/latex.py`**

Implement each exported function matching the interface signatures above. For `recommend_two_sample_method` and `recommend_anova_method`, apply textbook routing: if any group fails normality and `min(ns) < 30`, recommend non-parametric (`mann_whitney` / `kruskal_wallis`); else if homoscedasticity fails (`p < alpha`), recommend Welch (`welch_t` / `welch_anova`); otherwise classical parametric test. In `apa.py`, include frequentist CI interpretation reminder on every result.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_assumptions_and_reporting.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/assumptions.py stat_test_kit/reporting/__init__.py stat_test_kit/reporting/apa.py stat_test_kit/reporting/latex.py tests/test_assumptions_and_reporting.py
git commit -m "feat: add assumption diagnostics, IQR outlier detector, APA and LaTeX builders"
```

---

### Task 3: t-Test Family Core & Robustness Comparison

**Files:**
- Create: `stat_test_kit/core/__init__.py`
- Create: `stat_test_kit/core/t_test.py`
- Test: `tests/test_t_test.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py`, `stat_test_kit/parsing.py`, `stat_test_kit/assumptions.py`, `stat_test_kit/reporting/{apa,latex}.py`.
- Produces:
  - `run_one_sample_t(data: Sequence[float], mu0: float = 0.0, *, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", method: Literal["auto", "student_t", "wilcoxon"] = "auto", group_name: str = "样本") -> TestResult`
  - `run_two_sample_t(group1: Sequence[float], group2: Sequence[float], *, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", method: Literal["auto", "student_t", "welch_t", "mann_whitney"] = "auto", names: tuple[str, str] = ("组 A", "组 B")) -> TestResult`
  - `run_paired_t(before: Sequence[float], after: Sequence[float], *, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", method: Literal["auto", "paired_t", "wilcoxon"] = "auto", names: tuple[str, str] = ("前测", "后测")) -> TestResult`
  - `run_summary_t(*, mode: Literal["one_sample", "two_sample"], n1: int, mean1: float, sd1: float, mu0: float = 0.0, n2: int | None = None, mean2: float | None = None, sd2: float | None = None, equal_var: bool = False, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", names: tuple[str, str] = ("组 A", "组 B")) -> TestResult`

- [ ] **Step 1: Write failing tests in `tests/test_t_test.py`**

```python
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
        mode="two_sample", n1=len(x), mean1=float(np.mean(x)), sd1=float(np.std(x, ddof=1)),
        n2=len(y), mean2=float(np.mean(y)), sd2=float(np.std(y, ddof=1)), equal_var=False
    )
    sp_sum = stats.ttest_ind_from_stats(
        np.mean(x), np.std(x, ddof=1), len(x), np.mean(y), np.std(y, ddof=1), len(y), equal_var=False
    )
    assert np.isclose(res_sum.statistic, sp_sum.statistic, rtol=1e-10)
    assert np.isclose(res_sum.p_value, sp_sum.pvalue, rtol=1e-10)


def test_t_test_zero_variance_and_outlier_underflow_handled_cleanly():
    with pytest.raises(ValueError, match="方差为 0|zero variance"):
        run_one_sample_t([5.0, 5.0, 5.0, 5.0], mu0=5.0, method="student_t")

    # Small group where removing the single outlier leaves constant values -> robustness row marks unavailable instead of crashing
    res = run_two_sample_t([10.0, 10.0, 10.0, 50.0], [12.0, 13.0, 14.0, 15.0], method="welch_t")
    assert res.robustness is not None
    trimmed = [r for r in res.robustness.rows if r.variant == "outlier_removed"][0]
    assert trimmed.available is False and trimmed.note
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_t_test.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/core/t_test.py`**

Hand-implement sample mean, unbiased variance (`ddof=1`), pooled SE, Welch SE & Welch-Satterthwaite `df`, exact `t` statistic, CI using `scipy.stats.t.ppf`, `p_value` using `scipy.stats.t.cdf`/`sf`, Cohen's d & Hedges' g. Delegate non-parametric fallbacks to `scipy.stats.mannwhitneyu` / `scipy.stats.wilcoxon` (returning rank-biserial correlation as effect size). Build robustness comparison (full sample vs IQR-outlier-removed vs non-parametric) catching underflow/zero-variance on the trimmed branch into `RobustnessRow(available=False, note=...)`, flagging `conclusion_flipped` when significance flips across valid rows. Populate `derivations`, `latex_table`, `apa_zh`/`apa_en`, `warnings`, and `plot_data` (distribution curve + rejection region thresholds + group values + Q-Q points).

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_t_test.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/core/__init__.py stat_test_kit/core/t_test.py tests/test_t_test.py
git commit -m "feat: implement t-test family with assumption routing, derivations, and robustness"
```

---

### Task 4: Chi-Square Family Core & Fisher's Exact Fallback

**Files:**
- Create: `stat_test_kit/core/chi_square.py`
- Test: `tests/test_chi_square.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py`, `stat_test_kit/parsing.py`, `stat_test_kit/assumptions.py`, `stat_test_kit/reporting/{apa,latex}.py`.
- Produces:
  - `run_chi_square_independence(observed: Sequence[Sequence[int | float]], *, row_labels: list[str] | None = None, col_labels: list[str] | None = None, alpha: float = 0.05, yates: bool = False, method: Literal["auto", "chi2", "fisher"] = "auto") -> TestResult`
  - `run_chi_square_gof(observed: Sequence[int | float], expected_probs: Sequence[float] | None = None, *, category_labels: list[str] | None = None, alpha: float = 0.05) -> TestResult`

- [ ] **Step 1: Write failing tests in `tests/test_chi_square.py`**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_chi_square.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/core/chi_square.py`**

Hand-compute row/column totals, expected frequencies $E_{ij} = R_i C_j / N$, Pearson $\chi^2 = \sum (O_{ij} - E_{ij})^2 / E_{ij}$ (with optional Yates continuity correction for 2×2), adjusted standardized residuals, Cramér's V, and `scipy.stats.chi2.sf(stat, df)`. Reject tables with zero-sum rows/cols or dimensions outside `2..10`. When `method="auto"` on a 2×2 table failing `check_contingency_expected`, switch to `scipy.stats.fisher_exact` and report odds ratio + Cramér's V. Generate step-by-step LaTeX derivations, contingency three-line table, APA sentences, and residual matrix in `plot_data`.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_chi_square.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/core/chi_square.py tests/test_chi_square.py
git commit -m "feat: implement chi-square independence, GOF, and Fisher exact fallback"
```

---

### Task 5: One-Way ANOVA, Welch ANOVA, Kruskal-Wallis & Post-Hoc Comparisons

**Files:**
- Create: `stat_test_kit/core/anova.py`
- Test: `tests/test_anova.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py`, `stat_test_kit/parsing.py`, `stat_test_kit/assumptions.py`, `stat_test_kit/reporting/{apa,latex}.py`.
- Produces:
  - `run_oneway_anova(groups: dict[str, Sequence[float]], *, alpha: float = 0.05, method: Literal["auto", "oneway_anova", "welch_anova", "kruskal_wallis"] = "auto", run_post_hoc: Literal["auto", "always", "never"] = "auto") -> TestResult`

- [ ] **Step 1: Write failing tests in `tests/test_anova.py`**

```python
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

    # Verify Tukey HSD p-values against statsmodels (matched by group pair)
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_anova.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/core/anova.py`**

Hand-implement classic ANOVA ($SS_B, SS_W, df_1, df_2, MS_B, MS_W, F$, $\eta^2 = SS_B/SS_T$, $\omega^2 = \max(0, (SS_B - df_1 MS_W)/(SS_T + MS_W))$), Welch ANOVA (exact Welch weights $w_i = n_i/s_i^2$ and $df_2$), and Kruskal-Wallis (`scipy.stats.kruskal` + $\epsilon^2$). Hand-implement Post-Hoc:
- **Tukey HSD**: $q = |\bar{x}_i - \bar{x}_j| / \sqrt{\frac{MS_W}{2}(1/n_i + 1/n_j)}$, p-value via `scipy.stats.studentized_range.sf(q, k, df_w)`.
- **Games-Howell**: pairwise Welch SE & df with `scipy.stats.studentized_range.sf(q, k, df_ij)`.
- **Dunn-Bonferroni**: rank-sum z-statistic with tie correction and Bonferroni adjustment (`min(1.0, p * m)`).
Include IQR robustness comparison (graceful `available=False` on underflow/zero-variance), LaTeX ANOVA table, APA sentences, and group summary + pairwise significance brackets in `plot_data`.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_anova.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/core/anova.py tests/test_anova.py
git commit -m "feat: implement one-way ANOVA, Welch ANOVA, Kruskal-Wallis, and post-hoc tests"
```

---

### Task 6: Confidence Intervals & Vectorized Chunked Bootstrap

**Files:**
- Create: `stat_test_kit/core/bootstrap.py`
- Test: `tests/test_bootstrap.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py`, `stat_test_kit/parsing.py`, `stat_test_kit/reporting/{apa,latex}.py`.
- Produces:
  - `run_bootstrap_ci(data: Sequence[float], *, data2: Sequence[float] | None = None, statistic: Literal["mean", "median", "mean_diff", "proportion"] = "mean", ci_method: Literal["bca", "percentile"] = "bca", confidence_level: float = 0.95, n_boot: int = 2000, seed: int | None = 42, successes: int | None = None, trials: int | None = None) -> BootstrapResult`

- [ ] **Step 1: Write failing tests in `tests/test_bootstrap.py`**

```python
import numpy as np
import pytest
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_bootstrap.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/core/bootstrap.py`**

Implement NumPy vectorized chunked resampling (`chunk_size=500`) using `np.random.default_rng(seed)` so peak memory stays under 30 MB even at `n_boot=5000, n=5000`. Compute Percentile CI and BCa CI (bias-correction `z0` from proportion of `boot_stats < observed`, jackknife leave-one-out acceleration `a`; fall back safely to Percentile with note when jackknife variance is zero or `z0` is infinite on degenerate/constant data). Compute analytical CIs alongside: t-CI for `mean`, Welch t-CI for `mean_diff`, Wilson score CI for `proportion`, None for `median`. Return histogram bin edges/counts (`np.histogram`), derivations, APA strings, and frequentist CI warning.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_bootstrap.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/core/bootstrap.py tests/test_bootstrap.py
git commit -m "feat: implement analytical CIs and chunked vectorized Bootstrap (Percentile & BCa)"
```

---

### Task 7: Monte Carlo Classroom Lab & t-Family Power/Sample Size Engine

**Files:**
- Create: `stat_test_kit/simulation/__init__.py`
- Create: `stat_test_kit/simulation/monte_carlo.py`
- Create: `stat_test_kit/simulation/power.py`
- Test: `tests/test_simulation.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py`.
- Produces:
  - `stat_test_kit/simulation/monte_carlo.py`:
    - `simulate_type1_error(*, n: int = 30, alpha: float = 0.05, n_sim: int = 2000, test_type: Literal["one_sample", "two_sample"] = "two_sample", distribution: Literal["normal", "exponential", "uniform"] = "normal", seed: int = 42) -> SimulationResult`
    - `simulate_ci_coverage(*, n: int = 25, true_mean: float = 0.0, true_sd: float = 1.0, confidence_level: float = 0.95, n_sim: int = 1000, show_intervals: int = 100, seed: int = 42) -> SimulationResult`
    - `simulate_t_power(*, mode: Literal["one_sample", "two_sample", "paired"] = "two_sample", effect_size_d: float = 0.5, n: int = 30, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", n_sim: int = 2000, seed: int = 42) -> SimulationResult`
  - `stat_test_kit/simulation/power.py`:
    - `calculate_t_power(*, mode: Literal["one_sample", "two_sample", "paired"], effect_size_d: float, n: int, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", ratio: float = 1.0) -> float`
    - `calculate_t_sample_size(*, mode: Literal["one_sample", "two_sample", "paired"], effect_size_d: float, target_power: float = 0.80, alpha: float = 0.05, alternative: Literal["two-sided", "greater", "less"] = "two-sided", ratio: float = 1.0) -> PowerCurveResult` (returns minimum `n` per group, achieved power, curve arrays `ns`/`powers`, optional LaTeX formula, and `to_clean_dict`-ready structure)

- [ ] **Step 1: Write failing tests in `tests/test_simulation.py`**

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_simulation.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/simulation/power.py` and `stat_test_kit/simulation/monte_carlo.py`**

In `power.py`, compute noncentrality parameter ($\delta = d\sqrt{n}$ for 1-sample/paired, $\delta = d\sqrt{\frac{n_1 n_2}{n_1 + n_2}}$ for 2-sample) and exact power via `scipy.stats.nct.sf`/`cdf` against central `t` critical values; solve minimum integer `n` via binary search over `[2, 50000]` and build a smooth power curve around `required_n`.
In `monte_carlo.py`, use chunked vectorized NumPy draws (`chunk_size=1000`) with `np.random.default_rng(seed)` so 10,000 simulations finish in `< 250ms`; enforce `n <= 500` and `n_sim <= 10000`.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_simulation.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/simulation/__init__.py stat_test_kit/simulation/power.py stat_test_kit/simulation/monte_carlo.py tests/test_simulation.py
git commit -m "feat: implement t-family analytical power calculator and vectorized Monte Carlo lab"
```

---

### Task 8: Static Academic Plotter, HTML/Markdown Exporter & Public SDK

**Files:**
- Create: `stat_test_kit/reporting/plotter.py`
- Create: `stat_test_kit/reporting/exporter.py`
- Modify: `stat_test_kit/__init__.py`
- Test: `tests/test_reporting.py`

**Interfaces:**
- Consumes: `stat_test_kit/types.py`, `stat_test_kit/core/*`, `stat_test_kit/simulation/*`.
- Produces:
  - `stat_test_kit/reporting/plotter.py`:
    - `render_plot_bytes(result_dict: dict, *, chart_kind: Literal["primary", "rejection", "qq"] = "primary", fmt: Literal["png", "svg"] = "png", dpi: int = 200) -> bytes`
  - `stat_test_kit/reporting/exporter.py`:
    - `export_markdown_card(result_dict: dict, title: str = "统计检验报告卡片") -> str`
    - `export_html_card(result_dict: dict, title: str = "统计检验报告卡片") -> str` (strictly HTML-escaped, standalone single-file HTML)
  - `stat_test_kit/__init__.py`: re-exports all public `run_*`, `simulate_*`, `calculate_*`, `export_*`, `render_plot_bytes`.

- [ ] **Step 1: Write failing tests in `tests/test_reporting.py`**

```python
import stat_test_kit as stk
from stat_test_kit.types import to_clean_dict


def test_plotter_produces_valid_png_and_svg_without_open_figures():
    import matplotlib.pyplot as plt

    res = to_clean_dict(stk.run_two_sample_t([10, 12, 11, 13, 12], [15, 16, 14, 17, 15]))
    png = stk.render_plot_bytes(res, chart_kind="rejection", fmt="png")
    svg = stk.render_plot_bytes(res, chart_kind="primary", fmt="svg")
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) > 5000
    assert b"<svg" in svg
    assert plt.get_fignums() == []


def test_html_and_markdown_export_escape_xss_labels():
    res = to_clean_dict(
        stk.run_two_sample_t(
            [10, 11, 12, 13], [14, 15, 16, 17], names=("<script>alert(1)</script>", "对照组")
        )
    )
    html = stk.export_html_card(res, title="<b>Title</b>")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;b&gt;Title&lt;/b&gt;" in html

    md = stk.export_markdown_card(res)
    assert "APA" in md and "LaTeX" in md
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_reporting.py -v`
Expected: FAIL (`AttributeError` / `ModuleNotFoundError`).

- [ ] **Step 3: Implement `stat_test_kit/reporting/plotter.py`, `stat_test_kit/reporting/exporter.py`, and `stat_test_kit/__init__.py`**

In `plotter.py`, force `matplotlib.use("Agg")` before importing `pyplot`, configure a CJK-safe font fallback list (`["WenQuanYi Micro Hei", "Noto Sans CJK SC", "PingFang SC", "Hiragino Sans GB", "DejaVu Sans"]`) with `axes.unicode_minus = False`, support `t_test`, `chi_square`, `anova` (with pairwise significance brackets), `bootstrap`, and `simulation` `plot_data` shapes, and wrap every render in `try ... finally: plt.close(fig)`.
In `exporter.py`, use `html.escape` on all dynamic strings (title, group names, APA, warnings, derivations, table cells) and generate clean print-ready CSS inside the standalone HTML card.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_reporting.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add stat_test_kit/reporting/plotter.py stat_test_kit/reporting/exporter.py stat_test_kit/__init__.py tests/test_reporting.py
git commit -m "feat: add Matplotlib Agg academic plotter, escaped HTML/MD exporter, and public SDK"
```

---

### Task 9: FastAPI Server Core — Config, SQLite WAL, Mailer, Auth (OTP + Bearer API Keys) & 2C4G Resource Guard

**Files:**
- Create: `server/__init__.py`
- Create: `server/config.py`
- Create: `server/db.py`
- Create: `server/mailer.py`
- Create: `server/auth.py`
- Create: `server/guard.py`
- Test: `tests/test_server_core.py`

**Interfaces:**
- Consumes: `stat_test_kit/` (for compute timeout wrapping only; no circular imports).
- Produces:
  - `server/config.py`: `Settings(BaseSettings)` with every spec default (`db_path`, `secret_key`, `mail_mode`, SMTP fields, `max_concurrent_light=4`, `max_concurrent_heavy=1`, `heavy_queue_timeout_seconds=3.0`, `compute_timeout_seconds=5.0`, `guest_daily_light=15`, `guest_daily_heavy=5`, `ip_guest_daily_light=300`, `ip_guest_daily_heavy=100`, `user_daily_light=150`, `user_daily_heavy=40`, `ip_burst_per_minute=60`, `otp_email_cooldown_seconds=60`, `otp_max_per_email_hour=5`, `otp_max_per_ip_hour=30`, `max_daily_emails=200`, `max_api_keys_per_user=3`, `trust_proxy_headers=False`, `cors_origins=[]`).
  - `server/db.py`: `Database(path)` using SQLite WAL with tables `users`, `email_otps`, `api_keys`, `daily_usage`, `mail_audit`; methods for OTP lifecycle, user upsert, API key create/lookup/list/revoke, UTC+8 daily usage atomic check+increment, daily email count.
  - `server/mailer.py`: `Mailer(settings, db)` supporting `console` (logs OTP + exposes last code in debug hook for tests) and `smtp` (TLS/SSL), enforcing `otp_email_cooldown_seconds`, `otp_max_per_email_hour`, `otp_max_per_ip_hour`, and global `max_daily_emails=200`.
  - `server/auth.py`: `AuthService(settings, db)` with `resolve_identity(request) -> Identity` (supports `Authorization: Bearer stk_live_...`, signed `stk_session` cookie, signed `stk_guest_id` cookie), `enforce_csrf_if_cookie(request, identity)`, `create_session_cookie(user_id, email)`, `create_guest_cookie()`, `issue_api_key(user_id, name) -> tuple[str, dict]`, `extract_client_ip(request)`.
  - `server/guard.py`: `ResourceGuard(settings, db)` with `check_burst(ip)`, `check_quota(identity, ip, kind: Literal["light", "heavy"]) -> QuotaSnapshot`, `consume_quota(identity, ip, kind)`, `run_guarded(kind, fn, *args, cache_key: str | None = None)` (checks deterministic LRU+TTL cache `maxsize=256, ttl=1800s` before acquiring semaphore or consuming quota; runs CPU work in bounded threadpool with `asyncio.wait_for(..., timeout=compute_timeout_seconds)`).

- [ ] **Step 1: Write failing tests in `tests/test_server_core.py`**

```python
import asyncio
import time
import pytest
from server.config import Settings
from server.db import Database
from server.auth import AuthService
from server.mailer import Mailer
from server.guard import ResourceGuard, QuotaExceededError, ServerBusyError


def make_stack(tmp_path, **overrides):
    s = Settings(
        db_path=str(tmp_path / "stk.db"),
        secret_key="test-secret-key-at-least-32-bytes-long",
        mail_mode="console",
        **overrides,
    )
    db = Database(s.db_path)
    return s, db, AuthService(s, db), Mailer(s, db), ResourceGuard(s, db)


def test_otp_lockout_and_global_daily_mail_fuse(tmp_path):
    _, db, auth, mailer, _ = make_stack(tmp_path, max_daily_emails=2, otp_email_cooldown_seconds=0)
    code1 = mailer.send_otp("a@edu.cn", "1.2.3.4")
    assert len(code1) == 6
    # 5 wrong attempts invalidate the code
    for _ in range(5):
        assert auth.verify_otp("a@edu.cn", "000000") is None
    assert auth.verify_otp("a@edu.cn", code1) is None

    mailer.send_otp("b@edu.cn", "1.2.3.4")
    with pytest.raises(RuntimeError, match="发信|daily"):
        mailer.send_otp("c@edu.cn", "1.2.3.4")


def test_api_key_lifecycle_hash_only_and_max_three(tmp_path):
    _, db, auth, _, _ = make_stack(tmp_path)
    uid = db.get_or_create_user("prof@edu.cn")
    keys = [auth.issue_api_key(uid, f"k{i}") for i in range(3)]
    assert keys[0][0].startswith("stk_live_")
    # Plaintext is never stored in DB
    stored = db.list_api_keys(uid)
    assert all(keys[0][0] not in str(row) for row in stored)
    with pytest.raises(ValueError, match="3"):
        auth.issue_api_key(uid, "k4")

    assert auth.authenticate_bearer(keys[0][0]).user_id == uid
    db.revoke_api_key(uid, keys[0][1]["id"])
    assert auth.authenticate_bearer(keys[0][0]) is None


def test_guard_cache_hit_bypasses_heavy_quota_and_semaphore(tmp_path):
    _, db, _, _, guard = make_stack(tmp_path, guest_daily_heavy=1, max_concurrent_heavy=1)
    calls = {"n": 0}

    def heavy_work():
        calls["n"] += 1
        return {"ok": True, "n": calls["n"]}

    res1, cached1 = asyncio.run(
        guard.run_guarded("heavy", heavy_work, cache_key="sim:v1:seed42")
    )
    assert res1["n"] == 1 and cached1 is False
    res2, cached2 = asyncio.run(
        guard.run_guarded("heavy", heavy_work, cache_key="sim:v1:seed42")
    )
    assert res2["n"] == 1 and cached2 is True
    assert calls["n"] == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_server_core.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `server/{config,db,mailer,auth,guard}.py`**

Implement each module matching the interfaces and Global Constraints above:
- `db.py`: Enable `PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;`, compute UTC+8 date strings (`datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")`), lazily prune expired OTPs.
- `auth.py`: HMAC-SHA256 signed cookies (`payload.sig`), `extract_client_ip` strictly ignores `X-Forwarded-For` unless `settings.trust_proxy_headers` is True; `enforce_csrf_if_cookie` checks `Origin`/`Referer` host matches `request.url.netloc` when `identity.auth_via == "cookie"`.
- `guard.py`: `OrderedDict` LRU+TTL cache (`maxsize=256, ttl=1800`), separate `asyncio.Semaphore(max_concurrent_light)` and `asyncio.Semaphore(max_concurrent_heavy)` with `asyncio.wait_for(..., timeout=heavy_queue_timeout_seconds)` raising `ServerBusyError`, and bounded `ThreadPoolExecutor(max_workers=max_concurrent_light + max_concurrent_heavy)`.

- [ ] **Step 4: Run tests and verify pass**

Run: `.venv/bin/pytest tests/test_server_core.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add server/__init__.py server/config.py server/db.py server/mailer.py server/auth.py server/guard.py tests/test_server_core.py
git commit -m "feat: add FastAPI core config, SQLite WAL, OTP/Bearer auth, and 2C4G guardrails"
```

---

### Task 10: FastAPI Routers, Built-In Examples & End-to-End API Guard Tests

**Files:**
- Create: `server/examples.py`
- Create: `server/routers/__init__.py`
- Create: `server/routers/meta.py`
- Create: `server/routers/auth.py`
- Create: `server/routers/tests.py`
- Create: `server/routers/simulation.py`
- Create: `server/routers/export.py`
- Create: `server/main.py`
- Test: `tests/test_server_guard_auth.py`

**Interfaces:**
- Consumes: `stat_test_kit/*`, `server/{config,db,mailer,auth,guard}.py`.
- Produces:
  - `server/main.py`: `create_app(settings: Settings | None = None) -> FastAPI` and module-level `app`.
  - REST Endpoints:
    - `GET /api/v1/health`, `GET /api/v1/examples`, `GET /api/v1/quota`
    - `POST /api/v1/auth/send-code`, `POST /api/v1/auth/verify-code`, `POST /api/v1/auth/logout`, `GET /api/v1/auth/me`
    - `GET /api/v1/auth/api-keys`, `POST /api/v1/auth/api-keys`, `DELETE /api/v1/auth/api-keys/{key_id}`
    - `POST /api/v1/tests/parse-preview` (no quota), `POST /api/v1/tests/t-test` (light), `POST /api/v1/tests/chi-square` (light), `POST /api/v1/tests/anova` (light), `POST /api/v1/tests/bootstrap` (heavy)
    - `POST /api/v1/sim/type1-error` (heavy, cached by seed), `POST /api/v1/sim/ci-coverage` (heavy, cached by seed), `POST /api/v1/sim/power` (heavy when `run_mc=True`, light analytical-only, cached by seed), `POST /api/v1/sim/sample-size` (light)
    - `POST /api/v1/export/plot` (heavy, returns `image/png` or `image/svg+xml`), `POST /api/v1/export/card` (no quota, returns HTML/Markdown download)
  - Quota headers on compute responses: `X-Quota-Remaining-Light`, `X-Quota-Remaining-Heavy`, `X-Cache-Status` (`HIT`/`MISS`).

- [ ] **Step 1: Write failing tests in `tests/test_server_guard_auth.py`**

```python
from fastapi.testclient import TestClient
from server.config import Settings
from server.main import create_app


def make_client(tmp_path, **overrides):
    settings = Settings(
        db_path=str(tmp_path / "api.db"),
        secret_key="integration-test-secret-key-32-bytes",
        mail_mode="console",
        **overrides,
    )
    return TestClient(create_app(settings)), settings


def test_guest_quota_exhaustion_upgrade_via_otp_and_bearer_api_key(tmp_path):
    client, _ = make_client(tmp_path, guest_daily_light=2, user_daily_light=10)
    payload = {"mode": "two_sample", "group1": [10, 12, 11, 13, 14], "group2": [15, 16, 17, 15, 18]}

    # Invalid input (422) must NOT consume quota
    bad = client.post("/api/v1/tests/t-test", json={"mode": "two_sample", "group1": [1], "group2": [2]})
    assert bad.status_code == 422

    # 2 valid guest requests succeed, 3rd returns 429 quota_exceeded
    assert client.post("/api/v1/tests/t-test", json=payload).status_code == 200
    r2 = client.post("/api/v1/tests/t-test", json=payload)
    assert r2.status_code == 200 and r2.headers["X-Quota-Remaining-Light"] == "0"
    r3 = client.post("/api/v1/tests/t-test", json=payload)
    assert r3.status_code == 429 and r3.json()["code"] == "quota_exceeded"

    # OTP login upgrades session to registered user quota
    send = client.post("/api/v1/auth/send-code", json={"email": "stu@edu.cn"})
    assert send.status_code == 200
    code = client.app.state.mailer.last_console_code("stu@edu.cn")
    assert client.post("/api/v1/auth/verify-code", json={"email": "stu@edu.cn", "code": code}).status_code == 200
    assert client.post("/api/v1/tests/t-test", json=payload).status_code == 200

    # Cross-origin cookie mutation blocked by CSRF (403)
    csrf_blocked = client.post(
        "/api/v1/auth/api-keys",
        json={"name": "evil"},
        headers={"Origin": "https://evil.example"},
    )
    assert csrf_blocked.status_code == 403

    # Same-origin API key creation succeeds, and Bearer token works cleanly in a fresh cookie-less client
    created = client.post(
        "/api/v1/auth/api-keys",
        json={"name": "lab-script"},
        headers={"Origin": "http://testserver"},
    )
    assert created.status_code == 201
    token = created.json()["api_key"]
    bare = TestClient(client.app)
    r_api = bare.post(
        "/api/v1/tests/t-test",
        json=payload,
        headers={"Authorization": f"Bearer {token}", "Origin": "https://external.app"},
    )
    assert r_api.status_code == 200


def test_deterministic_sim_cache_and_proxy_spoof_ignored(tmp_path):
    client, _ = make_client(tmp_path, guest_daily_heavy=1, trust_proxy_headers=False, ip_burst_per_minute=2)
    sim_body = {"n": 25, "alpha": 0.05, "n_sim": 500, "seed": 42}
    r1 = client.post("/api/v1/sim/type1-error", json=sim_body)
    assert r1.status_code == 200 and r1.headers["X-Cache-Status"] == "MISS"
    # Second identical seed call hits cache and does NOT trigger heavy quota exhaustion
    r2 = client.post("/api/v1/sim/type1-error", json=sim_body)
    assert r2.status_code == 200 and r2.headers["X-Cache-Status"] == "HIT"
    # Spoofing X-Forwarded-For does not bypass ip_burst_per_minute=2
    r3 = client.post(
        "/api/v1/sim/type1-error",
        json=sim_body,
        headers={"X-Forwarded-For": "9.9.9.9"},
    )
    assert r3.status_code == 429
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/test_server_guard_auth.py -v`
Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `server/examples.py`, `server/routers/*.py`, and `server/main.py`**

Implement all routers cleanly:
- Enforce tier-aware caps (`n_boot <= 2000` guest vs `5000` registered; `n_sim <= 2000` guest vs `10000` registered) returning structured HTTP `422`/`429` explaining that signing in unlocks higher simulation ceilings.
- Deduct quota only after Pydantic validation succeeds and cache is a MISS (never on `422`, `503`, or cache `HIT`).
- Attach `stk_guest_id` cookie automatically when unauthenticated browser hits `/api/v1/quota` or compute endpoints; expose `examples.py` with 5 realistic university datasets (教改两班成绩、物理实验误差、问卷偏好列联表、三种实验剂量 ANOVA、偏态实验数据 Bootstrap).
- Mount `web/` static files at `/` in `server/main.py` when directory exists, with security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`).

- [ ] **Step 4: Run full backend test suite**

Run: `.venv/bin/pytest tests/ -v`
Expected: ALL backend and statistical tests PASS.

- [ ] **Step 5: Commit**

```bash
git add server/examples.py server/routers/ server/main.py tests/test_server_guard_auth.py
git commit -m "feat: implement FastAPI routers, university examples, and full quota/auth tests"
```

---

### Task 11: Offline-Ready Zero-Build Web Frontend, 2C4G Docker Packaging & Mini-Paper README

**Files:**
- Create: `web/vendor/` (`plotly-basic.min.js`, `katex.min.js`, `katex.min.css`, `fonts/*.woff2`)
- Create: `web/index.html`
- Create: `web/css/style.css`
- Create: `web/js/api.js`
- Create: `web/js/charts.js`
- Create: `web/js/render.js`
- Create: `web/js/app.js`
- Create: `Dockerfile`
- Create: `docker-compose.yml`
- Create: `scripts/generate_readme_figures.py`
- Create: `README.md`
- Test: `tests/test_frontend_and_smoke.py`

**Interfaces:**
- Consumes: All `/api/v1/*` endpoints from Task 10.
- Produces: Complete self-hosted web application at `/` with zero external CDN dependencies, 2C4G Docker deployment config, and mini-paper README with reproducible Monte Carlo figures.

- [ ] **Step 1: Vendor `plotly-basic.min.js` and `katex` assets locally into `web/vendor/`**

Download pinned versions of `plotly-basic.min.js` (v2.35.x) and `katex` (v0.16.x: `katex.min.js`, `katex.min.css`, and essential `.woff2` fonts) into `web/vendor/` and verify zero external `<script src="http...">` or `<link href="http...">` references exist in `web/index.html`.

- [ ] **Step 2: Implement `web/index.html`, `web/css/style.css`, and `web/js/{api,charts,render,app}.js`**

Build a crisp, calm academic lab workbench:
- **Header**: Brand title, 5 workspace tabs (`t 检验`, `卡方检验`, `方差分析`, `置信区间 & Bootstrap`, `蒙特卡洛与样本量`), live quota pill (`游客剩余：检验 X/15 · 模拟 Y/5`), and Account / API Key button.
- **Input panels**: One-click university example loader, raw paste mode with live non-quota parse preview, summary-stats toggle for t-tests, interactive dynamic R×C table grid (with Excel tab-matrix paste support) for chi-square, and Monte Carlo / Power sliders with URL query-parameter sync (`复制演示链接`).
- **Result workbench**: Method decision banner (normality/variance/expected-count badges + one-click alternative test switch), core KPI strip, APA copy card (ZH/EN switch), dynamic anti-pitfall alert box, Plotly.js multi-tab charts (primary / rejection region / Q-Q) + PNG/SVG download buttons, collapsible KaTeX derivation + LaTeX three-line table copy, collapsible IQR robustness comparison table, HTML/MD export bar.
- **Auth & API Key modal**: Triggered smoothly on `429 quota_exceeded` (auto-replays the intercepted request after OTP login without losing form inputs!) or via header click; logged-in view shows active API keys (prefix, last used, revoke) + create key (one-time copy) + copyable `curl` and Python `requests` snippets.
- **XSS discipline**: Render all user strings (group names, emails, key names, ignored tokens) via `textContent` or an explicit `escapeHtml` helper.

- [ ] **Step 3: Create `Dockerfile`, `docker-compose.yml`, `scripts/generate_readme_figures.py`, and mini-paper `README.md`**

- `Dockerfile`: single-stage `python:3.12-slim`, installs `fonts-wqy-microhei` (lightweight CJK font for Matplotlib) + `pip install --no-cache-dir ".[server]"`, runs as non-root `appuser`, `HEALTHCHECK` against `/api/v1/health`, starts `uvicorn server.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1`.
- `docker-compose.yml`: mounts `./data:/app/data`, reads `.env`, enforces `cpus: "1.5"` and `mem_limit: "1024m"`, maps `${PORT:-8000}:8000`.
- `scripts/generate_readme_figures.py`: generates reproducible publication PNGs (`docs/assets/mc_type1_power.png`, `docs/assets/ttest_rejection.png`) using `stat_test_kit` itself.
- `README.md`: mini-paper style documentation covering motivation & differentiation, mathematical derivation highlights (Welch-Satterthwaite, Tukey/Games-Howell, BCa Bootstrap), reproducible Monte Carlo experiment results, Python SDK + Cloud Bearer API examples, and 2C4G Docker Compose deployment guide.

- [ ] **Step 4: Write and run `tests/test_frontend_and_smoke.py`**

```python
import re
from pathlib import Path
from fastapi.testclient import TestClient
from server.config import Settings
from server.main import create_app


def test_root_serves_offline_html_with_local_vendors(tmp_path):
    app = create_app(Settings(db_path=str(tmp_path / "web.db"), secret_key="smoke-secret-key-32-bytes-long!!"))
    client = TestClient(app)

    r = client.get("/")
    assert r.status_code == 200 and "stat-test-kit" in r.text
    # Zero external CDN script/stylesheet tags
    assert not re.search(r"<(script|link)[^>]+(src|href)=[\"']https?://", r.text, re.I)

    assert client.get("/vendor/plotly-basic.min.js").status_code == 200
    assert client.get("/vendor/katex.min.js").status_code == 200
    assert client.get("/vendor/katex.min.css").status_code == 200
    assert client.get("/api/v1/health").json()["status"] == "ok"
    assert len(client.get("/api/v1/examples").json()) >= 5
```

Run: `.venv/bin/pytest tests/ -v`
Expected: ALL tests across all 6 test files PASS with 0 errors and 0 warnings about unclosed figures.

- [ ] **Step 5: Commit**

```bash
git add web/ Dockerfile docker-compose.yml scripts/generate_readme_figures.py docs/assets/ README.md tests/test_frontend_and_smoke.py
git commit -m "feat: add offline-ready web workbench, 2C4G Docker config, and mini-paper README"
```
