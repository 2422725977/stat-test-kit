"""LaTeX step-by-step derivation builders and academic three-line table helpers."""

from __future__ import annotations

from stat_test_kit.types import DerivationStep

_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def escape_latex(text: str) -> str:
    return "".join(_LATEX_ESCAPES.get(ch, ch) for ch in str(text))


def make_step(
    title: str,
    formula_latex: str,
    substituted_latex: str,
    note: str = "",
) -> DerivationStep:
    return DerivationStep(
        title=title,
        formula_latex=formula_latex,
        substituted_latex=substituted_latex,
        note=note,
    )


def build_three_line_table(
    caption: str,
    headers: list[str],
    rows: list[list[str]],
) -> str:
    """Build a clean booktabs three-line academic LaTeX table with escaped cells."""
    col_spec = "l" + "r" * max(0, len(headers) - 1)
    header_line = " & ".join(escape_latex(h) for h in headers) + r" \\"
    body_lines = [
        "    " + " & ".join(escape_latex(cell) for cell in row) + r" \\"
        for row in rows
    ]
    lines = [
        r"\begin{table}[htbp]",
        r"  \centering",
        f"  \\caption{{{escape_latex(caption)}}}",
        f"  \\begin{{tabular}}{{{col_spec}}}",
        r"    \toprule",
        f"    {header_line}",
        r"    \midrule",
        *body_lines,
        r"    \bottomrule",
        r"  \end{tabular}",
        r"\end{table}",
    ]
    return "\n".join(lines)
