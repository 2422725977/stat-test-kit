# stat-test-kit

**面向高校师生、实验课与科研入门场景的轻量统计检验工具箱与蒙特卡洛推断实验室** —— 集纯 Python 透明统计内核、2C4G 云端限流 FastAPI 服务、无密码邮箱注册 + 个人 Bearer API Key，以及零构建国内校园网离线 Web 工作台于一体。

---

## 1. 研究动机与设计定位（Why `stat-test-kit`）

在高校日常的《概率论与数理统计》课程、理化生实验报告、问卷分析与本科/研究生论文写作中，师生反复面临四类具体痛点：

1. **方法误选**：手里只有从 Excel 复制的两三列数字（甚至只有汇总的 $n, \bar{x}, s$），不清楚该用 Student's $t$、Welch's $t$、配对 $t$ 还是非参数检验；方差分析（ANOVA）显著后不知道如何做多重比较校正。
2. **规范汇报成本高**：算出 $p$ 值后仍需手工拼接 APA 第 7 版规范句、效应量、置信区间、LaTeX 逐步代入过程与三线表。
3. **离群值与 $p$ 值误区**：单个实验异常点可能翻转显著性结论；大样本下极小效应也会产生 $p < 0.001$；学生常将 $95\%$ CI 误读为“真值落入该区间的概率”。
4. **课堂演示与样本量规划缺教具**：讲授第一类错误、$p$ 值均匀性、置信区间覆盖率与检验效能（Power）时，静态 PPT 缺乏直觉；发问卷前不知道至少需要收集多少样本。

> **与商业 BI 工具的严格区分**：本项目**刻意不做**大文件 CSV/Excel 多表清洗或经营看板（此类需求请使用同作者全栈项目 `smart_data_analyzer`），而是专注把“**统计推断严谨性 + 推导透明度 + 师生零门槛交互**”做到极致，且**所有粘贴的成绩、问卷或实验数据仅在内存计算，绝不落盘存储**。

---

## 2. 核心统计方法与数学推导摘要

`stat_test_kit` 仅复用 `scipy` 的基础分布 CDF/PPF 与精确检验数学原语，手写全部估计量、自由度、效应量、事后比较与向量化分块重抽样逻辑，并在 `tests/` 中与 `scipy.stats` / `statsmodels` 进行数值精度交叉校验。

### 2.1 Welch's t 检验与 Welch-Satterthwaite 自由度

当 Brown-Forsythe（中位数中心化 Levene）检验提示两组方差不齐时，自动路由至 Welch's $t$ 检验：

$$t_{\text{Welch}} = \frac{\bar{x}_1 - \bar{x}_2}{\sqrt{\frac{s_1^2}{n_1} + \frac{s_2^2}{n_2}}}, \qquad df = \frac{\left(\frac{s_1^2}{n_1} + \frac{s_2^2}{n_2}\right)^2}{\frac{(s_1^2/n_1)^2}{n_1 - 1} + \frac{(s_2^2/n_2)^2}{n_2 - 1}}$$

![独立双样本 t 检验拒绝域可视化](docs/assets/ttest_rejection.png)

### 2.2 单因素 ANOVA、Welch ANOVA 与事后多重比较

- **方差齐性成立**：经典 $F = MS_B / MS_W$，效应量 $\eta^2 = SS_B / SS_T$ 与无偏修正 $\omega^2 = \frac{SS_B - (k-1)MS_W}{SS_T + MS_W}$；事后检验采用 **Tukey HSD**（基于学生化极差分布 $q_{k, df_W}$）。
- **方差不齐**：采用加权 **Welch ANOVA**（$w_i = n_i / s_i^2$），事后检验采用 **Games-Howell**（两两 Welch 自由度配对学生化极差分布）。
- **非正态小样本**：自动切换 **Kruskal-Wallis $H$ 检验** 与含结修正的 **Dunn-Bonferroni** 事后两两比较。

### 2.3 向量化分块 BCa Bootstrap

为防止大重抽样次数打满 2C4G 内存，Bootstrap 按 `chunk_size = 500` 向量化分块抽样。BCa 置信区间通过偏差修正量 $z_0 = \Phi^{-1}\!\left(\frac{\#\{\hat{\theta}^{*(b)} < \hat{\theta}\}}{B}\right)$ 与留一法 Jackknife 加速项

$$\hat{a} = \frac{\sum_{i=1}^{n}(\bar{\theta}_{(\cdot)} - \hat{\theta}_{(-i)})^3}{6\left[\sum_{i=1}^{n}(\bar{\theta}_{(\cdot)} - \hat{\theta}_{(-i)})^2\right]^{3/2}}$$

校正分位点 $\alpha_k = \Phi\!\left(z_0 + \frac{z_0 + z_{\alpha/2}}{1 - \hat{a}(z_0 + z_{\alpha/2})}\right)$；当零方差或分布退化导致分母为 0 时自动安全回退至 Percentile 百分位法。

### 2.4 蒙特卡洛实验复现：第一类错误与非中心 $t$ 检验效能

在 $H_0$ 为真且正态假设成立时，双样本 $t$ 检验的 $p$ 值服从 $\mathrm{Uniform}(0, 1)$；在真实效应量 $d$ 下，检验统计量服从非中心分布 $T_{df, \delta}$（其中独立双样本 $\delta = d\sqrt{\frac{n_1 n_2}{n_1 + n_2}}$）。下图由 [scripts/generate_readme_figures.py](scripts/generate_readme_figures.py) 直接调用本工具箱复现：

![蒙特卡洛第一类错误分布与检验效能曲线交叉验证](docs/assets/mc_type1_power.png)

| 实验场景（`seed=42`） | 理论 / 解析值 | 蒙特卡洛模拟经验值 | 结论 |
| --- | --- | --- | --- |
| 第一类错误率（$H_0$ 为真，$n=30, \alpha=0.05, B=5000$） | `5.00%` | `~5.0%` | $p$ 值呈均匀分布，假阳性率贴合名义 $\alpha$ |
| 95% 置信区间覆盖率（$n=25, B=2000$） | `95.00%` | `~95.0%` | 直观印证置信区间的频率派覆盖含义 |
| 双样本 $t$ 检验所需最小样本量（$d=0.50, \text{Power}=80\%$） | $n_1=n_2=64$（总计 $128$） | 与 `statsmodels.TTestIndPower` 完全一致 | 蒙特卡洛检查点与非中心 $t$ 解析曲线高度吻合 |

---

## 3. 2C4G 服务器架构与安全限流设计

采用 **纯 Python 统计包 + FastAPI + 零构建静态前端 + SQLite WAL** 架构：

- **极低内存与零前端构建**：Plotly.js 与 KaTeX 离线打包在 `web/vendor/`（国内校园网无外网 CDN 风险），公式与交互图全部在师生浏览器端渲染；容器空载内存仅 ~100–150 MB，Docker 硬限 `cpus: "1.5"`、`mem_limit: "1024m"`、`uvicorn --workers 1`。
- **并发锁与校园网 NAT 课堂兼容**：
  - 全局并发信号量：`MAX_CONCURRENT_LIGHT=4`、`MAX_CONCURRENT_HEAVY=1`（重计算排队超 3s 返回 HTTP `503`），单次计算硬超时 `5s`。
  - **确定性种子 LRU 内存缓存**：老师分享带 `seed` 的蒙特卡洛课堂链接给 50 名同学，第 1 次计算后其余 49 次 `< 1ms` 命中缓存，**不占用重计算锁也不扣重计算配额**。
- **阶梯配额、无密码邮箱 OTP 与个人 Bearer API Key**：
  - **游客免登录**：每日 `15` 次常规检验 + `5` 次重计算（模拟上限 `2,000` 次），超额自动弹出邮箱验证码窗口并在登录后无缝续跑请求。
  - **邮箱注册用户**：每日 `150` 次常规检验 + `40` 次重计算（模拟上限 `10,000` 次），并可在网页内创建/吊销最多 `3` 个个人 `Bearer API Key`（`stk_live_...`，库内仅存 HMAC-SHA256 哈希）。
  - **全站防刷保险丝**：每 IP 突发限流 `60 req/min`、单邮箱发信 `60s` 冷却与 `5 次/小时`、全站每日发信总量熔断 `200 封/天`，Cookie 写接口强制同源 CSRF 校验。

---

## 4. 快速开始与运维部署

完整技术架构、全部环境变量表、Nginx/Caddy HTTPS 反代与同机共存指南见 **[docs/DEPLOY.md](docs/DEPLOY.md)**。

### 4.1 方式一：2C4G 云服务器 Docker Compose 一键部署（推荐）

```bash
git clone https://github.com/2422725977/stat-test-kit.git && cd stat-test-kit
cp .env.example .env
# 生成强随机 SECRET_KEY；配置真实发信时将 MAIL_MODE 改为 smtp 并填写 SMTP_*
docker compose up --build -d
```

打开浏览器访问 `http://<你的服务器IP>:8000` 即可使用（若 8000 端口已被其他服务如 `smart_data_analyzer` 占用，可在 `.env` 将 `PORT` 改为 `8001`），Swagger API 文档位于 `/docs`，健康检查端点 `/api/v1/health`。

<details>
<summary><strong>AI Agent 一键部署提示词（直接复制给服务器上的 Claude Code / Codex / Antigravity / Cursor）</strong></summary>

```text
请帮我部署开源项目 stat-test-kit 到当前服务器（2C4G 资源受限环境）：
仓库地址：https://github.com/2422725977/stat-test-kit.git
详细运维规范请先阅读仓库内的 docs/DEPLOY.md。

请按以下顺序自动完成，并在最后汇报访问地址、模式、容器资源占用与验收结果：
1. 环境与端口检查：
   - 优先使用 Docker + Docker Compose（docker info 成功）；若无 Docker 则按 docs/DEPLOY.md 路径 B 使用 Python 3.12 venv + systemd 部署并安装 fonts-wqy-microhei。
   - 检查 8000 端口是否已被占用（例如同机运行了 smart_data_analyzer）；若被占用则自动改用 8001 或其他空闲端口并记录最终 PORT。
2. 拉取代码并配置 .env：
   - 克隆仓库到当前目录或 /opt/stat-test-kit 并复制 .env.example 为 .env。
   - 务必使用 python3 secrets 生成 >=32 位强随机 SECRET_KEY 替换占位值。
   - 若我未提供 SMTP 账号密码，先保持 MAIL_MODE=console 以便立即启动试跑（并告知我查看验证码日志的命令）；若我提供了 SMTP 参数，则设为 MAIL_MODE=smtp 并写入对应项。
   - 若前端挂在 Nginx/Caddy HTTPS 反代后，设置 TRUST_PROXY_HEADERS=true。
   - 严格保持 MAX_CONCURRENT_HEAVY=1、uvicorn --workers 1 以及 docker-compose.yml 的 CPU/内存硬限，严禁调大并发压满 2C4G。
3. 启动并验收：
   - Docker 方案运行 docker compose up --build -d；
   - 依次验收 GET /api/v1/health 返回 status=ok、GET / 返回 200、GET /vendor/plotly-basic.min.js 返回 200、POST /api/v1/tests/t-test 返回含 apa_zh 的 200、POST /api/v1/sim/sample-size (d=0.5, power=0.8) 返回 required_n=64；
   - 输出 docker stats --no-stream stat-test-kit 内存与 CPU 占用、日志查看与停止命令。
```

</details>

### 4.2 方式二：本地 Python 源码运行与测试

```bash
uv venv --python 3.12
uv pip install -e ".[server,dev]"
.venv/bin/pytest tests/ -v
.venv/bin/uvicorn server.main:app --host 127.0.0.1 --port 8000 --workers 1
```

> 本地开发默认 `MAIL_MODE=console`，点击“发送验证码”后 6 位验证码会直接打印在服务端终端日志中，无需配置 SMTP 即可完整体验登录与 API Key 流程。

---

## 5. Python SDK 与云端 REST API 示例

### 本地 Python SDK 调用

```python
import stat_test_kit as stk

res = stk.run_two_sample_t(
    [84, 88, 91, 79, 86, 92, 85, 89],
    [76, 78, 81, 74, 79, 82, 77, 75],
    names=("教改班", "传统班"),
)
print(res.apa_zh)
print(res.warnings)

ss = stk.calculate_t_sample_size(mode="two_sample", effect_size_d=0.5, target_power=0.80)
print(f"每组至少需要 n = {ss.required_n}，总样本 N = {ss.total_n}")
```

### 云端 Bearer API Key 远程调用

在网页端邮箱登录后点击右上角「账户与 API Key」生成 `stk_live_...` 密钥，即可在任何 Python 脚本或终端远程调用：

```bash
curl -X POST http://localhost:8000/api/v1/tests/t-test \
  -H "Authorization: Bearer stk_live_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"mode":"two_sample","group1":[84,88,91,79,86],"group2":[76,78,81,74,79]}'
```

---

## 6. 许可证

MIT License.
