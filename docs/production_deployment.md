# 园区智营罗盘（ParkOps Agent）企业级生产部署与运维手册

本文档面向单园区正式生产上线，涵盖生产环境安全基线、Alembic 数据库版本迁移、Docker 全栈一键编排、HTTPS 接入及日常备份回滚流程。

---

## 1. 上线前安全与配置检查清单

1. 复制 `.env.example` 为根目录 `.env`（已被 `.gitignore` 严格保护，严禁提交至 Git）。
2. 必须修改以下生产必填项：
   - `APP_ENV=production`（自动硬禁用免密 `/api/v1/auth/switch-role` 与 `/api/v1/auth/accounts`，并强制校验 JWT 密钥强度）
   - `JWT_SECRET_KEY`：替换为不少于 32 位的强随机字符串（可使用 `python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成）
   - `POSTGRES_PASSWORD`：替换为强密码，并同步更新 `DATABASE_URL`
   - `CORS_ORIGINS`：替换为正式企业域名（如 `https://parkops.example.com`）
   - `AUTO_SEED=false`（生产库默认不自动灌入初始数据；首次上线可用管理员账号或批量 Excel 导入正式数据）
3. 配置大模型与 RAG 接口：
   - 填写 `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL`、`LLM_TIMEOUT_SECONDS=60`
   - 如需接入阿里百炼或硅基流动 Embedding / Reranker，填写 `EMBEDDING_*` 与 `RERANKER_*`（已自动兼容 DashScope 原生 Rerank 协议）
4. 可选配置群机器人告警：
   - 填写 `ALERT_WEBHOOK_URL`（支持企业微信 / 钉钉 / 飞书群机器人 Webhook），触发 **🚨 紧急安全红线** 或 **L2 管理员待审批** 时自动推送值班群。

---

## 2. Docker Compose 全栈一键生产启动

```bash
# 在项目根目录执行（构建前后端镜像 + 拉起 PostgreSQL / Redis / Milvus + 自动执行 alembic upgrade head）
docker compose --profile fullstack up -d --build

# 检查全部容器健康状态
docker compose --profile fullstack ps
```

### 常用维护命令

```bash
# 查看后端结构化 JSON 访问日志（含 X-Request-ID）
docker compose --profile fullstack logs -f backend

# 手动执行数据库迁移（已有旧表升级前可先 stamp 基线）
docker compose --profile fullstack exec backend alembic upgrade head

# PostgreSQL 定时热备示例
docker exec park-postgres pg_dump -U park_admin park_platform > backup_$(date +%Y%m%d).sql
```

---

## 3. 本地开发与生产模式切换说明

- **本地个人电脑开发（默认）**：`.env` 中 `APP_ENV=development`、`ENABLE_DEV_ROLE_SWITCH=true`、`AUTO_SEED=true`，打开登录页既可输入账号密码，也可一键切换 4 类角色调试，零阻力启动。
- **生产服务器上线**：仅需在 `.env` 将 `APP_ENV=production` 并替换强随机 `JWT_SECRET_KEY`，所有开发态快捷入口自动关闭、全接口与 `/mcp` 端点强制 JWT 认证并启用 Redis 防爆破限流。
