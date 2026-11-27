import math
import numpy as np
import pytest
from stat_test_kit.parsing import (
    parse_numeric_text,
    parse_groups_from_columns,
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


def test_parse_groups_from_columns_tab_and_header():
    raw = "班A\t班B\n78\t85\n80\t88\n82\t90"
    groups = parse_groups_from_columns(raw)
    assert list(groups.keys()) == ["班A", "班B"]
    assert np.allclose(groups["班A"].values, [78.0, 80.0, 82.0])
    assert np.allclose(groups["班B"].values, [85.0, 88.0, 90.0])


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
