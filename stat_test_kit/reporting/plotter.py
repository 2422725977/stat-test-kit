"""Headless Agg Matplotlib publication-grade static plot renderer (PNG / SVG)."""

from __future__ import annotations

import io
from typing import Any, Literal

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = [
    "WenQuanYi Micro Hei",
    "Noto Sans CJK SC",
    "PingFang SC",
    "Hiragino Sans GB",
    "Microsoft YaHei",
    "DejaVu Sans",
]
plt.rcParams["axes.unicode_minus"] = False

_PALETTE = ["#1D4ED8", "#0F766E", "#B45309", "#7C3AED", "#BE123C", "#0369A1", "#4D7C0F", "#9A3412"]


def _style_axes(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#94A3B8")
    ax.spines["bottom"].set_color("#94A3B8")
    ax.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")
    ax.set_axisbelow(True)


def _draw_rejection(ax: plt.Axes, rej: dict[str, Any], title: str) -> None:
    xs = np.asarray(rej["x"], dtype=float)
    ys = np.asarray(rej["y"], dtype=float)
    obs = float(rej["observed"])
    c_low = rej.get("crit_low")
    c_high = rej.get("crit_high")

    ax.plot(xs, ys, color="#1E293B", linewidth=2.0, label="零假设分布 $H_0$")
    ax.fill_between(xs, 0, ys, color="#E2E8F0", alpha=0.45)

    if c_low is not None:
        mask = xs <= float(c_low)
        ax.fill_between(xs[mask], 0, ys[mask], color="#EF4444", alpha=0.35, label="拒绝域 (α)")
        ax.axvline(float(c_low), color="#DC2626", linestyle="--", linewidth=1.3)
    if c_high is not None:
        mask = xs >= float(c_high)
        ax.fill_between(
            xs[mask],
            0,
            ys[mask],
            color="#EF4444",
            alpha=0.35,
            label="拒绝域 (α)" if c_low is None else None,
        )
        ax.axvline(float(c_high), color="#DC2626", linestyle="--", linewidth=1.3)

    ax.axvline(obs, color="#1D4ED8", linewidth=2.2, label=f"观测统计量 = {obs:.3f}")
    ax.set_title(title or "假设检验拒绝域与观测值定位", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel("检验统计量")
    ax.set_ylabel("概率密度")
    ax.legend(frameon=False, fontsize=9)
    _style_axes(ax)


def _draw_qq(ax: plt.Axes, qq_list: list[dict[str, Any]]) -> None:
    for idx, qq in enumerate(qq_list):
        color = _PALETTE[idx % len(_PALETTE)]
        theo = np.asarray(qq["theoretical"], dtype=float)
        obs = np.asarray(qq["observed"], dtype=float)
        line_y = np.asarray(qq.get("line_y", obs), dtype=float)
        ax.scatter(theo, obs, s=26, alpha=0.78, color=color, label=qq.get("label", f"组 {idx + 1}"))
        ax.plot(theo, line_y, color=color, linestyle="--", linewidth=1.2, alpha=0.7)
    ax.set_title("正态 Q-Q 诊断图", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel("理论标准正态分位数")
    ax.set_ylabel("样本观测分位数")
    ax.legend(frameon=False, fontsize=9)
    _style_axes(ax)


def _draw_groups(ax: plt.Axes, groups: list[dict[str, Any]], title: str, post_hoc: list[dict[str, Any]] | None = None, mu0: float | None = None) -> None:
    labels = [g["name"] for g in groups]
    has_raw = all("values" in g and g["values"] for g in groups)
    positions = np.arange(1, len(groups) + 1)

    if has_raw:
        data_list = [np.asarray(g["values"], dtype=float) for g in groups]
        bp = ax.boxplot(
            data_list,
            positions=positions,
            widths=0.45,
            patch_artist=True,
            showfliers=True,
            medianprops={"color": "#0F172A", "linewidth": 1.8},
        )
        for idx, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(_PALETTE[idx % len(_PALETTE)])
            patch.set_alpha(0.28)
            patch.set_edgecolor(_PALETTE[idx % len(_PALETTE)])
        rng = np.random.default_rng(0)
        for idx, vals in enumerate(data_list):
            jitter = rng.uniform(-0.1, 0.1, size=vals.size)
            ax.scatter(
                positions[idx] + jitter,
                vals,
                s=20,
                alpha=0.65,
                color=_PALETTE[idx % len(_PALETTE)],
                zorder=3,
            )
        y_max = max(float(np.max(v)) for v in data_list)
        y_min = min(float(np.min(v)) for v in data_list)
    else:
        means = [float(g["mean"]) for g in groups]
        sds = [float(g.get("sd", 0.0)) for g in groups]
        ax.bar(
            positions,
            means,
            yerr=sds,
            width=0.5,
            capsize=6,
            color=[_PALETTE[i % len(_PALETTE)] for i in range(len(groups))],
            alpha=0.75,
        )
        y_max = max(m + s for m, s in zip(means, sds))
        y_min = min(m - s for m, s in zip(means, sds))

    if mu0 is not None:
        ax.axhline(float(mu0), color="#DC2626", linestyle="--", linewidth=1.4, label=rf"基准 $\mu_0$ = {mu0}")
        ax.legend(frameon=False, fontsize=9)

    if post_hoc:
        sig_pairs = [c for c in post_hoc if c.get("reject_null")]
        span = max(1e-6, y_max - y_min)
        name_to_pos = {name: pos for name, pos in zip(labels, positions)}
        for level, comp in enumerate(sig_pairs[:6]):
            x1 = name_to_pos.get(comp["group1"])
            x2 = name_to_pos.get(comp["group2"])
            if x1 is None or x2 is None:
                continue
            y_bar = y_max + span * (0.08 + level * 0.12)
            h = span * 0.03
            ax.plot([x1, x1, x2, x2], [y_bar - h, y_bar, y_bar, y_bar - h], color="#0F172A", linewidth=1.2)
            ax.text(
                (x1 + x2) / 2.0,
                y_bar + span * 0.015,
                comp.get("stars", "*"),
                ha="center",
                va="bottom",
                fontsize=10,
                fontweight="bold",
                color="#DC2626",
            )
        if sig_pairs:
            ax.set_ylim(top=y_max + span * (0.20 + min(len(sig_pairs), 6) * 0.12))

    ax.set_xticks(positions)
    ax.set_xticklabels(labels)
    ax.set_title(title or "分组对比图", fontsize=12, fontweight="bold", pad=10)
    ax.set_ylabel("观测值")
    _style_axes(ax)


def _draw_chi_square(ax: plt.Axes, pd: dict[str, Any], title: str) -> None:
    if pd.get("mode") == "gof":
        cats = pd["categories"]
        obs = pd["observed"]
        exp = pd["expected"]
        x = np.arange(len(cats))
        w = 0.36
        ax.bar(x - w / 2, obs, width=w, label="观测频数 O", color="#1D4ED8", alpha=0.85)
        ax.bar(x + w / 2, exp, width=w, label="期望频数 E", color="#94A3B8", alpha=0.85)
        ax.set_xticks(x)
        ax.set_xticklabels(cats)
        ax.set_ylabel("频数")
        ax.legend(frameon=False)
        ax.set_title(title or "卡方拟合优度对比", fontsize=12, fontweight="bold", pad=10)
        _style_axes(ax)
    else:
        res = np.asarray(pd["std_residuals"], dtype=float)
        obs = np.asarray(pd["observed"], dtype=int)
        vmax = max(2.5, float(np.max(np.abs(res))))
        im = ax.imshow(res, cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")
        ax.set_xticks(range(len(pd["col_labels"])))
        ax.set_xticklabels(pd["col_labels"])
        ax.set_yticks(range(len(pd["row_labels"])))
        ax.set_yticklabels(pd["row_labels"])
        for i in range(res.shape[0]):
            for j in range(res.shape[1]):
                ax.text(j, i, f"O={obs[i, j]}\nz={res[i, j]:+.2f}", ha="center", va="center", fontsize=9)
        ax.set_title(title or "列联表标准化残差热力图", fontsize=12, fontweight="bold", pad=10)
        plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="标准化残差 z")


def _draw_bootstrap(ax: plt.Axes, pd: dict[str, Any], title: str) -> None:
    hist = pd["histogram"]
    centers = np.asarray(hist["bin_centers"], dtype=float)
    counts = np.asarray(hist["counts"], dtype=float)
    width = (centers[1] - centers[0]) * 0.9 if centers.size > 1 else 0.1
    ax.bar(centers, counts, width=width, color="#0F766E", alpha=0.65, edgecolor="white")
    ax.axvline(float(pd["observed"]), color="#0F172A", linewidth=2.0, label=f"样本估计 = {pd['observed']:.3f}")
    ax.axvline(float(pd["ci_low"]), color="#DC2626", linestyle="--", linewidth=1.5, label=f"Bootstrap CI [{pd['ci_low']:.3f}, {pd['ci_high']:.3f}]")
    ax.axvline(float(pd["ci_high"]), color="#DC2626", linestyle="--", linewidth=1.5)
    ax.set_title(title or "Bootstrap 重抽样经验分布", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel(pd.get("statistic_name", "统计量"))
    ax.set_ylabel("重抽样频数")
    ax.legend(frameon=False, fontsize=9)
    _style_axes(ax)


def _draw_simulation(ax: plt.Axes, pd: dict[str, Any], title: str) -> None:
    kind = pd.get("kind")
    if kind == "type1_error":
        centers = np.asarray(pd["bin_centers"], dtype=float)
        counts = np.asarray(pd["counts"], dtype=float)
        colors = ["#DC2626" if c < float(pd["alpha"]) else "#2563EB" for c in centers]
        ax.bar(centers, counts, width=0.045, color=colors, alpha=0.8)
        ax.axhline(float(pd["expected_uniform_count"]), color="#0F172A", linestyle="--", linewidth=1.4, label="$H_0$ 均匀分布期望线")
        ax.set_title(title or "$H_0$ 下 p 值分布（红色为第一类错误区域）", fontsize=12, fontweight="bold", pad=10)
        ax.set_xlabel("p 值")
        ax.set_ylabel("模拟次数")
        ax.legend(frameon=False, fontsize=9)
        _style_axes(ax)
    elif kind == "ci_coverage":
        intervals = pd["intervals"]
        true_m = float(pd["true_mean"])
        ax.axvline(true_m, color="#0F172A", linestyle="--", linewidth=1.5, label=f"总体真值 μ = {true_m}")
        for it in intervals:
            color = "#2563EB" if it["covered"] else "#DC2626"
            ax.plot([it["low"], it["high"]], [it["index"], it["index"]], color=color, linewidth=1.1, alpha=0.85)
        ax.set_title(title or f"置信区间覆盖率模拟（命中率 {pd['coverage_rate'] * 100:.1f}%）", fontsize=12, fontweight="bold", pad=10)
        ax.set_xlabel("参数估计区间")
        ax.set_ylabel("抽样序号")
        ax.legend(frameon=False, fontsize=9)
        _style_axes(ax)
    elif kind == "power":
        ax.plot(pd["curve_n"], pd["curve_power"], color="#1D4ED8", linewidth=2.2, label="解析检验效能曲线")
        ax.axhline(float(pd["target_power"]), color="#DC2626", linestyle="--", linewidth=1.3, label=f"目标效能 = {pd['target_power']:.0%}")
        ax.axvline(int(pd["required_n"]), color="#0F766E", linestyle=":", linewidth=1.5, label=f"所需最小 n = {pd['required_n']}")
        ax.set_ylim(0, 1.03)
        ax.set_title(title or "样本量与检验效能 (Power) 曲线", fontsize=12, fontweight="bold", pad=10)
        ax.set_xlabel("每组样本量 n")
        ax.set_ylabel("检验效能 (1 - β)")
        ax.legend(frameon=False, fontsize=9)
        _style_axes(ax)
    else:
        centers = np.asarray(pd["t_bin_centers"], dtype=float)
        counts = np.asarray(pd["t_counts"], dtype=float)
        w = (centers[1] - centers[0]) * 0.9 if centers.size > 1 else 0.1
        ax.bar(centers, counts, width=w, color="#1D4ED8", alpha=0.72)
        ax.axvline(float(pd["crit"]), color="#DC2626", linestyle="--", linewidth=1.5, label=f"临界值 = {pd['crit']:.2f}")
        ax.set_title(title or "蒙特卡洛 t 统计量分布与检验效能", fontsize=12, fontweight="bold", pad=10)
        ax.set_xlabel("模拟 t 统计量")
        ax.set_ylabel("频数")
        ax.legend(frameon=False, fontsize=9)
        _style_axes(ax)


def render_plot_bytes(
    result_dict: dict[str, Any],
    *,
    chart_kind: Literal["primary", "rejection", "qq"] = "primary",
    fmt: Literal["png", "svg"] = "png",
    dpi: int = 200,
) -> bytes:
    """Render a clean publication-grade static figure as PNG or SVG bytes and always close the figure."""
    if fmt not in {"png", "svg"}:
        raise ValueError("导出格式仅支持 'png' 或 'svg'")
    pd = result_dict.get("plot_data") or {}
    kind = pd.get("kind")
    title = (result_dict.get("test_name") or result_dict.get("title") or result_dict.get("statistic_name") or "").replace("H₀", "$H_0$").replace("μ₀", r"$\mu_0$")

    fig, ax = plt.subplots(figsize=(7.2, 4.4), dpi=dpi)
    try:
        if chart_kind == "rejection" and pd.get("rejection"):
            _draw_rejection(ax, pd["rejection"], f"{title} — 拒绝域图")
        elif chart_kind == "qq" and pd.get("qq"):
            _draw_qq(ax, pd["qq"])
        elif kind in {"t_test", "anova"}:
            _draw_groups(ax, pd["groups"], title, post_hoc=pd.get("post_hoc"), mu0=pd.get("mu0"))
        elif kind == "chi_square":
            _draw_chi_square(ax, pd, title)
        elif kind == "bootstrap":
            _draw_bootstrap(ax, pd, title)
        elif kind in {"type1_error", "ci_coverage", "power", "empirical_power"}:
            _draw_simulation(ax, pd, title)
        else:
            raise ValueError(f"当前结果不支持绘制 chart_kind={chart_kind!r}")

        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=dpi, bbox_inches="tight", facecolor="white")
        return buf.getvalue()
    finally:
        plt.close(fig)
