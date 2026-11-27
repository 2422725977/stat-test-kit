// Client-side Plotly.js chart renderers (offloading interactive plotting to browser).

const PALETTE = ["#1d4ed8", "#0f766e", "#b45309", "#7c3aed", "#be123c", "#0369a1", "#4d7c0f", "#9a3412"];

const BASE_LAYOUT = {
  margin: { t: 42, r: 20, b: 48, l: 54 },
  paper_bgcolor: "#ffffff",
  plot_bgcolor: "#ffffff",
  font: { family: "-apple-system, BlinkMacSystemFont, PingFang SC, sans-serif", size: 12, color: "#0f172a" },
  hovermode: "closest",
};

const PLOT_CONFIG = { responsive: true, displaylogo: false };

export function renderPlotlyChart(container, result, chartKind = "primary") {
  if (!window.Plotly || !container) return;
  const pd = result.plot_data || {};

  if (chartKind === "rejection" && pd.rejection) {
    drawRejection(container, pd.rejection, `${result.test_name || ""} — 拒绝域定位`);
    return;
  }
  if (chartKind === "qq" && Array.isArray(pd.qq) && pd.qq.length > 0) {
    drawQQ(container, pd.qq);
    return;
  }

  switch (pd.kind) {
    case "t_test":
    case "anova":
      drawGroups(container, pd, result.test_name || "分组分布对比");
      break;
    case "chi_square":
      drawChiSquare(container, pd, result.test_name || "卡方检验可视化");
      break;
    case "bootstrap":
      drawBootstrap(container, pd);
      break;
    case "type1_error":
      drawType1(container, pd);
      break;
    case "ci_coverage":
      drawCICoverage(container, pd);
      break;
    case "power":
      drawPowerCurve(container, pd);
      break;
    case "empirical_power":
      drawEmpiricalPower(container, pd);
      break;
    default:
      container.textContent = "暂无可绘制图表";
  }
}

function drawRejection(el, rej, title) {
  const xs = rej.x;
  const ys = rej.y;
  const traces = [
    { x: xs, y: ys, type: "scatter", mode: "lines", name: "零假设分布 H₀", line: { color: "#1e293b", width: 2 } },
  ];
  if (rej.crit_low !== null && rej.crit_low !== undefined) {
    const lx = []; const ly = [];
    xs.forEach((v, i) => { if (v <= rej.crit_low) { lx.push(v); ly.push(ys[i]); } });
    traces.push({ x: lx, y: ly, type: "scatter", mode: "lines", fill: "tozeroy", name: "左侧拒绝域", line: { color: "rgba(220,38,38,0.6)" }, fillcolor: "rgba(239,68,68,0.32)" });
  }
  if (rej.crit_high !== null && rej.crit_high !== undefined) {
    const rx = []; const ry = [];
    xs.forEach((v, i) => { if (v >= rej.crit_high) { rx.push(v); ry.push(ys[i]); } });
    traces.push({ x: rx, y: ry, type: "scatter", mode: "lines", fill: "tozeroy", name: "右侧拒绝域", line: { color: "rgba(220,38,38,0.6)" }, fillcolor: "rgba(239,68,68,0.32)" });
  }

  const ymax = Math.max(...ys, 0.1) * 1.08;
  const shapes = [
    { type: "line", x0: rej.observed, x1: rej.observed, y0: 0, y1: ymax, line: { color: "#1d4ed8", width: 2.5 } },
  ];
  const annotations = [
    { x: rej.observed, y: ymax * 0.96, text: `观测值 = ${rej.observed.toFixed(3)}`, showarrow: true, arrowhead: 2, font: { color: "#1d4ed8", size: 12 } },
  ];

  window.Plotly.newPlot(el, traces, {
    ...BASE_LAYOUT,
    title: { text: title, font: { size: 14 } },
    xaxis: { title: "统计量" },
    yaxis: { title: "概率密度" },
    shapes,
    annotations,
  }, PLOT_CONFIG);
}

function drawQQ(el, qqList) {
  const traces = [];
  qqList.forEach((qq, i) => {
    const color = PALETTE[i % PALETTE.length];
    traces.push({
      x: qq.theoretical, y: qq.observed, mode: "markers", type: "scatter",
      name: qq.label, marker: { color, size: 7, opacity: 0.8 },
    });
    traces.push({
      x: qq.theoretical, y: qq.line_y, mode: "lines", type: "scatter",
      name: `${qq.label} 正态参考线`, line: { color, dash: "dash", width: 1.4 }, showlegend: false,
    });
  });
  window.Plotly.newPlot(el, traces, {
    ...BASE_LAYOUT,
    title: { text: "正态 Q-Q 诊断图", font: { size: 14 } },
    xaxis: { title: "理论正态分位数" },
    yaxis: { title: "样本观测分位数" },
  }, PLOT_CONFIG);
}

function drawGroups(el, pd, title) {
  const groups = pd.groups || [];
  const hasRaw = groups.every((g) => Array.isArray(g.values) && g.values.length > 0);
  let traces;
  if (hasRaw) {
    traces = groups.map((g, i) => ({
      y: g.values,
      type: "box",
      name: g.name,
      boxpoints: "all",
      jitter: 0.3,
      pointpos: -1.5,
      marker: { color: PALETTE[i % PALETTE.length], size: 6, opacity: 0.75 },
    }));
  } else {
    traces = [{
      x: groups.map((g) => g.name),
      y: groups.map((g) => g.mean),
      error_y: { type: "data", array: groups.map((g) => g.sd || 0), visible: true },
      type: "bar",
      marker: { color: groups.map((_, i) => PALETTE[i % PALETTE.length]) },
      name: "均值 ± 标准差",
    }];
  }

  const shapes = [];
  if (pd.mu0 !== undefined && pd.mu0 !== null) {
    shapes.push({
      type: "line", xref: "paper", x0: 0, x1: 1, y0: pd.mu0, y1: pd.mu0,
      line: { color: "#dc2626", dash: "dash", width: 1.8 },
    });
  }

  window.Plotly.newPlot(el, traces, {
    ...BASE_LAYOUT,
    title: { text: title, font: { size: 14 } },
    yaxis: { title: "观测值" },
    shapes,
  }, PLOT_CONFIG);
}

function drawChiSquare(el, pd, title) {
  if (pd.mode === "gof") {
    window.Plotly.newPlot(el, [
      { x: pd.categories, y: pd.observed, name: "观测频数 O", type: "bar", marker: { color: "#1d4ed8" } },
      { x: pd.categories, y: pd.expected, name: "期望频数 E", type: "bar", marker: { color: "#94a3b8" } },
    ], {
      ...BASE_LAYOUT,
      barmode: "group",
      title: { text: title, font: { size: 14 } },
      yaxis: { title: "频数" },
    }, PLOT_CONFIG);
    return;
  }

  // Grouped observed vs expected bar per row (available in plotly-basic without heatmap bundle bloat)
  const traces = pd.col_labels.map((col, j) => ({
    x: pd.row_labels,
    y: pd.observed.map((row) => row[j]),
    customdata: pd.std_residuals.map((row, i) => [pd.expected[i][j], row[j]]),
    hovertemplate: "%{x} / " + col + "<br>观测 O=%{y}<br>期望 E=%{customdata[0]:.2f}<br>标准化残差 z=%{customdata[1]:+.2f}<extra></extra>",
    name: col,
    type: "bar",
    marker: { color: PALETTE[j % PALETTE.length] },
  }));

  window.Plotly.newPlot(el, traces, {
    ...BASE_LAYOUT,
    barmode: "group",
    title: { text: `${title}（悬停查看期望频数与标准化残差）`, font: { size: 14 } },
    yaxis: { title: "频数" },
  }, PLOT_CONFIG);
}

function drawBootstrap(el, pd) {
  const h = pd.histogram;
  const ymax = Math.max(...h.counts, 1) * 1.1;
  window.Plotly.newPlot(el, [{
    x: h.bin_centers,
    y: h.counts,
    type: "bar",
    marker: { color: "rgba(15, 118, 110, 0.72)" },
    name: "重抽样分布",
  }], {
    ...BASE_LAYOUT,
    title: { text: `Bootstrap 经验分布与 ${Math.round(pd.confidence_level * 100)}% 置信区间`, font: { size: 14 } },
    xaxis: { title: pd.statistic_name },
    yaxis: { title: "频数" },
    shapes: [
      { type: "line", x0: pd.observed, x1: pd.observed, y0: 0, y1: ymax, line: { color: "#0f172a", width: 2.2 } },
      { type: "line", x0: pd.ci_low, x1: pd.ci_low, y0: 0, y1: ymax, line: { color: "#dc2626", dash: "dash", width: 1.8 } },
      { type: "line", x0: pd.ci_high, x1: pd.ci_high, y0: 0, y1: ymax, line: { color: "#dc2626", dash: "dash", width: 1.8 } },
    ],
  }, PLOT_CONFIG);
}

function drawType1(el, pd) {
  const colors = pd.bin_centers.map((c) => (c < pd.alpha ? "#dc2626" : "#2563eb"));
  window.Plotly.newPlot(el, [{
    x: pd.bin_centers, y: pd.counts, type: "bar", marker: { color: colors }, name: "模拟 p 值频数",
  }], {
    ...BASE_LAYOUT,
    title: { text: `H₀ 下 p 值分布（红色为假阳性区域，经验 α = ${(pd.empirical_rate * 100).toFixed(2)}%）`, font: { size: 14 } },
    xaxis: { title: "p 值", range: [0, 1] },
    yaxis: { title: "次数" },
    shapes: [{
      type: "line", xref: "paper", x0: 0, x1: 1,
      y0: pd.expected_uniform_count, y1: pd.expected_uniform_count,
      line: { color: "#0f172a", dash: "dash", width: 1.6 },
    }],
  }, PLOT_CONFIG);
}

function drawCICoverage(el, pd) {
  const covX = []; const covY = [];
  const missX = []; const missY = [];
  for (const it of pd.intervals) {
    if (it.covered) {
      covX.push(it.low, it.high, null);
      covY.push(it.index, it.index, null);
    } else {
      missX.push(it.low, it.high, null);
      missY.push(it.index, it.index, null);
    }
  }
  window.Plotly.newPlot(el, [
    { x: covX, y: covY, mode: "lines", type: "scatter", name: "命中真值", line: { color: "#2563eb", width: 1.6 } },
    { x: missX, y: missY, mode: "lines", type: "scatter", name: "未命中真值", line: { color: "#dc2626", width: 2.0 } },
  ], {
    ...BASE_LAYOUT,
    height: 440,
    title: { text: `前 ${pd.intervals.length} 次抽样置信区间（总覆盖率 ${(pd.coverage_rate * 100).toFixed(2)}%）`, font: { size: 14 } },
    xaxis: { title: "区间范围" },
    yaxis: { title: "抽样序号" },
    shapes: [{
      type: "line", x0: pd.true_mean, x1: pd.true_mean, y0: 0, y1: pd.intervals.length + 1,
      line: { color: "#0f172a", dash: "dash", width: 1.8 },
    }],
  }, PLOT_CONFIG);
}

function drawPowerCurve(el, pd) {
  window.Plotly.newPlot(el, [{
    x: pd.curve_n, y: pd.curve_power, mode: "lines+markers", type: "scatter",
    name: "解析检验效能", line: { color: "#1d4ed8", width: 2.4 },
  }], {
    ...BASE_LAYOUT,
    title: { text: `样本量与检验效能曲线（所需每组最小 n = ${pd.required_n}）`, font: { size: 14 } },
    xaxis: { title: "每组样本量 n" },
    yaxis: { title: "检验效能 (1 - β)", range: [0, 1.03] },
    shapes: [
      { type: "line", xref: "paper", x0: 0, x1: 1, y0: pd.target_power, y1: pd.target_power, line: { color: "#dc2626", dash: "dash" } },
      { type: "line", yref: "paper", y0: 0, y1: 1, x0: pd.required_n, x1: pd.required_n, line: { color: "#0f766e", dash: "dot" } },
    ],
  }, PLOT_CONFIG);
}

function drawEmpiricalPower(el, pd) {
  const ymax = Math.max(...pd.t_counts, 1) * 1.1;
  const shapes = [];
  if (pd.alternative === "two-sided") {
    shapes.push({ type: "line", x0: pd.crit, x1: pd.crit, y0: 0, y1: ymax, line: { color: "#dc2626", dash: "dash" } });
    shapes.push({ type: "line", x0: -pd.crit, x1: -pd.crit, y0: 0, y1: ymax, line: { color: "#dc2626", dash: "dash" } });
  } else {
    shapes.push({ type: "line", x0: pd.crit, x1: pd.crit, y0: 0, y1: ymax, line: { color: "#dc2626", dash: "dash" } });
  }
  window.Plotly.newPlot(el, [{
    x: pd.t_bin_centers, y: pd.t_counts, type: "bar", marker: { color: "#1d4ed8" }, name: "模拟 t 分布",
  }], {
    ...BASE_LAYOUT,
    title: { text: `经验效能 ${(pd.empirical_power * 100).toFixed(2)}% vs 解析效能 ${(pd.analytical_power * 100).toFixed(2)}%`, font: { size: 14 } },
    xaxis: { title: "模拟 t 统计量" },
    yaxis: { title: "频数" },
    shapes,
  }, PLOT_CONFIG);
}
