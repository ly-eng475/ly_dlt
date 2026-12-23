import { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  Building2,
  CheckCircle2,
  Clock,
  Cpu,
  Lock,
  ShieldCheck,
} from 'lucide-react';
import { fetchDashboardSummary, fetchPendingApprovals } from '../api/client';
import type { ChatSession, DashboardSummary, UserInfo } from '../types/domain';
import type { InfraHealthResponse, SystemOverviewResponse } from '../types/system';

interface InsightDashboardPageProps {
  currentUser: UserInfo | null;
  overview: SystemOverviewResponse | null;
  infra: InfraHealthResponse | null;
  onJumpToSession: (threadId: string) => void;
  onNavigate: (tab: string) => void;
}

export function InsightDashboardPage({
  currentUser,
  overview,
  infra,
  onJumpToSession,
  onNavigate,
}: InsightDashboardPageProps) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [pendingList, setPendingList] = useState<ChatSession[]>([]);
  const [restrictedMsg, setRestrictedMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setRestrictedMsg(null);
      try {
        const [sum, pend] = await Promise.all([
          fetchDashboardSummary(),
          fetchPendingApprovals().catch(() => []),
        ]);
        if (!active) return;
        setSummary(sum);
        setPendingList(pend);
      } catch (err) {
        if (!active) return;
        setSummary(null);
        setRestrictedMsg(err instanceof Error ? err.message : '无法加载经营看板');
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [currentUser?.username]);

  if (restrictedMsg && !summary) {
    return (
      <div className="rounded-2xl border border-amber-200 bg-amber-50/70 p-6">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-amber-100 p-2.5 text-amber-700">
            <Lock className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-amber-950">
              RBAC 数据隔离提示 · 受限入驻企业租户视图
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-amber-800">{restrictedMsg}</p>
            <p className="mt-2 text-xs text-amber-700">
              入驻企业租户（当前：{currentUser?.display_name}）仅可查阅公开政策文档、本企业档案与本企业服务工单；如需查看全园区经营 KPI，请在右上角切换为「园区总经理 / 招商经理 / 物业企服调度员」。
            </p>
            <div className="mt-4 flex gap-2">
              <button
                type="button"
                onClick={() => onNavigate('chat')}
                className="rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
              >
                返回 AI 协同工作台
              </button>
              <button
                type="button"
                onClick={() => onNavigate('tickets')}
                className="rounded-lg border border-amber-300 bg-white px-3.5 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-50"
              >
                查看本企业工单与档案
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* 顶部 6 大经营 KPI 指标卡片 */}
      <section className="grid grid-cols-2 gap-3.5 lg:grid-cols-6">
        {[
          {
            label: '园区整体出租率',
            value: summary ? `${summary.occupancy_rate}%` : '—',
            sub: summary ? `空置率 ${summary.vacancy_rate}%` : '',
            accent: 'text-indigo-600',
          },
          {
            label: '空置单元 / 超 30 天',
            value: summary ? `${summary.available_units} / ${summary.vacant_over_30d_units}` : '—',
            sub: summary ? `空置面积 ${summary.vacant_area_sqm}㎡` : '',
            accent: 'text-amber-600',
          },
          {
            label: '月度租金营收',
            value: summary ? `${summary.monthly_rent_wan} 万` : '—',
            sub: summary ? `在租 ${summary.leased_units}/${summary.total_units} 套` : '',
            accent: 'text-emerald-600',
          },
          {
            label: '在园企业 / 招商线索',
            value: summary ? `${summary.active_tenants} / ${summary.active_leads}` : '—',
            sub: summary ? `覆盖 ${summary.total_buildings} 栋楼宇` : '',
            accent: 'text-sky-600',
          },
          {
            label: '待审批 HITL / 活跃工单',
            value: summary ? `${summary.pending_hitl} / ${summary.open_tickets}` : '—',
            sub: summary ? `现行有效政策 ${summary.active_policies} 份` : '',
            accent: 'text-rose-600',
          },
          {
            label: 'MCP 累计工具调用',
            value: summary ? `${summary.total_tool_calls}` : '—',
            sub: 'PostgreSQL 持久化审计',
            accent: 'text-slate-900',
          },
        ].map((card) => (
          <div
            key={card.label}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
          >
            <div className="text-[11px] font-medium text-slate-500">{card.label}</div>
            <div className={`mt-1.5 text-xl font-bold tracking-tight ${card.accent}`}>
              {loading ? '…' : card.value}
            </div>
            <div className="mt-1 text-[11px] text-slate-400">{card.sub}</div>
          </div>
        ))}
      </section>

      {/* 待办 HITL 审批快速入口 + 基础设施实时探针 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs lg:col-span-7">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <Building2 className="h-4 w-4 text-indigo-600" />
              六大楼宇出租率与长周期空置态势
            </h3>
            <span className="text-xs text-slate-400">数据源：PostgreSQL 实时聚合</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 text-[11px] text-slate-400">
                  <th className="py-2 font-medium">楼宇</th>
                  <th className="py-2 font-medium">业态定位</th>
                  <th className="py-2 font-medium">出租率</th>
                  <th className="py-2 font-medium">空置套数</th>
                  <th className="py-2 font-medium">超 30 天空置</th>
                  <th className="py-2 font-medium">空置面积</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(summary?.building_stats ?? []).map((b) => (
                  <tr key={b.code} className="hover:bg-slate-50/70">
                    <td className="py-2.5 font-semibold text-slate-800">
                      {b.code} · {b.name}
                    </td>
                    <td className="py-2.5 text-slate-600">{b.building_type}</td>
                    <td className="py-2.5">
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full bg-indigo-500"
                            style={{ width: `${Math.min(100, b.occupancy_rate)}%` }}
                          />
                        </div>
                        <span className="font-mono font-medium text-slate-700">
                          {b.occupancy_rate}%
                        </span>
                      </div>
                    </td>
                    <td className="py-2.5 font-mono text-slate-700">
                      {b.vacant_units} / {b.total_units}
                    </td>
                    <td className="py-2.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          b.vacant_over_30d > 0
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-50 text-emerald-700'
                        }`}
                      >
                        {b.vacant_over_30d} 套
                      </span>
                    </td>
                    <td className="py-2.5 font-mono text-slate-600">{b.vacant_area_sqm} ㎡</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="space-y-4 lg:col-span-5">
          {/* 行业分布 */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <h3 className="mb-3 flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <BarChart3 className="h-4 w-4 text-sky-600" />
              在园企业主导产业分布
            </h3>
            <div className="space-y-2.5">
              {(summary?.industry_distribution ?? []).map((item) => {
                const pct = summary?.active_tenants
                  ? Math.round((item.count / summary.active_tenants) * 100)
                  : 0;
                return (
                  <div key={item.industry} className="text-xs">
                    <div className="mb-1 flex justify-between text-slate-700">
                      <span className="font-medium">{item.industry}</span>
                      <span className="font-mono text-slate-500">
                        {item.count} 家 ({pct}%)
                      </span>
                    </div>
                    <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                      <div
                        className="h-full rounded-full bg-sky-500"
                        style={{ width: `${Math.max(8, pct)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* 待处理 HITL 审批提醒 */}
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="mb-2.5 flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
                <Clock className="h-4 w-4 text-amber-600" />
                当前待处理 L1 / L2 人工审批 ({pendingList.length})
              </h3>
            </div>
            {pendingList.length === 0 ? (
              <div className="rounded-lg bg-slate-50 px-3 py-3 text-xs text-slate-500">
                当前暂无挂起的 HITL 写操作，所有 L0 查询已全自动直通完成。
              </div>
            ) : (
              <div className="space-y-2">
                {pendingList.slice(0, 4).map((sess) => (
                  <div
                    key={sess.thread_id}
                    className="flex items-center justify-between rounded-lg border border-amber-200 bg-amber-50/50 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 pr-2">
                      <div className="truncate font-medium text-slate-900">
                        [{sess.pending_risk_level}] {sess.pending_hitl?.action_label ?? sess.title}
                      </div>
                      <div className="text-[11px] text-slate-500">
                        会话 {sess.thread_id} · 需 {sess.required_approver_role_label || '发起人'} 确认
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => onJumpToSession(sess.thread_id)}
                      className="shrink-0 rounded-lg bg-amber-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-amber-700"
                    >
                      前往处理
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>
      </div>

      {/* 3 个专业 Agent 架构卡 + 基础设施连通条 */}
      <section className="grid grid-cols-1 gap-3.5 lg:grid-cols-3">
        {(overview?.agents ?? []).map((agent) => (
          <div
            key={agent.key}
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Cpu className="h-4 w-4 text-indigo-600" />
                <h4 className="text-sm font-semibold text-slate-900">{agent.name}</h4>
              </div>
              <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
                {agent.risk_badge}
              </span>
            </div>
            <div className="mt-1 font-mono text-[11px] text-slate-400">{agent.key}</div>
            <p className="mt-2 text-xs leading-relaxed text-slate-600">{agent.summary}</p>
            <div className="mt-3 flex flex-wrap gap-1">
              {agent.tools.map((t) => (
                <span
                  key={t}
                  className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700"
                >
                  {t}
                </span>
              ))}
            </div>
          </div>
        ))}
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
            <Activity className="h-4 w-4 text-emerald-600" />
            底层数据与基础设施实时探针（PostgreSQL + Redis + Milvus）
          </h3>
          <span className="inline-flex items-center gap-1 text-xs text-slate-500">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
            {overview?.mcp.transport} · {overview?.mcp.planned_tool_count} 工具在线
          </span>
        </div>
        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
          {Object.values(infra?.services ?? {}).map((svc) => (
            <div
              key={svc.name}
              className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 px-3.5 py-2.5 text-xs"
            >
              <div>
                <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                  <CheckCircle2
                    className={`h-3.5 w-3.5 ${
                      svc.status === 'healthy' ? 'text-emerald-600' : 'text-rose-500'
                    }`}
                  />
                  {svc.name}
                </div>
                <div className="mt-0.5 text-[11px] text-slate-500">{svc.detail}</div>
              </div>
              <span className="font-mono text-[11px] text-slate-600">
                {svc.latency_ms !== null ? `${svc.latency_ms} ms` : svc.status}
              </span>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
