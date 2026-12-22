import { useEffect, useState } from 'react';
import {
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  Play,
  Plus,
  Printer,
  Save,
  ShieldAlert,
  Sparkles,
  Wrench,
  XCircle,
} from 'lucide-react';
import {
  createLead,
  fetchLeads,
  fetchWorkflows,
  getProposalExportUrl,
  saveWorkflowProposal,
  startLeasingWorkflow,
  submitApprovalDecision,
} from '../api/client';
import type { Lead, TraceEvent, UserInfo, WorkflowRun } from '../types/domain';

interface LeasingWorkbenchPageProps {
  currentUser: UserInfo | null;
  initialThreadId?: string | null;
  onDataChanged: () => void;
}

const LEAD_STATUS_LABEL: Record<string, string> = {
  new: '新线索',
  analyzing: '分析中',
  pending_approval: '待特批',
  proposal_ready: '方案待定稿',
  contracted: '已签约拆单',
  closed: '已终止',
};

function TopologyBar({ run }: { run: WorkflowRun }) {
  const nodes =
    run.workflow_type === 'renewal'
      ? [
          { key: 'tenant_ops_prepare', label: '企服运营 Agent', sub: '续约与政策测算' },
          { key: 'compliance_review', label: '合规风控 Agent', sub: '优惠红线核验' },
          { key: 'renewal_approval_gate', label: 'HITL 续租审批', sub: '审批主管裁决' },
          { key: 'tenant_ops_execute', label: '企服运营 Agent', sub: '派发跟进工单' },
        ]
      : [
          { key: 'leasing_advisor', label: '招商方案 Agent', sub: '房源/RAG/测算' },
          { key: 'compliance_review', label: '合规风控 Agent', sub: '准入与底价审查' },
          { key: 'hitl_gate', label: 'HITL 审批卡点', sub: '特批 / 定稿 / 拆单' },
          { key: 'tenant_ops', label: '企服运营 Agent', sub: '锁房与跨部门拆单' },
        ];

  function nodeState(key: string): 'done' | 'active' | 'pending' {
    if (run.status === 'completed') return 'done';
    if (key === 'hitl_gate' || key === 'renewal_approval_gate') {
      if (run.status === 'waiting_approval') return 'active';
      return run.current_node === 'tenant_ops' || run.current_node === 'tenant_ops_execute'
        ? 'done'
        : 'pending';
    }
    if (key === 'leasing_advisor' || key === 'tenant_ops_prepare') return 'done';
    if (key === 'compliance_review') {
      return run.current_node === 'leasing_advisor' ? 'pending' : 'done';
    }
    return run.current_node === key ? 'active' : 'pending';
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-900">
          <Bot className="h-4 w-4 text-indigo-600" />
          多 Agent 协作拓扑（{run.thread_id}）
        </div>
        <span
          className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
            run.status === 'completed'
              ? 'bg-emerald-50 text-emerald-700'
              : run.status === 'waiting_approval'
              ? 'bg-amber-50 text-amber-700'
              : run.status === 'rejected'
              ? 'bg-rose-50 text-rose-700'
              : 'bg-indigo-50 text-indigo-700'
          }`}
        >
          {run.status === 'completed'
            ? '已完成闭环'
            : run.status === 'waiting_approval'
            ? '等待人工审批'
            : run.status === 'rejected'
            ? '审批驳回'
            : '执行中'}
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-4">
        {nodes.map((node, idx) => {
          const st = nodeState(node.key);
          return (
            <div
              key={node.key}
              className={`rounded-lg border px-3 py-2.5 text-xs ${
                st === 'done'
                  ? 'border-emerald-200 bg-emerald-50/70 text-emerald-900'
                  : st === 'active'
                  ? 'border-amber-300 bg-amber-50 text-amber-900 ring-1 ring-amber-200'
                  : 'border-slate-200 bg-slate-50 text-slate-500'
              }`}
            >
              <div className="flex items-center justify-between font-semibold">
                <span>
                  {idx + 1}. {node.label}
                </span>
                {st === 'done' && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />}
                {st === 'active' && <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />}
              </div>
              <div className="mt-0.5 text-[11px] opacity-80">{node.sub}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function TraceTimeline({ events }: { events: TraceEvent[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-xs font-semibold text-slate-900">Agent 执行与 MCP 调用时间线</h3>
        <span className="text-[11px] text-slate-400">{events.length} 条轨迹</span>
      </div>
      <div className="max-h-[620px] space-y-2 overflow-y-auto pr-1">
        {events.map((ev) => {
          const isMcp = ev.event_type.startsWith('mcp_');
          const isHitl = ev.event_type.startsWith('hitl_');
          const expanded = expandedId === ev.id;
          return (
            <div
              key={ev.id}
              className={`rounded-lg border p-2.5 text-xs ${
                isHitl
                  ? 'border-amber-200 bg-amber-50/60'
                  : isMcp
                  ? 'border-indigo-100 bg-indigo-50/40'
                  : 'border-slate-200 bg-slate-50/60'
              }`}
            >
              <button
                type="button"
                onClick={() => setExpandedId(expanded ? null : ev.id)}
                className="flex w-full items-start justify-between gap-2 text-left"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    {isMcp ? (
                      <Wrench className="h-3 w-3 shrink-0 text-indigo-600" />
                    ) : (
                      <Bot className="h-3 w-3 shrink-0 text-slate-500" />
                    )}
                    <span className="font-mono text-[11px] font-semibold text-slate-700">
                      {ev.agent}
                    </span>
                    <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-500 ring-1 ring-slate-200">
                      {ev.event_type}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-700">{ev.summary}</p>
                </div>
                {expanded ? (
                  <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                )}
              </button>
              {expanded && (
                <pre className="mt-2 max-h-48 overflow-auto rounded-md bg-slate-900 p-2 font-mono text-[10px] text-slate-100">
                  {JSON.stringify(ev.payload, null, 2)}
                </pre>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function LeasingWorkbenchPage({
  currentUser,
  initialThreadId,
  onDataChanged,
}: LeasingWorkbenchPageProps) {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [workflows, setWorkflows] = useState<WorkflowRun[]>([]);
  const [selectedLeadId, setSelectedLeadId] = useState<number | null>(null);
  const [activeRun, setActiveRun] = useState<WorkflowRun | null>(null);
  const [proposedRent, setProposedRent] = useState<string>('');
  const [freeMonths, setFreeMonths] = useState<number>(1);
  const [proposalDraft, setProposalDraft] = useState<string>('');
  const [approvalComment, setApprovalComment] = useState<string>('');
  const [adjustedRent, setAdjustedRent] = useState<string>('');
  const [adjustedFreeMonths, setAdjustedFreeMonths] = useState<string>('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showNewLeadForm, setShowNewLeadForm] = useState(false);

  // 新建线索表单状态
  const [newCompany, setNewCompany] = useState('');
  const [newIndustry, setNewIndustry] = useState('人工智能');
  const [newArea, setNewArea] = useState('500');
  const [newBudget, setNewBudget] = useState('90');
  const [newContact, setNewContact] = useState('');
  const [newPhone, setNewPhone] = useState('13800008888');

  async function loadAll(preferredThreadId?: string | null) {
    try {
      const [leadList, wfList] = await Promise.all([fetchLeads(), fetchWorkflows()]);
      setLeads(leadList);
      setWorkflows(wfList);
      if (leadList.length > 0 && selectedLeadId === null) {
        setSelectedLeadId(leadList[0].id);
      }
      if (preferredThreadId) {
        const found = wfList.find((w) => w.thread_id === preferredThreadId);
        if (found) {
          setActiveRun(found);
          setProposalDraft(found.proposal_markdown);
          return;
        }
      }
      if (!activeRun && wfList.length > 0) {
        setActiveRun(wfList[0]);
        setProposalDraft(wfList[0].proposal_markdown);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载招商工作台数据失败');
    }
  }

  useEffect(() => {
    void loadAll(initialThreadId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialThreadId]);

  async function handleStartWorkflow() {
    if (!selectedLeadId) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const run = await startLeasingWorkflow({
        lead_id: selectedLeadId,
        proposed_rent_per_sqm: proposedRent ? Number(proposedRent) : undefined,
        free_months: freeMonths,
      });
      setActiveRun(run);
      setProposalDraft(run.proposal_markdown);
      setMessage(`已启动招商多 Agent 编排（${run.thread_id}）`);
      await loadAll(run.thread_id);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '启动工作流失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveProposal() {
    if (!activeRun) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await saveWorkflowProposal(activeRun.thread_id, proposalDraft);
      setActiveRun(updated);
      setMessage('方案书修订内容已保存');
    } catch (err) {
      setError(err instanceof Error ? err.message : '保存方案书失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleApproval(decision: 'approve' | 'reject') {
    if (!activeRun) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const updated = await submitApprovalDecision(activeRun.thread_id, {
        decision,
        comment: approvalComment,
        adjusted_rent_per_sqm: adjustedRent ? Number(adjustedRent) : undefined,
        adjusted_free_months: adjustedFreeMonths ? Number(adjustedFreeMonths) : undefined,
        proposal_markdown:
          activeRun.pending_gate === 'proposal_confirm' ? proposalDraft : undefined,
      });
      setActiveRun(updated);
      setProposalDraft(updated.proposal_markdown);
      setApprovalComment('');
      setAdjustedRent('');
      setAdjustedFreeMonths('');
      setMessage(decision === 'approve' ? '审批已放行，工作流已推进' : '已驳回当前流程');
      await loadAll(updated.thread_id);
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '审批提交失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateLead(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const targetDate = new Date(Date.now() + 45 * 86400_000).toISOString().slice(0, 10);
      const created = await createLead({
        company_name: newCompany,
        industry: newIndustry,
        contact_name: newContact || '企业负责人',
        contact_phone: newPhone,
        required_area_sqm: Number(newArea),
        budget_per_sqm: Number(newBudget),
        qualifications: ['高新技术企业'],
        expected_move_in_date: targetDate,
      });
      setSelectedLeadId(created.id);
      setShowNewLeadForm(false);
      setNewCompany('');
      setNewContact('');
      setMessage(`已录入招商线索「${created.company_name}」`);
      await loadAll();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '新建线索失败');
    } finally {
      setBusy(false);
    }
  }

  const canApproveCurrentGate =
    Boolean(activeRun?.status === 'waiting_approval') &&
    Boolean(
      currentUser &&
        (currentUser.role === 'admin' || currentUser.role === activeRun?.required_role)
    );

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      {(error || message) && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs font-medium ${
            error
              ? 'border-rose-200 bg-rose-50 text-rose-700'
              : 'border-emerald-200 bg-emerald-50 text-emerald-700'
          }`}
        >
          {error || message}
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-12">
        {/* 左栏：招商线索与工作流历史 */}
        <div className="space-y-4 xl:col-span-3">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-xs font-semibold text-slate-900">意向企业线索</h2>
              <button
                type="button"
                onClick={() => setShowNewLeadForm((v) => !v)}
                className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-200"
              >
                <Plus className="h-3 w-3" />
                新建线索
              </button>
            </div>

            {showNewLeadForm && (
              <form
                onSubmit={(e) => void handleCreateLead(e)}
                className="mb-3 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
              >
                <input
                  placeholder="企业名称"
                  value={newCompany}
                  onChange={(e) => setNewCompany(e.target.value)}
                  className="w-full rounded border border-slate-200 bg-white px-2 py-1.5"
                  required
                />
                <div className="grid grid-cols-2 gap-1.5">
                  <input
                    placeholder="行业"
                    value={newIndustry}
                    onChange={(e) => setNewIndustry(e.target.value)}
                    className="rounded border border-slate-200 bg-white px-2 py-1.5"
                  />
                  <input
                    placeholder="联系人"
                    value={newContact}
                    onChange={(e) => setNewContact(e.target.value)}
                    className="rounded border border-slate-200 bg-white px-2 py-1.5"
                  />
                </div>
                <div className="grid grid-cols-2 gap-1.5">
                  <input
                    type="number"
                    placeholder="面积㎡"
                    value={newArea}
                    onChange={(e) => setNewArea(e.target.value)}
                    className="rounded border border-slate-200 bg-white px-2 py-1.5"
                  />
                  <input
                    type="number"
                    placeholder="预算元/㎡"
                    value={newBudget}
                    onChange={(e) => setNewBudget(e.target.value)}
                    className="rounded border border-slate-200 bg-white px-2 py-1.5"
                  />
                </div>
                <input
                  placeholder="联系电话"
                  value={newPhone}
                  onChange={(e) => setNewPhone(e.target.value)}
                  className="w-full rounded border border-slate-200 bg-white px-2 py-1.5"
                />
                <button
                  type="submit"
                  disabled={busy}
                  className="w-full rounded-md bg-indigo-600 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
                >
                  保存线索
                </button>
              </form>
            )}

            <div className="space-y-2">
              {leads.map((lead) => {
                const selected = lead.id === selectedLeadId;
                return (
                  <button
                    key={lead.id}
                    type="button"
                    onClick={() => {
                      setSelectedLeadId(lead.id);
                      setProposedRent(String(lead.budget_per_sqm));
                    }}
                    className={`w-full rounded-lg border p-2.5 text-left text-xs transition-colors ${
                      selected
                        ? 'border-indigo-400 bg-indigo-50/70'
                        : 'border-slate-200 bg-white hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate font-semibold text-slate-900">
                        {lead.company_name}
                      </span>
                      <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                        {LEAD_STATUS_LABEL[lead.status] ?? lead.status}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-slate-500">
                      {lead.industry} · {lead.required_area_sqm}㎡ · 预算 {lead.budget_per_sqm}元/㎡
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="mt-4 space-y-2 border-t border-slate-100 pt-3 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-slate-500">拟报单价（可选）</label>
                  <input
                    type="number"
                    value={proposedRent}
                    onChange={(e) => setProposedRent(e.target.value)}
                    placeholder="默认按预算"
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-slate-500">免租期（月）</label>
                  <input
                    type="number"
                    min={0}
                    max={6}
                    value={freeMonths}
                    onChange={(e) => setFreeMonths(Number(e.target.value))}
                    className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
                  />
                </div>
              </div>
              <button
                type="button"
                disabled={busy || !selectedLeadId}
                onClick={() => void handleStartWorkflow()}
                className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 py-2 text-xs font-medium text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                启动三 Agent 招商方案
              </button>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <h3 className="mb-2.5 text-xs font-semibold text-slate-900">近期编排实例</h3>
            <div className="max-h-56 space-y-1.5 overflow-y-auto">
              {workflows.length === 0 ? (
                <p className="text-xs text-slate-400">暂无运行实例，请选择左侧线索启动。</p>
              ) : (
                workflows.map((wf) => (
                  <button
                    key={wf.thread_id}
                    type="button"
                    onClick={() => {
                      setActiveRun(wf);
                      setProposalDraft(wf.proposal_markdown);
                    }}
                    className={`flex w-full items-center justify-between rounded-lg border px-2.5 py-2 text-left text-xs ${
                      activeRun?.thread_id === wf.thread_id
                        ? 'border-indigo-300 bg-indigo-50/70 font-medium text-indigo-900'
                        : 'border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    <span className="truncate font-mono text-[11px]">{wf.thread_id}</span>
                    <span className="shrink-0 text-[10px] text-slate-500">{wf.status}</span>
                  </button>
                ))
              )}
            </div>
          </div>
        </div>

        {/* 中栏：3 Agent 拓扑 + HITL 审批卡片 + 可编辑方案书 */}
        <div className="space-y-4 xl:col-span-5">
          {activeRun ? (
            <>
              <TopologyBar run={activeRun} />

              {/* HITL 审批卡点 */}
              {activeRun.status === 'waiting_approval' && (
                <div className="rounded-xl border border-amber-300 bg-amber-50/80 p-4 shadow-sm">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-sm font-semibold text-amber-900">
                      <ShieldAlert className="h-4 w-4 text-amber-600" />
                      人工审批卡点：{String(activeRun.pending_payload?.gate_label ?? activeRun.pending_gate)}
                    </div>
                    <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200">
                      需角色：{activeRun.required_role_label || activeRun.required_role}
                    </span>
                  </div>

                  {Boolean(activeRun.pending_payload?.summary) && (
                    <p className="mt-2 text-xs leading-relaxed text-amber-900">
                      {String(activeRun.pending_payload.summary)}
                    </p>
                  )}

                  {activeRun.pending_gate === 'discount_approval' && (
                    <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                      <input
                        type="number"
                        placeholder="核准调整单价（可选）"
                        value={adjustedRent}
                        onChange={(e) => setAdjustedRent(e.target.value)}
                        className="rounded-lg border border-amber-200 bg-white px-2.5 py-1.5"
                      />
                      <input
                        type="number"
                        placeholder="核准免租期月数（可选）"
                        value={adjustedFreeMonths}
                        onChange={(e) => setAdjustedFreeMonths(e.target.value)}
                        className="rounded-lg border border-amber-200 bg-white px-2.5 py-1.5"
                      />
                    </div>
                  )}

                  <input
                    placeholder="填写审批意见或备注（可选）"
                    value={approvalComment}
                    onChange={(e) => setApprovalComment(e.target.value)}
                    className="mt-2.5 w-full rounded-lg border border-amber-200 bg-white px-3 py-1.5 text-xs"
                  />

                  {canApproveCurrentGate ? (
                    <div className="mt-3 flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleApproval('approve')}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-emerald-700 disabled:opacity-60"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        批准放行
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleApproval('reject')}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-rose-700 disabled:opacity-60"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        驳回流程
                      </button>
                    </div>
                  ) : (
                    <p className="mt-2.5 text-xs font-medium text-amber-800">
                      当前登录角色（{currentUser?.role_label ?? '未登录'}）无此卡点审批权，请在右上角切换至【
                      {activeRun.required_role_label || activeRun.required_role}】后操作。
                    </p>
                  )}
                </div>
              )}

              {/* 在线可编辑《定制招商入驻方案书》 */}
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
                    <Sparkles className="h-4 w-4 text-indigo-600" />
                    《定制招商入驻方案书》（在线编辑 / 导出）
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleSaveProposal()}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Save className="h-3 w-3" />
                      保存修改
                    </button>
                    <a
                      href={getProposalExportUrl(activeRun.thread_id)}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Download className="h-3 w-3" />
                      导出 Markdown
                    </a>
                    <button
                      type="button"
                      onClick={() => window.print()}
                      className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Printer className="h-3 w-3" />
                      打印 PDF
                    </button>
                  </div>
                </div>
                <textarea
                  value={proposalDraft}
                  onChange={(e) => setProposalDraft(e.target.value)}
                  rows={16}
                  className="w-full rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs leading-relaxed text-slate-800 focus:border-indigo-500 focus:bg-white focus:outline-none"
                />
              </div>
            </>
          ) : (
            <div className="flex h-64 flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center">
              <Sparkles className="h-8 w-8 text-indigo-400" />
              <h3 className="mt-3 text-sm font-semibold text-slate-800">
                选择招商线索启动多 Agent 协作
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                招商方案 Agent、合规风控 Agent 与企服运营 Agent 将实时协同调用标准 MCP 工具生成定制方案书并推进审批拆单。
              </p>
            </div>
          )}
        </div>

        {/* 右栏：实时协作与 MCP 调用时间线 */}
        <div className="xl:col-span-4">
          <TraceTimeline events={activeRun?.trace_events ?? []} />
        </div>
      </div>
    </div>
  );
}
