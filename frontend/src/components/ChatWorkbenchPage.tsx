import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Edit3,
  MessageSquarePlus,
  Send,
  ShieldAlert,
  Sparkles,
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
  },
  {
    title: '客户选址匹配与租金测算',
    prompt: '给星云科技筛房、算3年租金方案，并建明天回访任务',
  },
  {
    title: '科技空间与扶持政策联查',
    prompt: '帮我查空置超过30天适合科技企业的空间、对应潜在企业匹配以及最新扶持政策',
  },
  {
    title: '物业工单调度派发',
    prompt: '把工单 TK-2026-0005 派单给张师傅',
  },
];

const TENANT_SUGGESTIONS = [
  {
    title: '高新技术企业租金补贴咨询',
    prompt: '高新技术企业入驻研发办公有什么租金补贴政策？',
  },
  {
    title: '办公空间设施故障报修',
    prompt: '我们是星云智联，B2-305 中央空调不制冷了，请帮我报修',
  },
  {
    title: '查询本企业工单处理进度',
    prompt: '帮我查询我们公司最近提交的工单进度',
  },
  {
    title: '核对本企业承租与物业维保范围',
    prompt: '帮我查看我司企业档案及物业维保覆盖范围',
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
  const [inputText, setInputText] = useState('');
  const [sending, setSending] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [statusHint, setStatusHint] = useState('');
  const [streamingText, setStreamingText] = useState('');
  const [editMode, setEditMode] = useState(false);
  const [draftFields, setDraftFields] = useState<Record<string, string>>({});
  const [decisionComment, setDecisionComment] = useState('');

  const isTenant = currentUser?.role === 'tenant_user';
  const suggestions = isTenant ? TENANT_SUGGESTIONS : STAFF_SUGGESTIONS;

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
    <div className="grid h-[calc(100vh-116px)] min-h-[600px] grid-cols-1 gap-4 lg:grid-cols-12">
      {/* 左侧简洁历史会话列表 */}
      <aside className="flex flex-col rounded-2xl border border-slate-200/90 bg-white p-3.5 shadow-2xs lg:col-span-3">
        <button
          type="button"
          onClick={() => setActiveSession(null)}
          className="mb-3 flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-2.5 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-indigo-700"
        >
          <MessageSquarePlus className="h-4 w-4" />
          开启新对话
        </button>

        <div className="mb-2 px-1 text-[11px] font-medium text-slate-400">最近协同记录</div>

        <div className="flex-1 space-y-1 overflow-y-auto pr-0.5">
          {sessions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 px-3 py-8 text-center text-xs text-slate-400">
              暂无历史对话，可在右侧直接提问
            </div>
          ) : (
            sessions.map((sess) => {
              const selected = activeSession?.thread_id === sess.thread_id;
              return (
                <button
                  key={sess.thread_id}
                  type="button"
                  onClick={() => setActiveSession(sess)}
                  className={`w-full rounded-xl px-3 py-2.5 text-left transition-colors ${
                    selected
                      ? 'bg-indigo-50/90 text-indigo-950'
                      : 'text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-medium">{sess.title}</span>
                    {sess.status === 'waiting_hitl' && (
                      <span className="shrink-0 rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                        待确认
                      </span>
                    )}
                    {sess.status === 'emergency' && (
                      <span className="shrink-0 rounded-full bg-rose-100 px-1.5 py-0.5 text-[10px] font-semibold text-rose-700">
                        应急
                      </span>
                    )}
                  </div>
                  <div className="mt-1 text-[10px] text-slate-400">
                    {sess.updated_at ? sess.updated_at.slice(5, 16).replace('T', ' ') : ''}
                  </div>
                </button>
              );
            })
          )}
        </div>
      </aside>

      {/* 右侧主协同对话区 */}
      <section className="flex flex-col overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-2xs lg:col-span-9">
        {/* 极简会话顶栏 */}
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
              <Bot className="h-4 w-4" />
            </div>
            <div>
              <div className="text-xs font-semibold text-slate-900">
                {activeSession ? activeSession.title : '园区智能协同助手'}
              </div>
              <div className="text-[11px] text-slate-400">
                支持实时查数、选址测算、政策检索及工单线上办理 · 24h 应急值班：{emergencyHotline}
              </div>
            </div>
          </div>
        </div>

        {/* 对话内容流 */}
        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
          {!activeSession || activeSession.messages.length === 0 ? (
            <div className="mx-auto flex h-full max-w-2xl flex-col items-center justify-center text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
                <Sparkles className="h-6 w-6" />
              </div>
              <h2 className="mt-4 text-base font-semibold text-slate-900">
                您好，{currentUser?.display_name}，今天需要处理哪些园区事务？
              </h2>
              <p className="mt-1.5 text-xs text-slate-500">
                可直接输入自然语言需求，系统将自动关联园区实时资产台账、现行政策库与工单服务体系为您办理。
              </p>

              <div className="mt-6 grid w-full grid-cols-1 gap-2.5 sm:grid-cols-2">
                {suggestions.map((item) => (
                  <button
                    key={item.title}
                    type="button"
                    disabled={sending}
                    onClick={() => void handleSend(item.prompt, true)}
                    className="rounded-xl border border-slate-200 bg-slate-50/50 p-3.5 text-left transition-all hover:border-indigo-300 hover:bg-indigo-50/40"
                  >
                    <div className="text-xs font-semibold text-slate-900">{item.title}</div>
                    <div className="mt-1 line-clamp-2 text-[11px] text-slate-500">
                      {item.prompt}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-4">
              {activeSession.messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  {msg.role === 'user' ? (
                    <div className="max-w-[80%] rounded-2xl rounded-tr-sm bg-indigo-600 px-4 py-2.5 text-[13px] leading-relaxed text-white shadow-2xs">
                      {msg.content}
                    </div>
                  ) : (
                    <div
                      className={`w-full rounded-2xl border px-5 py-4 ${
                        msg.is_emergency
                          ? 'border-rose-200 bg-rose-50/80'
                          : 'border-slate-200/80 bg-slate-50/60'
                      }`}
                    >
                      {msg.is_emergency && (
                        <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-rose-700">
                          <AlertTriangle className="h-4 w-4" />
                          安全应急直通提示
                        </div>
                      )}
                      <MarkdownMessage content={msg.content} />
                    </div>
                  )}
                </div>
              ))}

              {/* 流式生成中气泡 */}
              {sending && (
                <div className="w-full rounded-2xl border border-indigo-200/80 bg-indigo-50/30 px-5 py-4">
                  <div className="mb-2 flex items-center gap-2 text-xs font-medium text-indigo-600">
                    <Sparkles className="h-3.5 w-3.5 animate-pulse" />
                    <span>{statusHint || '正在生成答复…'}</span>
                  </div>
                  {streamingText ? (
                    <MarkdownMessage content={streamingText} />
                  ) : (
                    <div className="space-y-2 py-1">
                      <div className="h-3 w-3/4 animate-pulse rounded bg-indigo-100" />
                      <div className="h-3 w-1/2 animate-pulse rounded bg-indigo-100" />
                    </div>
                  )}
                </div>
              )}

              {/* 业务化待确认/审批单据卡片 */}
              {pending && (
                <div className="rounded-2xl border border-amber-200 bg-amber-50/40 p-5 shadow-2xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {pending.risk_level === 'L2' ? (
                        <ShieldAlert className="h-4 w-4 text-rose-600" />
                      ) : (
                        <ClipboardCheck className="h-4 w-4 text-amber-600" />
                      )}
                      <h4 className="text-sm font-semibold text-slate-900">
                        {pending.action_label ?? '业务办理确认单'}
                      </h4>
                    </div>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        pending.risk_level === 'L2'
                          ? 'bg-rose-100 text-rose-700'
                          : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {pending.risk_level === 'L2' ? '需管理员核准' : '待本人确认'}
                    </span>
                  </div>

                  <div className="mt-3 rounded-xl border border-slate-200/80 bg-white p-3.5">
                    <div className="mb-2.5 flex items-center justify-between">
                      <span className="text-xs font-semibold text-slate-700">单据明细核对</span>
                      <button
                        type="button"
                        onClick={() => setEditMode((v) => !v)}
                        className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-800"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                        {editMode ? '完成修改' : '调整单据内容'}
                      </button>
                    </div>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                      {Object.entries(draftFields).map(([key, val]) => (
                        <div key={key} className="text-xs">
                          <label className="block text-[11px] text-slate-500">
                            {FIELD_LABELS[key] ?? key}
                          </label>
                          {editMode ? (
                            <input
                              value={val}
                              onChange={(e) =>
                                setDraftFields((prev) => ({ ...prev, [key]: e.target.value }))
                              }
                              className="mt-1 w-full rounded-lg border border-indigo-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                            />
                          ) : (
                            <div className="mt-0.5 rounded-lg bg-slate-50 px-2.5 py-1.5 font-medium text-slate-800">
                              {val || '—'}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="mt-3 space-y-2.5">
                    <input
                      value={decisionComment}
                      onChange={(e) => setDecisionComment(e.target.value)}
                      placeholder="补充审批或办理备注（选填）"
                      className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                    />

                    {!canDecideCurrent && (
                      <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                        当前账号暂无此单据的审批权限，请联系{' '}
                        <strong>
                          {pending.risk_level === 'L1'
                            ? pending.initiator_display_name ?? '单据发起人'
                            : activeSession?.required_approver_role_label || '物业调度员或园区总经理'}
                        </strong>{' '}
                        登录处理。
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={deciding || !canDecideCurrent}
                        onClick={() => void handleApprovalDecision('approve')}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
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
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                        {editMode ? '保存修改并重新核验' : '修改内容'}
                      </button>

                      <button
                        type="button"
                        disabled={deciding || !canDecideCurrent}
                        onClick={() => void handleApprovalDecision('reject')}
                        className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-rose-600 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        取消
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* 底部极简输入框 */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSend();
          }}
          className="border-t border-slate-100 bg-white px-5 py-3.5"
        >
          <div className="mx-auto flex max-w-3xl gap-2.5">
            <input
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              disabled={sending || activeSession?.status === 'waiting_hitl'}
              placeholder={
                activeSession?.status === 'waiting_hitl'
                  ? '请先在上方完成当前待确认业务单据，或点击左侧「开启新对话」'
                  : '输入经营查询、空间推荐、政策咨询或服务报修需求…'
              }
              className="flex-1 rounded-xl border border-slate-200 bg-slate-50/70 px-4 py-2.5 text-xs text-slate-900 transition-colors focus:border-indigo-500 focus:bg-white focus:outline-none disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={sending || !inputText.trim() || activeSession?.status === 'waiting_hitl'}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-5 py-2.5 text-xs font-semibold text-white shadow-2xs transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <Send className="h-3.5 w-3.5" />
              {sending ? '处理中' : '发送'}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
