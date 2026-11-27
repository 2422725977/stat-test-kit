import { apiRequest, configureApiCallbacks } from "./api.js";
import {
  escapeHtml,
  renderBootstrapResult,
  renderSimulationResult,
  renderTestResult,
} from "./render.js";

const state = {
  examples: [],
  quota: null,
  authenticated: false,
  email: null,
  pendingAuthResolve: null,
  chiRows: 2,
  chiCols: 2,
};

const $ = (sel) => document.querySelector(sel);

function showToast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => { el.hidden = true; }, 3200);
}

async function copyText(text, successMsg = "已复制到剪贴板") {
  try {
    await navigator.clipboard.writeText(text);
    showToast(successMsg);
  } catch {
    showToast("复制失败，请手动选中复制");
  }
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

async function handleExportPlot(result, chartKind, fmt) {
  try {
    const { blob } = await apiRequest("/api/v1/export/plot", {
      method: "POST",
      body: { result, chart_kind: chartKind, format: fmt },
      responseType: "blob",
    });
    downloadBlob(blob, `stat-test-kit-${chartKind}.${fmt}`);
    showToast(`已导出 ${fmt.toUpperCase()} 高清图`);
  } catch (err) {
    showToast(err.message);
  }
}

async function handleExportCard(result, fmt) {
  try {
    const { blob } = await apiRequest("/api/v1/export/card", {
      method: "POST",
      body: { result, format: fmt, title: result.test_name || "统计检验报告卡片" },
      responseType: "blob",
    });
    downloadBlob(blob, fmt === "markdown" ? "stat-test-kit-report.md" : "stat-test-kit-card.html");
    showToast("导出成功");
  } catch (err) {
    showToast(err.message);
  }
}

// --- Quota & Auth Dialog ---
function updateQuotaPill(info) {
  if (!info) return;
  const q = info.quota || info;
  const pill = $("#quota-pill");
  const role = state.authenticated ? state.email : "游客";
  pill.textContent = `${role} · 剩余 检验 ${q.light_remaining}/${q.light_limit} · 模拟 ${q.heavy_remaining}/${q.heavy_limit}`;
  $("#account-btn").textContent = state.authenticated ? "账户与 API Key" : "邮箱登录 / API Key";
}

async function refreshQuota() {
  try {
    const data = await apiRequest("/api/v1/quota");
    state.authenticated = data.authenticated;
    state.email = data.email;
    state.quota = data.quota;
    updateQuotaPill(data);
    updateAuthDialogView();
  } catch {
    $("#quota-pill").textContent = "配额服务连接失败";
  }
}

function showAuthAlert(msg, ok = false) {
  const el = $("#auth-alert");
  if (!msg) { el.hidden = true; return; }
  el.textContent = msg;
  el.className = ok ? "inline-alert ok" : "inline-alert";
  el.hidden = false;
}

function updateAuthDialogView() {
  $("#auth-guest-view").hidden = state.authenticated;
  $("#auth-user-view").hidden = !state.authenticated;
  if (state.authenticated) {
    $("#auth-user-email").textContent = state.email || "";
    if (state.quota) {
      $("#auth-user-quota").textContent = `今日剩余：基础检验 ${state.quota.light_remaining}/${state.quota.light_limit} · 重计算模拟 ${state.quota.heavy_remaining}/${state.quota.heavy_limit}`;
    }
    const baseUrl = window.location.origin;
    $("#api-snippet").textContent = `# curl 示例\ncurl -X POST ${baseUrl}/api/v1/tests/t-test \\\n  -H "Authorization: Bearer <你的 stk_live_... 密钥>" \\\n  -H "Content-Type: application/json" \\\n  -d '{"mode":"two_sample","group1":[84,88,91,79,86],"group2":[76,78,81,74,79]}'\n\n# Python 示例\nimport requests\nr = requests.post("${baseUrl}/api/v1/tests/t-test",\n  headers={"Authorization": "Bearer <你的密钥>"},\n  json={"mode": "two_sample", "group1": [84,88,91,79,86], "group2": [76,78,81,74,79]})\nprint(r.json()["apa_zh"])`;
  }
}

async function loadApiKeys() {
  if (!state.authenticated) return;
  const data = await apiRequest("/api/v1/auth/api-keys");
  const tbody = $("#api-keys-tbody");
  if (!data.keys.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="muted">暂无 API Key，点击上方生成后可用于脚本/云端调用。</td></tr>`;
    return;
  }
  tbody.innerHTML = data.keys
    .map(
      (k) => `<tr>
        <td>${escapeHtml(k.name)}</td>
        <td><code>${escapeHtml(k.key_prefix)}...</code></td>
        <td>${k.revoked_at ? '<span class="badge badge-skip">已吊销</span>' : '<span class="badge badge-ok">有效</span>'}</td>
        <td>${k.revoked_at ? "-" : `<button type="button" class="btn btn-sm btn-danger" data-revoke-id="${k.id}">吊销</button>`}</td>
      </tr>`
    )
    .join("");
  tbody.querySelectorAll("[data-revoke-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await apiRequest(`/api/v1/auth/api-keys/${btn.dataset.revokeId}`, { method: "DELETE" });
        showToast("密钥已吊销");
        await loadApiKeys();
      } catch (err) {
        showAuthAlert(err.message);
      }
    });
  });
}

function openAuthDialog(reasonMsg = "") {
  showAuthAlert(reasonMsg, false);
  $("#new-key-reveal").hidden = true;
  updateAuthDialogView();
  if (state.authenticated) loadApiKeys();
  const dialog = $("#auth-dialog");
  if (!dialog.open) dialog.showModal();
}

// Progressive fallback for light-dismiss where <dialog closedby> is unsupported (modern-web-guidance: dialog)
function setupDialogCloseBehavior() {
  const dialog = $("#auth-dialog");
  dialog.addEventListener("close", () => {
    dialog.returnValue = "";
    if (state.pendingAuthResolve) {
      const res = state.pendingAuthResolve;
      state.pendingAuthResolve = null;
      res(false);
    }
  });
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", (e) => { pressedOutside = outside(e); });
    dialog.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e)) dialog.close(); });
  }
}

// --- Workspace Tabs ---
function switchTab(tabId) {
  document.querySelectorAll(".nav-tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  document.querySelectorAll(".workspace-panel").forEach((p) => p.classList.toggle("active", p.id === `panel-${tabId}`));
}

// --- Module 1: t-Test ---
function syncTModeUI() {
  const mode = $("#t-mode").value;
  const isSummary = mode.startsWith("summary_");
  $("#t-raw-inputs").hidden = isSummary;
  $("#t-summary-inputs").hidden = !isSummary;
  $("#t-mu0-wrap").hidden = mode !== "one_sample";
  $("#t-name2-wrap").hidden = mode === "one_sample";
  $("#t-text2-wrap").hidden = mode === "one_sample";
  $("#t-summary-g2").hidden = mode === "summary_one_sample";
  $("#t-s-mu0-wrap").hidden = mode !== "summary_one_sample";
  $("#t-s-eq-wrap").hidden = mode === "summary_one_sample";
}

function bindParsePreview(textareaSel, hintSel) {
  let timer = null;
  $(textareaSel).addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const text = $(textareaSel).value.trim();
      if (!text) { $(hintSel).textContent = ""; return; }
      try {
        const res = await apiRequest("/api/v1/tests/parse-preview", { method: "POST", body: { text } });
        $(hintSel).textContent = `识别有效数值 ${res.n} 个` + (res.ignored_count ? `（已忽略 ${res.ignored_count} 项非数值：${res.ignored_sample.join(", ")}）` : "");
      } catch (err) {
        $(hintSel).textContent = err.message;
      }
    }, 260);
  });
}

async function runTTest() {
  const mode = $("#t-mode").value;
  const body = {
    mode,
    alpha: Number($("#t-alpha").value),
    alternative: $("#t-alt").value,
    method: $("#t-method").value,
    name1: $("#t-name1").value.trim() || "组 A",
    name2: $("#t-name2").value.trim() || "组 B",
  };
  if (mode.startsWith("summary_")) {
    body.n1 = Number($("#t-s-n1").value);
    body.mean1 = Number($("#t-s-m1").value);
    body.sd1 = Number($("#t-s-sd1").value);
    if (mode === "summary_one_sample") {
      body.mu0 = Number($("#t-s-mu0").value);
    } else {
      body.n2 = Number($("#t-s-n2").value);
      body.mean2 = Number($("#t-s-m2").value);
      body.sd2 = Number($("#t-s-sd2").value);
      body.equal_var = $("#t-s-eq").checked;
    }
  } else {
    body.text1 = $("#t-text1").value;
    if (mode === "one_sample") body.mu0 = Number($("#t-mu0").value);
    else body.text2 = $("#t-text2").value;
  }

  try {
    const res = await apiRequest("/api/v1/tests/t-test", { method: "POST", body });
    renderTestResult($("#result-t_test"), res, {
      onExportPlot: handleExportPlot,
      onExportCard: handleExportCard,
      onCopy: copyText,
    });
  } catch (err) {
    showToast(err.message);
  }
}

// --- Module 2: Chi-Square ---
function captureChiGridState() {
  const rLabels = [...document.querySelectorAll("[data-row-label]")].map((el) => el.value);
  const cLabels = [...document.querySelectorAll("[data-col-label]")].map((el) => el.value);
  const values = [];
  for (let i = 0; i < state.chiRows; i++) {
    const row = [];
    for (let j = 0; j < state.chiCols; j++) {
      const cell = document.querySelector(`[data-cell="${i}-${j}"]`);
      row.push(cell ? cell.value : "");
    }
    values.push(row);
  }
  return { values, rLabels, cLabels };
}

function resizeChiGrid(newRows, newCols) {
  const prev = captureChiGridState();
  renderChiGrid(newRows, newCols, prev.values, prev.rLabels, prev.cLabels);
}

function renderChiGrid(rows, cols, values = null, rLabels = null, cLabels = null) {
  state.chiRows = rows;
  state.chiCols = cols;
  const table = $("#chi-grid");
  let thead = `<thead><tr><th>行 \\ 列</th>`;
  for (let j = 0; j < cols; j++) {
    const cl = cLabels?.[j] ?? `列 ${j + 1}`;
    thead += `<th><input type="text" data-col-label="${j}" value="${escapeHtml(cl)}"></th>`;
  }
  thead += `</tr></thead>`;

  let tbody = "<tbody>";
  for (let i = 0; i < rows; i++) {
    const rl = rLabels?.[i] ?? `行 ${i + 1}`;
    tbody += `<tr><th><input type="text" data-row-label="${i}" value="${escapeHtml(rl)}"></th>`;
    for (let j = 0; j < cols; j++) {
      const v = values?.[i]?.[j] ?? (i === j ? 20 : 12);
      tbody += `<td><input type="number" min="0" step="1" data-cell="${i}-${j}" value="${v}"></td>`;
    }
    tbody += "</tr>";
  }
  tbody += "</tbody>";
  table.innerHTML = thead + tbody;
}

async function runChiSquare() {
  const mode = $("#chi-mode").value;
  const alpha = Number($("#chi-alpha").value);
  let body;
  if (mode === "gof") {
    const probsRaw = $("#chi-gof-probs").value.trim();
    const labelsRaw = $("#chi-gof-labels").value.trim();
    body = {
      mode: "gof",
      observed: $("#chi-gof-obs").value,
      expected_probs: probsRaw ? probsRaw.split(/[\s,，;]+/).filter(Boolean).map(Number) : null,
      category_labels: labelsRaw ? labelsRaw.split(/[,，;]+/).map((s) => s.trim()).filter(Boolean) : null,
      alpha,
    };
  } else {
    const pasted = $("#chi-paste").value.trim();
    const row_labels = [...document.querySelectorAll("[data-row-label]")].map((el) => el.value.trim() || "行");
    const col_labels = [...document.querySelectorAll("[data-col-label]")].map((el) => el.value.trim() || "列");
    let observed;
    if (pasted) {
      observed = pasted;
    } else {
      observed = [];
      for (let i = 0; i < state.chiRows; i++) {
        const row = [];
        for (let j = 0; j < state.chiCols; j++) {
          row.push(Number(document.querySelector(`[data-cell="${i}-${j}"]`).value));
        }
        observed.push(row);
      }
    }
    body = {
      mode: "independence",
      observed,
      row_labels: pasted ? null : row_labels,
      col_labels: pasted ? null : col_labels,
      alpha,
      yates: $("#chi-yates").checked,
      method: $("#chi-method").value,
    };
  }

  try {
    const res = await apiRequest("/api/v1/tests/chi-square", { method: "POST", body });
    renderTestResult($("#result-chi_square"), res, {
      onExportPlot: handleExportPlot,
      onExportCard: handleExportCard,
      onCopy: copyText,
    });
  } catch (err) {
    showToast(err.message);
  }
}

// --- Module 3: ANOVA ---
function addAnovaGroup(name = "", text = "") {
  const cont = $("#anova-groups-container");
  const idx = cont.children.length + 1;
  if (idx > 10) { showToast("最多支持 10 个分组"); return; }
  const div = document.createElement("div");
  div.className = "anova-group-item";
  div.innerHTML = `
    <div class="anova-group-head">
      <input type="text" class="anova-g-name" value="${escapeHtml(name || `组 ${idx}`)}" maxlength="32">
      <button type="button" class="btn btn-sm btn-outline anova-g-del">删除</button>
    </div>
    <textarea class="anova-g-text" rows="2" placeholder="粘贴该组观测值...">${escapeHtml(text)}</textarea>
  `;
  div.querySelector(".anova-g-del").addEventListener("click", () => {
    if (cont.children.length <= 3) { showToast("ANOVA 至少需要保留 3 个分组"); return; }
    div.remove();
  });
  cont.appendChild(div);
}

async function runAnova() {
  const groups_text = {};
  document.querySelectorAll(".anova-group-item").forEach((el, i) => {
    const name = el.querySelector(".anova-g-name").value.trim() || `组 ${i + 1}`;
    groups_text[name] = el.querySelector(".anova-g-text").value;
  });
  try {
    const res = await apiRequest("/api/v1/tests/anova", {
      method: "POST",
      body: {
        groups_text,
        alpha: Number($("#anova-alpha").value),
        method: $("#anova-method").value,
        run_post_hoc: $("#anova-posthoc").value,
      },
    });
    renderTestResult($("#result-anova"), res, {
      onExportPlot: handleExportPlot,
      onExportCard: handleExportCard,
      onCopy: copyText,
    });
  } catch (err) {
    showToast(err.message);
  }
}

// --- Module 4: Bootstrap ---
function syncBootUI() {
  const s = $("#boot-stat").value;
  $("#boot-raw-box").hidden = s === "proportion";
  $("#boot-prop-box").hidden = s !== "proportion";
  $("#boot-text2-wrap").hidden = s !== "mean_diff";
}

async function runBootstrap() {
  const statistic = $("#boot-stat").value;
  const body = {
    statistic,
    ci_method: $("#boot-method").value,
    confidence_level: Number($("#boot-conf").value),
    n_boot: Number($("#boot-n").value),
    seed: Number($("#boot-seed").value),
  };
  if (statistic === "proportion") {
    body.successes = Number($("#boot-succ").value);
    body.trials = Number($("#boot-trials").value);
  } else {
    body.text1 = $("#boot-text1").value;
    if (statistic === "mean_diff") body.text2 = $("#boot-text2").value;
  }
  try {
    const res = await apiRequest("/api/v1/tests/bootstrap", { method: "POST", body });
    renderBootstrapResult($("#result-bootstrap"), res, {
      onExportPlot: handleExportPlot,
      onExportCard: handleExportCard,
      onCopy: copyText,
    });
  } catch (err) {
    showToast(err.message);
  }
}

// --- Module 5: Monte Carlo & Sample Size ---
function syncSimTopicUI() {
  const topic = $("#sim-topic").value;
  document.querySelectorAll(".sim-param-group").forEach((g) => {
    g.hidden = g.id !== `sim-params-${topic}`;
  });
}

function getSimParamsAndUrl() {
  const topic = $("#sim-topic").value;
  if (topic === "type1") {
    return {
      endpoint: "/api/v1/sim/type1-error",
      body: {
        n: Number($("#s-t1-n").value),
        alpha: Number($("#s-t1-alpha").value),
        n_sim: Number($("#s-t1-nsim").value),
        test_type: $("#s-t1-type").value,
        distribution: $("#s-t1-dist").value,
        seed: Number($("#s-t1-seed").value),
      },
    };
  }
  if (topic === "ci_cov") {
    return {
      endpoint: "/api/v1/sim/ci-coverage",
      body: {
        n: Number($("#s-ci-n").value),
        confidence_level: Number($("#s-ci-conf").value),
        n_sim: Number($("#s-ci-nsim").value),
        seed: Number($("#s-ci-seed").value),
      },
    };
  }
  if (topic === "sample_size") {
    return {
      endpoint: "/api/v1/sim/sample-size",
      body: {
        mode: $("#s-ss-mode").value,
        alternative: $("#s-ss-alt").value,
        effect_size_d: Number($("#s-ss-d").value),
        target_power: Number($("#s-ss-pow").value),
        alpha: Number($("#s-ss-alpha").value),
      },
    };
  }
  return {
    endpoint: "/api/v1/sim/power",
    body: {
      mode: $("#s-pm-mode").value,
      effect_size_d: Number($("#s-pm-d").value),
      n: Number($("#s-pm-n").value),
      alpha: Number($("#s-pm-alpha").value),
      n_sim: Number($("#s-pm-nsim").value),
      seed: Number($("#s-pm-seed").value),
      run_mc: true,
    },
  };
}

async function runSimulation() {
  const { endpoint, body } = getSimParamsAndUrl();
  try {
    const res = await apiRequest(endpoint, { method: "POST", body });
    renderSimulationResult($("#result-simulation"), res, { onExportPlot: handleExportPlot });
  } catch (err) {
    showToast(err.message);
  }
}

function copyShareSimLink() {
  const topic = $("#sim-topic").value;
  const { body } = getSimParamsAndUrl();
  const qs = new URLSearchParams({ tab: "simulation", topic });
  Object.entries(body).forEach(([k, v]) => qs.set(k, String(v)));
  const url = `${window.location.origin}${window.location.pathname}?${qs.toString()}`;
  copyText(url, "已复制课堂演示链接（打开即可还原同一参数与随机种子）");
}

function hydrateFromUrl() {
  const qs = new URLSearchParams(window.location.search);
  if (qs.get("tab") !== "simulation") return;
  switchTab("simulation");
  const topic = qs.get("topic") || "type1";
  $("#sim-topic").value = topic;
  syncSimTopicUI();
  const setIf = (sel, key) => { if (qs.has(key)) $(sel).value = qs.get(key); };
  if (topic === "type1") {
    setIf("#s-t1-n", "n"); setIf("#s-t1-alpha", "alpha"); setIf("#s-t1-nsim", "n_sim");
    setIf("#s-t1-type", "test_type"); setIf("#s-t1-dist", "distribution"); setIf("#s-t1-seed", "seed");
  } else if (topic === "ci_cov") {
    setIf("#s-ci-n", "n"); setIf("#s-ci-conf", "confidence_level"); setIf("#s-ci-nsim", "n_sim"); setIf("#s-ci-seed", "seed");
  } else if (topic === "sample_size") {
    setIf("#s-ss-mode", "mode"); setIf("#s-ss-alt", "alternative"); setIf("#s-ss-d", "effect_size_d");
    setIf("#s-ss-pow", "target_power"); setIf("#s-ss-alpha", "alpha");
  } else if (topic === "power_mc") {
    setIf("#s-pm-mode", "mode"); setIf("#s-pm-d", "effect_size_d"); setIf("#s-pm-n", "n");
    setIf("#s-pm-alpha", "alpha"); setIf("#s-pm-nsim", "n_sim"); setIf("#s-pm-seed", "seed");
  }
  runSimulation();
}

// --- Load Examples ---
async function loadExamples() {
  try {
    state.examples = await apiRequest("/api/v1/examples");
    const sel = $("#t-example-select");
    state.examples
      .filter((e) => e.module === "t_test")
      .forEach((ex) => {
        const opt = document.createElement("option");
        opt.value = ex.id;
        opt.textContent = ex.title;
        sel.appendChild(opt);
      });
  } catch {
    // non-fatal
  }
}

// --- Bootstrap App ---
document.addEventListener("DOMContentLoaded", async () => {
  configureApiCallbacks({
    quotaExceededHandler: (message) =>
      new Promise((resolve) => {
        state.pendingAuthResolve = resolve;
        openAuthDialog(message);
      }),
    quotaHeadersHandler: ({ lightRemaining, heavyRemaining }) => {
      if (state.quota) {
        state.quota.light_remaining = lightRemaining;
        state.quota.heavy_remaining = heavyRemaining;
        updateQuotaPill(state.quota);
      }
    },
  });

  setupDialogCloseBehavior();
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // t-test bindings
  $("#t-mode").addEventListener("change", syncTModeUI);
  syncTModeUI();
  bindParsePreview("#t-text1", "#t-preview1");
  bindParsePreview("#t-text2", "#t-preview2");
  $("#btn-run-t").addEventListener("click", runTTest);
  $("#t-example-select").addEventListener("change", (e) => {
    const ex = state.examples.find((x) => x.id === e.target.value);
    if (!ex) return;
    const p = ex.payload;
    $("#t-mode").value = p.mode;
    syncTModeUI();
    $("#t-name1").value = p.name1 || "组 A";
    $("#t-name2").value = p.name2 || "组 B";
    if (p.mu0 !== undefined) $("#t-mu0").value = p.mu0;
    $("#t-text1").value = p.text1 || "";
    $("#t-text2").value = p.text2 || "";
    $("#t-method").value = "auto";
    showToast(`已载入示例：${ex.title}`);
  });

  // Chi-square bindings
  renderChiGrid(2, 2);
  $("#chi-mode").addEventListener("change", () => {
    const isGof = $("#chi-mode").value === "gof";
    $("#chi-indep-box").hidden = isGof;
    $("#chi-gof-box").hidden = !isGof;
  });
  $("#chi-add-row").addEventListener("click", () => { if (state.chiRows < 10) resizeChiGrid(state.chiRows + 1, state.chiCols); });
  $("#chi-del-row").addEventListener("click", () => { if (state.chiRows > 2) resizeChiGrid(state.chiRows - 1, state.chiCols); });
  $("#chi-add-col").addEventListener("click", () => { if (state.chiCols < 10) resizeChiGrid(state.chiRows, state.chiCols + 1); });
  $("#chi-del-col").addEventListener("click", () => { if (state.chiCols > 2) resizeChiGrid(state.chiRows, state.chiCols - 1); });
  $("#btn-run-chi").addEventListener("click", runChiSquare);
  $("#btn-chi-example").addEventListener("click", () => {
    const ex = state.examples.find((x) => x.module === "chi_square");
    if (!ex) return;
    $("#chi-mode").value = "independence";
    $("#chi-indep-box").hidden = false;
    $("#chi-gof-box").hidden = true;
    $("#chi-paste").value = "";
    renderChiGrid(ex.payload.observed.length, ex.payload.observed[0].length, ex.payload.observed, ex.payload.row_labels, ex.payload.col_labels);
    showToast(`已载入示例：${ex.title}`);
  });

  // ANOVA bindings
  addAnovaGroup("组 1"); addAnovaGroup("组 2"); addAnovaGroup("组 3");
  $("#anova-add-group").addEventListener("click", () => addAnovaGroup());
  $("#btn-run-anova").addEventListener("click", runAnova);
  $("#btn-anova-example").addEventListener("click", () => {
    const ex = state.examples.find((x) => x.module === "anova");
    if (!ex) return;
    $("#anova-groups-container").innerHTML = "";
    Object.entries(ex.payload.groups).forEach(([k, arr]) => addAnovaGroup(k, arr.join(", ")));
    showToast(`已载入示例：${ex.title}`);
  });

  // Bootstrap bindings
  $("#boot-stat").addEventListener("change", syncBootUI);
  syncBootUI();
  $("#btn-run-boot").addEventListener("click", runBootstrap);
  $("#btn-boot-example").addEventListener("click", () => {
    const ex = state.examples.find((x) => x.module === "bootstrap");
    if (!ex) return;
    $("#boot-stat").value = ex.payload.statistic;
    syncBootUI();
    $("#boot-text1").value = ex.payload.text1;
    $("#boot-n").value = ex.payload.n_boot;
    showToast(`已载入示例：${ex.title}`);
  });

  // Simulation bindings
  $("#sim-topic").addEventListener("change", syncSimTopicUI);
  syncSimTopicUI();
  $("#btn-run-sim").addEventListener("click", runSimulation);
  $("#btn-share-sim").addEventListener("click", copyShareSimLink);

  // Auth & API Key modal bindings
  $("#account-btn").addEventListener("click", () => openAuthDialog(""));
  $("#btn-send-code").addEventListener("click", async () => {
    const email = $("#auth-email").value.trim();
    if (!email) { showAuthAlert("请输入有效邮箱地址"); return; }
    try {
      const res = await apiRequest("/api/v1/auth/send-code", { method: "POST", body: { email } });
      showAuthAlert(res.message, true);
    } catch (err) {
      showAuthAlert(err.message);
    }
  });
  $("#btn-verify-code").addEventListener("click", async () => {
    const email = $("#auth-email").value.trim();
    const code = $("#auth-code").value.trim();
    try {
      await apiRequest("/api/v1/auth/verify-code", { method: "POST", body: { email, code } });
      await refreshQuota();
      showAuthAlert("登录成功！已解锁高配额。", true);
      if (state.pendingAuthResolve) {
        const res = state.pendingAuthResolve;
        state.pendingAuthResolve = null;
        $("#auth-dialog").close();
        res(true);
      } else {
        await loadApiKeys();
      }
    } catch (err) {
      showAuthAlert(err.message);
    }
  });
  $("#btn-logout").addEventListener("click", async () => {
    await apiRequest("/api/v1/auth/logout", { method: "POST" });
    await refreshQuota();
    showToast("已退出登录");
  });
  $("#btn-create-key").addEventListener("click", async () => {
    const name = $("#new-key-name").value.trim() || "lab-script";
    try {
      const res = await apiRequest("/api/v1/auth/api-keys", { method: "POST", body: { name } });
      $("#new-key-value").textContent = res.api_key;
      $("#new-key-reveal").hidden = false;
      $("#new-key-name").value = "";
      await loadApiKeys();
      showToast("新密钥已生成");
    } catch (err) {
      showAuthAlert(err.message);
    }
  });
  $("#btn-copy-new-key").addEventListener("click", () => copyText($("#new-key-value").textContent, "已复制个人 API Key"));

  await Promise.all([refreshQuota(), loadExamples()]);
  hydrateFromUrl();
});
