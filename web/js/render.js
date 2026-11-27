// XSS-safe result renderers for APA cards, KaTeX derivations, post-hoc, and robustness tables.

import { renderPlotlyChart } from "./charts.js";

export function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderKatex(tex) {
  if (window.katex) {
    try {
      return window.katex.renderToString(tex, { displayMode: true, throwOnError: false });
    } catch {
      return `<code>${escapeHtml(tex)}</code>`;
    }
  }
  return `<code>${escapeHtml(tex)}</code>`;
}

function fmtNum(v, digits = 4) {
  if (v === null || v === undefined) return "-";
  if (typeof v === "number") return v.toFixed(digits);
  return escapeHtml(v);
}

export function renderTestResult(container, res, { onExportPlot, onExportCard, onCopy }) {
  const pd = res.plot_data || {};
  const dfStr = Array.isArray(res.df)
    ? `(${res.df.map((d) => (Number.isInteger(d) ? d : d.toFixed(2))).join(", ")})`
    : res.df !== null && res.df !== undefined
      ? (Number.isInteger(res.df) ? String(res.df) : res.df.toFixed(2))
      : "-";

  const checksHtml = (res.assumptions?.checks || [])
    .map((c) => {
      const cls = c.passed === true ? "badge-ok" : c.passed === false ? "badge-fail" : "badge-skip";
      const icon = c.passed === true ? "✓" : c.passed === false ? "!" : "–";
      return `<span class="badge ${cls}" title="${escapeHtml(c.detail)}">${icon} ${escapeHtml(c.name)}</span>`;
    })
    .join("");

  const decisionBanner = res.assumptions
    ? `<div class="decision-banner">
        <div class="badge-row">${checksHtml}</div>
        <div><strong>方法选择：</strong>${escapeHtml(res.test_name)} — ${escapeHtml(res.assumptions.recommendation_reason)}</div>
      </div>`
    : `<div class="decision-banner"><strong>当前方法：</strong>${escapeHtml(res.test_name)}</div>`;

  const ciHtml =
    res.ci_low !== null && res.ci_low !== undefined
      ? `<div class="kpi-box"><span>${Math.round((res.ci_level || 0.95) * 100)}% 置信区间</span><strong>[${fmtNum(res.ci_low, 3)}, ${fmtNum(res.ci_high, 3)}]</strong></div>`
      : "";

  const esHtml =
    res.effect_size_name && res.effect_size !== null && res.effect_size !== undefined
      ? `<div class="kpi-box"><span>效应量 ${escapeHtml(res.effect_size_name)}</span><strong>${fmtNum(res.effect_size, 3)}</strong></div>`
      : "";

  const warningsHtml = (res.warnings || []).length
    ? `<div class="warn-box"><strong>防踩坑解读与提醒</strong><ul>${res.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>`
    : "";

  const postHocHtml = (res.post_hoc || []).length
    ? `<div class="card">
        <div class="card-head"><h2>事后多重比较 (${escapeHtml(res.post_hoc[0].method)})</h2></div>
        <div tabindex="0" role="region" aria-label="事后多重比较结果表" class="table-wrapper">
          <table class="data-table">
            <thead><tr><th>组对</th><th>差值</th><th>统计量</th><th>校正 p 值</th><th>显著性</th></tr></thead>
            <tbody>
              ${res.post_hoc
                .map(
                  (c) => `<tr>
                    <td>${escapeHtml(c.group1)} vs ${escapeHtml(c.group2)}</td>
                    <td>${fmtNum(c.diff, 3)}</td>
                    <td>${fmtNum(c.statistic, 3)}</td>
                    <td>${fmtNum(c.p_adj, 4)}</td>
                    <td><span class="badge ${c.reject_null ? "badge-fail" : "badge-skip"}">${escapeHtml(c.stars)}</span></td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>`
    : "";

  const robustnessHtml = res.robustness
    ? `<details>
        <summary>离群值稳健性对照（${escapeHtml(res.robustness.summary_note)}）</summary>
        <div style="margin-top:10px" tabindex="0" role="region" aria-label="离群值稳健性对照表" class="table-wrapper">
          <table class="data-table">
            <thead><tr><th>方案</th><th>方法</th><th>样本规模</th><th>统计量</th><th>p 值</th><th>结论</th><th>备注</th></tr></thead>
            <tbody>
              ${res.robustness.rows
                .map(
                  (r) => `<tr>
                    <td>${escapeHtml(r.label)}</td>
                    <td>${escapeHtml(r.method_name)}</td>
                    <td>${escapeHtml(r.n_summary || "-")}</td>
                    <td>${r.available ? fmtNum(r.statistic, 3) : "-"}</td>
                    <td>${r.available ? fmtNum(r.p_value, 4) : "-"}</td>
                    <td>${r.available ? (r.reject_null ? "拒绝 H₀" : "未拒绝") : "不可用"}</td>
                    <td>${escapeHtml(r.note || "")}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </details>`
    : "";

  const derivHtml = (res.derivations || []).length
    ? `<details>
        <summary>LaTeX 逐步推导与三线表源码（点击展开）</summary>
        <div style="margin-top:10px">
          ${res.derivations
            .map(
              (st) => `<div class="deriv-step">
                <div class="deriv-title">${escapeHtml(st.title)}</div>
                <div class="katex-line">${renderKatex(st.formula_latex)}</div>
                <div class="katex-line">${renderKatex(st.substituted_latex)}</div>
              </div>`
            )
            .join("")}
          ${res.latex_table ? `<div class="apa-head"><strong>LaTeX 三线表</strong><button type="button" class="btn btn-sm btn-outline" data-copy-tex>复制 LaTeX 表</button></div><pre class="code-box">${escapeHtml(res.latex_table)}</pre>` : ""}
        </div>
      </details>`
    : "";

  const chartTabs = [`<button type="button" class="btn btn-sm btn-outline active" data-chart="primary">主结果图</button>`];
  if (pd.rejection) chartTabs.push(`<button type="button" class="btn btn-sm btn-outline" data-chart="rejection">拒绝域图</button>`);
  if (Array.isArray(pd.qq) && pd.qq.length > 0) chartTabs.push(`<button type="button" class="btn btn-sm btn-outline" data-chart="qq">正态 Q-Q 图</button>`);

  container.innerHTML = `
    ${decisionBanner}
    <div class="card">
      <div class="kpi-grid">
        <div class="kpi-box"><span>${escapeHtml(res.statistic_name)} (df=${escapeHtml(dfStr)})</span><strong>${fmtNum(res.statistic, 4)}</strong></div>
        <div class="kpi-box ${res.reject_null ? "sig" : "ns"}"><span>p 值 (α=${res.alpha})</span><strong>${fmtNum(res.p_value, 4)}</strong></div>
        <div class="kpi-box ${res.reject_null ? "sig" : "ns"}"><span>检验结论</span><strong>${res.reject_null ? "拒绝 H₀ (显著)" : "未拒绝 H₀"}</strong></div>
        ${esHtml}
        ${ciHtml}
      </div>
      <div class="apa-box" style="margin-top:12px">
        <div class="apa-head">
          <strong>APA 规范结论句</strong>
          <div class="inline-pair">
            <button type="button" class="btn btn-sm btn-outline" data-apa-lang="zh">中文</button>
            <button type="button" class="btn btn-sm btn-outline" data-apa-lang="en">English</button>
            <button type="button" class="btn btn-sm btn-primary" data-copy-apa>复制结论</button>
          </div>
        </div>
        <p class="apa-text" data-apa-text>${escapeHtml(res.apa_zh)}</p>
      </div>
      <div style="margin-top:10px">${warningsHtml}</div>
    </div>

    <div class="card">
      <div class="chart-tabs">
        <div class="inline-pair">${chartTabs.join("")}</div>
        <div class="inline-pair">
          <button type="button" class="btn btn-sm btn-outline" data-export-plot="png">导出高清 PNG</button>
          <button type="button" class="btn btn-sm btn-outline" data-export-plot="svg">导出矢量 SVG</button>
        </div>
      </div>
      <div class="chart-stage" data-chart-stage></div>
    </div>

    ${postHocHtml}
    ${robustnessHtml}
    ${derivHtml}

    <div class="export-bar">
      <button type="button" class="btn btn-sm btn-outline" data-export-card="html">下载单页 HTML 卡片</button>
      <button type="button" class="btn btn-sm btn-outline" data-export-card="markdown">下载 Markdown 作业附录</button>
    </div>
  `;

  let activeChart = "primary";
  let activeLang = "zh";
  const stage = container.querySelector("[data-chart-stage]");
  renderPlotlyChart(stage, res, activeChart);

  container.querySelectorAll("[data-chart]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeChart = btn.dataset.chart;
      renderPlotlyChart(stage, res, activeChart);
    });
  });

  const apaEl = container.querySelector("[data-apa-text]");
  container.querySelectorAll("[data-apa-lang]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeLang = btn.dataset.apaLang;
      apaEl.textContent = activeLang === "zh" ? res.apa_zh : res.apa_en;
    });
  });

  container.querySelector("[data-copy-apa]")?.addEventListener("click", () => {
    onCopy(activeLang === "zh" ? res.apa_zh : res.apa_en, "已复制 APA 结论句");
  });
  container.querySelector("[data-copy-tex]")?.addEventListener("click", () => {
    onCopy(res.latex_table, "已复制 LaTeX 三线表");
  });
  container.querySelectorAll("[data-export-plot]").forEach((btn) => {
    btn.addEventListener("click", () => onExportPlot(res, activeChart, btn.dataset.exportPlot));
  });
  container.querySelectorAll("[data-export-card]").forEach((btn) => {
    btn.addEventListener("click", () => onExportCard(res, btn.dataset.exportCard));
  });
}

export function renderBootstrapResult(container, res, { onExportPlot, onExportCard, onCopy }) {
  const pct = Math.round((res.confidence_level || 0.95) * 100);
  const anaHtml =
    res.analytical_ci_low !== null && res.analytical_ci_low !== undefined
      ? `<div class="kpi-box"><span>${escapeHtml(res.analytical_ci_name || "解析 CI")}</span><strong>[${fmtNum(res.analytical_ci_low, 3)}, ${fmtNum(res.analytical_ci_high, 3)}]</strong></div>`
      : "";

  const derivHtml = (res.derivations || [])
    .map(
      (st) => `<div class="deriv-step"><div class="deriv-title">${escapeHtml(st.title)}</div><div class="katex-line">${renderKatex(st.formula_latex)}</div><div class="katex-line">${renderKatex(st.substituted_latex)}</div></div>`
    )
    .join("");

  container.innerHTML = `
    <div class="card">
      <div class="kpi-grid">
        <div class="kpi-box"><span>样本估计 (${escapeHtml(res.statistic_name)})</span><strong>${fmtNum(res.observed, 4)}</strong></div>
        <div class="kpi-box"><span>Bootstrap SE / 偏差</span><strong>${fmtNum(res.boot_se, 4)} / ${fmtNum(res.bias, 4)}</strong></div>
        <div class="kpi-box sig"><span>${pct}% Bootstrap CI (${escapeHtml(res.ci_method_used.toUpperCase())})</span><strong>[${fmtNum(res.ci_low, 3)}, ${fmtNum(res.ci_high, 3)}]</strong></div>
        ${anaHtml}
      </div>
      <div class="apa-box" style="margin-top:12px">
        <div class="apa-head"><strong>规范估计结论</strong><button type="button" class="btn btn-sm btn-primary" data-copy-apa>复制中文结论</button></div>
        <p class="apa-text">${escapeHtml(res.apa_zh)}</p>
      </div>
      <div class="warn-box" style="margin-top:10px"><ul>${(res.warnings || []).map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>
    </div>
    <div class="card">
      <div class="chart-tabs">
        <strong>Bootstrap 重抽样分布 (B = ${res.n_boot}, seed = ${escapeHtml(res.seed)})</strong>
        <div class="inline-pair">
          <button type="button" class="btn btn-sm btn-outline" data-export-plot="png">导出 PNG</button>
          <button type="button" class="btn btn-sm btn-outline" data-export-plot="svg">导出 SVG</button>
        </div>
      </div>
      <div class="chart-stage" data-chart-stage></div>
    </div>
    <details><summary>Bootstrap 推导步骤与 LaTeX 表格</summary><div style="margin-top:10px">${derivHtml}<pre class="code-box">${escapeHtml(res.latex_table)}</pre></div></details>
    <div class="export-bar">
      <button type="button" class="btn btn-sm btn-outline" data-export-card="html">下载 HTML 卡片</button>
      <button type="button" class="btn btn-sm btn-outline" data-export-card="markdown">下载 Markdown 附录</button>
    </div>
  `;

  renderPlotlyChart(container.querySelector("[data-chart-stage]"), res, "primary");
  container.querySelector("[data-copy-apa]")?.addEventListener("click", () => onCopy(res.apa_zh, "已复制 Bootstrap 结论"));
  container.querySelectorAll("[data-export-plot]").forEach((btn) => {
    btn.addEventListener("click", () => onExportPlot(res, "primary", btn.dataset.exportPlot));
  });
  container.querySelectorAll("[data-export-card]").forEach((btn) => {
    btn.addEventListener("click", () => onExportCard(res, btn.dataset.exportCard));
  });
}

const METRIC_META = {
  nominal_alpha: { label: "名义显著性 α", pct: true },
  empirical_type1_rate: { label: "经验第一类错误率", pct: true },
  false_positives: { label: "假阳性次数", pct: false },
  n_sim: { label: "模拟总次数", pct: false },
  median_p: { label: "p 值中位数", pct: false, digits: 4 },
  nominal_confidence: { label: "名义置信水平", pct: true },
  coverage_rate: { label: "经验区间覆盖率", pct: true },
  covered_count: { label: "命中真值次数", pct: false },
  missed_count: { label: "未命中次数", pct: false },
  avg_width: { label: "平均区间宽度", pct: false, digits: 3 },
  empirical_power: { label: "经验检验效能", pct: true },
  analytical_power: { label: "解析检验效能", pct: true },
  type2_error_beta: { label: "第二类错误率 β", pct: true },
  detected_count: { label: "成功检出次数", pct: false },
};

export function renderSimulationResult(container, res, { onExportPlot }) {
  const isPowerCurve = res.required_n !== undefined;
  let kpis = "";
  if (isPowerCurve) {
    kpis = `
      <div class="kpi-box sig"><span>每组所需最小样本量 n</span><strong>${res.required_n}</strong></div>
      <div class="kpi-box"><span>总样本量 N</span><strong>${res.total_n}</strong></div>
      <div class="kpi-box ns"><span>实际达到效能</span><strong>${(res.achieved_power * 100).toFixed(2)}%</strong></div>
      <div class="kpi-box"><span>设定效应量 d / α</span><strong>${res.effect_size_d} / ${res.alpha}</strong></div>
    `;
  } else {
    kpis = Object.entries(res.metrics || {})
      .map(([k, v]) => {
        const meta = METRIC_META[k] || { label: k, pct: false, digits: 4 };
        let disp;
        if (typeof v === "number") {
          if (meta.pct) disp = `${(v * 100).toFixed(2)}%`;
          else if (Number.isInteger(v) && !meta.digits) disp = String(v);
          else disp = v.toFixed(meta.digits ?? 3);
        } else {
          disp = escapeHtml(v);
        }
        return `<div class="kpi-box"><span>${escapeHtml(meta.label)}</span><strong>${disp}</strong></div>`;
      })
      .join("");
  }

  const formulaHtml = res.formula_latex ? `<div class="katex-line" style="margin-top:8px">${renderKatex(res.formula_latex)}</div>` : "";
  const warnHtml = (res.warnings || []).length
    ? `<div class="warn-box" style="margin-top:10px"><ul>${res.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("")}</ul></div>`
    : "";

  container.innerHTML = `
    <div class="card">
      <div class="kpi-grid">${kpis}</div>
      <p style="margin:12px 0 0">${escapeHtml(res.interpretation)}</p>
      ${formulaHtml}
      ${warnHtml}
    </div>
    <div class="card">
      <div class="chart-tabs">
        <strong>${escapeHtml(res.title || "样本量与检验效能曲线")}</strong>
        <div class="inline-pair">
          <button type="button" class="btn btn-sm btn-outline" data-export-plot="png">导出 PNG</button>
          <button type="button" class="btn btn-sm btn-outline" data-export-plot="svg">导出 SVG</button>
        </div>
      </div>
      <div class="chart-stage" data-chart-stage></div>
    </div>
  `;

  renderPlotlyChart(container.querySelector("[data-chart-stage]"), res, "primary");
  container.querySelectorAll("[data-export-plot]").forEach((btn) => {
    btn.addEventListener("click", () => onExportPlot(res, "primary", btn.dataset.exportPlot));
  });
}
