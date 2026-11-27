"""Strictly escaped standalone HTML test card and Markdown homework appendix exporters."""

from __future__ import annotations

import html
from typing import Any


def _esc(val: Any) -> str:
    return html.escape("" if val is None else str(val), quote=True)


def export_markdown_card(result_dict: dict[str, Any], title: str = "统计检验报告卡片") -> str:
    """Generate a clean Markdown homework/paper appendix snippet."""
    lines: list[str] = [f"# {title}", ""]

    test_name = result_dict.get("test_name") or result_dict.get("title") or result_dict.get("statistic_name", "")
    if test_name:
        lines.append(f"**检验/估计方法**：{test_name}")
        lines.append("")

    # Core metrics
    if "statistic_name" in result_dict and "p_value" in result_dict:
        df_val = result_dict.get("df")
        df_str = str(df_val) if df_val is not None else "-"
        lines.extend(
            [
                "## 核心统计量",
                "",
                "| 指标 | 数值 |",
                "| --- | --- |",
                f"| 统计量 ({result_dict['statistic_name']}) | {result_dict['statistic']:.4f} |",
                f"| 自由度 (df) | {df_str} |",
                f"| p 值 | {result_dict['p_value']:.4f} |",
                f"| 显著性结论 (α={result_dict.get('alpha', 0.05)}) | {'拒绝 H₀（显著）' if result_dict.get('reject_null') else '未拒绝 H₀（不显著）'} |",
            ]
        )
        if result_dict.get("effect_size_name") and result_dict.get("effect_size") is not None:
            lines.append(
                f"| 效应量 ({result_dict['effect_size_name']}) | {result_dict['effect_size']:.4f} ({result_dict.get('effect_size_magnitude', '')}) |"
            )
        if result_dict.get("ci_low") is not None and result_dict.get("ci_high") is not None:
            pct = int(round(float(result_dict.get("ci_level", 0.95)) * 100))
            lines.append(f"| {pct}% 置信区间 | [{result_dict['ci_low']:.4f}, {result_dict['ci_high']:.4f}] |")
        lines.append("")
    elif "observed" in result_dict and "ci_low" in result_dict:
        pct = int(round(float(result_dict.get("confidence_level", 0.95)) * 100))
        lines.extend(
            [
                "## Bootstrap 置信区间估计",
                "",
                f"- 点估计：`{result_dict['observed']:.4f}`",
                f"- Bootstrap SE：`{result_dict['boot_se']:.4f}`，偏差：`{result_dict['bias']:.4f}`",
                f"- {pct}% 置信区间（{result_dict.get('ci_method_used', '').upper()}）：`[{result_dict['ci_low']:.4f}, {result_dict['ci_high']:.4f}]`",
                "",
            ]
        )

    if result_dict.get("apa_zh") or result_dict.get("apa_en"):
        lines.append("## APA 规范结论句")
        lines.append("")
        if result_dict.get("apa_zh"):
            lines.append(f"- **中文**：{result_dict['apa_zh']}")
        if result_dict.get("apa_en"):
            lines.append(f"- **English**：{result_dict['apa_en']}")
        lines.append("")

    warnings = result_dict.get("warnings") or []
    if warnings:
        lines.append("## 防踩坑解读与提醒")
        lines.append("")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append("")

    post_hoc = result_dict.get("post_hoc") or []
    if post_hoc:
        lines.extend(
            [
                "## 事后多重比较",
                "",
                "| 组对 | 方法 | 差值 | 统计量 | 校正 p 值 | 显著性 |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for c in post_hoc:
            lines.append(
                f"| {c['group1']} vs {c['group2']} | {c['method']} | {c['diff']:.4f} | {c['statistic']:.3f} | {c['p_adj']:.4f} | {c['stars']} |"
            )
        lines.append("")

    derivations = result_dict.get("derivations") or []
    if derivations:
        lines.append("## LaTeX 逐步推导")
        lines.append("")
        for step in derivations:
            lines.append(f"### {step['title']}")
            lines.append(f"$$\n{step['formula_latex']}\n$$")
            lines.append(f"$$\n{step['substituted_latex']}\n$$")
            lines.append("")

    if result_dict.get("latex_table"):
        lines.extend(["## LaTeX 三线表源码", "", "```latex", result_dict["latex_table"], "```", ""])

    return "\n".join(lines)


def export_html_card(result_dict: dict[str, Any], title: str = "统计检验报告卡片") -> str:
    """Generate a strictly HTML-escaped standalone single-file HTML summary card."""
    safe_title = _esc(title)
    test_name = _esc(result_dict.get("test_name") or result_dict.get("title") or result_dict.get("statistic_name", ""))

    kpi_items: list[str] = []
    if "statistic_name" in result_dict and "p_value" in result_dict:
        kpi_items.append(
            f"<div class='kpi'><span>{_esc(result_dict['statistic_name'])}</span><strong>{result_dict['statistic']:.4f}</strong></div>"
        )
        kpi_items.append(
            f"<div class='kpi'><span>p 值</span><strong>{result_dict['p_value']:.4f}</strong></div>"
        )
        verdict = "拒绝 H₀ (显著)" if result_dict.get("reject_null") else "未拒绝 H₀"
        kpi_items.append(f"<div class='kpi'><span>检验结论</span><strong>{_esc(verdict)}</strong></div>")
        if result_dict.get("effect_size_name") and result_dict.get("effect_size") is not None:
            kpi_items.append(
                f"<div class='kpi'><span>{_esc(result_dict['effect_size_name'])}</span><strong>{result_dict['effect_size']:.4f}</strong></div>"
            )
    elif "observed" in result_dict and "ci_low" in result_dict:
        kpi_items.append(f"<div class='kpi'><span>点估计</span><strong>{result_dict['observed']:.4f}</strong></div>")
        kpi_items.append(
            f"<div class='kpi'><span>Bootstrap CI</span><strong>[{result_dict['ci_low']:.4f}, {result_dict['ci_high']:.4f}]</strong></div>"
        )

    apa_block = ""
    if result_dict.get("apa_zh") or result_dict.get("apa_en"):
        apa_block = (
            "<section class='box'><h2>APA 规范结论</h2>"
            + (f"<p><strong>中文：</strong>{_esc(result_dict['apa_zh'])}</p>" if result_dict.get("apa_zh") else "")
            + (f"<p><strong>English：</strong>{_esc(result_dict['apa_en'])}</p>" if result_dict.get("apa_en") else "")
            + "</section>"
        )

    warn_list = "".join(f"<li>{_esc(w)}</li>" for w in (result_dict.get("warnings") or []))
    warn_block = f"<section class='box warn'><h2>防踩坑解读</h2><ul>{warn_list}</ul></section>" if warn_list else ""

    deriv_items = ""
    for st in result_dict.get("derivations") or []:
        deriv_items += (
            f"<div class='step'><h3>{_esc(st['title'])}</h3>"
            f"<pre>{_esc(st['formula_latex'])}\n{_esc(st['substituted_latex'])}</pre></div>"
        )
    deriv_block = f"<section class='box'><h2>LaTeX 逐步推导</h2>{deriv_items}</section>" if deriv_items else ""

    table_block = (
        f"<section class='box'><h2>LaTeX 三线表</h2><pre>{_esc(result_dict['latex_table'])}</pre></section>"
        if result_dict.get("latex_table")
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; color: #0f172a; background: #f8fafc; margin: 0; padding: 24px; line-height: 1.6; }}
  .card {{ max-width: 840px; margin: 0 auto; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 28px; box-shadow: 0 2px 12px rgba(15, 23, 42, 0.05); }}
  h1 {{ margin: 0 0 6px; font-size: 22px; }}
  .subtitle {{ color: #475569; margin: 0 0 20px; font-size: 14px; }}
  .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 20px; }}
  .kpi {{ background: #f1f5f9; border-radius: 8px; padding: 12px 14px; }}
  .kpi span {{ display: block; font-size: 12px; color: #64748b; }}
  .kpi strong {{ font-size: 18px; color: #0f172a; }}
  .box {{ border-top: 1px solid #e2e8f0; padding-top: 16px; margin-top: 16px; }}
  .box h2 {{ font-size: 16px; margin: 0 0 10px; }}
  .warn {{ background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; padding: 14px 16px; }}
  pre {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px; padding: 10px 12px; overflow-x: auto; font-size: 12px; }}
  footer {{ margin-top: 24px; font-size: 12px; color: #94a3b8; text-align: right; }}
</style>
</head>
<body>
<main class="card">
  <h1>{safe_title}</h1>
  <p class="subtitle">{test_name}</p>
  <div class="kpis">{''.join(kpi_items)}</div>
  {apa_block}
  {warn_block}
  {deriv_block}
  {table_block}
  <footer>Generated by stat-test-kit (仅在内存计算，未留存原始数据)</footer>
</main>
</body>
</html>
"""
