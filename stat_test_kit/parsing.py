"""Tolerant parsers and validators for pasted numeric vectors and contingency tables."""

from __future__ import annotations

import math
import re
from typing import Sequence

import numpy as np

from stat_test_kit.types import ParsedSeries

_TOKEN_SPLIT_RE = re.compile(r"[\s,，;；\t\r\n]+")
_NON_FINITE_TOKENS = {"nan", "+nan", "-nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}


def _try_parse_finite_float(token: str) -> float | None:
    stripped = token.strip()
    if not stripped:
        return None
    if stripped.lower() in _NON_FINITE_TOKENS:
        return None
    try:
        val = float(stripped)
    except ValueError:
        return None
    if not math.isfinite(val):
        return None
    return val


def parse_numeric_text(text: str, max_len: int = 5000, label: str = "") -> ParsedSeries:
    """Parse pasted numbers separated by whitespace, tabs, newlines, commas, Chinese commas, or semicolons."""
    if not isinstance(text, str):
        raise ValueError("输入必须为字符串")
    tokens = [t for t in _TOKEN_SPLIT_RE.split(text.strip()) if t]
    values: list[float] = []
    ignored: list[str] = []

    for tok in tokens:
        val = _try_parse_finite_float(tok)
        if val is None:
            ignored.append(tok)
        else:
            values.append(val)
            if len(values) > max_len:
                raise ValueError(f"单组样本数超过上限 {max_len} (limit exceeded)")

    return ParsedSeries(
        values=np.asarray(values, dtype=np.float64),
        ignored_tokens=ignored,
        label=label,
    )


def parse_groups_from_columns(
    text: str,
    max_groups: int = 10,
    max_per_group: int = 5000,
    max_total: int = 20000,
) -> dict[str, ParsedSeries]:
    """Parse multi-column pasted text (tab/comma separated, optional header row) into named groups."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        raise ValueError("请输入至少一行数据")

    sep_re = re.compile(r"\t+|[,，;；]+")
    rows = [[cell.strip() for cell in sep_re.split(ln)] for ln in lines]
    max_cols = max(len(r) for r in rows)
    if max_cols < 2:
        raise ValueError("多列粘贴模式至少需要 2 列数据（可用 Tab 或逗号分隔）")
    if max_cols > max_groups:
        raise ValueError(f"分组数超过上限 {max_groups}")

    first_row_numeric = [_try_parse_finite_float(c) is not None for c in rows[0]]
    has_header = not any(first_row_numeric)
    if has_header:
        headers = [rows[0][i] if i < len(rows[0]) and rows[0][i] else f"组 {i + 1}" for i in range(max_cols)]
        data_rows = rows[1:]
    else:
        headers = [f"组 {i + 1}" for i in range(max_cols)]
        data_rows = rows

    # Ensure unique header names
    seen: dict[str, int] = {}
    unique_headers: list[str] = []
    for h in headers:
        cnt = seen.get(h, 0) + 1
        seen[h] = cnt
        unique_headers.append(h if cnt == 1 else f"{h}_{cnt}")

    buckets: list[list[float]] = [[] for _ in range(max_cols)]
    ignored: list[list[str]] = [[] for _ in range(max_cols)]
    total = 0

    for row in data_rows:
        for i in range(max_cols):
            if i >= len(row) or not row[i]:
                continue
            val = _try_parse_finite_float(row[i])
            if val is None:
                ignored[i].append(row[i])
            else:
                buckets[i].append(val)
                total += 1
                if len(buckets[i]) > max_per_group:
                    raise ValueError(f"分组「{unique_headers[i]}」样本数超过上限 {max_per_group}")
                if total > max_total:
                    raise ValueError(f"总样本点数超过上限 {max_total}")

    return {
        unique_headers[i]: ParsedSeries(
            values=np.asarray(buckets[i], dtype=np.float64),
            ignored_tokens=ignored[i],
            label=unique_headers[i],
        )
        for i in range(max_cols)
    }


def validate_numeric_array(
    values: Sequence[float] | np.ndarray,
    name: str = "x",
    min_len: int = 2,
    max_len: int = 5000,
) -> np.ndarray:
    """Validate a numeric sequence is finite and within [min_len, max_len]."""
    try:
        arr = np.asarray(values, dtype=np.float64).ravel()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 包含无法转换为数值的元素") from exc

    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} 包含 NaN 或 Inf 非有限数值 (non-finite values)")
    if arr.size < min_len:
        raise ValueError(f"{name} 至少需要 {min_len} 个有效观测值（当前 {arr.size} 个）")
    if arr.size > max_len:
        raise ValueError(f"{name} 样本数超过上限 {max_len}")
    return arr


def parse_contingency_table(
    text_or_matrix: str | Sequence[Sequence[int | float]],
    max_dim: int = 10,
    row_labels: list[str] | None = None,
    col_labels: list[str] | None = None,
) -> tuple[np.ndarray, list[str], list[str]]:
    """Parse a 2D contingency table from pasted text or nested sequences."""
    if isinstance(text_or_matrix, str):
        lines = [ln.strip() for ln in text_or_matrix.strip().splitlines() if ln.strip()]
        if len(lines) < 2:
            raise ValueError("列联表至少需要 2 行")
        sep_re = re.compile(r"[\t,，;；]+|\s+")
        parsed_rows: list[list[float]] = []
        for idx, ln in enumerate(lines):
            parts = [p for p in sep_re.split(ln.strip()) if p]
            row_vals: list[float] = []
            for p in parts:
                v = _try_parse_finite_float(p)
                if v is None:
                    raise ValueError(f"第 {idx + 1} 行包含非法频数「{p}」")
                row_vals.append(v)
            parsed_rows.append(row_vals)
        col_lens = {len(r) for r in parsed_rows}
        if len(col_lens) != 1:
            raise ValueError("列联表各行列数不一致，请检查粘贴格式")
        matrix = np.asarray(parsed_rows, dtype=np.float64)
    else:
        try:
            matrix = np.asarray(text_or_matrix, dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError("列联表格式不正确，应为二维数值矩阵") from exc

    if matrix.ndim != 2:
        raise ValueError("列联表必须为二维矩阵")
    r_cnt, c_cnt = matrix.shape
    if r_cnt < 2 or c_cnt < 2:
        raise ValueError("列联表维度至少为 2×2")
    if r_cnt > max_dim or c_cnt > max_dim:
        raise ValueError(f"列联表维度超过上限 {max_dim}×{max_dim}")
    if not np.all(np.isfinite(matrix)):
        raise ValueError("列联表包含非有限数值")
    if np.any(matrix < 0):
        raise ValueError("列联表频数必须为非负数 (non-negative)")
    if not np.allclose(matrix, np.round(matrix)):
        raise ValueError("列联表频数必须为非负整数")

    matrix = np.round(matrix).astype(np.int64)
    if np.any(matrix.sum(axis=1) == 0) or np.any(matrix.sum(axis=0) == 0):
        raise ValueError("列联表不能包含全为 0 的行或列")

    r_names = row_labels if row_labels and len(row_labels) == r_cnt else [f"行 {i + 1}" for i in range(r_cnt)]
    c_names = col_labels if col_labels and len(col_labels) == c_cnt else [f"列 {j + 1}" for j in range(c_cnt)]
    return matrix, r_names, c_names
