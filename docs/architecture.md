# 星河智谷 · 园区招商与企服智能工作台 架构设计文档

## 1. 平台定位与业务目标

**星河智谷产业园**招商与企业服务智能工作台面向园区内部运营团队，围绕「招商转化 → 入驻交付 → 在园企服与巡检预警」全生命周期构建多 Agent 协同工作流，核心设计原则如下：

- **透明协作**：实时呈现 3 个核心 Agent 的执行拓扑、思考节点与 MCP 工具调用依据。
- **人机协同（HITL）**：关键高影响节点（超底价特批、方案定稿、正式拆单下发、续租优惠推送）由 LangGraph 原生 `interrupt()` 暂停并交由对应权限角色审定放行。
- **确定性工具解耦**：房源硬约束筛选、政策切片向量检索、精确财务测算、合规红线核验与跨部门工单读写全部沉淀为标准 MCP 工具，避免纯自然语言推理产生的数值偏差。
- **双模式模型接入**：支持 OpenAI 兼容外部大模型 API（DeepSeek / 通义千问 / OpenAI 等），未配置外部 Key 时自动回退至内置本地推理与向量引擎，保障离线运行与测试稳定性。

---

## 2. 角色权限体系（RBAC）

系统采用 JWT + RBAC 鉴权，并支持在工作台顶栏快速切换当前工作角色以配合跨部门业务协同：

| 角色标识 | 中文名称 | 核心职责与权限边界 |
| :--- | :--- | :--- |
| `leasing_manager` | 招商专员 | 录入企业招商线索、发起招商多 Agent 方案生成、编辑与定稿《定制招商入驻方案书》、导出 Markdown / 打印 PDF |
| `approval_director` | 审批主管 | 审批超底价特批、合规风控拦截项及临期租户续租优惠方案，具备驳回修订或批准放行权限 |
| `service_specialist` | 企服专员 | 审核并下发跨部门入驻交付工单、推进看板状态流转、维护在园租户档案、处理日常企服工单与巡检预警 |
| `admin` | 园区管理员 | 全量业务数据管理、政策知识库文档上传与索引维护、模型参数与系统配置管理、全角色权限审计 |

---

## 3. LangGraph 3 核心 Agent 编排架构

系统以 **LangGraph StateGraph** 为多 Agent 编排内核，持久化状态存储于 PostgreSQL（`PostgresSaver`），通过 **3 个职责正交的核心 Agent** 覆盖园区全生命周期：

```mermaid
flowchart LR
    Intake["业务触发（线索/巡检/企服工单）"] --> A1["1. 招商方案 Agent\nLeasingAdvisor"]
    A1 -->|"生成房源+政策+报价方案"| A2["2. 合规风控 Agent\nComplianceReview"]
    A2 -->|"存在冲突/需修订"| A1
    A2 -->|"触发底价红线/合规特批"| H1["HITL 卡点 1：审批主管特批"]
    H1 -->|"批准放行"| H2["HITL 卡点 2：招商专员定稿"]
    A2 -->|"合规通过"| H2
    H2 -->|"方案生效"| A3["3. 企服运营 Agent\nTenantOps"]
    A3 -->|"生成跨部门拆单草案"| H3["HITL 卡点 3：入驻拆单确认"]
    H3 -->|"正式派单"| Board["入驻交付看板 & 租户档案"]
    Board -->|"周期/手动巡检"| A3
    A3 -->|"临期续租优惠建议"| H4["HITL 卡点 4：续租优惠审批"]
```

### 3.1 核心 Agent 职责说明

1. **招商方案 Agent（`LeasingAdvisor`）**
   - 解析企业行业、面积、层高/承重、预算与资质画像。
   - 调用空间房源、政策 RAG 与财务测算 MCP 工具，输出多维匹配评分、带原文引用的补贴测算与净入驻成本对比，生成结构化《定制招商入驻方案书》。
2. **合规风控 Agent（`ComplianceReview`）**
   - 独立交叉复核房源业态准入、政策适用楼宇/区域条件、报价底价红线与折扣审批等级。
   - 发现逻辑冲突时自动回退至 `LeasingAdvisor` 修订；涉及越权折扣或高风险条款时通过 `interrupt()` 挂起等待审批主管裁决。
3. **企服运营 Agent（`TenantOps`）**
   - 签约后自动拆解物业验房、IT 网络与门禁、工商/企服代办、法务签约等跨部门入驻工单。
   - 定时及手动巡检在园租户档案（合同 90 天内临期、可申报新政策、扩租需求信号），联动财务测算生成续租建议。
   - 对在园企业日常企服工单进行智能分类、SOP 匹配、SLA 设定与派单跟进。

### 3.2 关键 HITL 审批卡点（LangGraph `interrupt()` + `Command(resume=...)`）

1. **超底价特批卡点**：报价低于楼宇底价或触发风控规则时暂停，由 `approval_director` 批准、调整折扣或驳回。
2. **方案书定稿卡点**：合规复核通过后暂停，由 `leasing_manager` 在线审阅、编辑条款并确认定稿。
3. **跨部门入驻拆单确认卡点**：正式批量创建物业/IT/企服/法务工单前暂停，由 `service_specialist` 核对依赖与截止时间后放行。
4. **临期续租优惠下发卡点**：巡检触发临期续租挽留优惠方案前暂停，由 `approval_director` 审定后推送跟进。

---

## 4. 标准 MCP 工具服务设计（FastMCP）

系统内置单一标准 MCP Server（基于官方 `mcp` Python SDK 的 `FastMCP`，采用 Streamable HTTP 挂载于后端 `/mcp` 路径，同时支持以独立进程启动供外部 MCP 客户端接入）。全部确定性业务能力划分为 **4 组共 11 个标准工具**：

| 工具分组 | 工具名称 | 核心职责 | 底层数据源 |
| :--- | :--- | :--- | :--- |
| **空间房源工具** | `search_units` | 按面积、层高、承重、业态准入与预算硬约束筛选房源并综合评分 | PostgreSQL |
| **空间房源工具** | `get_unit_detail` | 查询指定房源与所属楼宇配套、物业标准与底价政策 | PostgreSQL |
| **空间房源工具** | `update_unit_lock` | 锁定或释放意向房源预留状态，防止多单撞房 | PostgreSQL + Redis 锁 |
| **政策 RAG 工具** | `search_policies` | 向量相似度检索 + 标量元数据过滤（行业/资质/补贴类型），返回条款原文出处 | Milvus + PostgreSQL |
| **政策 RAG 工具** | `estimate_policy_subsidy` | 结合政策条款与企业营收/面积/研发指标估算年度补贴金额与申报条件 | PostgreSQL |
| **测算与合规工具** | `calculate_lease_quote` | 确定性核算月租、年租、物业费、免租期、押金及扣补贴净入驻成本 | 确定性规则计算器 |
| **测算与合规工具** | `check_compliance_rules` | 校验业态准入、政策适用楼宇范围、底价红线与折扣审批级别 | PostgreSQL + 合规引擎 |
| **租户与工单工具** | `create_onboarding_workorders` | 批量拆建跨部门入驻交付工单（物业/IT/企服/法务）及依赖与 SLA | PostgreSQL |
| **租户与工单工具** | `scan_tenant_alerts` | 扫描合同临期、可申报新政策与扩租信号并生成预警记录 | PostgreSQL + Redis 巡检锁 |
| **租户与工单工具** | `dispatch_service_ticket` | 日常企服工单智能分类、SOP 匹配、SLA 设定与派发流转 | PostgreSQL + Milvus |
| **租户与工单工具** | `get_tenant_profile` | 查询在园企业完整档案、生效合同、历史补贴申报与工单记录 | PostgreSQL |

---

## 5. 基础设施职责与双模式部署

| 组件 | 选型版本 | 核心职责 |
| :--- | :--- | :--- |
| **PostgreSQL** | `postgres:15-alpine` | 存储楼宇房源、招商线索、方案书、租户档案、合同、工单、政策元数据、审批审计日志，以及 LangGraph `PostgresSaver` 检查点 |
| **Redis** | `redis:8.2` | 多 Agent 执行事件实时广播（Pub/Sub / Stream 支撑前端 SSE）、巡检定时任务分布式锁、房源锁防并发冲突与热点缓存 |
| **Milvus Standalone** | `milvusdb/milvus:v2.4.4`（配合 `etcd:v3.5.5` 与 `minio`） | 存储产业政策切片向量（支持 `MD / TXT / PDF` 上传解析）并执行向量检索与标量过滤 |
| **后端服务** | Python 3.13 + FastAPI + LangGraph + FastMCP | 提供 `/api/v1/*` REST 与 SSE 接口、`/mcp` 标准 MCP 服务端点及后台巡检调度 |
| **前端工作台** | React 18 + TypeScript + Vite + Tailwind CSS v3 | 现代浅色 B 端 SaaS 工作台，提供运营总览、3 Agent 协作拓扑、MCP 工具调用时间线、HITL 审批抽屉及全生命周期业务视图 |

**双模式运行说明**：
- **本地开发模式**：`docker compose up -d` 仅启动 PostgreSQL、Redis、Milvus 基础设施；前后端在宿主机本地热重载运行。
- **全栈容器模式**：`docker compose --profile fullstack up -d --build` 一键构建并拉起全套中间件与前后端容器。

---

## 6. 目录结构与 API 规划

```text
vb/
├── AGENTS.md                  # 工程提交与测试纪律
├── README.md                  # 快速启动与使用文档
├── docker-compose.yml         # 双模式 Docker 编排（默认中间件 + fullstack profile）
├── .env.example               # 环境变量模板
├── docs/
│   └── architecture.md        # 系统架构与里程碑设计文档
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py            # FastAPI 应用入口
│   │   ├── core/              # 配置管理、基础设施探针、安全鉴权
│   │   ├── api/               # /api/v1 业务与系统路由
│   │   ├── models/            # （阶段 2）SQLAlchemy 数据模型
│   │   ├── services/          # （阶段 2-5）业务服务、RAG 管道与巡检引擎
│   │   ├── mcp_server/        # （阶段 3）FastMCP 标准工具服务
│   │   └── agents/            # （阶段 4-5）LangGraph 3 核心 Agent 编排图
│   └── tests/                 # Pytest 单元与集成测试
└── frontend/
    ├── Dockerfile
    ├── nginx.conf
    ├── package.json
    ├── vite.config.ts
    └── src/
        ├── api/               # REST & SSE 客户端封装
        ├── types/             # TypeScript 领域类型定义
        ├── components/        # 通用与业务视图组件
        └── App.tsx            # 浅色 SaaS 工作台主框架
```

### API 命名空间规划
- `GET /api/v1/health`：后端服务存活检查
- `GET /api/v1/health/infra`：PostgreSQL / Redis / Milvus 并发连通探测
- `GET /api/v1/system/overview`：平台概览、3 核心 Agent 定义与 MCP 端点状态
- `/api/v1/auth/*`（阶段 2）：JWT 登录、当前用户信息与工作角色切换
- `/api/v1/units/*`、`/api/v1/leads/*`、`/api/v1/tenants/*`（阶段 2）：房源、线索、租户基础管理
- `/api/v1/policies/*`、`/mcp`（阶段 3）：政策文档上传、Milvus 检索与标准 FastMCP 协议挂载
- `/api/v1/workflows/leasing/*`、`/api/v1/approvals/*`（阶段 4）：LangGraph 招商协作触发、SSE 事件流、HITL 审批恢复与方案书导出
- `/api/v1/workorders/*`、`/api/v1/alerts/*`（阶段 5）：入驻拆单看板、巡检预警与日常企服工单

---

## 7. 六阶段实施路线与质量门禁

严格遵循仓库根目录 `AGENTS.md` 规范：**每阶段完成必须配套编写/更新测试并全量通过，然后创建独立 Git Commit**。

1. **阶段 1（当前）**：项目架构文档、双模式 Docker Compose（PG / Redis / Milvus）、FastAPI 与 React 工程骨架及健康探针测试。
2. **阶段 2**：PostgreSQL 数据模型、JWT + RBAC 权限体系、星河智谷产业园正式业务初始数据与基础 CRUD API。
3. **阶段 3**：Milvus 政策知识库（`MD / TXT / PDF` 解析切片与混合检索）+ FastMCP 标准工具服务（11 个工具挂载于 `/mcp`）。
4. **阶段 4**：LangGraph 3 核心 Agent 编排图、`PostgresSaver` 断点持久化、HITL 审批恢复、Redis + SSE 实时协作流与方案书导出。
5. **阶段 5**：入驻跨部门拆单看板、在园租户临期/政策/扩租自动巡检预警与日常企服工单流转。
6. **阶段 6**：React 浅色现代 B 端 SaaS 工作台全量业务页面、3 Agent 可视化拓扑与 MCP 追踪视图、端到端联调与回归验收。
