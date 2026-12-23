# 园区智营罗盘（ParkOps Agent）架构设计文档

## 1. 平台定位与五步全景流水线

**园区智营罗盘（ParkOps Agent）**是面向产业园区运营管理与企业综合服务场景的多 Agent 智能协同平台。系统以 **LangGraph StateGraph（Supervisor + 3 专业 Agent）+ FastMCP（15 个标准业务工具）+ Policy RAG（Milvus Dense/Sparse `WeightedRanker` + 父子分块 + Reranker）** 为核心，严格遵循五步业务安全流水线：

```mermaid
flowchart TD
    E["🚨 紧急安全红线（火灾/电梯困人/触电/严重漏水）"] --> E1["跳过 AI 审批流 · 秒弹应急值班电话 / 119 并留痕"]
    S1["第 1 步：FastAPI 认证 / RBAC 硬鉴权 → Supervisor 意图拆解与路由"] --> S2
    S2["第 2 步：3 个专业 Agent 协同（ParkInsight / AssetDecision / EnterpriseService）+ Policy RAG"] --> S3
    S3["第 3 步：三道独立工具安检门（① Pydantic 入参校验 → ② 身份与租户权限校验 → ③ Tool Policy 风险分级）"]
    S3 -->|"L0 只读/试算"| L0["绿灯直通 → Supervisor 汇总直接答复"]
    S3 -->|"L1 本人确认写入"| S4["第 4 步：LangGraph interrupt + PostgresSaver 存盘（操作预览 / 审批队列）"]
    S3 -->|"L2 管理员审批写入"| S4
    S4 -->|"决策 A：确认 / 批准"| S5["第 5 步：Command Resume 读档 → 二次复查（权限+状态机+幂等键）→ FastMCP 写库 → 审计留痕"]
    S4 -->|"决策 B：修改 / 退回修改"| S3
    S4 -->|"决策 C：取消 / 驳回"| REJ["不写库 · 保留只读分析 · 记录审计日志"]
```

---

## 2. 身份认证与 4 类 RBAC 角色隔离

| 角色标识 | 角色名称 | 典型场景与硬权限边界 |
| :--- | :--- | :--- |
| `park_admin` | 园区总经理 / 管理员 | 查看全园经营 KPI、触发三 Agent 联查、审批全部 L1/L2 写操作、维护政策知识库与系统模型参数 |
| `leasing_manager` | 招商经理 | 检索空置空间与企业需求、房源匹配与租金测算、发起并确认 L1 招商跟进任务；不可越权审批 L2 物业派单/关单 |
| `ops_dispatcher` | 物业 / 企服调度员 | 统一工单中心调度、审批 L2 派单（`assign_ticket`）、按状态机推进进度（`update_ticket_status`）与 L2 关单（`close_ticket`） |
| `tenant_user` | 入驻企业租户（受限） | 仅可查询本企业档案、查询公开有效政策、提交并自确认本企业 L1 报修/企服工单；**服务端硬鉴权禁止查看园区经营 KPI、他企档案与内部招商底价资料** |

---

## 3. Supervisor + 3 个专业 Agent 与 15 个 FastMCP 业务工具

全部 15 个工具通过 FastMCP 挂载于 `/mcp`，统一采用 Pydantic 强类型入参校验，并将每一次调用（入参、结果摘要、风险等级、耗时、状态）持久化至 PostgreSQL `tool_call_logs` 表：

| 所属 Agent | 工具名称 | 风险等级 | 核心能力 |
| :--- | :--- | :--- | :--- |
| `ParkInsightAgent`（经营分析 · 纯只读） | `query_park_kpis` | L0 | 园区整体出租率、空置率、在园企业数、均价与月度营收概览 |
| `ParkInsightAgent` | `query_occupancy_statistics` | L0 | 分楼宇出租率、空置面积与空置超 30 天空间统计 |
| `ParkInsightAgent` | `query_enterprise_distribution` | L0 | 在园企业行业分布、高新/专精特新资质结构与营收规模分析 |
| `AssetDecisionAgent`（招商匹配 · 含 L1 写） | `query_vacant_spaces` | L0 | 按楼宇类型、面积、层高、承重、空置时长筛选空置空间 |
| `AssetDecisionAgent` | `query_enterprise_requirements` | L0 | 查询潜在客户及在园扩租企业的招商需求线索 |
| `AssetDecisionAgent` | `match_enterprise_to_space` | L0 | 企业需求与空置房源多维硬约束匹配与评分排序 |
| `AssetDecisionAgent` | `calculate_lease_plan` | L0 | 租赁方案财务测算草稿（月租、年租、物业费、免租期、押金与补贴净成本） |
| `AssetDecisionAgent` | `create_leasing_followup_task` | **L1** | 需发起人确认：向招商任务表写入正式跟进/带看任务 |
| `EnterpriseServiceAgent`（企业综合服务三合一） | `retrieve_industry_policy` | L0 | 触发 Policy RAG（过滤过期/权限 + Milvus 双路混合检索 + Rerank + 父块恢复 + 证据质检） |
| `EnterpriseServiceAgent` | `query_enterprise_profile` | L0 | 查询企业档案、承租房源、物业维保范围边界与历史工单（租户隔离） |
| `EnterpriseServiceAgent` | `query_ticket_status` | L0 | 查询统一工单中心进度、派单人与状态流转历史（租户隔离） |
| `EnterpriseServiceAgent` | `create_service_ticket` | **L1** | 需发起人确认：校验企业身份与物业范围、展示工单预览后写入统一工单（`ticket_type` 区分政策申请/企服诉求/故障报修） |
| `EnterpriseServiceAgent` | `assign_ticket` | **L2** | 需管理员/调度员审批：将工单正式派发给对应物业/企服处理班组（`open → assigned`） |
| `EnterpriseServiceAgent` | `update_ticket_status` | L2 受控 | 过三道安检门 + 强制工单状态机校验（`assigned → in_progress → resolved`） |
| `EnterpriseServiceAgent` | `close_ticket` | **L2** | 需管理员/调度员审批：核验已解决状态后正式关单结案（`resolved → closed`） |

---

## 4. Policy RAG 双路混合检索与防幻觉机制

1. **离线建库**：覆盖 4 类正式文档（`产业扶持政策`、`人才补贴政策`、`企业服务 SOP`、`招商资料`/`租赁规范`），解析清洗并绑定 `doc_type`、`visibility`（`public`/`internal`）、`effective_date`、`expiry_date` 元数据；采用 **Parent-Child 父子分块**，将父块存 PostgreSQL `policy_parent_chunks`，子块经 BGE-M3（接口优先 / 本地引擎兜底）生成 `FLOAT_VECTOR`（Dense）与 `SPARSE_FLOAT_VECTOR`（Sparse）写入 Milvus `parkops_policy_kb`。
2. **在线检索**：Query 改写拆解 → **先按用户角色权限与当前有效期过滤（自动剔除过期政策与租户无权查看的内部资料）** → Milvus `hybrid_search`（Dense + Sparse + `WeightedRanker`）双路召回 → BGE-Reranker-Large 精排 → 还原父块完整上下文 → **证据质检**（置信度低于阈值或无有效证据时明确拒答并建议转人工，绝不编造政策）。

---

## 5. 基础设施与评测体系

- **PostgreSQL 15**：承载楼宇、空间、企业、招商需求、跟进任务、统一工单、政策与父块、会话记录、LangGraph `PostgresSaver` 检查点、`tool_call_logs` 与 `audit_logs`。
- **Redis 8.2**：承载多轮会话上下文缓存、SSE 实时轨迹推送、幂等键保护与分布式锁。
- **Milvus 2.4.4**：承载 Policy RAG `FLOAT_VECTOR` + `SPARSE_FLOAT_VECTOR` 双路混合检索与 `WeightedRanker` 融合。
- **自动化评测（`backend/eval/`）**：围绕意图路由、15 个 MCP 工具参数校验、过期/权限过滤与证据不足拒答、L0/L1/L2 分级与修改回环重检、幂等键防重单及紧急红线直通输出量化评估指标。
