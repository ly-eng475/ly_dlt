# 星河智谷 · 园区招商与企服智能工作台

基于 **FastAPI + LangGraph（3 核心 Agent）+ FastMCP 标准工具服务 + React/TypeScript** 构建的产业园区招商与企业服务全生命周期智能工作台，底层采用 **PostgreSQL + Redis + Milvus** 基础设施支撑。

详细架构设计与 6 阶段里程碑规划请查看 [docs/architecture.md](docs/architecture.md)。

---

## 环境要求

- **Docker Desktop**（已内置 Docker Compose v2）
- **Python 3.13**（本地后端开发）
- **Node.js 22+ / npm**（本地前端开发）

---

## 快速启动

### 1. 准备环境变量

将模板文件复制为 `.env`（默认配置可直接匹配本地 Docker 中间件；如需接入外部大模型，填写 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`，留空则自动启用内置本地引擎）：

```powershell
Copy-Item .env.example .env
```

### 2. 模式一：本地开发模式（推荐日常开发）

仅通过 Docker Compose 启动基础设施中间件（PostgreSQL、Redis、Milvus Standalone）：

```powershell
docker compose up -d
docker compose ps
```

在宿主机启动后端（默认监听 `http://127.0.0.1:8000`）：

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

在宿主机启动前端（默认监听 `http://localhost:5173`）：

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

### 3. 模式二：全栈容器模式

一键构建并启动基础设施与前后端容器：

```powershell
docker compose --profile fullstack up -d --build
```

启动完成后访问 `http://localhost:5173`，后端 API 文档位于 `http://localhost:8000/docs`。

---

## 常用端口一览

| 服务 | 默认端口 | 说明 |
| :--- | :--- | :--- |
| Frontend（Vite / Nginx） | `5173` | 园区招商与企服智能工作台前端 |
| Backend（FastAPI & `/mcp`） | `8000` | REST / SSE 业务接口与 MCP 协议端点 |
| PostgreSQL | `5432` | 业务关系型数据与 LangGraph Checkpointer |
| Redis | `6379` | 多 Agent 事件总线与分布式锁 |
| Milvus | `19530` / `9091` | 产业政策向量检索服务与健康检查端口 |

---

## 运行自动化测试

后端测试（Pytest）：

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

前端测试与类型构建（Vitest + TypeScript + Vite）：

```powershell
cd frontend
npm.cmd run test
npm.cmd run build
```
