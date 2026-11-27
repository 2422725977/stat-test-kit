# `stat-test-kit` 技术架构与 2C4G 服务器部署手册

本文档面向**运维工程师与自动化部署 Agent**，提供零歧义的架构说明、环境变量全表、Docker / 源码双路径部署、Nginx/Caddy HTTPS 反代配置、与 `smart_data_analyzer` 同机共存方案及验收清单。

---

## 1. 运行时架构与 2C4G 资源画像

| 层级 | 组件 | 运行特性与资源约束 |
| --- | --- | --- |
| 统计内核 | `stat_test_kit/` (`numpy` + `scipy` + `matplotlib[Agg]`) | 零 Web 依赖；Bootstrap/蒙特卡洛按 chunk 向量化执行；静态图导出完毕强制 `plt.close(fig)` |
| 服务端 | `server/` (`FastAPI` + `uvicorn --workers 1`) | 单进程异步 I/O；`MAX_CONCURRENT_LIGHT=4`、`MAX_CONCURRENT_HEAVY=1`（排队超 3s 返回 503）、单次硬超时 5s |
| 存储与缓存 | SQLite WAL（`data/stat_test_kit.db`）+ 内存 LRU | SQLite 仅存 `users`/`email_otps`/`api_keys`（哈希）/`daily_usage`/`mail_audit`，**绝不落盘任何统计输入数据**；确定性种子模拟结果走内存 LRU（默认 256 条 / 30 分钟，< 3 MB） |
| 前端 | `web/`（原生 HTML/CSS/ES Modules） | 无 Node.js 构建层；`plotly-basic.min.js` 与 `katex` 本地托管于 `web/vendor/`，无海外 CDN 依赖 |
| 容器边界 | `Dockerfile` (`python:3.12-slim`, UID `10001`) | `docker-compose.yml` 硬限 `cpus: "1.5"`、`mem_limit: "1024m"`，空载内存约 `100–150 MB` |

---

## 2. 完整环境变量一览表（`.env`）

全部配置由 `server/config.py` 读取（模板见 `.env.example`）：

| 变量名 | 默认值 | 生产建议 / 说明 |
| --- | --- | --- |
| `PORT` | `8000` | 宿主机映射端口。**若同机已运行 `smart_data_analyzer`（占 8000），请改为 `8001` 或其他空闲端口** |
| `DB_PATH` | `data/stat_test_kit.db` | SQLite 路径；Docker 下位于命名卷 `stk_data:/app/data` |
| `SECRET_KEY` | `dev-insecure-...` | **生产必填**：`MAIL_MODE=smtp` 时强制校验长度 ≥ 32 且不得为示例占位值（生成：`python3 -c "import secrets; print(secrets.token_urlsafe(36))"`） |
| `TRUST_PROXY_HEADERS` | `false` | 仅当服务置于 Nginx/Caddy 反代后设为 `true`（读取 `X-Real-IP` / 最右 `X-Forwarded-For` 与 `X-Forwarded-Proto`） |
| `CORS_ORIGINS` | 空 | 逗号分隔的允许跨域来源（如供外部前端调 Bearer API 时配置；不填则仅同源） |
| `MAX_CONCURRENT_LIGHT` | `4` | 常规检验（t/卡方/ANOVA/解析样本量）并发上限 |
| `MAX_CONCURRENT_HEAVY` | `1` | 重计算（Bootstrap/蒙特卡洛/Matplotlib PNG·SVG）并发上限，2C4G 强烈建议保持 `1` |
| `HEAVY_QUEUE_TIMEOUT_SECONDS` | `3.0` | 重计算排队等待超时（超时返回 HTTP `503 server_busy`，不扣配额） |
| `COMPUTE_TIMEOUT_SECONDS` | `5.0` | 单次计算硬超时（超时返回 HTTP `504 compute_timeout`，不扣配额） |
| `SIM_CACHE_MAXSIZE` / `SIM_CACHE_TTL_SECONDS` | `256` / `1800` | 确定性种子模拟结果内存 LRU 缓存容量与过期秒数 |
| `MAX_GROUP_SIZE` / `MAX_TOTAL_OBS` | `5000` / `20000` | 单组与总样本点数硬上限 |
| `MAX_ANOVA_GROUPS` / `MAX_CONTINGENCY_DIM` | `10` / `10` | ANOVA 最大组数、列联表最大行列数 |
| `GUEST_MAX_BOOT` / `USER_MAX_BOOT` | `2000` / `5000` | 游客 / 登录用户单次 Bootstrap 重抽样上限 |
| `GUEST_MAX_SIM` / `USER_MAX_SIM` / `MAX_SIM_N` | `2000` / `10000` / `500` | 游客 / 登录用户单次蒙特卡洛模拟上限与单次样本量上限 |
| `GUEST_DAILY_LIGHT` / `GUEST_DAILY_HEAVY` | `15` / `5` | 游客（按签名 Cookie 计，UTC+8 零点重置）每日免费额度 |
| `IP_GUEST_DAILY_LIGHT` / `IP_GUEST_DAILY_HEAVY` | `300` / `100` | 同一公网/校园网 NAT 出口游客每日兜底总额度 |
| `USER_DAILY_LIGHT` / `USER_DAILY_HEAVY` | `150` / `40` | 邮箱注册用户（网页与 Bearer API Key 共享）每日额度 |
| `IP_BURST_PER_MINUTE` | `60` | 单 IP 每分钟突发计算请求上限 |
| `MAX_API_KEYS_PER_USER` | `3` | 单账号最多同时有效的个人 Bearer API Key 数 |
| `MAIL_MODE` | `console` | `console`（验证码打印在容器/终端日志，便于无 SMTP 试跑）或 `smtp`（生产真实发信） |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_USE_SSL` | 空 / `465` / `true` | `MAIL_MODE=smtp` 必填；QQ/163 常用 `465` + `SMTP_USE_SSL=true`，STARTTLS 常用 `587` + `false` |
| `SMTP_USERNAME` / `SMTP_PASSWORD` / `SMTP_FROM` | 空 | `MAIL_MODE=smtp` 必填（QQ/163 请填写邮箱授权码而非登录密码） |
| `OTP_EMAIL_COOLDOWN_SECONDS` | `60` | 单邮箱两次发码冷却秒数 |
| `OTP_MAX_PER_EMAIL_HOUR` / `OTP_MAX_PER_IP_HOUR` | `5` / `30` | 单邮箱 / 单 IP 每小时发码上限（30/hr 兼容全班同 NAT 集中注册） |
| `MAX_DAILY_EMAILS` | `200` | 全站每日发信总量熔断保险丝 |

### 常见 SMTP 参数参考
- **QQ 邮箱**：`SMTP_HOST=smtp.qq.com`，`SMTP_PORT=465`，`SMTP_USE_SSL=true`，`SMTP_PASSWORD=<授权码>`
- **163 邮箱**：`SMTP_HOST=smtp.163.com`，`SMTP_PORT=465`，`SMTP_USE_SSL=true`，`SMTP_PASSWORD=<授权码>`
- **Resend SMTP**：`SMTP_HOST=smtp.resend.com`，`SMTP_PORT=465`，`SMTP_USE_SSL=true`，`SMTP_USERNAME=resend`，`SMTP_PASSWORD=<re_xxx>`

---

## 3. 路径 A：Docker Compose 部署（推荐，2C4G 零 Node 构建）

```bash
git clone https://github.com/2422725977/stat-test-kit.git
cd stat-test-kit
cp .env.example .env

# 1. 生成 32+ 位强随机 SECRET_KEY 并写入 .env
SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(36))")
sed -i.bak "s|^SECRET_KEY=.*|SECRET_KEY=${SECRET}|" .env && rm -f .env.bak

# 2. 检查 8000 端口是否被占用（如已被 smart_data_analyzer 占用则改为 8001）
if ss -tln 2>/dev/null | grep -q ':8000 '; then
  sed -i.bak "s|^PORT=.*|PORT=8001|" .env && rm -f .env.bak
fi

# 3. 构建并后台启动（容器内使用命名卷 stk_data，自动继承 appuser 写权限）
docker compose up --build -d
```

> **提示**：若与 `smart_data_analyzer` 同机部署在 2C4G 服务器上，建议在 `docker-compose.yml` 中根据总余量将 `stat-test-kit` 的 `cpus` 设为 `"1.0"`、`mem_limit` 设为 `"768m"`，两套服务总内存可稳定控制在 1.5 GB 以内。

---

## 4. 路径 B：无 Docker 时的源码 + systemd 部署

要求 Linux 服务器已安装 Python `3.12+` 与中文字体 `fonts-wqy-microhei`（用于 Matplotlib 导出中文图不乱码）：

```bash
sudo apt-get update && sudo apt-get install -y fonts-wqy-microhei fontconfig
git clone https://github.com/2422725977/stat-test-kit.git /opt/stat-test-kit
cd /opt/stat-test-kit
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip && .venv/bin/pip install ".[server]"
cp .env.example .env
# 编辑 .env：填写强随机 SECRET_KEY、PORT（例如 8001）与 SMTP 配置
```

创建 `/etc/systemd/system/stat-test-kit.service`：

```ini
[Unit]
Description=stat-test-kit Statistical Testing & Monte Carlo Lab
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/stat-test-kit
EnvironmentFile=/opt/stat-test-kit/.env
ExecStart=/opt/stat-test-kit/.venv/bin/uvicorn server.main:app --host 127.0.0.1 --port ${PORT} --workers 1
Restart=always
RestartSec=3
MemoryMax=768M
CPUQuota=120%

[Install]
WantedBy=multi-user.target
```

启用并启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now stat-test-kit
sudo systemctl status stat-test-kit --no-pager
```

---

## 5. HTTPS 反向代理配置（Nginx / Caddy）

启用反代后，务必在 `.env` 中设置 `TRUST_PROXY_HEADERS=true`，这样系统会正确读取客户端真实 IP（最右反代追加跳）并自动为 `stk_session` 启用 `Secure` Cookie 属性。

### Nginx 示例
```nginx
server {
    listen 443 ssl http2;
    server_name stat.example.edu.cn;

    # ssl_certificate / ssl_certificate_key 略
    client_max_body_size 2m;

    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 15s;
    }
}
```

### Caddy 示例（自动 HTTPS）
```caddyfile
stat.example.edu.cn {
    reverse_proxy 127.0.0.1:8001 {
        header_up X-Real-IP {remote_host}
    }
}
```

---

## 6. 部署验收清单（Agent / 运维必跑）

将 `PORT` 替换为实际监听端口（例如 `8000` 或 `8001`），全部通过即表示上线就绪：

```bash
PORT=8000

# 1. 健康检查
curl -sf "http://127.0.0.1:${PORT}/api/v1/health" | grep -q '"status":"ok"' && echo "OK: health"

# 2. 首页与离线静态库检查（确认无外部 CDN 依赖且 vendor 资源 200）
curl -sf "http://127.0.0.1:${PORT}/" | grep -q 'stat-test-kit' && echo "OK: web index"
curl -sfI "http://127.0.0.1:${PORT}/vendor/plotly-basic.min.js" | head -n 1
curl -sfI "http://127.0.0.1:${PORT}/vendor/katex.min.js" | head -n 1

# 3. 核心统计接口实测（t 检验 + 样本量计算）
curl -sf -X POST "http://127.0.0.1:${PORT}/api/v1/tests/t-test" \
  -H "Content-Type: application/json" \
  -d '{"mode":"two_sample","group1":[84,88,91,79,86],"group2":[76,78,81,74,79]}' \
  | grep -q '"apa_zh"' && echo "OK: t-test"

curl -sf -X POST "http://127.0.0.1:${PORT}/api/v1/sim/sample-size" \
  -H "Content-Type: application/json" \
  -d '{"mode":"two_sample","effect_size_d":0.5,"target_power":0.8}' \
  | grep -q '"required_n":64' && echo "OK: sample-size"

# 4. 容器资源占用检查（Docker 方案）
docker stats --no-stream stat-test-kit
```

---

## 7. 运维、更新与备份

- **查看日志**（`MAIL_MODE=console` 模式下验证码也会打印在此）：
  ```bash
  docker compose logs -f --tail=100
  ```
- **拉取新版本平滑重启**：
  ```bash
  git pull origin main && docker compose up --build -d
  ```
- **备份 SQLite（仅含用户邮箱、密钥哈希与配额，不含任何业务统计数据）**：
  ```bash
  docker compose exec stat-test-kit python -c "import sqlite3; src=sqlite3.connect('/app/data/stat_test_kit.db'); dst=sqlite3.connect('/tmp/backup.db'); src.backup(dst); dst.close(); src.close()"
  docker compose cp stat-test-kit:/tmp/backup.db ./stat_test_kit_backup.db
  ```
- **常见排错**：
  - 启动报 `生产环境 (MAIL_MODE=smtp) 必须设置不少于 32 位且非默认值的强随机 SECRET_KEY`：说明 `.env` 中 `SECRET_KEY` 仍为占位值，请重新生成写入。
  - 启动报 `MAIL_MODE=smtp 缺少必填配置`：补齐 `SMTP_HOST`/`SMTP_USERNAME`/`SMTP_PASSWORD`/`SMTP_FROM`，或暂改为 `MAIL_MODE=console` 试跑。
  - 前端报错 `403 csrf_rejected`：确认反代正确透传了 `Host` 头（`proxy_set_header Host $host;`）。
