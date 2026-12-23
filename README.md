# 园区智营罗盘（ParkOps Agent）

面向产业园区运营管理与企业综合服务场景的 **AI 智慧运营与企业服务协同平台**，基于 **FastAPI + LangGraph（Supervisor + 3 专业 Agent）+ FastMCP（15 个标准工具）+ Milvus（Dense/Sparse `WeightedRanker` + 父子分块 Policy RAG）+ PostgreSQL + Redis + React/TypeScript** 构建。

完整架构与五步安全流水线说明请查看 [docs/architecture.md](docs/architecture.md)。

---

## 核心特性

1. **Supervisor + 3 专业 Agent 协同**：`ParkInsightAgent`（经营分析）、`AssetDecisionAgent`（招商匹配）、`EnterpriseServiceAgent`（政策咨询 / 企服申请 / 故障报修三合一），按需单 Agent 或三 Agent 联合作战。
2. **15 个 FastMCP 标准业务工具（`/mcp`）**：全量 Pydantic 参数校验 + PostgreSQL `tool_call_logs` 持久化追踪。
3. **三道独立工具安检门 + HITL 三分支 + 二次复查**：Pydantic 入参校验 → RBAC/租户隔离硬鉴权 → L0/L1/L2 风险分级；对招商任务创建（L1）、工单提交（L1）、工单派单（L2）、工单关闭（L2）启用 LangGraph `interrupt()` + `PostgresSaver` 存盘，支持确认、修改绕回安检重检、取消/驳回，以及恢复后的权限、状态机与幂等键二次复查。
4. **Policy RAG 防过期防幻觉**：4 类文档 Parent-Child 父子分块 + Milvus `FLOAT_VECTOR` & `SPARSE_FLOAT_VECTOR` 双路召回 + `WeightedRanker` + Rerank + 证据不足自动拒答。
5. **🚨 紧急安全红线**：火灾、电梯困人、触电、严重漏水等危及人身安全事件跳过 AI 审批流，秒弹 24h 应急电话 / 119 指引并写入高危审计日志。

---

## 快速启动

```powershell
# 1. 启动 PostgreSQL / Redis / Milvus 基础设施
docker compose up -d

# 2. 启动后端服务（http://127.0.0.1:8000，Swagger：/docs，MCP：/mcp/）
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000

# 3. 启动前端工作台（http://localhost:5173）
cd frontend
npm.cmd run dev
```

## 自动化测试与评测

```powershell
# 后端全量测试
cd backend
.\.venv\Scripts\pytest.exe -v

# 一键运行自动化评测报告
.\.venv\Scripts\python.exe -m eval.run_eval

# 前端测试与构建
cd ..\frontend
npm.cmd run test
npm.cmd run build
```
