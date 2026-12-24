import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowUp,
  ArrowUpRight,
  BarChart3,
  BookOpen,
  Building2,
  CheckCircle2,
  ClipboardCheck,
  Compass,
  Edit3,
  MessageSquarePlus,
  PanelLeftClose,
  PanelLeftOpen,
  PhoneCall,
  ShieldAlert,
  Sparkles,
  Wrench,
  XCircle,
} from 'lucide-react';
import {
  decideHitlApproval,
  fetchChatSession,
  fetchChatSessions,
  sendChatMessageStream,
} from '../api/client';
import type { ChatSession, UserInfo } from '../types/domain';
import { MarkdownMessage } from './MarkdownMessage';
import { useToast } from './ToastProvider';

interface ChatWorkbenchPageProps {
  currentUser: UserInfo | null;
  emergencyHotline: string;
  initialThreadId?: string | null;
  onConsumeInitialThread?: () => void;
  onDataChanged?: () => void;
}

const STAFF_SUGGESTIONS = [
  {
    title: '园区经营与空置态势',
    prompt: '帮我分析目前园区整体出租率、空置超30天空间及企业行业分布',
    icon: BarChart3,
    tag: '经营洞察',
  },
  {
    title: '客户选址匹配与租金测算',
    prompt: '给星云科技筛房、算3年租金方案，并建明天回访任务',
    icon: Building2,
    tag: '招商决策',
  },
  {
    title: '科技空间与扶持政策联查',
    prompt: '帮我查空置超过30天适合科技企业的空间、对应潜在企业匹配以及最新扶持政策',
    icon: BookOpen,
    tag: '联合检索',
  },
  {
    title: '代企业登记报修或工单派发',
    prompt: '代星云智联登记 B2-305 中央空调不制冷故障报修工单',
    icon: Wrench,
    tag: '企服工单',
  },
];

const FIELD_LABELS: Record<string, string> = {
  company_name: '企业名称',
  unit_code: '空间单元',
  followup_time: '计划回访时间',
  assignee_name: '负责人 / 工程师',
  proposed_rent_per_sqm: '建议单价 (元/㎡·月)',
  lease_months: '拟签租期 (月)',
  free_months: '免租期 (月)',
  ticket_no: '工单编号',
  ticket_type: '服务类别',
  title: '事项标题',
  description: '详细说明',
  priority: '紧急程度',
  assignee_group: '承接班组',
  resolution_summary: '处理结果说明',
  notes: '备注',
};

export function ChatWorkbenchPage({
  currentUser,
  emergencyHotline,
  initialThreadId,
  onConsumeInitialThread,
  onDataChanged,
}: ChatWorkbenchPageProps) {
  const { pushToast } = useToast();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSession, setActiveSession] = useState<ChatSession | null>(null);
  const [historyOpen, setHistoryOpen] = useState(true);
  const [inputText, setInputText] = useState('');
  const [sending, setSending] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [statusHint, setStatusHint] = useState('');
  const [streamingText, setStreamingText] = useState('');
  const [editMode, setEditMode] = useState(false);
  const [draftFields, setDraftFields] = useState<Record<string, string>>({});
  const [decisionComment, setDecisionComment] = useState('');
  const bottomAnchorRef = useRef<HTMLDivElement>(null);

  const suggestions = STAFF_SUGGESTIONS;

  async function loadSessions(preferredThreadId?: string | null) {
    try {
      const list = await fetchChatSessions();
      setSessions(list);
      if (preferredThreadId) {
        const hit = list.find((s) => s.thread_id === preferredThreadId);
        if (hit) {
          setActiveSession(hit);
          return;
        }
        try {
          const single = await fetchChatSession(preferredThreadId);
          setActiveSession(single);
          return;
        } catch {
          // 忽略无权会话
        }
      }
      if (!activeSession && list.length > 0) {
        setActiveSession(list[0]);
      } else if (activeSession) {
        const refreshed = list.find((s) => s.thread_id === activeSession.thread_id);
        if (refreshed) setActiveSession(refreshed);
      }
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '加载对话记录失败', 'error');
    }
  }

  useEffect(() => {
    void loadSessions(initialThreadId);
    if (initialThreadId && onConsumeInitialThread) {
      onConsumeInitialThread();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.username, initialThreadId]);

  useEffect(() => {
    const rawPending = activeSession?.pending_hitl as Record<string, unknown> | undefined;
    const preview = (rawPending?.preview_arguments ?? rawPending?.preview_args) as
      | Record<string, unknown>
      | undefined;
    if (preview && typeof preview === 'object') {
      const next: Record<string, string> = {};
      for (const [k, v] of Object.entries(preview)) {
        if (k === 'idempotency_key') continue;
        next[k] = v === null || v === undefined ? '' : String(v);
      }
      setDraftFields(next);
      setEditMode(false);
      setDecisionComment('');
    }
  }, [activeSession?.thread_id, activeSession?.pending_hitl?.modify_round, activeSession?.status]);

  useEffect(() => {
    const el = bottomAnchorRef.current;
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [activeSession?.messages.length, streamingText, activeSession?.status]);

  async function handleSend(promptOverride?: string, startFresh = false) {
    const text = (promptOverride ?? inputText).trim();
    if (!text || sending) return;
    setSending(true);
    setStreamingText('');
    setStatusHint('正在理解需求并调取园区实时业务数据…');
    if (!promptOverride) setInputText('');

    const targetThreadId =
      startFresh || !activeSession || activeSession.status === 'waiting_hitl'
        ? undefined
        : activeSession.thread_id;

    const optimisticUserMsg = {
      id: `local-${Date.now()}`,
      role: 'user' as const,
      content: text,
      sender_name: currentUser?.display_name ?? '当前用户',
      sender_role: currentUser?.role,
      timestamp: new Date().toISOString(),
    };

    setActiveSession((prev) =>
      targetThreadId && prev && prev.thread_id === targetThreadId
        ? {
            ...prev,
            status: 'running',
            messages: [...prev.messages, optimisticUserMsg],
          }
        : {
            id: 0,
            thread_id: targetThreadId ?? 'new-session',
            username: currentUser?.username ?? '',
            user_role: currentUser?.role ?? '',
            user_role_label: currentUser?.role_label ?? '',
            title: text.slice(0, 36),
            messages: [optimisticUserMsg],
            active_agents: [],
            pipeline_stage: 'step1_supervisor',
            status: 'running',
            pending_hitl: {},
            pending_risk_level: null,
            required_approver_role: null,
            required_approver_role_label: '',
            trace_events: [],
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
    );

    try {
      const updated = await sendChatMessageStream(
        { message: text, thread_id: targetThreadId },
        {
          onTrace: (ev) => {
            if (ev.event_type === 'mcp_tool_call') {
              setStatusHint('正在查询园区实时台账与现行政策…');
            } else if (ev.event_type === 'security_gate_passed') {
              setStatusHint('参数校验通过，正在生成业务确认单…');
            } else if (ev.event_type === 'turn_completed') {
              setStatusHint('正在整理最终答复…');
            }
          },
          onDelta: (piece) => {
            setStreamingText((prev) => prev + piece);
          },
        },
      );
      setStreamingText('');
      setStatusHint('');
      setActiveSession(updated);
      await loadSessions(updated.thread_id);
      onDataChanged?.();
    } catch (err) {
      setStreamingText('');
      setStatusHint('');
      pushToast(err instanceof Error ? err.message : '发送失败，请稍后重试', 'error');
    } finally {
      setSending(false);
    }
  }

  async function handleApprovalDecision(action: 'approve' | 'modify' | 'reject') {
    if (!activeSession || deciding) return;
    setDeciding(true);
    try {
      const modifiedArgs: Record<string, unknown> = {};
      if (action === 'modify') {
        const rawPending = activeSession.pending_hitl as Record<string, unknown>;
        const orig = (rawPending?.preview_arguments ?? rawPending?.preview_args ?? {}) as Record<
          string,
          unknown
        >;
        for (const [k, rawVal] of Object.entries(draftFields)) {
          const origVal = orig[k];
          if (typeof origVal === 'number') {
            const parsed = Number(rawVal);
            modifiedArgs[k] = Number.isNaN(parsed) ? rawVal : parsed;
          } else {
            modifiedArgs[k] = rawVal;
          }
        }
      }
      const updated = await decideHitlApproval(activeSession.thread_id, {
        action,
        modified_args: action === 'modify' ? modifiedArgs : undefined,
        comment: decisionComment.trim(),
      });
      setActiveSession(updated);
      setEditMode(false);
      setDecisionComment('');
      if (action === 'approve') pushToast('业务单据已确认并生效');
      if (action === 'modify') pushToast('修改后的参数已重新核验，请确认提交', 'info');
      if (action === 'reject') pushToast('已取消本次业务申请', 'info');
      await loadSessions(updated.thread_id);
      onDataChanged?.();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '处理审批失败', 'error');
    } finally {
      setDeciding(false);
    }
  }

  const pending = activeSession?.status === 'waiting_hitl' ? activeSession.pending_hitl : null;
  const canDecideCurrent = useMemo(() => {
    if (!pending || !currentUser) return false;
    if (currentUser.role === 'park_admin') return true;
    if (pending.risk_level === 'L1') {
      return currentUser.username === pending.initiator_username;
    }
    return (pending.required_approver_roles ?? []).includes(currentUser.role);
  }, [pending, currentUser]);

  return (
    <div className="park-card flex h-[calc(100vh-106px)] min-h-[600px] overflow-hidden">
      {/* 左侧可折叠历史会话栏 */}
      {historyOpen && (
        <aside className="hidden w-[264px] shrink-0 flex-col border-r border-slate-200/80 bg-[#F8FAFC] md:flex">
          <div className="flex items-center justify-between gap-2 border-b border-slate-200/70 px-3.5 py-3">
            <button
              type="button"
              onClick={() => setActiveSession(null)}
              className="park-btn-primary flex-1 py-2"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              开启新对话
            </button>
            <button
              type="button"
              title="收起会话列表"
              aria-label="收起会话列表"
              onClick={() => setHistoryOpen(false)}
              className="rounded-lg border border-slate-200/80 bg-white p-2 text-slate-500 transition-colors hover:bg-slate-50 hover:text-slate-800"
            >
              <PanelLeftClose className="h-3.5 w-3.5" />
            </button>
          </div>

          <div className="px-4 pb-1.5 pt-3 text-[11px] font-medium text-slate-400">
            最近协同记录（{sessions.length}）
          </div>

          <div className="flex-1 space-y-1 overflow-y-auto px-2.5 pb-3">
            {sessions.length === 0 ? (
              <div className="mx-1 mt-2 rounded-xl border border-dashed border-slate-200 bg-white/60 px-3 py-8 text-center text-xs text-slate-400">
                暂无历史对话，在右侧直接提问即可开始
              </div>
            ) : (
              sessions.map((sess) => {
                const selected = activeSession?.thread_id === sess.thread_id;
                return (
                  <button
                    key={sess.thread_id}
                    type="button"
                    onClick={() => setActiveSession(sess)}
                    className={`group w-full rounded-lg px-3 py-2.5 text-left transition-all ${
                      selected
                        ? 'bg-white text-slate-900 shadow-[0_1px_3px_rgba(15,23,42,0.06)] ring-1 ring-slate-200/90'
                        : 'text-slate-600 hover:bg-white/70 hover:text-slate-900'
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          sess.status === 'waiting_hitl'
                            ? 'bg-amber-500'
                            : sess.status === 'emergency'
                              ? 'bg-rose-500'
                              : selected
                                ? 'bg-[#1E40AF]'
                                : 'bg-slate-300'
                        }`}
                      />
                      <span className="flex-1 truncate text-xs font-medium">{sess.title}</span>
                      {sess.status === 'waiting_hitl' && (
                        <span className="shrink-0 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                          待确认
                        </span>
                      )}
                      {sess.status === 'emergency' && (
                        <span className="shrink-0 rounded bg-rose-50 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                          应急
                        </span>
                      )}
                    </div>
                    <div className="park-num mt-1 pl-3.5 text-[10.5px] text-slate-400">
                      {sess.updated_at ? sess.updated_at.slice(5, 16).replace('T', ' ') : ''}
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </aside>
      )}

      {/* 右侧聚焦文档流协同主区 */}
      <section className="flex min-w-0 flex-1 flex-col bg-white">
        {/* 极简轻顶栏 */}
        <div className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-slate-100 px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            {!historyOpen && (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  title="展开会话列表"
                  aria-label="展开会话列表"
                  onClick={() => setHistoryOpen(true)}
                  className="rounded-lg border border-slate-200/80 bg-white p-1.5 text-slate-500 transition-colors hover:bg-slate-50 hover:text-slate-800"
                >
                  <PanelLeftOpen className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setActiveSession(null)}
                  className="park-btn-secondary py-1 text-[11.5px]"
                >
                  <MessageSquarePlus className="h-3.5 w-3.5" />
                  新对话
                </button>
              </div>
            )}
            <div className="truncate text-[13px] font-semibold text-slate-800">
              {activeSession ? activeSession.title : '智能协同工作台'}
            </div>
          </div>

          <div className="hidden items-center gap-1.5 rounded-full border border-slate-200/80 bg-slate-50 px-2.5 py-1 text-[11px] text-slate-500 sm:inline-flex">
            <PhoneCall className="h-3 w-3 text-rose-500" />
            <span>24h 应急值班：</span>
            <span className="park-num font-semibold text-slate-700">{emergencyHotline}</span>
          </div>
        </div>

        {/* 聚焦阅读流内容区 */}
        <div className="flex-1 overflow-y-auto px-5 py-6 sm:px-8">
          {!activeSession || activeSession.messages.length === 0 ? (
            <div className="mx-auto flex h-full max-w-2xl flex-col items-center justify-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#0B1120] text-white shadow-[0_6px_18px_rgba(15,23,42,0.18)]">
                <Compass className="h-6 w-6" />
              </div>
              <h2 className="mt-4 text-lg font-semibold tracking-tight text-slate-900">
                您好，{currentUser?.display_name}，今天需要处理哪些园区事务？
              </h2>
              <p className="mt-1.5 max-w-lg text-center text-xs leading-relaxed text-slate-500">
                直接输入自然语言指令，助手将自动调取实时房源与企业台账、现行政策库及工单系统，并在涉及写操作时生成结构化核准单。
              </p>

              <div className="mt-7 grid w-full grid-cols-1 gap-3 sm:grid-cols-2">
                {suggestions.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.title}
                      type="button"
                      disabled={sending}
                      onClick={() => void handleSend(item.prompt, true)}
                      className="group flex flex-col justify-between rounded-xl border border-slate-200/90 bg-slate-50/50 p-4 text-left transition-all duration-150 hover:border-blue-300 hover:bg-white hover:shadow-[0_4px_14px_rgba(30,64,175,0.07)]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-blue-50 text-[#1E40AF] transition-colors group-hover:bg-[#1E40AF] group-hover:text-white">
                            <Icon className="h-3.5 w-3.5" />
                          </span>
                          <span className="text-xs font-semibold text-slate-900">{item.title}</span>
                        </div>
                        <ArrowUpRight className="h-3.5 w-3.5 text-slate-300 transition-colors group-hover:text-[#1E40AF]" />
                      </div>
                      <p className="mt-2.5 line-clamp-2 text-[11.5px] leading-relaxed text-slate-500">
                        {item.prompt}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-6 pb-4">
              {activeSession.messages.map((msg) => (
                <div key={msg.id}>
                  {msg.role === 'user' ? (
                    <div className="flex justify-end">
                      <div className="max-w-[82%] rounded-2xl rounded-tr-sm bg-[#1E40AF] px-4 py-2.5 text-[13.5px] leading-relaxed text-white shadow-[0_2px_8px_rgba(30,64,175,0.2)]">
                        {msg.content}
                      </div>
                    </div>
                  ) : msg.is_emergency ? (
                    <div className="relative overflow-hidden rounded-xl border border-rose-200 bg-rose-50/70 py-4 pl-5 pr-5">
                      <span className="absolute inset-y-0 left-0 w-1 bg-rose-600" />
                      <div className="mb-2 flex items-center gap-2 text-xs font-bold text-rose-700">
                        <AlertTriangle className="h-4 w-4" />
                        安全应急直通提示
                      </div>
                      <MarkdownMessage content={msg.content} />
                    </div>
                  ) : (
                    /* 干净聚焦文档流（无笨重边框外盒） */
                    <div className="flex items-start gap-3.5">
                      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-blue-200/80 bg-blue-50 text-[#1E40AF]">
                        <Compass className="h-3.5 w-3.5" />
                      </div>
                      <div className="min-w-0 flex-1 pt-0.5">
                        <MarkdownMessage content={msg.content} />
                      </div>
                    </div>
                  )}
                </div>
              ))}

              {/* 流式生成中状态 */}
              {sending && (
                <div className="flex items-start gap-3.5">
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-blue-200 bg-blue-50 text-[#1E40AF]">
                    <Sparkles className="h-3.5 w-3.5 animate-pulse" />
                  </div>
                  <div className="min-w-0 flex-1 pt-0.5">
                    <div className="mb-2 flex items-center gap-2 text-xs font-medium text-[#1E40AF]">
                      <span>{statusHint || '正在生成答复…'}</span>
                    </div>
                    {streamingText ? (
                      <MarkdownMessage content={streamingText} />
                    ) : (
                      <div className="space-y-2.5 py-1">
                        <div className="h-3 w-4/5 animate-pulse rounded-full bg-slate-100" />
                        <div className="h-3 w-3/5 animate-pulse rounded-full bg-slate-100" />
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* 结构化企业审批单卡片（HITL） */}
              {pending && (
                <div className="relative overflow-hidden rounded-xl border border-slate-200/90 bg-white shadow-[0_6px_22px_rgba(15,23,42,0.06)]">
                  <span
                    className={`absolute inset-y-0 left-0 w-1 ${
                      pending.risk_level === 'L2' ? 'bg-rose-600' : 'bg-[#D97706]'
                    }`}
                  />

                  {/* 审批单头部 */}
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 py-3.5 pl-5 pr-5">
                    <div className="flex items-center gap-2.5">
                      {pending.risk_level === 'L2' ? (
                        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-rose-50 text-rose-600">
                          <ShieldAlert className="h-4 w-4" />
                        </span>
                      ) : (
                        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-50 text-[#D97706]">
                          <ClipboardCheck className="h-4 w-4" />
                        </span>
                      )}
                      <div>
                        <h4 className="text-[13.5px] font-semibold text-slate-900">
                          {pending.action_label ?? '业务办理确认单'}
                        </h4>
                        <p className="text-[11px] text-slate-500">
                          发起人：{pending.initiator_display_name ?? activeSession?.username} · 关键业务写操作需人工核准后落库
                        </p>
                      </div>
                    </div>
                    <span
                      className={`park-badge ${
                        pending.risk_level === 'L2'
                          ? 'bg-rose-50 text-rose-700'
                          : 'bg-amber-50 text-amber-800'
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          pending.risk_level === 'L2' ? 'bg-rose-500' : 'bg-amber-500'
                        }`}
                      />
                      {pending.risk_level === 'L2' ? '需管理员核准' : '待本人确认'}
                    </span>
                  </div>

                  {/* 单据明细核对区 */}
                  <div className="space-y-4 py-4 pl-5 pr-5">
                    <div className="rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4">
                      <div className="mb-3 flex items-center justify-between">
                        <span className="text-xs font-semibold text-slate-700">单据明细核对</span>
                        <button
                          type="button"
                          onClick={() => setEditMode((v) => !v)}
                          className="inline-flex items-center gap-1 text-xs font-medium text-[#1E40AF] transition-colors hover:text-[#1E3A8A]"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                          {editMode ? '完成修改' : '调整单据内容'}
                        </button>
                      </div>
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        {Object.entries(draftFields).map(([key, val]) => (
                          <div key={key} className="text-xs">
                            <label className="block text-[11px] font-medium text-slate-500">
                              {FIELD_LABELS[key] ?? key}
                            </label>
                            {editMode ? (
                              <input
                                value={val}
                                onChange={(e) =>
                                  setDraftFields((prev) => ({ ...prev, [key]: e.target.value }))
                                }
                                className="park-input mt-1 w-full"
                              />
                            ) : (
                              <div className="park-num mt-1 rounded-lg border border-slate-200/70 bg-white px-3 py-1.5 font-medium text-slate-800">
                                {val || '—'}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>

                    <input
                      value={decisionComment}
                      onChange={(e) => setDecisionComment(e.target.value)}
                      placeholder="补充审批或办理备注（选填）"
                      className="park-input w-full"
                    />

                    {!canDecideCurrent && (
                      <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-700">
                        当前账号暂无此单据的审批权限，请联系{' '}
                        <strong>
                          {pending.risk_level === 'L1'
                            ? pending.initiator_display_name ?? '单据发起人'
                            : activeSession?.required_approver_role_label || '物业调度员或园区总经理'}
                        </strong>{' '}
                        登录处理。
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2 pt-0.5">
                      <button
                        type="button"
                        disabled={deciding || !canDecideCurrent}
                        onClick={() => void handleApprovalDecision('approve')}
                        className="park-btn-primary"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {pending.risk_level === 'L2' ? '同意并执行' : '确认提交'}
                      </button>

                      <button
                        type="button"
                        disabled={deciding || !canDecideCurrent}
                        onClick={() => {
                          if (!editMode) {
                            setEditMode(true);
                            return;
                          }
                          void handleApprovalDecision('modify');
                        }}
                        className="park-btn-secondary"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                        {editMode ? '保存修改并重新核验' : '修改内容'}
                      </button>

                      <button
                        type="button"
                        disabled={deciding || !canDecideCurrent}
                        onClick={() => void handleApprovalDecision('reject')}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200/90 bg-white px-3.5 py-2 text-xs font-medium text-rose-600 transition-colors hover:border-rose-200 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        取消
                      </button>
                    </div>
                  </div>
                </div>
              )}

              <div ref={bottomAnchorRef} />
            </div>
          )}
        </div>

        {/* 底部悬浮质感输入胶囊 */}
        <div className="shrink-0 bg-gradient-to-t from-white via-white to-white/80 px-5 pb-4 pt-2 sm:px-8">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSend();
            }}
            className="mx-auto max-w-3xl"
          >
            <div className="flex items-center gap-2 rounded-2xl border border-slate-200/90 bg-white p-1.5 pl-4 shadow-[0_4px_18px_rgba(15,23,42,0.06)] transition-all focus-within:border-[#1E40AF] focus-within:ring-4 focus-within:ring-blue-900/[0.08]">
              <input
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                disabled={sending || activeSession?.status === 'waiting_hitl'}
                placeholder={
                  activeSession?.status === 'waiting_hitl'
                    ? '请先在上方完成待确认业务单据，或点击左侧「开启新对话」'
                    : '输入经营查询、空置选址推荐、现行政策检索或服务报修需求…'
                }
                className="flex-1 bg-transparent py-2 text-[13.5px] text-slate-900 placeholder:text-slate-400 focus:outline-none disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={sending || !inputText.trim() || activeSession?.status === 'waiting_hitl'}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[#1E40AF] px-4 text-xs font-semibold text-white shadow-xs transition-all hover:bg-[#1E3A8A] disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400 disabled:shadow-none"
              >
                <ArrowUp className="h-4 w-4" />
                <span>{sending ? '处理中' : '发送'}</span>
              </button>
            </div>
            <div className="mt-1.5 text-center text-[10.5px] text-slate-400">
              按 Enter 发送指令 · 关键写操作（建招商任务 / 提交工单 / 派单 / 结案）均经人工确认后生效
            </div>
          </form>
        </div>
      </section>
    </div>
  );
}
