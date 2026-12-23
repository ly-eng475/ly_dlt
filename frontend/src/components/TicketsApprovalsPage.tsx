import { useEffect, useState } from 'react';
import {
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Lock,
  Plus,
  ShieldAlert,
  Wrench,
} from 'lucide-react';
import {
  createServiceTicketManual,
  downloadAuthenticatedFile,
  fetchPendingApprovals,
  fetchServiceTickets,
  fetchTenants,
  transitionTicketManual,
} from '../api/client';
import type { ChatSession, ServiceTicket, Tenant, UserInfo } from '../types/domain';

interface TicketsApprovalsPageProps {
  currentUser: UserInfo | null;
  onJumpToSession: (threadId: string) => void;
}

const TICKET_TYPE_LABELS: Record<string, { label: string; badge: string }> = {
  policy_application: { label: '政策补贴申请', badge: 'bg-indigo-50 text-indigo-700' },
  enterprise_request: { label: '综合企服申请', badge: 'bg-sky-50 text-sky-700' },
  repair_request: { label: '物业故障报修', badge: 'bg-amber-50 text-amber-800' },
};

const TICKET_STATUS_LABELS: Record<string, { label: string; badge: string }> = {
  open: { label: '待派单 (open)', badge: 'bg-rose-50 text-rose-700' },
  assigned: { label: '已派单 (assigned)', badge: 'bg-amber-50 text-amber-800' },
  in_progress: { label: '处理中 (in_progress)', badge: 'bg-sky-50 text-sky-700' },
  resolved: { label: '已解决 (resolved)', badge: 'bg-emerald-50 text-emerald-700' },
  closed: { label: '已结案 (closed)', badge: 'bg-slate-100 text-slate-600' },
};

export function TicketsApprovalsPage({
  currentUser,
  onJumpToSession,
}: TicketsApprovalsPageProps) {
  const [subTab, setSubTab] = useState<'tickets' | 'approvals' | 'tenants'>('tickets');
  const [tickets, setTickets] = useState<ServiceTicket[]>([]);
  const [approvals, setApprovals] = useState<ChatSession[]>([]);
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [typeFilter, setTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [showNewTicket, setShowNewTicket] = useState(false);
  const [tkForm, setTkForm] = useState({
    ticket_type: 'repair_request',
    company_name: '',
    unit_code: 'B2-305',
    title: '',
    description: '',
    priority: 'medium',
  });
  const [opMsg, setOpMsg] = useState<string | null>(null);

  const isTenant = currentUser?.role === 'tenant_user';
  const canDispatch =
    currentUser?.role === 'park_admin' || currentUser?.role === 'ops_dispatcher';

  async function reloadData() {
    try {
      const [tkList, appList, tenList] = await Promise.all([
        fetchServiceTickets({
          ticket_type: typeFilter || undefined,
          status: statusFilter || undefined,
        }),
        fetchPendingApprovals(),
        fetchTenants(),
      ]);
      setTickets(tkList);
      setApprovals(appList);
      setTenants(tenList);
    } catch {
      // 忽略瞬时请求异常
    }
  }

  useEffect(() => {
    void reloadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.username, typeFilter, statusFilter]);

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    setOpMsg(null);
    try {
      const res = await createServiceTicketManual({
        ...tkForm,
        company_name: tkForm.company_name.trim() || tenants[0]?.company_name || '在园企业',
        category: tkForm.ticket_type === 'repair_request' ? '暖通工程' : '企业综合服务',
      });
      setOpMsg(`已创建工单 ${res.ticket_no}`);
      setTkForm((p) => ({ ...p, title: '', description: '' }));
      setShowNewTicket(false);
      await reloadData();
    } catch (err) {
      setOpMsg(err instanceof Error ? err.message : '建单失败');
    }
  }

  async function handleQuickTransition(tk: ServiceTicket, targetStatus: string) {
    setOpMsg(null);
    let assigneeName: string | undefined;
    if (targetStatus === 'assigned') {
      const input = window.prompt(`请指定工单 ${tk.ticket_no} 承接人员：`, '张师傅');
      if (!input) return;
      assigneeName = input.trim();
    }
    try {
      await transitionTicketManual(tk.id, {
        target_status: targetStatus,
        assignee_name: assigneeName,
        note: `后台操作流转至 ${targetStatus}`,
      });
      setOpMsg(`工单 ${tk.ticket_no} 已流转至 ${targetStatus}`);
      await reloadData();
    } catch (err) {
      setOpMsg(err instanceof Error ? err.message : '状态流转失败');
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: 'tickets', label: `统一服务工单 (${tickets.length})`, icon: Wrench },
            { id: 'approvals', label: `L1/L2 待办审批 (${approvals.length})`, icon: ClipboardCheck },
            { id: 'tenants', label: `在园企业档案 (${tenants.length})`, icon: Building2 },
          ].map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSubTab(item.id as 'tickets' | 'approvals' | 'tenants')}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200/70'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>

        {subTab === 'tickets' && (
          <div className="flex items-center gap-2 text-xs">
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="">全部工单类型</option>
              <option value="policy_application">政策补贴申请</option>
              <option value="enterprise_request">综合企服申请</option>
              <option value="repair_request">物业故障报修</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="">全部状态</option>
              <option value="open">待派单 (open)</option>
              <option value="assigned">已派单 (assigned)</option>
              <option value="in_progress">处理中 (in_progress)</option>
              <option value="resolved">已解决 (resolved)</option>
              <option value="closed">已结案 (closed)</option>
            </select>
            <button
              type="button"
              onClick={() =>
                void downloadAuthenticatedFile('/api/v1/export/tickets?format=xlsx', 'parkops_tickets.xlsx')
              }
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              导出 Excel
            </button>
            <button
              type="button"
              onClick={() => setShowNewTicket((v) => !v)}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1.5 font-medium text-white hover:bg-indigo-700"
            >
              <Plus className="h-3.5 w-3.5" />
              手工建单
            </button>
          </div>
        )}
        {subTab === 'tenants' && (
          <button
            type="button"
            onClick={() =>
              void downloadAuthenticatedFile('/api/v1/export/tenants?format=xlsx', 'parkops_tenants.xlsx')
            }
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" />
            导出企业台账 Excel
          </button>
        )}
      </div>

      {opMsg && (
        <div className="rounded-lg border border-indigo-200 bg-indigo-50 px-3.5 py-2 text-xs text-indigo-800">
          {opMsg}
        </div>
      )}

      {subTab === 'tickets' && showNewTicket && (
        <form
          onSubmit={(e) => void handleCreateTicket(e)}
          className="grid grid-cols-1 gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3.5 md:grid-cols-6"
        >
          <select
            value={tkForm.ticket_type}
            onChange={(e) => setTkForm((p) => ({ ...p, ticket_type: e.target.value }))}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
          >
            <option value="repair_request">物业故障报修</option>
            <option value="enterprise_request">综合企服申请</option>
            <option value="policy_application">政策补贴申请</option>
          </select>
          <input
            value={tkForm.unit_code}
            onChange={(e) => setTkForm((p) => ({ ...p, unit_code: e.target.value }))}
            placeholder="单元编号（如 B2-305）"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            value={tkForm.title}
            onChange={(e) => setTkForm((p) => ({ ...p, title: e.target.value }))}
            placeholder="工单标题"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            value={tkForm.description}
            onChange={(e) => setTkForm((p) => ({ ...p, description: e.target.value }))}
            placeholder="详细说明"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs md:col-span-2"
            required
          />
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            提交工单
          </button>
        </form>
      )}

      {isTenant && (
        <div className="flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-800">
          <Lock className="h-4 w-4 shrink-0 text-amber-600" />
          服务端 RBAC 硬隔离已生效：当前仅展示您所属企业（{currentUser?.display_name}）的工单、待确认审批与企业档案。
        </div>
      )}

      {/* 统一企业服务工单表 */}
      {subTab === 'tickets' && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
                <th className="px-4 py-2.5 font-medium">工单编号 / 类型</th>
                <th className="px-4 py-2.5 font-medium">企业与单元</th>
                <th className="px-4 py-2.5 font-medium">标题与维保范围校验</th>
                <th className="px-4 py-2.5 font-medium">状态机流转</th>
                <th className="px-4 py-2.5 font-medium">处理人 / SLA</th>
                {canDispatch && <th className="px-4 py-2.5 font-medium">状态机操作</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {tickets.map((tk) => {
                const typeMeta = TICKET_TYPE_LABELS[tk.ticket_type] ?? {
                  label: tk.ticket_type,
                  badge: 'bg-slate-100 text-slate-700',
                };
                const stMeta = TICKET_STATUS_LABELS[tk.status] ?? {
                  label: tk.status,
                  badge: 'bg-slate-100 text-slate-700',
                };
                return (
                  <tr key={tk.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-2.5">
                      <div className="font-mono font-semibold text-slate-900">{tk.ticket_no}</div>
                      <span
                        className={`mt-1 inline-block rounded px-1.5 py-0.5 text-[10px] font-medium ${typeMeta.badge}`}
                      >
                        {typeMeta.label}
                      </span>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-slate-800">{tk.company_name}</div>
                      <div className="font-mono text-[11px] text-slate-400">{tk.unit_code}</div>
                    </td>
                    <td className="max-w-md px-4 py-2.5">
                      <div className="font-medium text-slate-900">{tk.title}</div>
                      <div className="mt-0.5 flex items-center gap-1 text-[11px] text-slate-500">
                        <CheckCircle2
                          className={`h-3 w-3 shrink-0 ${
                            tk.verified_in_scope ? 'text-emerald-600' : 'text-amber-500'
                          }`}
                        />
                        <span className="truncate">{tk.verification_note || tk.description}</span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${stMeta.badge}`}
                      >
                        {stMeta.label}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-600">
                      <div>{tk.assignee_name || '待派单'}</div>
                      <div className="text-[11px] text-slate-400">
                        {tk.assignee_group} · SLA {tk.sla_hours}h
                      </div>
                    </td>
                    {canDispatch && (
                      <td className="px-4 py-2.5">
                        <div className="flex flex-wrap gap-1">
                          {tk.status === 'open' && (
                            <button
                              type="button"
                              onClick={() => void handleQuickTransition(tk, 'assigned')}
                              className="rounded border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700 hover:bg-indigo-100"
                            >
                              派单
                            </button>
                          )}
                          {tk.status === 'assigned' && (
                            <button
                              type="button"
                              onClick={() => void handleQuickTransition(tk, 'in_progress')}
                              className="rounded border border-sky-200 bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-700"
                            >
                              开始处理
                            </button>
                          )}
                          {tk.status === 'in_progress' && (
                            <button
                              type="button"
                              onClick={() => void handleQuickTransition(tk, 'resolved')}
                              className="rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700"
                            >
                              标记解决
                            </button>
                          )}
                          {tk.status === 'resolved' && (
                            <button
                              type="button"
                              onClick={() => void handleQuickTransition(tk, 'closed')}
                              className="rounded border border-slate-300 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                            >
                              关单结案
                            </button>
                          )}
                        </div>
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {/* 待办 L1/L2 HITL 审批队列 */}
      {subTab === 'approvals' && (
        <div className="space-y-3">
          {approvals.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
              当前角色暂无待处理的 L1 / L2 人工确认任务。
            </div>
          ) : (
            approvals.map((sess) => (
              <div
                key={sess.thread_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-white p-4 shadow-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                        sess.pending_risk_level === 'L2'
                          ? 'bg-rose-100 text-rose-700'
                          : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {sess.pending_risk_level === 'L2' ? (
                        <ShieldAlert className="h-3 w-3" />
                      ) : (
                        <Clock className="h-3 w-3" />
                      )}
                      {sess.pending_risk_level}
                    </span>
                    <span className="text-sm font-semibold text-slate-900">
                      {sess.pending_hitl?.action_label ?? sess.title}
                    </span>
                    <span className="font-mono text-xs text-slate-400">{sess.thread_id}</span>
                  </div>
                  <div className="text-xs text-slate-600">
                    发起人：{sess.pending_hitl?.initiator_display_name ?? sess.username} · 工具：
                    <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[11px]">
                      {sess.pending_hitl?.tool_name}
                    </code>
                    {' · '}所需权限：{sess.required_approver_role_label || '发起人本人'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onJumpToSession(sess.thread_id)}
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  前往 AI 协同台审批 / 修改
                </button>
              </div>
            ))
          )}
        </div>
      )}

      {/* 在园企业档案 */}
      {subTab === 'tenants' && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
          {tenants.map((t) => (
            <div
              key={t.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <h4 className="truncate text-sm font-semibold text-slate-900">{t.company_name}</h4>
                <span className="shrink-0 rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-medium text-indigo-700">
                  {t.industry}
                </span>
              </div>
              <div className="mt-2 space-y-1 text-xs text-slate-600">
                <div>
                  承租单元：<strong className="font-mono text-slate-900">{t.unit_code}</strong>（
                  {t.building_name} · {t.area_sqm}㎡）
                </div>
                <div>
                  联系人：{t.contact_name} · 团队 {t.headcount} 人 · 租期至 {t.lease_end_date}
                </div>
                <div className="text-[11px] text-emerald-700">
                  物业维保覆盖：{t.property_service_scope.slice(0, 3).join('、')}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
