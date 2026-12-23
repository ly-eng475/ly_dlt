import { useEffect, useState } from 'react';
import {
  ArrowRight,
  Building2,
  ClipboardCheck,
  Clock,
  Lock,
  Sparkles,
  TrendingUp,
  Users,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { fetchDashboardSummary, fetchPendingApprovals } from '../api/client';
import type { ChatSession, DashboardSummary, UserInfo } from '../types/domain';

interface InsightDashboardPageProps {
  currentUser: UserInfo | null;
  onJumpToSession: (threadId: string) => void;
  onNavigate: (tab: string) => void;
}

const PIE_COLORS = ['#4f46e5', '#0284c7', '#10b981', '#f59e0b', '#ec4899', '#8b5cf6', '#64748b'];

export function InsightDashboardPage({
  currentUser,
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
        setRestrictedMsg(err instanceof Error ? err.message : '当前账号暂无经营总览权限');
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
            <h2 className="text-sm font-semibold text-amber-950">企业服务专享视图</h2>
            <p className="mt-1 text-xs leading-relaxed text-amber-800">{restrictedMsg}</p>
            <div className="mt-4 flex gap-2">
              <button
                type="button"
                onClick={() => onNavigate('chat')}
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
              >
                前往智能协同助手
              </button>
              <button
                type="button"
                onClick={() => onNavigate('tickets')}
                className="rounded-xl border border-amber-300 bg-white px-4 py-2 text-xs font-medium text-amber-900 hover:bg-amber-50"
              >
                查看本企业工单
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const buildingChartData = (summary?.building_stats ?? []).map((b) => ({
    name: b.code,
    出租率: b.occupancy_rate,
    空置套数: b.vacant_units,
  }));

  const industryChartData = (summary?.industry_distribution ?? []).map((item) => ({
    name: item.industry,
    value: item.count,
  }));

  return (
    <div className="space-y-5">
      {/* 顶部欢迎与快捷行动条 */}
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200/80 bg-white px-6 py-4 shadow-2xs">
        <div>
          <h2 className="text-base font-bold tracking-tight text-slate-900">
            欢迎回来，{currentUser?.display_name}
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            园区当前共管理 {summary?.total_buildings ?? 6} 栋楼宇、{summary?.total_units ?? 48} 套空间单元，{summary?.active_tenants ?? 32} 家企业在园经营。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onNavigate('assets')}
            className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            空间与招商台账
          </button>
          <button
            type="button"
            onClick={() => onNavigate('chat')}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-2xs hover:bg-indigo-700"
          >
            <Sparkles className="h-3.5 w-3.5" />
            发起智能协同
          </button>
        </div>
      </section>

      {/* 4 大核心经营指标卡片 */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            label: '园区整体出租率',
            value: summary ? `${summary.occupancy_rate}%` : '—',
            sub: summary ? `在租 ${summary.leased_units} / ${summary.total_units} 套 · 空置率 ${summary.vacancy_rate}%` : '',
            icon: TrendingUp,
            iconBg: 'bg-indigo-50 text-indigo-600',
          },
          {
            label: '月度租金营收',
            value: summary ? `¥${summary.monthly_rent_wan} 万` : '—',
            sub: summary ? `已租面积 ${summary.leased_area_sqm.toLocaleString()} ㎡` : '',
            icon: Building2,
            iconBg: 'bg-emerald-50 text-emerald-600',
          },
          {
            label: '长周期空置关注',
            value: summary ? `${summary.vacant_over_30d_units} 套` : '—',
            sub: summary ? `空置超 30 天 · 总可租空置 ${summary.available_units} 套 (${summary.vacant_area_sqm}㎡)` : '',
            icon: Clock,
            iconBg: 'bg-amber-50 text-amber-600',
          },
          {
            label: '在园企业与在办服务',
            value: summary ? `${summary.active_tenants} 家` : '—',
            sub: summary ? `活跃工单 ${summary.open_tickets} 件 · 待核准事项 ${summary.pending_hitl} 项` : '',
            icon: Users,
            iconBg: 'bg-sky-50 text-sky-600',
          },
        ].map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-2xs"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500">{card.label}</span>
                <div className={`rounded-xl p-2 ${card.iconBg}`}>
                  <Icon className="h-4 w-4" />
                </div>
              </div>
              <div className="mt-3 text-2xl font-bold tracking-tight text-slate-900">
                {loading ? '…' : card.value}
              </div>
              <div className="mt-1 text-[11px] text-slate-400">{card.sub}</div>
            </div>
          );
        })}
      </section>

      {/* 可视化图表区：楼宇出租率柱状图 + 产业分布环形图 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-2xs lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">各楼宇出租率概览</h3>
              <p className="text-[11px] text-slate-400">按面积口径统计六大主要楼宇实时去化率（%）</p>
            </div>
          </div>
          <div className="h-60 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={buildingChartData} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
                <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#64748b' }} axisLine={false} tickLine={false} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: '#94a3b8' }} axisLine={false} tickLine={false} unit="%" />
                <Tooltip
                  cursor={{ fill: '#f8fafc' }}
                  contentStyle={{
                    borderRadius: 12,
                    border: '1px solid #e2e8f0',
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="出租率" fill="#4f46e5" radius={[8, 8, 0, 0]} maxBarSize={38} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-2xs lg:col-span-5">
          <div className="mb-3">
            <h3 className="text-sm font-semibold text-slate-900">在园企业产业结构</h3>
            <p className="text-[11px] text-slate-400">覆盖主导产业集群分布占比</p>
          </div>
          <div className="grid grid-cols-1 items-center gap-3 sm:grid-cols-2">
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={industryChartData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={48}
                    outerRadius={76}
                    paddingAngle={3}
                  >
                    {industryChartData.map((_, idx) => (
                      <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      borderRadius: 12,
                      border: '1px solid #e2e8f0',
                      fontSize: 12,
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="space-y-2 text-xs">
              {industryChartData.map((item, idx) => (
                <div key={item.name} className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 truncate">
                    <span
                      className="h-2.5 w-2.5 shrink-0 rounded-full"
                      style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
                    />
                    <span className="truncate text-slate-700">{item.name}</span>
                  </div>
                  <span className="font-semibold text-slate-900">{item.value} 家</span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>

      {/* 底部：楼宇去化明细 + 我的待办审批 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-2xs lg:col-span-7">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-900">楼宇空间资产明细</h3>
            <button
              type="button"
              onClick={() => onNavigate('assets')}
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-800"
            >
              查看全部空间
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 text-[11px] text-slate-400">
                  <th className="py-2 font-medium">楼宇名称</th>
                  <th className="py-2 font-medium">业态定位</th>
                  <th className="py-2 font-medium">出租率</th>
                  <th className="py-2 font-medium">可租空置</th>
                  <th className="py-2 font-medium">超 30 天空置</th>
                  <th className="py-2 font-medium">空置面积</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(summary?.building_stats ?? []).map((b) => (
                  <tr key={b.code} className="hover:bg-slate-50/70">
                    <td className="py-2.5 font-semibold text-slate-900">
                      {b.code} · {b.name}
                    </td>
                    <td className="py-2.5 text-slate-600">{b.building_type}</td>
                    <td className="py-2.5 font-semibold text-slate-800">{b.occupancy_rate}%</td>
                    <td className="py-2.5 text-slate-600">
                      {b.vacant_units} / {b.total_units} 套
                    </td>
                    <td className="py-2.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          b.vacant_over_30d > 0
                            ? 'bg-amber-50 text-amber-800'
                            : 'bg-emerald-50 text-emerald-700'
                        }`}
                      >
                        {b.vacant_over_30d} 套
                      </span>
                    </td>
                    <td className="py-2.5 text-slate-600">{b.vacant_area_sqm} ㎡</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-2xs lg:col-span-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <ClipboardCheck className="h-4 w-4 text-indigo-600" />
              待处理审批事项 ({pendingList.length})
            </h3>
            <button
              type="button"
              onClick={() => onNavigate('tickets')}
              className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
            >
              工单中心
            </button>
          </div>
          {pendingList.length === 0 ? (
            <div className="flex h-44 flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 text-center text-xs text-slate-400">
              <p>当前暂无待核准业务事项</p>
              <p className="mt-1 text-[11px]">所有审批与任务派发均已处理完毕</p>
            </div>
          ) : (
            <div className="space-y-2.5">
              {pendingList.slice(0, 5).map((sess) => (
                <div
                  key={sess.thread_id}
                  className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/50 px-3.5 py-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="truncate font-semibold text-slate-900">
                      {sess.pending_hitl?.action_label ?? sess.title}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-500">
                      发起人：{sess.pending_hitl?.initiator_display_name ?? sess.username} · 待{' '}
                      {sess.required_approver_role_label || '发起人'} 处理
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onJumpToSession(sess.thread_id)}
                    className="shrink-0 rounded-lg bg-indigo-600 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-indigo-700"
                  >
                    去审批
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
