# 园区智营罗盘（ParkOps Agent）

面向产业园区**内部运营团队**的 **AI 智慧运营与企业服务协同平台**，基于 **FastAPI + LangGraph（Supervisor + 3 专业 Agent）+ FastMCP（15 个标准工具）+ Milvus（Dense/Sparse `WeightedRanker` + 父子分块 Policy RAG）+ PostgreSQL + Redis + React/TypeScript** 构建。

完整架构与五步安全流水线说明请查看 [docs/architecture.md](docs/architecture.md)，生产环境部署细节请查看 [docs/production_deployment.md](docs/production_deployment.md)。

---

## 核心特性

1. **内部运营专属三岗权限体系（RBAC）**：系统仅面向园区内部运营工作人员开放（`park_admin` 园区总经理、`leasing_manager` 招商经理、`ops_dispatcher` 物业企服调度员），全链路 JWT 鉴权与岗位越权硬隔离。
2. **Supervisor + 3 专业 Agent 协同**：`ParkInsightAgent`（经营分析）、`AssetDecisionAgent`（招商匹配）、`EnterpriseServiceAgent`（政策咨询 / 企服申请 / 故障报修三合一），支持 SSE 实时流式输出与最近 6 轮多轮上下文记忆。
3. **15 个 FastMCP 标准业务工具（`/mcp`）**：全量 Pydantic 参数校验 + PostgreSQL `tool_call_logs` 持久化追踪。
4. **三道独立工具安检门 + HITL 人工确认 + 二次复查**：Pydantic 入参校验 → RBAC 岗位硬鉴权 → L0/L1/L2 风险分级；仅对「招商任务创建（L1）、工单提交（L1）、工单派单（L2）、工单关闭（L2）」启用 LangGraph `interrupt()` + `PostgresSaver` 存盘，支持确认、修改参数后重检、取消/驳回及恢复后二次校验。
5. **Policy RAG 防过期防幻觉**：4 类政策文档 Parent-Child 父子分块 + Milvus `FLOAT_VECTOR` & `SPARSE_FLOAT_VECTOR` 双路召回 + `WeightedRanker` + Rerank + 证据不足自动拒答，支持 Word（`.docx`）政策上传与自动切片入库。
6. **紧急安全红线与运维告警**：火灾、电梯困人、触电、严重漏水等高危事件跳过 AI 审批流，立即触发应急指引、写入高危审计日志，并支持企业微信 / 钉钉 / 飞书 Webhook 实时推送。
7. **完整业务闭环**：涵盖经营总览（Recharts 图表）、房源与招商客户台账、统一企服工单流转、制度知识库管理、Excel/CSV 批量导入导出、账号权限管理与 Redis 接口限流。

---

## 环境要求

- **Docker & Docker Compose**（用于一键运行 PostgreSQL、Redis、Milvus，或全栈容器）
- 若采用本地开发模式，还需：**Python 3.11+**、**Node.js 20+**

---

## 快速启动

### 方式一：Docker Compose 全栈一键启动（推荐，免配 Python / Node 环境）

```bash
# 1. 克隆仓库并进入项目目录
git clone https://github.com/ly-eng475/ly_dlt.git
cd ly_dlt

# 2. 复制环境变量模板（按需填入大模型 API Key；留空也可直接使用内置本地引擎运行）
cp .env.example .env

# 3. 首次启动建议在 .env 中设置 AUTO_SEED=true 并替换强 JWT_SECRET_KEY，然后一键拉起全栈服务
docker compose --profile fullstack up -d --build
```

启动完成后直接访问：`http://localhost:5173`（后端接口文档：`http://localhost:8000/docs`）。

---

### 方式二：本地开发模式启动（基础设施走 Docker，前后端本地热重载）

#### 1. 准备环境变量

将根目录的 `.env.example` 复制为 `.env`（`.env` 已在 `.gitignore` 中被忽略，不会被提交到 Git）：

```powershell
Copy-Item .env.example .env
```

> 说明：`.env` 中 `LLM_API_KEY` / `EMBEDDING_API_KEY` / `RERANKER_API_KEY` 均为**可选项**。
> - 留空时，系统自动启用内置本地引擎，可零成本跑通全部业务流程、检索与 HITL 审批；
> - 填入任意 OpenAI 兼容大模型接口（如阿里云百炼、DeepSeek、SiliconFlow、本地 Ollama）并重启后端即可接入真实大模型推理。

#### 2. 启动 PostgreSQL / Redis / Milvus 基础设施

```powershell
docker compose up -d
```

#### 3. 安装依赖并启动后端服务

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

> macOS / Linux 请将 `.\.venv\Scripts\` 替换为 `./.venv/bin/`。

#### 4. 安装依赖并启动前端工作台

```powershell
cd frontend
npm install
npm run dev
```

打开浏览器访问：`http://localhost:5173`

---

## 默认业务数据规模与内部体验账号

系统默认采用 `SEED_SCALE=full` 自动幂等写入完整产业园区业务验证数据（纯核心业务表合计 **12,316 条**）：
- **16 栋楼宇**（`A1~A4` 研发办公、`B1~B4` 研发中试/智造厂房、`C1~C4` 独栋总部/低空研发、`D1~D4` 生物医药/新材料/绿色能源）
- **640 个空间单元**（出租率约 79%，含 60+ 套空置超 30 天去化重点房源）
- **136 家在园企业档案**（覆盖 10 大主导产业与完整物业维保范围边界）
- **1,200 条招商需求线索**、**1,800 条招商跟进任务**、**8,500 条近 24 个月企业服务工单**、**24 份政策与规范文档**（Milvus 父子分块检索）

同时自动初始化以下 3 个内部运营岗位账号（默认密码均为 `Park@2026`）：

| 用户名 | 姓名 | 内部岗位 | 权限范围 |
|---|---|---|---|
| `wang_director` | 王志远 | 园区总经理 (`park_admin`) | 全局经营总览、全量业务协作、知识库/账号/系统运维管理 |
| `chen_leasing` | 陈明远 | 招商经理 (`leasing_manager`) | 招商匹配、房源客户管理、内部底价政策查询、招商任务创建 |
| `zhao_dispatch` | 赵建华 | 物业企服调度员 (`ops_dispatcher`) | 企服与物业工单受理/派单/关闭、常规政策查询（不可查招商底价） |

---

## 自动化测试与评测

```powershell
# 1. 后端全量单元测试与集成测试（自动隔离真实 .env API Key，不消耗额度）
cd backend
.\.venv\Scripts\pytest.exe -v

# 2. 端到端 Agent 评测套件（360 组全链路场景，自动输出四大核心指标与 docs/eval_report_360.md）
.\.venv\Scripts\python.exe -m eval.run_eval

# 3. 前端测试与生产构建检查
cd ..\frontend
npm run test
npm run build
```
