# `stat-test-kit` 系统设计文档

> 日期：2026-11-27  
> 状态：正式设计稿（待用户最终批准）

---

## 1. 项目意图与核心定位

`stat-test-kit` 是一个面向**高校师生、实验课与科研入门场景**的轻量统计检验工具箱与课堂推断实验室，同时作为高质量开源项目发布在 GitHub，并部署至个人 **2C4G 云服务器**，支持**浏览器点选使用**与**个人 API Key 云端程序调用**。

### 与现有项目 `smart_data_analyzer` 的严格隔离
作者已有全栈项目 `smart_data_analyzer`（智析 Studio），聚焦业务数据多表分析、CSV/Excel/SQLite 上传、BI 周期报表与 PDF/Word/ZIP 导出。`stat-test-kit` 与其完全正交、互不重叠：

| 维度 | `smart_data_analyzer`（已有） | `stat-test-kit`（本项目） |
| --- | --- | --- |
| 目标人群 | 数据分析师与业务团队 | 高校师生、实验课与论文写作场景 |
| 核心问题 | 经营取数、异常归因、周期报告交付 | 严谨统计推断、方法选型、课堂交互演示、学术规范汇报 |
| 数据输入 | 多表 CSV / Excel / SQLite | 从 Excel/问卷直接粘贴数列，或仅输入汇总统计量（`n, mean, sd` / 列联表） |
| 核心产出 | 商业报告（PDF/Word/ZIP） | 中英文 APA 结论句、LaTeX 逐步推导、论文级统计图、蒙特卡洛演示现场、HTML/MD 作业卡片、云端 JSON API |
| 数据持久化 | 持久化数据源与报告版本 | **统计输入数据仅在内存计算、绝不落盘**；SQLite 仅保存邮箱账户、API Key 哈希与配额计数 |

---

## 2. 目标、非目标与反目标

### 2.1 核心目标（一次性完整交付 v1）

1. **完整统计检验与参数估计核**
   - **t 检验族**：单样本 t、独立双样本 t（自动判别 Student's t 与 Welch's t）、配对样本 t；支持**粘贴原始数据**与**仅填汇总统计量（`n, mean, sd`）**两种输入；自动运行正态性（Shapiro-Wilk + Q-Q 分位数）与方差齐性（Levene）诊断，不满足前提时自动建议/一键切换非参数检验（Mann-Whitney U / Wilcoxon 符号秩检验）；输出效应量（Cohen's d / Hedges' g）与精确置信区间。
   - **卡方检验族**：R×C 列联表独立性检验、单维度拟合优度检验；自动检查期望频数条件（期望频数 `< 5` 单元格超过 20% 或存在 `< 1`），2×2 表不满足大样本条件时自动联动 **Fisher 精确检验**；输出 Cramér's V 效应量、期望频数表与标准化残差。
   - **单因素方差分析（One-way ANOVA）**：经典 F 检验、方差不齐时自动切换/对比 **Welch ANOVA**、非正态时提供 **Kruskal-Wallis** 检验；整体显著（或用户主动勾选）时自动执行**事后两两多重比较**（方差齐时 Tukey HSD，方差不齐时 Games-Howell，非参数时 Dunn/Bonferroni 校正对比），输出校正后两两 p 值、效应量（η²、ω²）与显著性分组标注。
   - **参数估计与 Bootstrap**：支持单组均值、单组中位数、双组均值差、单组比例的解析置信区间与**向量化分块 Bootstrap 置信区间（Percentile 与 BCa）**，输出 Bootstrap 标准误、偏差估计与重抽样分布图。
   - **离群值稳健性对照（敏感性分析）**：凡输入原始样本的检验，自动以 `1.5 × IQR` 规则识别疑似离群点，提供一键并排对照视图：**原始全样本 vs 剔除疑似离群值 vs 非参数/Bootstrap 结果**，帮助师生判断结论是否脆弱，避免盲目删数据。

2. **蒙特卡洛交互实验室 & 样本量/效能计算器（v1 聚焦 t 检验族）**
   - **第一类错误与 p 值陷阱模拟**：H₀ 为真（真实差异 = 0）下重复抽样，可视化 p 值均匀分布与经验假阳性率（对照名义 α）。
   - **置信区间频率派覆盖率模拟**：重复抽样展示多条 95% 置信区间（默认可视前 100 条 + 全部模拟命中率统计），直觉区分“重复抽样覆盖率”与常见误读。
   - **t 检验族样本量与检验效能（Power）计算器**：覆盖**单样本 t、独立双样本 t、配对 t** 三种场景，基于非中心 t 分布解析计算最小所需样本量与 Power vs 样本量曲线，并支持用向量化蒙特卡洛模拟交叉验证解析效能。
   - **课堂现场链接分享**：模拟页与样本量页参数（含随机种子 `seed`）同步至 URL Query String，老师调好参数发班级群即可还原同一演示现场。

3. **学术/作业级规范输出与防误读机制**
   - **一键复制 APA 规范结论句**（支持中文论文风格与英文 APA 第 7 版风格切换），包含统计量、自由度、精确 p 值、效应量与 95% CI。
   - **动态“防踩坑解读”引擎**：基于结果自动触发提醒（例如：`p < α` 但 `|d| < 0.2` 时提示大样本导致的“统计显著但实际效应微弱”；`p ≥ α` 时提示“未拒绝 H₀ ≠ 证明无差异”并结合样本量提醒效能不足风险；离群点翻转结论时发出稳健性预警）。
   - **LaTeX 逐步推导与代入面板**：针对课堂核心公式（样本均值、样本方差、合并/Welch 标准误、自由度、t/χ²/F 统计量、临界值与置信区间边界），动态生成带具体数值代入的 LaTeX 推导步骤与学术三线表源码，浏览器端 KaTeX 渲染并支持一键复制。
   - **双轨可视化与导出**：浏览器端使用本地托管的 **Plotly.js** 渲染交互图（拒绝域分布图、组间对比 + 显著性标注图、Q-Q 图、Bootstrap/蒙特卡洛分布图）；后端按需生成 **Matplotlib 高清论文静图（PNG / SVG）**；支持一键导出**单页独立 HTML 检验卡片**与 **Markdown 作业附录**。
   - **内置高校经典示例**：每个模块内置 1~2 套贴近高校日常的示例数据（教改前后成绩、物理实验误差、问卷列联表、三组实验条件对照），打开即点即看。

4. **2C4G 严控资源 + 邮箱注册配额 + 个人 API Key 云端调用**
   - 在 2 vCPU / 4 GB RAM 服务器上长期稳跑，容器硬限制内存 ≤ 1 GB、CPU ≤ 1.5 核。
   - 游客免登录即用（享每日基础试用额度）；超限时弹出邮箱验证码注册/登录弹窗（保留表单数据不丢失），验证通过即升级为注册用户高额度。
   - 邮箱登录用户可在页面生成/吊销**个人 `Bearer API Key`**，供 Python/curl/外部程序远程云端调用并共享注册用户配额。

5. **高质量 GitHub 开源交付**
   - `stat_test_kit` 核心统计包通过 `pyproject.toml` 独立可安装。
   - 完整 `pytest` 套件将自研统计计算与 `scipy.stats` / `statsmodels` 交叉校验。
   - 小论文式 `README.md`（理论推导摘要、蒙特卡洛复现实验图、Python SDK & 云端 API 示例、2C4G Docker 一键部署指南）。

### 2.2 非目标（明确不做）
- 不做 CSV/Excel 大文件上传清洗、多表 SQL 查询、BI 经营看板、Word/PDF 商业报告导出（归属 `smart_data_analyzer`）。
- 样本量与检验效能计算器 v1 仅覆盖 **t 检验族**，单因素 ANOVA / 卡方 / 比例检验的效能计算留作 v2 扩展。
- 不做多元回归、多因素 ANOVA、混合效应模型、生存分析或机器学习建模。
- 不做用户历史分析记录云端存档、团队协作空间或付费订阅系统。
- 不引入 Node.js / React / Vite 前端构建链路。

### 2.3 反目标（坚决避免的失败形态）
- 2C4G 上被课堂 30~50 人同时打开演示或恶意刷接口打满 CPU / 触发 OOM。
- 沦为只吐 `p` 值的 `scipy.stats` 薄壳封装，缺乏前提诊断、效应量、推导步骤与防误读解读。
- 依赖海外公共 CDN 加载 Plotly/KaTeX 导致国内校园网白屏或卡顿。
- 同一校园网 Wi-Fi NAT 出口下的全班同学被严格按 IP 限流误伤、无法同时上课体验或注册。
- 没配 SMTP 时本地开发跑不通邮箱验证流程。

---

## 3. 技术方案对比与选定

| 方案 | 架构 | 权衡结论 |
| --- | --- | --- |
| **方案 A（已选定）** | 纯 Python `stat_test_kit` 包 + FastAPI 后端 + 零构建静态 Web 前端（原生 HTML/CSS/ES 模块 + 本地托管 Plotly.js & KaTeX）+ SQLite | 2C4G 运行内存最低（~100–150MB），图表与公式渲染全在浏览器端执行，零 Node 构建负担，限流/并发锁/邮箱配额/Bearer API 原生可控 |
| 方案 B | 纯 Python 包 + Streamlit 单体 + SQLite | 开发略快，但 WebSocket 长连接与每会话重跑在 2C4G 多人课堂并发下内存/CPU 风险高，Cookie/IP 限流与对外 REST API 别扭 |
| 方案 C | 纯 Python 包 + FastAPI + React/TS（Vite 构建）+ SQLite | 组件化上限高，但增加 Node 构建链，在 2C4G 服务器本机 Docker 构建前端易内存吃紧 |

用户已明确选定 **方案 A**。

---

## 4. 核心工程边界与 2C4G 资源保护设计

### 4.1 `stat_test_kit` 运行时依赖边界（工程决策）
- **运行时依赖**：`numpy` + `scipy`（`matplotlib` 作为可选 `[plot]` / 服务端依赖用于按需导出静态论文图）。
- **手写层 vs 底层原语边界**：
  - **手写核心**：全部估计量、合并方差与 Welch-Satterthwaite 自由度、Welch ANOVA、前提诊断与方法路由逻辑、全部效应量（Cohen's d / Hedges' g / Cramér's V / η² / ω²）、事后多重比较（Tukey HSD / Games-Howell / Dunn-Bonferroni）、向量化分块 Bootstrap（Percentile & BCa 含 jackknife 加速项）、蒙特卡洛模拟器、以及 LaTeX 推导中间量。
  - **复用 `scipy` 底层数学原语**：分布 CDF/PPF 与特殊函数（`t`, `f`, `chi2`, `norm`, `studentized_range`, 非中心 `nct`）、Royston Shapiro-Wilk 与 Fisher 精确超几何分布检验。
  - **交叉校验**：`statsmodels` 仅作为**开发测试依赖（dev-only）**，在 `tests/test_accuracy_vs_scipy.py` 中与 `scipy.stats` 高层函数一起交叉验证自研计算精度，保持生产 Docker 镜像精简。

### 4.2 容器与计算并发硬限
- Docker Compose 资源上限：`cpus: "1.5"`，`mem_limit: "1024m"`。
- 进程模型：`uvicorn server.main:app --workers 1`（单进程异步 I/O，重计算走受控线程/工作池）。
- Matplotlib 固定无头 `Agg` 后端，每次导出后强制 `plt.close(fig)`，受重计算并发锁串行/限流保护。
- 全部数值上限均可通过 `.env` 调整，默认安全值：

| 防护项 | 默认值 | 说明 |
| --- | --- | --- |
| 轻量检验并发上限 | `MAX_CONCURRENT_LIGHT = 4` | 覆盖 t / 卡方 / ANOVA / 解析样本量 |
| 重计算并发上限 | `MAX_CONCURRENT_HEAVY = 1`（排队超时 3s 返回 503） | 覆盖 Bootstrap / 蒙特卡洛 / Matplotlib 导出，硬锁 CPU ≤ 1 核 |
| 单次计算超时 | `COMPUTE_TIMEOUT_SECONDS = 5` | 防止异常输入占核 |
| 输入规模硬限 | 单组 ≤ 5,000；总点数 ≤ 20,000；ANOVA ≤ 10 组；列联表 ≤ 10×10 | 覆盖教学与实验常规规模，拦截超大负载 |
| Bootstrap 次数上限 | 游客 ≤ 2,000；注册用户 ≤ 5,000 | NumPy 向量化分块（chunk=500），单次 < 150ms |
| 蒙特卡洛次数上限 | 游客 ≤ 2,000；注册用户 ≤ 10,000；单次模拟样本量 n ≤ 500 | NumPy 向量化分块，单次 < 250ms |

### 4.3 校园网 NAT 课堂友好机制与防刷平衡（工程决策）
为解决“30~50 名学生在同一教室 Wi-Fi NAT 出口下同时打开老师分享的演示链接或注册账号”与“单 IP 防刷保护”的矛盾，采用三项协同机制：

1. **确定性模拟结果内存 LRU 缓存**：
   - 蒙特卡洛模拟与样本量曲线接口支持显式随机种子 `seed`（分享链接自动携带 `seed`）。
   - 对带确定性种子的模拟请求启用进程内 LRU+TTL 缓存（`maxsize = 256`，TTL 30 分钟，内存占用 < 3 MB）。
   - **效果**：老师分享演示链接给全班 50 人，第 1 人计算后其余 49 人 `< 1ms` 命中内存缓存，**既不占用 `MAX_CONCURRENT_HEAVY=1` 锁，也不消耗重计算配额**。
2. **分层速率限制（拆分“防单人刷爆”与“防全班误杀”）**：
   - 突发计算速率：按 IP 限制 `60 次/分钟`（配合全局并发锁已从物理上保护 2C4G CPU）。
   - 邮箱验证码发送：单邮箱 `60 秒冷却` + `≤ 5 次/小时/邮箱`；单 IP `≤ 30 次/小时/IP`（支持全班同学集中注册）；同时设置**全站每日发信总量保险丝**（`MAX_DAILY_EMAILS = 200`），防止 SMTP 额度被恶意打穿。
3. **阶梯配额与 NAT 兜底**：
   - **游客（按签名 HttpOnly `stk_guest_id` Cookie 计数，UTC+8 每日重置）**：每日 `15` 次常规检验 + `5` 次重计算。
   - **游客同 IP 日兜底上限**：默认 `300` 次常规 + `100` 次重计算/IP/日（允许同教室同学各自试用，同时阻断单 IP 清 Cookie 无限刷接口）。
   - **注册用户（网页 Session 与个人 API Key 共享配额）**：每日 `150` 次常规检验 + `40` 次重计算。
   - **不扣配额操作**：加载内置示例、文本解析预览、切换 APA 中英文、查看 LaTeX 推导、导出已算结果的 HTML/MD 卡片、命中模拟缓存的分享演示。
   - **反代真实 IP 配置**：由 `.env` 中 `TRUST_PROXY_HEADERS` 控制（默认 `false`，部署在 Nginx/Caddy 后显式开启并按可信代理跳数提取客户端 IP）。

### 4.4 无密码邮箱注册与个人 Bearer API Key 鉴权体系
1. **无密码邮箱 OTP 登录/注册合一**：
   - 用户输入邮箱 → `/api/v1/auth/send-code` 生成 6 位数字验证码（加盐哈希存 SQLite `email_otps`，10 分钟有效，单码最多试错 5 次）→ 通过标准 SMTP（兼容 QQ/163/Gmail/Resend）发送。
   - `/api/v1/auth/verify-code` 校验通过后签发 30 天有效期 HMAC 签名 `HttpOnly; SameSite=Lax` Cookie（`stk_session`），并自动延续此前因配额耗尽被拦截的前端请求（表单数据不丢失）。
   - **本地开发降级**：`MAIL_MODE=console` 时将验证码打印到服务端日志并在前端提示本地演示模式；`MAIL_MODE=smtp` 启动时校验 SMTP 必填配置。
2. **个人云端 API Key（Bearer Token）**：
   - 已登录用户可在网页端「账户与 API 密钥」弹窗中创建、查看前缀与吊销个人密钥（每人默认最多 `3` 个活跃密钥）。
   - 密钥格式为 `stk_live_<32字节随机串>`，**明文仅在创建瞬间展示一次**，服务端 SQLite `api_keys` 表仅保存 `key_prefix` 与 HMAC-SHA256 哈希值及 `last_used_at`、`revoked_at`。
   - 程序调用携带 `Authorization: Bearer stk_live_...`：
     - 鉴权通过后按对应注册用户账户扣减日配额，响应头附带 `X-Quota-Remaining-Light`、`X-Quota-Remaining-Heavy` 与 `X-RateLimit-Reset`。
     - 明确分离认证安全边界：**Cookie 鉴权的写/认证接口校验同源 `Origin`/`Referer` 防 CSRF**；**Bearer Token 接口免 Cookie CSRF 并支持可配置 CORS 跨域调用**。

---

## 5. 系统架构与目录规划

项目创建于 `/Users/xi/.gemini/antigravity/scratch/stat-test-kit/`（获批后实施阶段再建立目录与代码）：

```text
stat-test-kit/
├── pyproject.toml                  # 纯 Python 包元信息（运行时 numpy+scipy；dev 含 statsmodels+pytest）
├── .env.example                    # 完整配置模板（并发锁、配额、NAT 兜底、SMTP、密钥、反代）
├── Dockerfile                      # 单阶段 python:3.12-slim（无 Node，非 root 运行，含轻量中文字体）
├── docker-compose.yml              # 2C4G 资源硬限、SQLite 持久化卷与 /api/v1/health 健康检查
├── stat_test_kit/                  # Layer 1：零 Web 依赖的纯 Python 统计内核包
│   ├── __init__.py                 # 简洁公开 Python API
│   ├── types.py                    # 强类型结构化结果模型（可序列化 JSON）
│   ├── parsing.py                  # 高容错文本数列解析（Excel Tab/逗号/中文逗号/换行/缺失汇报）
│   ├── assumptions.py              # Shapiro-Wilk、Levene、列联表期望频数、IQR 离群检测与方法路由
│   ├── core/
│   │   ├── t_test.py               # 单样本/双样本 Student & Welch/配对/汇总统计量 + 非参数回退
│   │   ├── chi_square.py           # R×C 独立性、拟合优度、Fisher 精确检验、残差与 Cramér's V
│   │   ├── anova.py                # 单因素 ANOVA、Welch ANOVA、Kruskal-Wallis + 事后多重比较
│   │   └── bootstrap.py            # 解析置信区间 + 向量化分块 Bootstrap（Percentile & BCa）
│   ├── simulation/
│   │   ├── monte_carlo.py          # 第一类错误、CI 覆盖率、t 检验经验 Power 向量化模拟器
│   │   └── power.py                # t 检验族解析样本量与 Power 曲线计算器（非中心 t 分布）
│   └── reporting/
│       ├── apa.py                  # 中英文 APA 结论句 + 动态防踩坑解读引擎
│       ├── latex.py                # 逐步代入 LaTeX 公式与学术三线表生成器
│       ├── plotter.py              # Matplotlib 高清论文静态图（PNG/SVG，Agg 后端）
│       └── exporter.py             # 单页独立 HTML 检验卡片与 Markdown 作业附录导出
├── server/                         # Layer 2：FastAPI 服务端（配额、认证、API Key、限流、REST API）
│   ├── main.py                     # 应用工厂、静态文件托管、安全响应头与异常脱敏
│   ├── config.py                   # Pydantic Settings 配置校验
│   ├── db.py                       # SQLite WAL（users / email_otps / api_keys / daily_usage / mail_audit）
│   ├── guard.py                    # 并发信号量、LRU 模拟缓存、IP 突发限流、计算超时与日配额扣减
│   ├── auth.py                     # 访客 Cookie、邮箱 OTP、Session 校验、Bearer API Key 双鉴权与 CSRF 检查
│   ├── mailer.py                   # SMTP 异步发信器（含全站日上限保险丝）+ console 开发模式
│   ├── examples.py                 # 内置高校日常场景经典示例数据
│   └── routers/
│       ├── tests.py                # /api/v1/tests/*（t 检验、卡方、ANOVA、Bootstrap、解析预览）
│       ├── simulation.py           # /api/v1/sim/*（第一类错误、CI 覆盖率、t 族 Power 与样本量）
│       ├── export.py               # /api/v1/export/*（PNG/SVG 高清图、HTML/Markdown 卡片）
│       ├── auth.py                 # /api/v1/auth/*（OTP、登录态、API Key 管理）与 /api/v1/quota
│       └── meta.py                 # /api/v1/health 与 /api/v1/examples
├── web/                            # Layer 3：零构建静态 Web 前端（国内校园网离线直出）
│   ├── index.html                  # 主页面外壳
│   ├── css/style.css               # 学术实验室风格响应式样式
│   ├── js/
│   │   ├── api.js                  # 请求封装、配额超限弹窗与续跑、防抖、API Key 面板逻辑
│   │   ├── charts.js               # Plotly.js 各类统计图、拒绝域与 Q-Q 图绘制
│   │   ├── render.js               # APA 卡片、防踩坑提示、KaTeX 推导、稳健性对照表渲染
│   │   └── app.js                  # 5 大模块交互状态、URL 现场参数同步与导出
│   └── vendor/                     # 本地托管 plotly-basic.min.js、katex.min.js、CSS 与字体
├── tests/                          # 自动化测试套件
│   ├── test_accuracy_vs_scipy.py   # 核心统计量、事后比较、Power 与 scipy/statsmodels 交叉校验
│   ├── test_edge_cases.py          # 小样本、零方差、极端离群、稀疏列联表、脏文本解析
│   ├── test_simulation.py          # 随机种子复现性、Type I error 收敛、Power 解析与模拟一致性
│   └── test_server_guard_auth.py   # API 契约、配额扣减、OTP 登录、Bearer API Key、缓存命中与限流
└── README.md                       # 小论文式文档：核心推导、蒙特卡洛实验图、SDK/API 示例与 2C4G 部署
```

---

## 6. 核心交互流程

1. **五模块清晰顶栏**：`t 检验` | `卡方检验` | `方差分析 (ANOVA)` | `置信区间 & Bootstrap` | `蒙特卡洛与样本量`，右侧常驻**剩余配额徽章**与**邮箱登录 / API 密钥**入口。
2. **极速零门槛输入**：
   - 支持从 Excel/WPS/问卷星直接粘贴原始数据，粘贴时实时提示有效样本数与忽略项（不扣配额）；提供**一键填入经典示例**。
   - t 检验支持“原始数据 / 汇总统计量”切换；卡方提供可增减行列的交互列联表网格（支持直接粘贴 Tab 矩阵）。
3. **统一学术结果工作台**：
   - **方法决策条**：正态性 / 方差齐性 / 期望频数徽章 + 自动选型理由 + 同族替代方法一键切换。
   - **核心指标 + APA 结论卡**：一键复制中/英文 APA 规范句 + 动态防踩坑提醒。
   - **交互图表区**：主结果图 / 拒绝域分布图 / Q-Q 图多标签页切换 + 导出论文级 PNG/SVG。
   - **折叠区 1 — LaTeX 逐步推导与三线表**：KaTeX 实时渲染 + 一键复制源码。
   - **折叠区 2 — 离群值稳健性对照**：并排展示“原始全样本 / 剔除 IQR 离群点 / 非参数或 Bootstrap”。
   - **底部导出条**：下载单页 HTML 检验卡片、复制 Markdown 作业附录；模拟页提供“复制课堂演示链接”。
4. **配额触发与平滑升级**：游客触达额度时弹出邮箱 OTP 浮层，验证通过后**自动续跑刚才的请求**；登录后可在弹窗内顺手创建个人 `Bearer API Key` 并复制 `curl` / Python 调用示例。

---

## 7. 决策归属与留给实现阶段的事项

### 已由用户确认的决策
- 项目名 `stat-test-kit`，与 `smart_data_analyzer` 严格区分，不做 CSV 上传与商业报告导出。
- 一次性完整交付 v1 核心检验与模拟模块；其中**样本量与效能计算器 v1 仅覆盖 t 检验族**。
- 选定 **方案 A**：纯 Python 统计包 + FastAPI + 零构建静态 Web 前端 + SQLite。
- 部署至 2C4G 服务器，严格控资源不跑满；游客超额需邮箱注册，且**需要为注册用户提供个人 Bearer API Key 支持云端程序调用**。

### 由设计阶段代定的工程方案（请审阅确认）
1. **统计内核依赖边界**：运行时保留 `numpy` + `scipy`（复用分布 CDF/PPF、Shapiro-Wilk、Fisher 等数学原语），手写估计量、自由度、效应量、事后检验、向量化 Bootstrap/MC 与推导中间量；`statsmodels` 仅作开发测试交叉校验依赖以精简 2C4G 镜像。
2. **校园网 NAT 课堂兼容策略**：对带确定性种子的模拟请求加内存 LRU 缓存（全班打开同一演示链接只算一次、不占重计算锁与配额）；拆细 IP 突发限流（60/min）、单 IP 发信（30/hr）与全站每日发信保险丝（200/day），避免误杀同教室 NAT 学生同时防刷。
3. **无密码邮箱 OTP + API Key 安全边界**：6 位验证码 10 分钟有效 + 30 天签名 HttpOnly Cookie + `MAIL_MODE=console` 本地开发降级；个人 API Key 仅创建时显示一次明文、库内仅存哈希，Cookie 与 Bearer 分离 CSRF 策略。
4. **国内校园网离线资源策略**：将 `plotly-basic.min.js` 与 `katex` 资源本地托管在 `web/vendor/`，不依赖海外 CDN。
5. **默认配额与并发参数**：游客每日 `15` 常规 + `5` 重计算（同 IP 兜底 `300/100`）；注册用户每日 `150` 常规 + `40` 重计算；重计算全局并发锁 `1`、游客模拟上限 `2,000`、注册用户模拟上限 `10,000`（全部支持 `.env` 一键微调）。

### 留给实现计划（Builder）自主决定的细节
- 具体 REST API JSON 请求/响应字段命名与错误码枚举。
- `web/css/style.css` 的配色、间距与响应式断点细节。
- Docker 镜像内 Matplotlib 轻量中文字体选型（如 WenQuanYi Micro Hei）以兼顾中文不乱码与镜像体积。
- 向量化 Bootstrap BCa jackknife 分块实现与 SQLite 过期记录惰性清理细节。
