"""Generate reproducible publication-grade figures for the mini-paper README."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import stat_test_kit as stk
from stat_test_kit.types import to_clean_dict

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "docs" / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)


def main() -> None:
    # 1. t-test rejection region PNG directly from stat_test_kit plotter
    t_res = to_clean_dict(
        stk.run_two_sample_t(
            [84, 88, 91, 79, 86, 92, 85, 89, 83, 87, 90, 82, 88, 86],
            [76, 78, 81, 74, 79, 82, 77, 75, 80, 73, 78, 76, 81, 77],
            names=("教改班", "传统班"),
        )
    )
    (ASSETS / "ttest_rejection.png").write_bytes(
        stk.render_plot_bytes(t_res, chart_kind="rejection", fmt="png", dpi=180)
    )

    # 2. Combined Monte Carlo Type I Error + Power curve comparison figure
    t1 = stk.simulate_type1_error(n=30, alpha=0.05, n_sim=5000, seed=42)
    ss = stk.calculate_t_sample_size(mode="two_sample", effect_size_d=0.5, target_power=0.80, alpha=0.05)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.0), dpi=180)
    centers = np.asarray(t1.plot_data["bin_centers"])
    counts = np.asarray(t1.plot_data["counts"])
    colors = ["#DC2626" if c < 0.05 else "#2563EB" for c in centers]
    ax1.bar(centers, counts, width=0.045, color=colors, alpha=0.82)
    ax1.axhline(t1.plot_data["expected_uniform_count"], color="#0F172A", linestyle="--", linewidth=1.3, label="Uniform(0,1) 期望")
    ax1.set_title(f"(a) $H_0$ 下 p 值分布 (经验 $\\alpha$ = {t1.metrics['empirical_type1_rate']*100:.2f}%)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("p 值")
    ax1.set_ylabel("模拟频数 (B=5000)")
    ax1.legend(frameon=False, fontsize=9)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    ax2.plot(ss.curve_n, ss.curve_power, color="#1D4ED8", linewidth=2.2, label="解析 Power (非中心 t)")
    # Overlay empirical Monte Carlo checkpoints
    mc_ns = [15, 30, 45, 64, 90]
    mc_ps = [stk.simulate_t_power(mode="two_sample", effect_size_d=0.5, n=nv, n_sim=2000, seed=42).metrics["empirical_power"] for nv in mc_ns]
    ax2.scatter(mc_ns, mc_ps, color="#DC2626", zorder=5, s=42, label="蒙特卡洛经验值 (B=2000)")
    ax2.axhline(0.80, color="#0F766E", linestyle="--", linewidth=1.2, label="目标效能 80% ($n=64$)")
    ax2.axvline(ss.required_n, color="#0F766E", linestyle=":", linewidth=1.3)
    ax2.set_ylim(0, 1.03)
    ax2.set_title("(b) 独立双样本 t 检验效能曲线 (d = 0.50, $\\alpha$ = 0.05)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("每组样本量 n")
    ax2.set_ylabel("检验效能 (1 - $\\beta$)")
    ax2.legend(frameon=False, fontsize=9)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.tight_layout()
    fig.savefig(ASSETS / "mc_type1_power.png", dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("Generated:", ASSETS / "ttest_rejection.png", ASSETS / "mc_type1_power.png")


if __name__ == "__main__":
    main()
