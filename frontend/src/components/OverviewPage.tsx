import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  Building2,
  CheckCircle2,
  ClipboardList,
  Database,
  FileText,
  ShieldCheck,
  Users,
  Wrench,
  XCircle,
} from 'lucide-react';
import type { DashboardSummary, WorkflowRun } from '../types/domain';
import type {
  HealthState,
  InfraHealthResponse,
  ServiceHealth,
  SystemOverviewResponse,
} from '../types/system';

interface OverviewPageProps {
  overview: SystemOverviewResponse | null;
  infra: InfraHealthResponse | null;
  summary: DashboardSummary | null;
  pendingApprovals: WorkflowRun[];
  loading: boolean;
  onOpenWorkflow: (threadId: string) => void;
  onNavigate: (nav: string) => void;
}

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

export function OverviewPage({
  overview,
  infra,
  summary,
  pendingApprovals,
  loading,
  onOpenWorkflow,
  onNavigate,
}: OverviewPageProps) {
  const serviceList: ServiceHealth[] = infra
    ? [infra.services.postgres, infra.services.redis, infra.services.milvus]
    : [];

  const kpiCards = [
    {
      label: '可租 / 总房源',
      value: summary ? `${summary.available_units} / ${summary.total_units}` : '--',
      sub: summary ? `当前出租率 ${summary.occupancy_rate}%` : '加载中',
      icon: Building2,
      target: 'units',
    },
    {
      label: '活跃招商线索',
      value: summary ? String(summary.active_leads) : '--',
      sub: '支持一键启动 3 Agent 方案',
      icon: FileText,
      target: 'leasing',
    },
    {
      label: '待审批 HITL 卡点',
      value: summary ? String(summary.pending_approvals) : '--',
      sub: '超底价 / 定稿 / 拆单 / 续租',
      icon: ShieldCheck,
      target: 'leasing',
    },
    {
      label: '在园企业 / 预警',
      value: summary ? `${summary.active_tenants} 家 / ${summary.open_alerts} 条` : '--',
      sub: '临期、扩租与政策申报提醒',
      icon: Users,
      target: 'tenants',
    },
    {
      label: '进行中工单',
      value: summary ? String(summary.open_workorders) : '--',
      sub: '入驻交付与日常企服工单',
      icon: ClipboardList,
      target: 'onboarding',
    },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      {/* 园区核心运营指标 */}
      <section aria-label="核心运营指标" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        {kpiCards.map((card) => {
          const Icon = card.icon;
          return (
            <button
              key={card.label}
              type="button"
              onClick={() => onNavigate(card.target)}
              className="rounded-xl border border-slate-200 bg-white p-4 text-left shadow-sm transition-all hover:border-indigo-300 hover:shadow"
            >
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>{card.label}</span>
                <Icon className="h-4 w-4 text-indigo-500" />
              </div>
              <div className="mt-2 text-xl font-semibold text-slate-900">{card.value}</div>
              <div className="mt-1 text-[11px] text-slate-500">{card.sub}</div>
            </button>
          );
        })}
      </section>

      {/* 待人工审批卡点快捷列表 */}
      {pendingApprovals.length > 0 && (
        <section
          aria-label="待审批卡点"
          className="rounded-xl border border-amber-200 bg-amber-50/60 p-4 shadow-sm"
        >
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
              <ShieldCheck className="h-4 w-4 text-amber-600" />
              待处理人工审批卡点（{pendingApprovals.length}）
            </div>
            <span className="text-xs text-amber-700">LangGraph interrupt() 断点挂起中</span>
          </div>
          <div className="grid gap-2.5 md:grid-cols-2">
            {pendingApprovals.slice(0, 4).map((run) => {
              const company =
                String(run.pending_payload?.company_name ?? '') ||
                String((run.result_payload?.lead as Record<string, unknown> | undefined)?.company_name ?? run.thread_id);
              const gateLabel = String(run.pending_payload?.gate_label ?? run.pending_gate ?? '待审批');
              return (
                <div
                  key={run.thread_id}
                  className="flex items-center justify-between rounded-lg border border-amber-200 bg-white px-3.5 py-2.5"
                >
                  <div className="min-w-0">
                    <div className="truncate text-xs font-semibold text-slate-900">
                      {company} · {gateLabel}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-500">
                      需审批角色：{run.required_role_label || run.required_role}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenWorkflow(run.thread_id)}
                    className="inline-flex shrink-0 items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-indigo-700"
                  >
                    去审批
                    <ArrowRight className="h-3 w-3" />
                  </button>
                </div>
              );
            })}
          </div>
        </section>
      )}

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
              <strong className={infra.status === 'healthy' ? 'text-emerald-700' : 'text-amber-700'}>
                {infra.status === 'healthy' ? '全部健康' : '部分降级'}
              </strong>
            </span>
          )}
        </div>

        {loading && !infra ? (
          <div className="grid gap-4 md:grid-cols-3">
            {['PostgreSQL', 'Redis', 'Milvus'].map((name) => (
              <div key={name} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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
                  <span className="text-sm font-semibold text-slate-900">{service.name}</span>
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
            <h2 className="text-sm font-semibold text-slate-900">LangGraph 三核心 Agent 编排</h2>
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
                <p className="mt-2.5 text-xs leading-relaxed text-slate-600">{agent.summary}</p>
              </div>

              <div className="mt-4 space-y-2.5 border-t border-slate-100 pt-3">
                <div>
                  <div className="mb-1 text-[11px] font-medium text-slate-400">绑定 MCP 工具域</div>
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
                <h2 className="text-sm font-semibold text-slate-900">标准 MCP 工具服务端点</h2>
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

          <button
            type="button"
            onClick={() => onNavigate('mcp')}
            className="rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700 ring-1 ring-inset ring-indigo-200 hover:bg-indigo-100"
          >
            {overview?.mcp.status ?? '运行中（11 个工具已注册）'}
          </button>
        </div>
      </section>
    </div>
  );
}
