import { useEffect, useState } from 'react';
import {
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Lock,
  Plus,
  Wrench,
  X,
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
import { useToast } from './ToastProvider';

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
  open: { label: '待派单', badge: 'bg-rose-50 text-rose-700' },
  assigned: { label: '已派单', badge: 'bg-amber-50 text-amber-800' },
  in_progress: { label: '处理中', badge: 'bg-sky-50 text-sky-700' },
  resolved: { label: '已解决', badge: 'bg-emerald-50 text-emerald-700' },
  closed: { label: '已结案', badge: 'bg-slate-100 text-slate-600' },
};

const ENGINEER_PRESETS = [
  { name: '张师傅', group: '暖通空调组' },
  { name: '李师傅', group: '强弱电工程组' },
  { name: '王师傅', group: '给排水工程组' },
  { name: '周清雅', group: '企业服务专员组' },
];

export function TicketsApprovalsPage({
  currentUser,
  onJumpToSession,
}: TicketsApprovalsPageProps) {
  const { pushToast } = useToast();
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

  // 精致派单模态框状态（彻底替代浏览器原生 prompt）
  const [dispatchTarget, setDispatchTarget] = useState<ServiceTicket | null>(null);
  const [assigneeName, setAssigneeName] = useState('张师傅');
  const [assigneeGroup, setAssigneeGroup] = useState('暖通空调组');
  const [dispatchNote, setDispatchNote] = useState('');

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
      // 忽略异常
    }
  }

  useEffect(() => {
    void reloadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.username, typeFilter, statusFilter]);

  async function handleCreateTicket(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await createServiceTicketManual({
        ...tkForm,
        company_name: tkForm.company_name.trim() || tenants[0]?.company_name || '在园企业',
        category: tkForm.ticket_type === 'repair_request' ? '暖通工程' : '企业综合服务',
      });
      pushToast(`服务工单 ${res.ticket_no} 已创建`);
      setTkForm((p) => ({ ...p, title: '', description: '' }));
      setShowNewTicket(false);
      await reloadData();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '提交工单失败', 'error');
    }
  }

  async function handleConfirmDispatch(e: React.FormEvent) {
    e.preventDefault();
    if (!dispatchTarget || !assigneeName.trim()) return;
    try {
      await transitionTicketManual(dispatchTarget.id, {
        target_status: 'assigned',
        assignee_name: assigneeName.trim(),
        assignee_group: assigneeGroup.trim(),
        note: dispatchNote.trim() || `已派发至 ${assigneeName.trim()} 跟进处置`,
      });
      pushToast(`工单 ${dispatchTarget.ticket_no} 已派发给 ${assigneeName.trim()}`);
      setDispatchTarget(null);
      setDispatchNote('');
      await reloadData();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '派单失败', 'error');
    }
  }

  async function handleStatusStep(tk: ServiceTicket, targetStatus: string) {
    try {
      await transitionTicketManual(tk.id, {
        target_status: targetStatus,
        note: `工单状态已推进至 ${TICKET_STATUS_LABELS[targetStatus]?.label ?? targetStatus}`,
      });
      pushToast(`工单 ${tk.ticket_no} 已更新为「${TICKET_STATUS_LABELS[targetStatus]?.label}」`);
      await reloadData();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '状态更新失败', 'error');
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200/80 bg-white p-3.5 shadow-2xs">
        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: 'tickets', label: `企业服务工单 (${tickets.length})`, icon: Wrench },
            { id: 'approvals', label: `待核准事项 (${approvals.length})`, icon: ClipboardCheck },
            { id: 'tenants', label: `在园企业档案 (${tenants.length})`, icon: Building2 },
          ].map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSubTab(item.id as 'tickets' | 'approvals' | 'tenants')}
                className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium transition-colors ${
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
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700"
            >
              <option value="">全部类别</option>
              <option value="policy_application">政策补贴申请</option>
              <option value="enterprise_request">综合企服申请</option>
              <option value="repair_request">物业故障报修</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700"
            >
              <option value="">全部状态</option>
              <option value="open">待派单</option>
              <option value="assigned">已派单</option>
              <option value="in_progress">处理中</option>
              <option value="resolved">已解决</option>
              <option value="closed">已结案</option>
            </select>
            <button
              type="button"
              onClick={() =>
                void downloadAuthenticatedFile('/api/v1/export/tickets?format=xlsx', 'parkops_tickets.xlsx')
              }
              className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" />
              导出 Excel
            </button>
            <button
              type="button"
              onClick={() => setShowNewTicket((v) => !v)}
              className="inline-flex items-center gap-1 rounded-xl bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-700"
            >
              <Plus className="h-3.5 w-3.5" />
              新建工单
            </button>
          </div>
        )}

        {subTab === 'tenants' && (
          <button
            type="button"
            onClick={() =>
              void downloadAuthenticatedFile('/api/v1/export/tenants?format=xlsx', 'parkops_tenants.xlsx')
            }
            className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-3.5 w-3.5" />
            导出企业台账
          </button>
        )}
      </div>

      {isTenant && (
        <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600">
          <Lock className="h-4 w-4 shrink-0 text-indigo-500" />
          当前仅展示您所在企业（{currentUser?.display_name}）的服务工单与企业档案信息。
        </div>
      )}

      {subTab === 'tickets' && showNewTicket && (
        <form
          onSubmit={(e) => void handleCreateTicket(e)}
          className="grid grid-cols-1 gap-2.5 rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4 md:grid-cols-6"
        >
          <select
            value={tkForm.ticket_type}
            onChange={(e) => setTkForm((p) => ({ ...p, ticket_type: e.target.value }))}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
          >
            <option value="repair_request">物业故障报修</option>
            <option value="enterprise_request">综合企服申请</option>
            <option value="policy_application">政策补贴申请</option>
          </select>
          <input
            value={tkForm.unit_code}
            onChange={(e) => setTkForm((p) => ({ ...p, unit_code: e.target.value }))}
            placeholder="空间单元（如 B2-305）"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            required
          />
          <input
            value={tkForm.title}
            onChange={(e) => setTkForm((p) => ({ ...p, title: e.target.value }))}
            placeholder="事项标题"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            required
          />
          <input
            value={tkForm.description}
            onChange={(e) => setTkForm((p) => ({ ...p, description: e.target.value }))}
            placeholder="具体需求或故障现象描述"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs md:col-span-2"
            required
          />
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            提交工单
          </button>
        </form>
      )}

      {/* 工单列表 */}
      {subTab === 'tickets' && (
        <div className="overflow-x-auto rounded-2xl border border-slate-200/80 bg-white shadow-2xs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] text-slate-500">
                <th className="px-5 py-2.5 font-medium">工单号与类别</th>
                <th className="px-5 py-2.5 font-medium">申请企业与单元</th>
                <th className="px-5 py-2.5 font-medium">事项详情</th>
                <th className="px-5 py-2.5 font-medium">当前状态</th>
                <th className="px-5 py-2.5 font-medium">负责人 / 时效</th>
                {canDispatch && <th className="px-5 py-2.5 font-medium">流转操作</th>}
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
                  <tr key={tk.id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3">
                      <div className="font-mono font-semibold text-slate-900">{tk.ticket_no}</div>
                      <span
                        className={`mt-1 inline-block rounded-full px-2 py-0.5 text-[10px] font-medium ${typeMeta.badge}`}
                      >
                        {typeMeta.label}
                      </span>
                    </td>
                    <td className="px-5 py-3">
                      <div className="font-medium text-slate-900">{tk.company_name}</div>
                      <div className="font-mono text-[11px] text-slate-400">{tk.unit_code}</div>
                    </td>
                    <td className="max-w-md px-5 py-3">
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
                    <td className="px-5 py-3">
                      <span
                        className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${stMeta.badge}`}
                      >
                        {stMeta.label}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-slate-600">
                      <div>{tk.assignee_name || '待分配'}</div>
                      <div className="text-[11px] text-slate-400">
                        {tk.assignee_group} · {tk.sla_hours}h 响应
                      </div>
                    </td>
                    {canDispatch && (
                      <td className="px-5 py-3">
                        <div className="flex flex-wrap gap-1.5">
                          {tk.status === 'open' && (
                            <button
                              type="button"
                              onClick={() => {
                                setDispatchTarget(tk);
                                setAssigneeName('张师傅');
                                setAssigneeGroup('暖通空调组');
                              }}
                              className="rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-[11px] font-medium text-indigo-700 hover:bg-indigo-100"
                            >
                              指派人员
                            </button>
                          )}
                          {tk.status === 'assigned' && (
                            <button
                              type="button"
                              onClick={() => void handleStatusStep(tk, 'in_progress')}
                              className="rounded-lg border border-sky-200 bg-sky-50 px-2.5 py-1 text-[11px] font-medium text-sky-700 hover:bg-sky-100"
                            >
                              开始处理
                            </button>
                          )}
                          {tk.status === 'in_progress' && (
                            <button
                              type="button"
                              onClick={() => void handleStatusStep(tk, 'resolved')}
                              className="rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100"
                            >
                              标记完成
                            </button>
                          )}
                          {tk.status === 'resolved' && (
                            <button
                              type="button"
                              onClick={() => void handleStatusStep(tk, 'closed')}
                              className="rounded-lg border border-slate-200 bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-200"
                            >
                              结案归档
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

      {/* 待核准事项 */}
      {subTab === 'approvals' && (
        <div className="space-y-3">
          {approvals.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-slate-200 bg-white p-10 text-center text-xs text-slate-400">
              当前暂无待核准业务事项。
            </div>
          ) : (
            approvals.map((sess) => (
              <div
                key={sess.thread_id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800">
                      <Clock className="h-3 w-3" />
                      {sess.pending_risk_level === 'L2' ? '管理员审批' : '本人确认'}
                    </span>
                    <span className="text-sm font-semibold text-slate-900">
                      {sess.pending_hitl?.action_label ?? sess.title}
                    </span>
                  </div>
                  <div className="text-xs text-slate-500">
                    发起人：{sess.pending_hitl?.initiator_display_name ?? sess.username} · 待处理角色：
                    {sess.required_approver_role_label || '单据发起人'}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onJumpToSession(sess.thread_id)}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  查看并办理
                </button>
              </div>
            ))
          )}
        </div>
      )}

      {/* 在园企业档案 */}
      {subTab === 'tenants' && (
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 lg:grid-cols-3">
          {tenants.map((t) => (
            <div
              key={t.id}
              className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-2xs"
            >
              <div className="flex items-center justify-between gap-2">
                <h4 className="truncate text-sm font-semibold text-slate-900">{t.company_name}</h4>
                <span className="shrink-0 rounded-full bg-indigo-50 px-2.5 py-0.5 text-[10px] font-medium text-indigo-700">
                  {t.industry}
                </span>
              </div>
              <div className="mt-2.5 space-y-1 text-xs text-slate-600">
                <div>
                  承租空间：<strong className="font-mono text-slate-900">{t.unit_code}</strong>（
                  {t.building_name} · {t.area_sqm}㎡）
                </div>
                <div>
                  联系人：{t.contact_name} · 团队 {t.headcount} 人 · 租期至 {t.lease_end_date}
                </div>
                <div className="text-[11px] text-emerald-700">
                  维保范围：{t.property_service_scope.slice(0, 3).join('、')}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* 精致指派人员模态框 */}
      {dispatchTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-xs">
          <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                指派处理人员 · {dispatchTarget.ticket_no}
              </h3>
              <button
                type="button"
                onClick={() => setDispatchTarget(null)}
                className="rounded-md p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {dispatchTarget.company_name}（{dispatchTarget.unit_code}）— {dispatchTarget.title}
            </p>
            <form onSubmit={(e) => void handleConfirmDispatch(e)} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">快速选择工程师</label>
                <div className="grid grid-cols-2 gap-2">
                  {ENGINEER_PRESETS.map((eng) => (
                    <button
                      key={eng.name}
                      type="button"
                      onClick={() => {
                        setAssigneeName(eng.name);
                        setAssigneeGroup(eng.group);
                      }}
                      className={`rounded-xl border px-3 py-2 text-left text-xs ${
                        assigneeName === eng.name
                          ? 'border-indigo-400 bg-indigo-50 text-indigo-900'
                          : 'border-slate-200 text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="font-semibold">{eng.name}</div>
                      <div className="text-[10px] text-slate-400">{eng.group}</div>
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">指派姓名</label>
                <input
                  value={assigneeName}
                  onChange={(e) => setAssigneeName(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">派单说明（选填）</label>
                <input
                  value={dispatchNote}
                  onChange={(e) => setDispatchNote(e.target.value)}
                  placeholder="例如：请携带制冷压力表于今日下午上门排查"
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setDispatchTarget(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  确认派发
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
