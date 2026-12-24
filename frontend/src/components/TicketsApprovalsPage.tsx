import { useEffect, useState } from 'react';
import {
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Download,
  Plus,
  Search,
  Wrench,
  X,
} from 'lucide-react';
import {
  createServiceTicketManual,
  downloadAuthenticatedFile,
  fetchPendingApprovals,
  fetchServiceTicketsPaged,
  fetchTenantsPaged,
  transitionTicketManual,
} from '../api/client';
import type { ChatSession, ServiceTicket, Tenant, UserInfo } from '../types/domain';
import { PaginationBar } from './PaginationBar';
import { useToast } from './ToastProvider';

interface TicketsApprovalsPageProps {
  currentUser: UserInfo | null;
  onJumpToSession: (threadId: string) => void;
}

const TICKET_PAGE_SIZE = 20;
const TENANT_PAGE_SIZE = 18;

const TICKET_TYPE_LABELS: Record<string, { label: string; badge: string }> = {
  policy_application: { label: '政策补贴申请', badge: 'bg-blue-50 text-[#1E40AF]' },
  enterprise_request: { label: '综合企服申请', badge: 'bg-sky-50 text-sky-700' },
  repair_request: { label: '物业故障报修', badge: 'bg-amber-50 text-amber-800' },
};

const TICKET_STATUS_LABELS: Record<string, { label: string; badge: string; dot: string }> = {
  open: { label: '待派单', badge: 'bg-rose-50 text-rose-700', dot: 'bg-rose-500' },
  assigned: { label: '已派单', badge: 'bg-amber-50 text-amber-800', dot: 'bg-amber-500' },
  in_progress: { label: '处理中', badge: 'bg-sky-50 text-sky-700', dot: 'bg-sky-500' },
  resolved: { label: '已解决', badge: 'bg-emerald-50 text-emerald-700', dot: 'bg-emerald-500' },
  closed: { label: '已结案', badge: 'bg-slate-100 text-slate-600', dot: 'bg-slate-400' },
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
  const [ticketsTotal, setTicketsTotal] = useState(0);
  const [ticketsPage, setTicketsPage] = useState(1);

  const [approvals, setApprovals] = useState<ChatSession[]>([]);

  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [tenantsTotal, setTenantsTotal] = useState(0);
  const [tenantsPage, setTenantsPage] = useState(1);

  const [typeFilter, setTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [searchText, setSearchText] = useState('');
  const [showNewTicket, setShowNewTicket] = useState(false);
  const [tkForm, setTkForm] = useState({
    ticket_type: 'repair_request',
    company_name: '',
    unit_code: 'B2-305',
    title: '',
    description: '',
    priority: 'medium',
  });

  const [dispatchTarget, setDispatchTarget] = useState<ServiceTicket | null>(null);
  const [assigneeName, setAssigneeName] = useState('张师傅');
  const [assigneeGroup, setAssigneeGroup] = useState('暖通空调组');
  const [dispatchNote, setDispatchNote] = useState('');

  const canDispatch =
    currentUser?.role === 'park_admin' || currentUser?.role === 'ops_dispatcher';

  async function reloadData() {
    try {
      const [tkPaged, appList, tenPaged] = await Promise.all([
        fetchServiceTicketsPaged({
          ticket_type: typeFilter || undefined,
          status: statusFilter || undefined,
          search: subTab === 'tickets' && searchText.trim() ? searchText.trim() : undefined,
          limit: TICKET_PAGE_SIZE,
          offset: (ticketsPage - 1) * TICKET_PAGE_SIZE,
        }),
        fetchPendingApprovals(),
        fetchTenantsPaged({
          search: subTab === 'tenants' && searchText.trim() ? searchText.trim() : undefined,
          limit: TENANT_PAGE_SIZE,
          offset: (tenantsPage - 1) * TENANT_PAGE_SIZE,
        }),
      ]);
      setTickets(tkPaged.items);
      setTicketsTotal(tkPaged.total);
      setApprovals(appList);
      setTenants(tenPaged.items);
      setTenantsTotal(tenPaged.total);
    } catch {
      // 忽略异常
    }
  }

  useEffect(() => {
    void reloadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    currentUser?.username,
    subTab,
    typeFilter,
    statusFilter,
    searchText,
    ticketsPage,
    tenantsPage,
  ]);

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
      setTicketsPage(1);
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
    <div className="space-y-5">
      {/* 顶部工具栏 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="park-segmented">
          {[
            { id: 'tickets', label: '企业服务工单', count: ticketsTotal, icon: Wrench },
            { id: 'approvals', label: '待核准事项', count: approvals.length, icon: ClipboardCheck },
            { id: 'tenants', label: '在园企业档案', count: tenantsTotal, icon: Building2 },
          ].map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setSubTab(item.id as 'tickets' | 'approvals' | 'tenants');
                  setSearchText('');
                }}
                className={`park-segmented-btn ${
                  active ? 'park-segmented-btn-active' : 'park-segmented-btn-idle'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{item.label}</span>
                <span
                  className={`park-num rounded-full px-1.5 py-0.5 text-[10.5px] ${
                    active ? 'bg-blue-50 text-[#1E40AF]' : 'bg-slate-200/70 text-slate-600'
                  }`}
                >
                  {item.count.toLocaleString()}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {(subTab === 'tickets' || subTab === 'tenants') && (
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                value={searchText}
                onChange={(e) => {
                  setSearchText(e.target.value);
                  setTicketsPage(1);
                  setTenantsPage(1);
                }}
                placeholder={
                  subTab === 'tickets' ? '搜索工单号 / 企业 / 标题…' : '搜索企业 / 行业 / 单元…'
                }
                className="park-input w-48 py-1.5 pl-8"
              />
            </div>
          )}

          {subTab === 'tickets' && (
            <>
              <select
                value={typeFilter}
                onChange={(e) => {
                  setTypeFilter(e.target.value);
                  setTicketsPage(1);
                }}
                className="park-input py-1.5"
              >
                <option value="">全部类别</option>
                <option value="policy_application">政策补贴申请</option>
                <option value="enterprise_request">综合企服申请</option>
                <option value="repair_request">物业故障报修</option>
              </select>
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setTicketsPage(1);
                }}
                className="park-input py-1.5"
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
                className="park-btn-secondary py-1.5"
              >
                <Download className="h-3.5 w-3.5" />
                导出 Excel
              </button>
              <button
                type="button"
                onClick={() => setShowNewTicket((v) => !v)}
                className="park-btn-primary py-1.5"
              >
                <Plus className="h-3.5 w-3.5" />
                新建工单
              </button>
            </>
          )}

          {subTab === 'tenants' && (
            <button
              type="button"
              onClick={() =>
                void downloadAuthenticatedFile('/api/v1/export/tenants?format=xlsx', 'parkops_tenants.xlsx')
              }
              className="park-btn-secondary py-1.5"
            >
              <Download className="h-3.5 w-3.5" />
              导出企业台账
            </button>
          )}
        </div>
      </div>

      {/* 新建工单表单 */}
      {subTab === 'tickets' && showNewTicket && (
        <form
          onSubmit={(e) => void handleCreateTicket(e)}
          className="park-card grid grid-cols-1 gap-3 border-blue-200/80 bg-blue-50/30 p-4 md:grid-cols-6"
        >
          <select
            value={tkForm.ticket_type}
            onChange={(e) => setTkForm((p) => ({ ...p, ticket_type: e.target.value }))}
            className="park-input"
          >
            <option value="repair_request">物业故障报修</option>
            <option value="enterprise_request">综合企服申请</option>
            <option value="policy_application">政策补贴申请</option>
          </select>
          <input
            value={tkForm.unit_code}
            onChange={(e) => setTkForm((p) => ({ ...p, unit_code: e.target.value }))}
            placeholder="空间单元（如 B2-305）"
            className="park-input"
            required
          />
          <input
            value={tkForm.title}
            onChange={(e) => setTkForm((p) => ({ ...p, title: e.target.value }))}
            placeholder="事项标题"
            className="park-input"
            required
          />
          <input
            value={tkForm.description}
            onChange={(e) => setTkForm((p) => ({ ...p, description: e.target.value }))}
            placeholder="具体需求或故障现象描述"
            className="park-input md:col-span-2"
            required
          />
          <button type="submit" className="park-btn-primary">
            提交工单
          </button>
        </form>
      )}

      {/* 工单列表 */}
      {subTab === 'tickets' && (
        <div className="park-card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/90 text-[11px] font-medium text-slate-500">
                  <th className="px-5 py-3">工单号与类别</th>
                  <th className="px-4 py-3">申请企业与单元</th>
                  <th className="px-4 py-3">事项详情</th>
                  <th className="px-4 py-3">当前状态</th>
                  <th className="px-4 py-3">负责人 / 时效</th>
                  {canDispatch && <th className="px-5 py-3 text-right">流转操作</th>}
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
                    dot: 'bg-slate-400',
                  };
                  return (
                    <tr key={tk.id} className="transition-colors hover:bg-slate-50/70">
                      <td className="px-5 py-3.5">
                        <div className="park-num font-mono font-semibold text-slate-900">
                          {tk.ticket_no}
                        </div>
                        <span
                          className={`mt-1 inline-block rounded-full px-2 py-0.5 text-[10px] font-medium ${typeMeta.badge}`}
                        >
                          {typeMeta.label}
                        </span>
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="font-medium text-slate-900">{tk.company_name}</div>
                        <div className="park-num mt-0.5 font-mono text-[11px] text-slate-400">
                          {tk.unit_code}
                        </div>
                      </td>
                      <td className="max-w-md px-4 py-3.5">
                        <div className="font-medium text-slate-900">{tk.title}</div>
                        <div className="mt-1 flex items-center gap-1.5 text-[11px] text-slate-500">
                          <CheckCircle2
                            className={`h-3.5 w-3.5 shrink-0 ${
                              tk.verified_in_scope ? 'text-emerald-600' : 'text-amber-500'
                            }`}
                          />
                          <span className="truncate">{tk.verification_note || tk.description}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3.5">
                        <span className={`park-badge ${stMeta.badge}`}>
                          <span className={`h-1.5 w-1.5 rounded-full ${stMeta.dot}`} />
                          {stMeta.label}
                        </span>
                      </td>
                      <td className="px-4 py-3.5 text-slate-700">
                        <div className="font-medium">{tk.assignee_name || '待分配'}</div>
                        <div className="park-num mt-0.5 text-[11px] text-slate-400">
                          {tk.assignee_group} · {tk.sla_hours}h 响应
                        </div>
                      </td>
                      {canDispatch && (
                        <td className="px-5 py-3.5 text-right">
                          <div className="inline-flex flex-wrap justify-end gap-1.5">
                            {tk.status === 'open' && (
                              <button
                                type="button"
                                onClick={() => {
                                  setDispatchTarget(tk);
                                  setAssigneeName('张师傅');
                                  setAssigneeGroup('暖通空调组');
                                }}
                                className="rounded-lg border border-blue-200 bg-blue-50/80 px-2.5 py-1 text-[11px] font-medium text-[#1E40AF] transition-colors hover:bg-blue-100"
                              >
                                指派人员
                              </button>
                            )}
                            {tk.status === 'assigned' && (
                              <button
                                type="button"
                                onClick={() => void handleStatusStep(tk, 'in_progress')}
                                className="rounded-lg border border-sky-200 bg-sky-50 px-2.5 py-1 text-[11px] font-medium text-sky-700 transition-colors hover:bg-sky-100"
                              >
                                开始处理
                              </button>
                            )}
                            {tk.status === 'in_progress' && (
                              <button
                                type="button"
                                onClick={() => void handleStatusStep(tk, 'resolved')}
                                className="rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 transition-colors hover:bg-emerald-100"
                              >
                                标记完成
                              </button>
                            )}
                            {tk.status === 'resolved' && (
                              <button
                                type="button"
                                onClick={() => void handleStatusStep(tk, 'closed')}
                                className="park-btn-secondary px-2.5 py-1 text-[11px]"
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
          <PaginationBar
            total={ticketsTotal}
            page={ticketsPage}
            pageSize={TICKET_PAGE_SIZE}
            onPageChange={setTicketsPage}
          />
        </div>
      )}

      {/* 待核准事项 */}
      {subTab === 'approvals' && (
        <div className="space-y-3">
          {approvals.length === 0 ? (
            <div className="park-card flex flex-col items-center justify-center p-12 text-center">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
                <ClipboardCheck className="h-5 w-5" />
              </div>
              <p className="mt-2.5 text-xs font-medium text-slate-600">当前暂无待核准业务事项</p>
            </div>
          ) : (
            approvals.map((sess) => {
              const isL2 = sess.pending_risk_level === 'L2';
              return (
                <div
                  key={sess.thread_id}
                  className="park-card-hover relative flex flex-wrap items-center justify-between gap-3 overflow-hidden py-4 pl-5 pr-5"
                >
                  <span
                    className={`absolute inset-y-0 left-0 w-1 ${
                      isL2 ? 'bg-rose-500' : 'bg-[#D97706]'
                    }`}
                  />
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span
                        className={`park-badge ${
                          isL2 ? 'bg-rose-50 text-rose-700' : 'bg-amber-50 text-amber-800'
                        }`}
                      >
                        <Clock className="h-3 w-3" />
                        {isL2 ? '管理员审批' : '本人确认'}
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
                    className="park-btn-primary"
                  >
                    查看并办理
                  </button>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* 在园企业档案 */}
      {subTab === 'tenants' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {tenants.map((t) => (
              <div key={t.id} className="park-card-hover p-5">
                <div className="flex items-start justify-between gap-2">
                  <h4 className="truncate text-sm font-semibold text-slate-900">
                    {t.company_name}
                  </h4>
                  <span className="park-badge shrink-0 bg-blue-50 text-[#1E40AF]">
                    {t.industry}
                  </span>
                </div>
                <div className="mt-3 space-y-1.5 text-xs text-slate-600">
                  <div className="park-num">
                    承租空间：
                    <strong className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-900">
                      {t.unit_code}
                    </strong>{' '}
                    <span className="text-slate-500">
                      （{t.building_name} · {t.area_sqm}㎡）
                    </span>
                  </div>
                  <div className="park-num">
                    联系人：{t.contact_name} · 团队 {t.headcount} 人 · 租期至 {t.lease_end_date}
                  </div>
                  <div className="pt-1 text-[11px] text-emerald-700">
                    维保范围：{t.property_service_scope.slice(0, 3).join('、')}
                  </div>
                </div>
              </div>
            ))}
          </div>
          <div className="park-card overflow-hidden">
            <PaginationBar
              total={tenantsTotal}
              page={tenantsPage}
              pageSize={TENANT_PAGE_SIZE}
              onPageChange={setTenantsPage}
            />
          </div>
        </div>
      )}

      {/* 精致指派人员模态框 */}
      {dispatchTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[2px]">
          <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                指派处理人员 · {dispatchTarget.ticket_no}
              </h3>
              <button
                type="button"
                aria-label="关闭弹窗"
                onClick={() => setDispatchTarget(null)}
                className="rounded-lg p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {dispatchTarget.company_name}（{dispatchTarget.unit_code}）— {dispatchTarget.title}
            </p>
            <form onSubmit={(e) => void handleConfirmDispatch(e)} className="mt-4 space-y-3.5">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">快速选择工程师</label>
                <div className="grid grid-cols-2 gap-2">
                  {ENGINEER_PRESETS.map((eng) => (
                    <button
                      key={eng.name}
                      type="button"
                      onClick={() => {
                        setAssigneeName(eng.name);
                        setAssigneeGroup(eng.group);
                      }}
                      className={`rounded-xl border px-3 py-2.5 text-left text-xs transition-all ${
                        assigneeName === eng.name
                          ? 'border-[#1E40AF] bg-blue-50/80 text-[#1E3A8A]'
                          : 'border-slate-200 text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <div className="font-semibold">{eng.name}</div>
                      <div className="mt-0.5 text-[10.5px] text-slate-500">{eng.group}</div>
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">指派姓名</label>
                <input
                  value={assigneeName}
                  onChange={(e) => setAssigneeName(e.target.value)}
                  className="park-input w-full"
                  required
                />
              </div>
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">
                  派单说明（选填）
                </label>
                <input
                  value={dispatchNote}
                  onChange={(e) => setDispatchNote(e.target.value)}
                  placeholder="例如：请携带制冷压力表于今日下午上门排查"
                  className="park-input w-full"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setDispatchTarget(null)}
                  className="park-btn-secondary"
                >
                  取消
                </button>
                <button type="submit" className="park-btn-primary">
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
