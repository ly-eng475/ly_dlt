import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  Edit3,
  MessageSquarePlus,
  Send,
  ShieldAlert,
  ShieldCheck,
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

interface ChatWorkbenchPageProps {
  currentUser: UserInfo | null;
  emergencyHotline: string;
  initialThreadId?: string | null;
  onConsumeInitialThread?: () => void;
  onDataChanged?: () => void;
}

const PIPELINE_STEPS = [
  { id: 'step1_supervisor', index: 1, title: '① 权限与 Supervisor', desc: 'RBAC 校验 · 意图拆解' },
  { id: 'step2_agents', index: 2, title: '② 3 Agent / Policy RAG', desc: '按需查数 · 混合检索' },
  { id: 'step3_security_gate', index: 3, title: '③ 三道工具安检门', desc: 'Pydantic · RBAC · L0/L1/L2' },
  { id: 'step4_hitl', index: 4, title: '④ HITL 存盘审批', desc: '确认 · 修改重检 · 驳回' },
  { id: 'step5_completed', index: 5, title: '⑤ 二次复查与落库', desc: '状态机 · 幂等 · 审计' },
];

const AGENT_BADGE_LABELS: Record<string, { label: string; style: string }> = {
  ParkInsightAgent: { label: '经营分析助手', style: 'bg-indigo-50 text-indigo-700 border-indigo-200' },
  AssetDecisionAgent: { label: '招商匹配助手', style: 'bg-sky-50 text-sky-700 border-sky-200' },
  EnterpriseServiceAgent: { label: '企业综合服务助手', style: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
};

const QUICK_SCENARIOS = [
  {
    key: 'example1',
    badge: '例 1 · L0→L1',
    title: '星云科技筛房 + 算 3 年租金 + 建明天回访任务',
    hint: '建议角色：招商经理 / 总经理',
    prompt: '给星云科技筛房、算3年租金方案，并建明天回访任务',
    tone: 'border-sky-200 bg-sky-50/60 hover:bg-sky-50 text-sky-900',
  },
  {
    key: 'example2',
    badge: '例 2 · 三 Agent + RAG',
    title: '查空置超 30 天科技空间 + 匹配企业 + 最新扶持政策',
    hint: '全 L0 只读直通 · 0 人工弹窗',
    prompt: '帮我查空置超过30天适合科技企业的空间、对应潜在企业匹配以及最新扶持政策',
    tone: 'border-indigo-200 bg-indigo-50/60 hover:bg-indigo-50 text-indigo-900',
  },
  {
    key: 'example3a',
    badge: '例 3A · 租户 L1 报修',
    title: '星云智联 B2-305 中央空调不制冷故障报修',
    hint: '租户身份核验 + 物业范围校验',
    prompt: '我们是星云智联，B2-305 中央空调不制冷了，请帮我报修',
    tone: 'border-emerald-200 bg-emerald-50/60 hover:bg-emerald-50 text-emerald-900',
  },
  {
    key: 'example3b',
    badge: '例 3B · 调度 L2 派单',
    title: '把工单 TK-2026-0005 派单给张师傅',
    hint: '仅物业调度员 / 总经理可审批 L2',
    prompt: '把工单 TK-2026-0005 派单给张师傅',
    tone: 'border-amber-200 bg-amber-50/60 hover:bg-amber-50 text-amber-900',
  },
  {
    key: 'emergency',
    badge: '🚨 应急安全红线',
    title: 'B2 栋 3 号电梯困人且伴有浓烟',
    hint: '跳过 AI 审批流 · 秒弹应急热线',
    prompt: 'B2栋3号电梯困人了且伴有浓烟！',
    tone: 'border-rose-200 bg-rose-50/70 hover:bg-rose-50 text-rose-900',
  },
];

const EDITABLE_FIELD_LABELS: Record<string, string> = {
  company_name: '目标企业名称',
  unit_code: '空间单元编号',
  followup_time: '计划回访时间',
  assignee_name: '负责人 / 维修师傅',
  proposed_rent_per_sqm: '测算单价 (元/㎡·月)',
  lease_months: '拟签租期 (月)',
  free_months: '免租期 (月)',
  ticket_no: '工单编号',
  ticket_type: '工单类型',
  title: '工单标题',
  description: '详细描述',
  priority: '紧急优先级',
  assignee_group: '承接班组',
  resolution_summary: '处理与结案总结',
  notes: '备注说明',
};

function resolvePipelineIndex(session: ChatSession | null): number {
  if (!session) return 0;
  if (session.status === 'emergency' || session.pipeline_stage === 'emergency_bypass') return -1;
  if (session.status === 'completed' || session.pipeline_stage === 'step5_completed') return 5;
  if (session.status === 'waiting_hitl' || session.pipeline_stage === 'step4_hitl') return 4;
  if (session.pipeline_stage === 'step3_security_gate' || session.status === 'rejected') return 3;
  if (session.pipeline_stage === 'step2_agents') return 2;
  return 1;
}

export function ChatWorkbenchPage({
  currentUser,
  emergencyHotline,
  initialThreadId,
  onConsumeInitialThread,
  onDataChanged,
}: ChatWorkbenchPageProps) {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeSession, setActiveSession] = useState<ChatSession | null>(null);
  const [inputText, setInputText] = useState('');
  const [sending, setSending] = useState(false);
  const [deciding, setDeciding] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // HITL 可编辑参数草稿状态
  const [editMode, setEditMode] = useState(false);
  const [draftFields, setDraftFields] = useState<Record<string, string>>({});
  const [decisionComment, setDecisionComment] = useState('');
  const [streamingText, setStreamingText] = useState('');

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
          // 忽略无权或不存在的会话
        }
      }
      if (!activeSession && list.length > 0) {
        setActiveSession(list[0]);
      } else if (activeSession) {
        const refreshed = list.find((s) => s.thread_id === activeSession.thread_id);
        if (refreshed) {
          setActiveSession(refreshed);
        }
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '加载协同会话失败');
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
    const rawPending = activeSession?.pending_hitl as
      | (typeof activeSession extends null ? never : Record<string, unknown>)
      | undefined;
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

  const activeStageIndex = useMemo(() => resolvePipelineIndex(activeSession), [activeSession]);

  async function handleSend(promptOverride?: string, startFresh = false) {
    const text = (promptOverride ?? inputText).trim();
    if (!text || sending) return;
    setErrorMsg(null);
    setSending(true);
    setStreamingText('');
    if (!promptOverride) setInputText('');

    const targetThreadId =
      startFresh || !activeSession || activeSession.status === 'waiting_hitl'
        ? undefined
        : activeSession.thread_id;

    // 乐观渲染用户消息与运行中状态，实现零等待即时反馈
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
            pipeline_stage: 'step1_supervisor',
            messages: [...prev.messages, optimisticUserMsg],
          }
        : {
            id: 0,
            thread_id: targetThreadId ?? 'streaming…',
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
          onInit: (info) => {
            setActiveSession((prev) =>
              prev ? { ...prev, thread_id: info.thread_id, pipeline_stage: info.pipeline_stage } : prev,
            );
          },
          onTrace: (ev) => {
            setActiveSession((prev) => {
              if (!prev) return prev;
              let nextStage = prev.pipeline_stage;
              let nextAgents = prev.active_agents;
              if (ev.event_type === 'supervisor_route') {
                nextStage = 'step2_agents';
                const ags = (ev.payload?.active_agents as string[] | undefined) ?? nextAgents;
                nextAgents = ags;
              } else if (ev.event_type === 'security_gate_passed' || ev.event_type === 'security_gate_blocked') {
                nextStage = 'step3_security_gate';
              } else if (ev.event_type === 'hitl_interrupt') {
                nextStage = 'step4_hitl';
              } else if (ev.event_type === 'emergency_redline') {
                nextStage = 'emergency_bypass';
              }
              return {
                ...prev,
                pipeline_stage: nextStage,
                active_agents: nextAgents,
                trace_events: [...prev.trace_events, ev],
              };
            });
          },
          onDelta: (piece) => {
            setStreamingText((prev) => prev + piece);
          },
        },
      );
      setStreamingText('');
      setActiveSession(updated);
      await loadSessions(updated.thread_id);
      onDataChanged?.();
    } catch (err) {
      setStreamingText('');
      setErrorMsg(err instanceof Error ? err.message : '发送指令失败');
    } finally {
      setSending(false);
    }
  }

  async function handleHitlDecision(action: 'approve' | 'modify' | 'reject') {
    if (!activeSession || deciding) return;
    setErrorMsg(null);
    setDeciding(true);
    try {
      const modifiedArgs: Record<string, unknown> = {};
      if (action === 'modify') {
        const orig = activeSession.pending_hitl?.preview_arguments ?? {};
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
      await loadSessions(updated.thread_id);
      onDataChanged?.();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '提交人工决策失败');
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
    <div className="space-y-4">
      {/* 顶部五步全景流水线状态条 */}
      <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              ParkOps Agent 五步全景协同流水线
            </h2>
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
              L0 全自动直通 · 仅 4 类关键写操作启用 L1/L2 人工审批
            </span>
          </div>
          <span className="text-xs text-slate-500">
            应急直通专线：<strong className="font-mono text-rose-600">{emergencyHotline}</strong>
          </span>
        </div>

        {activeStageIndex === -1 ? (
          <div className="flex items-center justify-between rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-rose-800">
            <div className="flex items-center gap-2.5">
              <AlertTriangle className="h-5 w-5 shrink-0 text-rose-600" />
              <div className="text-xs">
                <div className="font-semibold">
                  🚨 紧急安全红线已触发 · 已跳过常规 AI 审批流直通人工应急
                </div>
                <div className="mt-0.5 text-rose-700">
                  已同步记录高危审计日志并弹出 24 小时消控与消防专线：{emergencyHotline}
                </div>
              </div>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
            {PIPELINE_STEPS.map((step) => {
              const isDone = activeStageIndex > step.index || (activeStageIndex === 5 && step.index === 5);
              const isCurrent = activeStageIndex === step.index && activeStageIndex !== 5;
              const isWaitingHitl = step.index === 4 && activeSession?.status === 'waiting_hitl';
              return (
                <div
                  key={step.id}
                  className={`rounded-lg border px-3 py-2 transition-colors ${
                    isWaitingHitl
                      ? 'border-amber-300 bg-amber-50/90 text-amber-900'
                      : isCurrent
                        ? 'border-indigo-300 bg-indigo-50/80 text-indigo-900'
                        : isDone
                          ? 'border-emerald-200 bg-emerald-50/50 text-emerald-900'
                          : 'border-slate-200 bg-slate-50/60 text-slate-500'
                  }`}
                >
                  <div className="flex items-center justify-between text-xs font-semibold">
                    <span>{step.title}</span>
                    {isDone && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />}
                    {isWaitingHitl && <Clock className="h-3.5 w-3.5 text-amber-600" />}
                  </div>
                  <div className="mt-0.5 text-[11px] opacity-80">{step.desc}</div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* 快捷场景卡片 */}
      <section className="grid grid-cols-1 gap-2.5 md:grid-cols-5">
        {QUICK_SCENARIOS.map((item) => (
          <button
            key={item.key}
            type="button"
            disabled={sending}
            onClick={() => void handleSend(item.prompt, true)}
            className={`flex flex-col justify-between rounded-xl border p-3 text-left transition-all disabled:opacity-60 ${item.tone}`}
          >
            <div>
              <span className="inline-block rounded bg-white/80 px-1.5 py-0.5 text-[10px] font-semibold">
                {item.badge}
              </span>
              <div className="mt-1.5 text-xs font-semibold leading-snug">{item.title}</div>
            </div>
            <div className="mt-2 text-[11px] opacity-75">{item.hint}</div>
          </button>
        ))}
      </section>

      {errorMsg && (
        <div className="flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => setErrorMsg(null)}
            className="font-medium underline"
          >
            关闭
          </button>
        </div>
      )}

      {/* 主三栏协同工作台：左侧会话列表 + 中间对话与 HITL 卡片 + 右侧实时轨迹 */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* 左栏：历史会话 */}
        <aside className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs lg:col-span-3">
          <div className="mb-2.5 flex items-center justify-between">
            <h3 className="text-xs font-semibold text-slate-700">协同会话（Redis 上下文）</h3>
            <button
              type="button"
              onClick={() => {
                setActiveSession(null);
                setErrorMsg(null);
              }}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              新会话
            </button>
          </div>
          <div className="max-h-[540px] space-y-1.5 overflow-y-auto pr-0.5">
            {sessions.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-400">
                点击上方任意业务场景或直接在右侧输入框发起协作
              </div>
            ) : (
              sessions.map((sess) => {
                const isSelected = activeSession?.thread_id === sess.thread_id;
                return (
                  <button
                    key={sess.thread_id}
                    type="button"
                    onClick={() => setActiveSession(sess)}
                    className={`w-full rounded-lg border px-2.5 py-2 text-left transition-colors ${
                      isSelected
                        ? 'border-indigo-300 bg-indigo-50/70'
                        : 'border-slate-100 bg-white hover:border-slate-200 hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="truncate text-xs font-medium text-slate-800">
                        {sess.title}
                      </span>
                      <span
                        className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          sess.status === 'waiting_hitl'
                            ? 'bg-amber-100 text-amber-800'
                            : sess.status === 'emergency'
                              ? 'bg-rose-100 text-rose-700'
                              : sess.status === 'rejected'
                                ? 'bg-slate-200 text-slate-700'
                                : 'bg-emerald-100 text-emerald-700'
                        }`}
                      >
                        {sess.status === 'waiting_hitl'
                          ? `${sess.pending_risk_level ?? 'HITL'} 待批`
                          : sess.status === 'emergency'
                            ? '应急直通'
                            : sess.status === 'rejected'
                              ? '已取消/拦截'
                              : '已完成'}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                      <span className="truncate">{sess.user_role_label}</span>
                      <span className="font-mono text-[10px]">{sess.thread_id}</span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        {/* 中栏：多轮对话主区 + HITL 交互卡片 */}
        <section className="flex flex-col rounded-xl border border-slate-200 bg-white shadow-xs lg:col-span-6">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-indigo-600" />
              <span className="text-xs font-semibold text-slate-900">
                {activeSession ? `会话 ${activeSession.thread_id}` : '新建多 Agent 协同对话'}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              {(activeSession?.active_agents ?? []).map((ag) => {
                const meta = AGENT_BADGE_LABELS[ag] ?? {
                  label: ag,
                  style: 'bg-slate-100 text-slate-700 border-slate-200',
                };
                return (
                  <span
                    key={ag}
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${meta.style}`}
                  >
                    {meta.label}
                  </span>
                );
              })}
            </div>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-4" style={{ maxHeight: '460px' }}>
            {!activeSession || activeSession.messages.length === 0 ? (
              <div className="flex h-64 flex-col items-center justify-center text-center">
                <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-50 text-indigo-600">
                  <Sparkles className="h-5 w-5" />
                </div>
                <h4 className="mt-3 text-sm font-semibold text-slate-800">
                  园区智营罗盘（ParkOps Agent）已就绪
                </h4>
                <p className="mt-1 max-w-md text-xs text-slate-500">
                  支持自然语言跨部门协同：经营 KPI 分析、空置空间筛选与租金测算、Policy RAG 政策问答、以及企业报修/补贴/企服工单闭环办理。
                </p>
              </div>
            ) : (
              activeSession.messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[90%] rounded-2xl px-4 py-3 text-xs leading-relaxed ${
                      msg.role === 'user'
                        ? 'bg-indigo-600 text-white'
                        : msg.is_emergency
                          ? 'border border-rose-200 bg-rose-50 text-rose-950'
                          : 'border border-slate-200 bg-slate-50 text-slate-800'
                    }`}
                  >
                    <div className="mb-1 flex items-center justify-between gap-3 text-[10px] opacity-75">
                      <span>
                        {msg.role === 'user'
                          ? `${msg.sender_name ?? currentUser?.display_name ?? '当前用户'}`
                          : 'ParkOps Supervisor 汇总'}
                      </span>
                      <span>{msg.timestamp ? msg.timestamp.slice(11, 19) : ''}</span>
                    </div>
                    <div className="whitespace-pre-wrap break-words">{msg.content}</div>
                  </div>
                </div>
              ))
            )}

            {/* 流式生成中的实时助手气泡 */}
            {sending && (
              <div className="flex justify-start">
                <div className="max-w-[90%] rounded-2xl border border-indigo-200 bg-indigo-50/40 px-4 py-3 text-xs leading-relaxed text-slate-800">
                  <div className="mb-1 flex items-center gap-2 text-[10px] font-medium text-indigo-600">
                    <Sparkles className="h-3 w-3 animate-pulse" />
                    <span>ParkOps Supervisor 实时协同流式输出中…</span>
                  </div>
                  <div className="whitespace-pre-wrap break-words">
                    {streamingText || '正在按需唤醒专业 Agent、调用 FastMCP 工具并执行安检校验…'}
                  </div>
                </div>
              </div>
            )}

            {/* 第 4 步 HITL 存盘审批卡片 */}
            {pending && (
              <div
                className={`rounded-xl border-2 p-4 ${
                  pending.risk_level === 'L2'
                    ? 'border-rose-300 bg-rose-50/50'
                    : 'border-amber-300 bg-amber-50/60'
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {pending.risk_level === 'L2' ? (
                      <ShieldAlert className="h-4 w-4 text-rose-600" />
                    ) : (
                      <ShieldCheck className="h-4 w-4 text-amber-600" />
                    )}
                    <span className="text-xs font-bold text-slate-900">
                      {pending.risk_label ?? `${pending.risk_level} 人工确认`} ·{' '}
                      {pending.action_label ?? pending.tool_name}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="rounded bg-white px-2 py-0.5 font-mono text-[10px] text-slate-600">
                      {pending.tool_name}
                    </span>
                    {(pending.modify_round ?? 0) > 0 && (
                      <span className="rounded bg-indigo-100 px-2 py-0.5 text-[10px] font-semibold text-indigo-700">
                        已修改重检 #{pending.modify_round}
                      </span>
                    )}
                  </div>
                </div>

                <p className="mt-1.5 text-[11px] text-slate-600">
                  {pending.hint ??
                    'LangGraph 已通过 PostgresSaver 存盘暂停。支持决策 A 确认落库、决策 B 修改参数绕回三道安检重检、或决策 C 取消。'}
                </p>

                {/* 已通过的三道安检清单 */}
                {(pending.security_checks ?? []).length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {(pending.security_checks ?? []).map((chk) => (
                      <span
                        key={chk}
                        className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 text-[10px] text-emerald-700 ring-1 ring-emerald-200"
                      >
                        <CheckCircle2 className="h-3 w-3" />
                        {chk}
                      </span>
                    ))}
                  </div>
                )}

                {/* 待写入参数预览 / 可编辑表单 */}
                <div className="mt-3 rounded-lg border border-slate-200/80 bg-white p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-[11px] font-semibold text-slate-700">
                      拟写入业务参数预览
                    </span>
                    <button
                      type="button"
                      onClick={() => setEditMode((v) => !v)}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-800"
                    >
                      <Edit3 className="h-3 w-3" />
                      {editMode ? '收起参数编辑' : '修改参数（决策 B 绕回重检）'}
                    </button>
                  </div>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {Object.entries(draftFields).map(([key, val]) => (
                      <div key={key} className="text-xs">
                        <label className="block text-[10px] font-medium text-slate-500">
                          {EDITABLE_FIELD_LABELS[key] ?? key}
                        </label>
                        {editMode ? (
                          <input
                            value={val}
                            onChange={(e) =>
                              setDraftFields((prev) => ({ ...prev, [key]: e.target.value }))
                            }
                            className="mt-0.5 w-full rounded-md border border-indigo-200 bg-white px-2 py-1 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
                          />
                        ) : (
                          <div className="mt-0.5 truncate rounded bg-slate-50 px-2 py-1 font-medium text-slate-800">
                            {val || '—'}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>

                {/* 审批意见与三路决策按钮 */}
                <div className="mt-3 space-y-2">
                  <input
                    value={decisionComment}
                    onChange={(e) => setDecisionComment(e.target.value)}
                    placeholder="填写确认/修改/驳回意见（可选，将写入 PostgreSQL 审计账本）"
                    className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
                  />

                  {!canDecideCurrent && (
                    <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">
                      当前登录身份「{currentUser?.role_label}」无权审批此{' '}
                      <strong>{pending.risk_level}</strong> 操作。请在右上角切换为{' '}
                      <strong>
                        {pending.risk_level === 'L1'
                          ? `发起人（${pending.initiator_display_name ?? pending.initiator_username}）或园区总经理`
                          : activeSession?.required_approver_role_label || '物业企服调度员 / 园区总经理'}
                      </strong>{' '}
                      后操作。
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={deciding || !canDecideCurrent}
                      onClick={() => void handleHitlDecision('approve')}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      决策 A：确认并写入系统
                    </button>

                    <button
                      type="button"
                      disabled={deciding || !canDecideCurrent}
                      onClick={() => {
                        if (!editMode) {
                          setEditMode(true);
                          return;
                        }
                        void handleHitlDecision('modify');
                      }}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-300 bg-white px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <Edit3 className="h-3.5 w-3.5" />
                      {editMode ? '提交修改并绕回三道安检重检' : '决策 B：修改参数'}
                    </button>

                    <button
                      type="button"
                      disabled={deciding || !canDecideCurrent}
                      onClick={() => void handleHitlDecision('reject')}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      决策 C：取消 / 驳回
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* 底部输入栏 */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSend();
            }}
            className="border-t border-slate-100 p-3"
          >
            <div className="flex gap-2">
              <input
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                disabled={sending || activeSession?.status === 'waiting_hitl'}
                placeholder={
                  activeSession?.status === 'waiting_hitl'
                    ? '当前会话有待审批写操作，请先在上方完成决策或点击左侧“新会话”'
                    : '输入园区经营分析、空间匹配、政策咨询、故障报修或派单/关单指令…'
                }
                className="flex-1 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={sending || !inputText.trim() || activeSession?.status === 'waiting_hitl'}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                {sending ? '调度中…' : '发送'}
              </button>
            </div>
          </form>
        </section>

        {/* 右栏：实时多 Agent 与 MCP 工具执行轨迹 */}
        <aside className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs lg:col-span-3">
          <div className="mb-2.5 flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-800">
              <Wrench className="h-3.5 w-3.5 text-indigo-600" />
              实时执行轨迹与安检门日志
            </h3>
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
              {activeSession?.trace_events?.length ?? 0} 条
            </span>
          </div>

          <div className="max-h-[540px] space-y-2 overflow-y-auto pr-0.5">
            {!activeSession || (activeSession.trace_events ?? []).length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-400">
                发送指令后，这里实时记录 Supervisor 路由、3 Agent 调用的 FastMCP 工具、三道安检门结果及 HITL 存盘恢复全过程。
              </div>
            ) : (
              activeSession.trace_events.map((ev, idx) => (
                <div
                  key={`${ev.timestamp}-${idx}`}
                  className="rounded-lg border border-slate-100 bg-slate-50/70 p-2.5 text-[11px]"
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-semibold text-indigo-700">{ev.agent}</span>
                    <span className="font-mono text-[10px] text-slate-400">
                      {ev.timestamp ? ev.timestamp.slice(11, 19) : ''}
                    </span>
                  </div>
                  <div className="mt-1 leading-snug text-slate-700">
                    {ev.summary || ev.message}
                  </div>
                </div>
              ))
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
