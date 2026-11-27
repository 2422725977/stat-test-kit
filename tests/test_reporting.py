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

    # Also test ANOVA + simulation plots leave zero open figures
    anova_res = to_clean_dict(stk.run_oneway_anova({"A": [1, 2, 3, 2], "B": [5, 6, 7, 6], "C": [1, 3, 2, 2]}))
    assert stk.render_plot_bytes(anova_res, chart_kind="primary", fmt="png").startswith(b"\x89PNG\r\n\x1a\n")
    sim_res = to_clean_dict(stk.simulate_type1_error(n=20, n_sim=400, seed=42))
    assert stk.render_plot_bytes(sim_res, chart_kind="primary", fmt="png").startswith(b"\x89PNG\r\n\x1a\n")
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
