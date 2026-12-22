import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  Building2,
  CheckCircle2,
  ClipboardList,
  Cpu,
  Database,
  FileText,
  Kanban,
  LayoutDashboard,
  RefreshCw,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  Wrench,
  AlertTriangle,
  XCircle,
} from 'lucide-react';
import { fetchInfraHealth, fetchSystemOverview } from './api/client';
import type {
  HealthState,
  InfraHealthResponse,
  ServiceHealth,
  SystemOverviewResponse,
} from './types/system';

type NavKey =
  | 'overview'
  | 'leasing'
  | 'units'
  | 'policies'
  | 'onboarding'
  | 'tenants'
  | 'tickets'
  | 'mcp'
  | 'settings';

interface NavItem {
  key: NavKey;
  label: string;
  group: string;
  stage: string;
  description: string;
  icon: typeof LayoutDashboard;
}

const NAV_ITEMS: NavItem[] = [
  {
    key: 'overview',
    label: '运营总览',
    group: '工作台',
    stage: '阶段 1 已就绪',
    description: '实时监控园区平台基础设施状态、3 核心 Agent 编排架构与 MCP 协议端点。',
    icon: LayoutDashboard,
  },
  {
    key: 'leasing',
    label: '招商智能工作台',
    group: '招商转化',
    stage: '阶段 4 交付',
    description: '基于 LangGraph 实时展示 3 Agent 协作拓扑、MCP 工具调用轨迹与 HITL 审批卡点，在线生成并导出定制招商入驻方案书。',
    icon: Sparkles,
  },
  {
    key: 'units',
    label: '房源资产',
    group: '招商转化',
    stage: '阶段 2 交付',
    description: '管理星河智谷产业园各栋楼宇与房源面积、层高、承重、业态准入、底价标准及锁定状态。',
    icon: Building2,
  },
  {
    key: 'policies',
    label: '产业政策库',
    group: '招商转化',
    stage: '阶段 3 交付',
    description: '支持上传 MD / TXT / PDF 产业政策文档，自动切片写入 Milvus 向量库并支持带原文出处的混合检索。',
    icon: FileText,
  },
  {
    key: 'onboarding',
    label: '入驻交付看板',
    group: '在园企服',
    stage: '阶段 5 交付',
    description: '方案确认后自动拆解物业验房、IT 网络与门禁、工商企服、法务签约跨部门工单并可视化跟进 SLA。',
    icon: Kanban,
  },
  {
    key: 'tenants',
    label: '在园租户与预警',
    group: '在园企服',
    stage: '阶段 5 交付',
    description: '管理在园企业全生命周期档案，定期与手动巡检合同临期、政策申报机会与扩租信号。',
    icon: Users,
  },
  {
    key: 'tickets',
    label: '企服工单',
    group: '在园企服',
    stage: '阶段 5 交付',
    description: '在园企业日常企服诉求智能分诊、SOP 匹配、SLA 计时与跨部门协同闭环。',
    icon: ClipboardList,
  },
  {
    key: 'mcp',
    label: 'MCP 工具中心',
    group: '平台架构',
    stage: '阶段 3 交付',
    description: '展示挂载于 /mcp 的 FastMCP 标准工具清单、入参 Schema、调用耗时统计与服务状态。',
    icon: Wrench,
  },
  {
    key: 'settings',
    label: '系统设置',
    group: '平台架构',
    stage: '阶段 2 / 4 交付',
    description: '配置 OpenAI 兼容大模型 API 与 Embedding 参数、RBAC 角色权限及巡检周期。',
    icon: Settings,
  },
];

const NAV_GROUPS = ['工作台', '招商转化', '在园企服', '平台架构'];

function renderHealthBadge(status: HealthState) {
  if (status === 'healthy') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
        <CheckCircle2 className="h-3.5 w-3.5" />
        正常
      </span>
    );
  }
  if (status === 'degraded') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-200">
        <AlertTriangle className="h-3.5 w-3.5" />
        降级
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-medium text-rose-700 ring-1 ring-inset ring-rose-200">
      <XCircle className="h-3.5 w-3.5" />
      不可用
    </span>
  );
}

export function App() {
  const [activeNav, setActiveNav] = useState<NavKey>('overview');
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [infra, setInfra] = useState<InfraHealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshingInfra, setRefreshingInfra] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadInitialData = useCallback(async () => {
    setLoading(true);
    setErrorMessage(null);
    try {
      const [overviewData, infraData] = await Promise.all([
        fetchSystemOverview(),
        fetchInfraHealth(),
      ]);
      setOverview(overviewData);
      setInfra(infraData);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : '无法连接后端服务');
    } finally {
      setLoading(false);
    }
  }, []);

  const handleRefreshInfra = useCallback(async () => {
    setRefreshingInfra(true);
    setErrorMessage(null);
    try {
      const infraData = await fetchInfraHealth();
      setInfra(infraData);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : '基础设施状态刷新失败');
    } finally {
      setRefreshingInfra(false);
    }
  }, []);

  useEffect(() => {
    void loadInitialData();
  }, [loadInitialData]);

  const currentNav = NAV_ITEMS.find((item) => item.key === activeNav) ?? NAV_ITEMS[0];
  const serviceList: ServiceHealth[] = infra
    ? [infra.services.postgres, infra.services.redis, infra.services.milvus]
    : [];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* 左侧导航栏 */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-200 bg-white">
        <div className="flex items-center gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
            <Building2 className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-slate-900">
              {overview?.park_name ?? '星河智谷产业园'}
            </div>
            <div className="truncate text-xs text-slate-500">招商与企服智能工作台</div>
          </div>
        </div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4" aria-label="主导航">
          {NAV_GROUPS.map((group) => (
            <div key={group}>
              <div className="mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {group}
              </div>
              <ul className="space-y-0.5">
                {NAV_ITEMS.filter((item) => item.group === group).map((item) => {
                  const Icon = item.icon;
                  const isActive = item.key === activeNav;
                  return (
                    <li key={item.key}>
                      <button
                        type="button"
                        onClick={() => setActiveNav(item.key)}
                        className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
                          isActive
                            ? 'bg-indigo-50 font-medium text-indigo-700'
                            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                        }`}
                      >
                        <Icon
                          className={`h-4 w-4 shrink-0 ${
                            isActive ? 'text-indigo-600' : 'text-slate-400'
                          }`}
                        />
                        <span className="truncate">{item.label}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="border-t border-slate-200 px-4 py-3 text-xs text-slate-500">
          <div className="flex items-center justify-between">
            <span>平台版本</span>
            <span className="font-mono font-medium text-slate-700">
              v{overview?.version ?? '0.1.0'}
            </span>
          </div>
        </div>
      </aside>

      {/* 右侧主内容区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3.5">
          <div>
            <h1 className="text-lg font-semibold text-slate-900">{currentNav.label}</h1>
            <p className="text-xs text-slate-500">
              {overview?.app_name ?? '星河智谷 · 园区招商与企服智能工作台'}
            </p>
          </div>

          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700">
              <Cpu className="h-3.5 w-3.5 text-indigo-600" />
              {overview?.llm_engine_label ?? '内置本地引擎'}
            </span>

            <button
              type="button"
              onClick={() => void handleRefreshInfra()}
              disabled={refreshingInfra}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshingInfra ? 'animate-spin' : ''}`} />
              刷新状态
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-6">
          {errorMessage && (
            <div
              role="alert"
              className="mb-5 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
            >
              <span>{errorMessage}</span>
              <button
                type="button"
                onClick={() => void loadInitialData()}
                className="rounded-md bg-white px-3 py-1 text-xs font-medium text-rose-700 ring-1 ring-inset ring-rose-200 hover:bg-rose-100"
              >
                重试连接
              </button>
            </div>
          )}

          {activeNav === 'overview' ? (
            <div className="mx-auto max-w-6xl space-y-6">
              {/* 基础设施连通状态 */}
              <section aria-label="基础设施状态">
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Database className="h-4 w-4 text-indigo-600" />
                    <h2 className="text-sm font-semibold text-slate-900">基础设施实时状态</h2>
                  </div>
                  {infra && (
                    <span className="text-xs text-slate-500">
                      整体状态：
                      <strong
                        className={
                          infra.status === 'healthy' ? 'text-emerald-700' : 'text-amber-700'
                        }
                      >
                        {infra.status === 'healthy' ? '全部健康' : '部分降级'}
                      </strong>
                    </span>
                  )}
                </div>

                {loading && !infra ? (
                  <div className="grid gap-4 md:grid-cols-3">
                    {['PostgreSQL', 'Redis', 'Milvus'].map((name) => (
                      <div
                        key={name}
                        className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                      >
                        <div className="text-sm font-medium text-slate-700">{name}</div>
                        <div className="mt-2 text-xs text-slate-400">正在探测连接状态...</div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="grid gap-4 md:grid-cols-3">
                    {serviceList.map((service) => (
                      <div
                        key={service.name}
                        className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-sm font-semibold text-slate-900">
                            {service.name}
                          </span>
                          {renderHealthBadge(service.status)}
                        </div>
                        <p className="mt-2 text-xs text-slate-600">{service.detail}</p>
                        <div className="mt-3 flex items-center gap-1 text-[11px] text-slate-400">
                          <Activity className="h-3.5 w-3.5" />
                          <span>响应延迟：{service.latency_ms} ms</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {/* 3 核心 Agent 编排总览 */}
              <section aria-label="核心 Agent 架构">
                <div className="mb-3 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Bot className="h-4 w-4 text-indigo-600" />
                    <h2 className="text-sm font-semibold text-slate-900">
                      LangGraph 三核心 Agent 编排
                    </h2>
                  </div>
                  <span className="text-xs text-slate-500">
                    共 {overview?.agents.length ?? 3} 个核心协作 Agent
                  </span>
                </div>

                <div className="grid gap-4 lg:grid-cols-3">
                  {(overview?.agents ?? []).map((agent) => (
                    <article
                      key={agent.key}
                      className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <h3 className="text-sm font-semibold text-slate-900">{agent.name}</h3>
                          <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                            {agent.key}
                          </span>
                        </div>
                        <p className="mt-1 text-xs font-medium text-indigo-600">{agent.role}</p>
                        <p className="mt-2.5 text-xs leading-relaxed text-slate-600">
                          {agent.summary}
                        </p>
                      </div>

                      <div className="mt-4 space-y-2.5 border-t border-slate-100 pt-3">
                        <div>
                          <div className="mb-1 text-[11px] font-medium text-slate-400">
                            绑定 MCP 工具域
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {agent.tool_domains.map((domain) => (
                              <span
                                key={domain}
                                className="rounded-md bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700"
                              >
                                {domain}
                              </span>
                            ))}
                          </div>
                        </div>

                        <div>
                          <div className="mb-1 text-[11px] font-medium text-slate-400">
                            人工审批卡点（HITL）
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {agent.hitl_gates.map((gate) => (
                              <span
                                key={gate}
                                className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700"
                              >
                                <ShieldCheck className="h-3 w-3" />
                                {gate}
                              </span>
                            ))}
                          </div>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              </section>

              {/* 标准 MCP 服务端点卡片 */}
              <section
                aria-label="MCP 工具服务"
                className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                      <Wrench className="h-5 w-5" />
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <h2 className="text-sm font-semibold text-slate-900">
                          标准 MCP 工具服务端点
                        </h2>
                        <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
                          {overview?.mcp.path ?? '/mcp'}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-slate-600">
                        传输协议：{overview?.mcp.transport ?? 'Streamable HTTP (FastMCP)'} · 覆盖空间房源、政策 RAG、测算合规与租户工单共{' '}
                        {overview?.mcp.planned_tool_count ?? 11} 个确定性工具。
                      </p>
                    </div>
                  </div>

                  <span className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200">
                    {overview?.mcp.status ?? '阶段 3 挂载就绪'}
                  </span>
                </div>
              </section>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex items-center justify-between gap-4">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                    <currentNav.icon className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="text-base font-semibold text-slate-900">{currentNav.label}</h2>
                    <p className="text-xs text-slate-500">模块分组：{currentNav.group}</p>
                  </div>
                </div>
                <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
                  {currentNav.stage}
                </span>
              </div>
              <p className="mt-4 text-sm leading-relaxed text-slate-600">
                {currentNav.description}
              </p>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
