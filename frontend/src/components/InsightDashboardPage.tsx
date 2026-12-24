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

const PIE_COLORS = ['#1E40AF', '#0284C7', '#059669', '#D97706', '#475569', '#2563EB', '#0F766E'];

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
      <div className="park-card border-amber-200 bg-amber-50/70 p-6">
        <div className="flex items-start gap-3">
          <div className="rounded-lg bg-amber-100 p-2.5 text-amber-700">
            <Lock className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-amber-950">当前岗位权限提示</h2>
            <p className="mt-1 text-xs leading-relaxed text-amber-800">{restrictedMsg}</p>
            <div className="mt-4 flex gap-2">
              <button
                type="button"
                onClick={() => onNavigate('chat')}
                className="park-btn-primary"
              >
                前往智能协同助手
              </button>
              <button
                type="button"
                onClick={() => onNavigate('tickets')}
                className="park-btn-secondary"
              >
                进入工单中心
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
  const industryTotal = industryChartData.reduce((acc, item) => acc + item.value, 0);

  return (
    <div className="space-y-6">
      {/* 顶部清爽页面头（融入画布，突出主次） */}
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              欢迎回来，{currentUser?.display_name}
            </h2>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200/80 bg-emerald-50/80 px-2.5 py-0.5 text-[11px] font-medium text-emerald-700">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              运营数据实时同步
            </span>
          </div>
          <p className="mt-1.5 text-xs text-slate-500">
            园区当前共纳管{' '}
            <span className="park-num font-semibold text-slate-700">
              {summary?.total_buildings ?? 6}
            </span>{' '}
            栋楼宇、
            <span className="park-num font-semibold text-slate-700">
              {summary?.total_units ?? 48}
            </span>{' '}
            套空间单元、
            <span className="park-num font-semibold text-slate-700">
              {summary?.active_tenants ?? 32}
            </span>{' '}
            家在园企业。
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => onNavigate('assets')}
            className="park-btn-secondary"
          >
            <Building2 className="h-3.5 w-3.5 text-slate-500" />
            空间与招商台账
          </button>
          <button
            type="button"
            onClick={() => onNavigate('chat')}
            className="park-btn-primary"
          >
            <Sparkles className="h-3.5 w-3.5" />
            发起智能协同
          </button>
        </div>
      </section>

      {/* 4 大核心经营指标 Bento 卡片 */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            label: '园区整体出租率',
            value: summary ? `${summary.occupancy_rate}%` : '—',
            sub: summary
              ? `在租 ${summary.leased_units} / ${summary.total_units} 套 · 空置率 ${summary.vacancy_rate}%`
              : '',
            icon: TrendingUp,
            accentTop: 'bg-[#1E40AF]',
            iconBg: 'bg-blue-50 text-[#1E40AF]',
            progress: summary?.occupancy_rate,
          },
          {
            label: '月度租金营收',
            value: summary ? `¥${summary.monthly_rent_wan} 万` : '—',
            sub: summary ? `已租面积 ${summary.leased_area_sqm.toLocaleString()} ㎡` : '',
            icon: Building2,
            accentTop: 'bg-emerald-600',
            iconBg: 'bg-emerald-50 text-emerald-700',
          },
          {
            label: '长周期空置关注',
            value: summary ? `${summary.vacant_over_30d_units} 套` : '—',
            sub: summary
              ? `空置超 30 天 · 总空置 ${summary.available_units} 套 (${summary.vacant_area_sqm.toLocaleString()} ㎡)`
              : '',
            icon: Clock,
            accentTop: 'bg-[#D97706]',
            iconBg: 'bg-amber-50 text-[#D97706]',
          },
          {
            label: '在园企业与在办服务',
            value: summary ? `${summary.active_tenants} 家` : '—',
            sub: summary
              ? `活跃工单 ${summary.open_tickets} 件 · 待核准 ${summary.pending_hitl} 项`
              : '',
            icon: Users,
            accentTop: 'bg-sky-600',
            iconBg: 'bg-sky-50 text-sky-700',
          },
        ].map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="park-card-hover relative overflow-hidden p-5"
            >
              <span className={`absolute inset-x-0 top-0 h-[2.5px] ${card.accentTop}`} />
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-500">{card.label}</span>
                <div className={`flex h-8 w-8 items-center justify-center rounded-lg ${card.iconBg}`}>
                  <Icon className="h-4 w-4" />
                </div>
              </div>
              <div className="park-num mt-3 text-[28px] font-semibold leading-none tracking-tight text-slate-900">
                {loading ? '…' : card.value}
              </div>
              {typeof card.progress === 'number' && (
                <div className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-[#1E40AF] transition-all duration-500"
                    style={{ width: `${Math.min(100, Math.max(0, card.progress))}%` }}
                  />
                </div>
              )}
              <div className="park-num mt-2.5 text-[11.5px] text-slate-500">{card.sub}</div>
            </div>
          );
        })}
      </section>

      {/* 可视化图表区 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className="park-card p-5 lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">各楼宇出租率概览</h3>
              <p className="mt-0.5 text-[11.5px] text-slate-500">
                按面积口径统计园区各主要楼宇实时去化率（%）
              </p>
            </div>
            <span className="park-badge bg-blue-50 text-[#1E40AF]">实时去化口径</span>
          </div>
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={buildingChartData} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
                <defs>
                  <linearGradient id="parkBarGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#1E40AF" stopOpacity={0.96} />
                    <stop offset="100%" stopColor="#3B82F6" stopOpacity={0.78} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fontSize: 12, fill: '#475569', fontWeight: 500 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  domain={[0, 100]}
                  tick={{ fontSize: 11, fill: '#94A3B8' }}
                  axisLine={false}
                  tickLine={false}
                  unit="%"
                />
                <Tooltip
                  cursor={{ fill: 'rgba(30, 64, 175, 0.04)' }}
                  contentStyle={{
                    borderRadius: 10,
                    border: '1px solid #E2E8F0',
                    boxShadow: '0 8px 20px rgba(15, 23, 42, 0.08)',
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="出租率" fill="url(#parkBarGrad)" radius={[6, 6, 0, 0]} maxBarSize={42} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="park-card p-5 lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">在园企业产业结构</h3>
              <p className="mt-0.5 text-[11.5px] text-slate-500">主导产业集群数量与分布占比</p>
            </div>
            <span className="park-num text-xs font-semibold text-slate-500">
              共 {industryTotal} 家
            </span>
          </div>
          <div className="grid grid-cols-1 items-center gap-4 sm:grid-cols-2">
            <div className="relative h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={industryChartData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={54}
                    outerRadius={80}
                    paddingAngle={2.5}
                    strokeWidth={0}
                  >
                    {industryChartData.map((_, idx) => (
                      <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      borderRadius: 10,
                      border: '1px solid #E2E8F0',
                      boxShadow: '0 8px 20px rgba(15, 23, 42, 0.08)',
                      fontSize: 12,
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                <span className="park-num text-xl font-semibold text-slate-900">
                  {industryTotal}
                </span>
                <span className="text-[10.5px] text-slate-400">在园企业</span>
              </div>
            </div>

            <div className="space-y-2.5 text-xs">
              {industryChartData.map((item, idx) => {
                const pct = industryTotal > 0 ? Math.round((item.value / industryTotal) * 100) : 0;
                return (
                  <div key={item.name} className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <span
                        className="h-2.5 w-2.5 shrink-0 rounded-full"
                        style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
                      />
                      <span className="truncate text-slate-700">{item.name}</span>
                    </div>
                    <div className="park-num shrink-0 text-right">
                      <span className="font-semibold text-slate-900">{item.value} 家</span>
                      <span className="ml-1.5 text-[11px] text-slate-400">{pct}%</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      </div>

      {/* 底部：楼宇去化明细 + 待处理审批事项 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className="park-card overflow-hidden lg:col-span-7">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
            <h3 className="text-sm font-semibold text-slate-900">楼宇空间资产明细</h3>
            <button
              type="button"
              onClick={() => onNavigate('assets')}
              className="inline-flex items-center gap-1 text-xs font-medium text-[#1E40AF] transition-colors hover:text-[#1E3A8A]"
            >
              查看全部空间
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] font-medium text-slate-500">
                  <th className="px-5 py-2.5">楼宇名称</th>
                  <th className="px-3 py-2.5">业态定位</th>
                  <th className="px-3 py-2.5">出租率</th>
                  <th className="px-3 py-2.5">可租空置</th>
                  <th className="px-3 py-2.5">超 30 天空置</th>
                  <th className="px-5 py-2.5 text-right">空置面积</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(summary?.building_stats ?? []).map((b) => (
                  <tr key={b.code} className="transition-colors hover:bg-slate-50/70">
                    <td className="px-5 py-3 font-semibold text-slate-900">
                      <span className="park-num mr-1.5 inline-flex h-5 items-center rounded bg-slate-100 px-1.5 font-mono text-[11px] font-semibold text-slate-700">
                        {b.code}
                      </span>
                      {b.name}
                    </td>
                    <td className="px-3 py-3 text-slate-600">{b.building_type}</td>
                    <td className="px-3 py-3">
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-14 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full bg-[#1E40AF]"
                            style={{ width: `${Math.min(100, b.occupancy_rate)}%` }}
                          />
                        </div>
                        <span className="park-num font-semibold text-slate-800">
                          {b.occupancy_rate}%
                        </span>
                      </div>
                    </td>
                    <td className="park-num px-3 py-3 text-slate-600">
                      {b.vacant_units} / {b.total_units} 套
                    </td>
                    <td className="px-3 py-3">
                      <span
                        className={`park-badge park-num ${
                          b.vacant_over_30d > 0
                            ? 'bg-amber-50 text-amber-800'
                            : 'bg-emerald-50 text-emerald-700'
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            b.vacant_over_30d > 0 ? 'bg-amber-500' : 'bg-emerald-500'
                          }`}
                        />
                        {b.vacant_over_30d} 套
                      </span>
                    </td>
                    <td className="park-num px-5 py-3 text-right text-slate-600">
                      {b.vacant_area_sqm.toLocaleString()} ㎡
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="park-card flex flex-col lg:col-span-5">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <ClipboardCheck className="h-4 w-4 text-[#1E40AF]" />
              <span>待处理审批事项</span>
              <span className="park-num rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
                {pendingList.length}
              </span>
            </h3>
            <button
              type="button"
              onClick={() => onNavigate('tickets')}
              className="text-xs font-medium text-[#1E40AF] transition-colors hover:text-[#1E3A8A]"
            >
              工单中心
            </button>
          </div>

          <div className="flex-1 p-5">
            {pendingList.length === 0 ? (
              <div className="flex h-48 flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/40 text-center">
                <div className="flex h-10 w-10 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
                  <ClipboardCheck className="h-5 w-5" />
                </div>
                <p className="mt-2.5 text-xs font-medium text-slate-600">当前暂无待核准业务事项</p>
                <p className="mt-1 text-[11px] text-slate-400">所有审批与任务派发均已处理完毕</p>
              </div>
            ) : (
              <div className="space-y-2.5">
                {pendingList.slice(0, 5).map((sess) => {
                  const isL2 = sess.pending_risk_level === 'L2';
                  return (
                    <div
                      key={sess.thread_id}
                      className="group relative flex items-center justify-between gap-3 overflow-hidden rounded-xl border border-slate-200/80 bg-slate-50/50 py-3 pl-4 pr-3.5 text-xs transition-all hover:border-slate-300 hover:bg-white"
                    >
                      <span
                        className={`absolute inset-y-0 left-0 w-1 ${
                          isL2 ? 'bg-rose-500' : 'bg-[#D97706]'
                        }`}
                      />
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="truncate font-semibold text-slate-900">
                            {sess.pending_hitl?.action_label ?? sess.title}
                          </span>
                          <span
                            className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                              isL2
                                ? 'bg-rose-50 text-rose-700'
                                : 'bg-amber-50 text-amber-800'
                            }`}
                          >
                            {isL2 ? '管理核准' : '待确认'}
                          </span>
                        </div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          发起人：{sess.pending_hitl?.initiator_display_name ?? sess.username} · 待{' '}
                          {sess.required_approver_role_label || '发起人'} 处理
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onJumpToSession(sess.thread_id)}
                        className="park-btn-primary shrink-0 px-3 py-1.5 text-[11.5px]"
                      >
                        去审批
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
