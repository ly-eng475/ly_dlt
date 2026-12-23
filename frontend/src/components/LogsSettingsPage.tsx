import { useEffect, useState } from 'react';
import { FileClock, Lock, Save, Settings2, ShieldCheck, Terminal } from 'lucide-react';
import {
  fetchAuditLogs,
  fetchRuntimeSettings,
  fetchToolCallLogs,
  updateRuntimeSettings,
} from '../api/client';
import type { AuditLogItem, RuntimeSettings, ToolCallLogItem, UserInfo } from '../types/domain';

interface LogsSettingsPageProps {
  currentUser: UserInfo | null;
  onSettingsUpdated?: () => void;
}

export function LogsSettingsPage({ currentUser, onSettingsUpdated }: LogsSettingsPageProps) {
  const [subTab, setSubTab] = useState<'tools' | 'audits' | 'settings'>('tools');
  const [toolLogs, setToolLogs] = useState<ToolCallLogItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [formState, setFormState] = useState({
    llm_base_url: '',
    llm_api_key: '',
    llm_model: '',
    embedding_base_url: '',
    embedding_api_key: '',
    embedding_model: '',
    reranker_base_url: '',
    reranker_api_key: '',
    reranker_model: '',
  });
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const isTenant = currentUser?.role === 'tenant_user';
  const isAdmin = currentUser?.role === 'park_admin';

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const cfg = await fetchRuntimeSettings();
        if (active) {
          setSettings(cfg);
          setFormState({
            llm_base_url: cfg.llm_base_url,
            llm_api_key: '',
            llm_model: cfg.llm_model,
            embedding_base_url: cfg.embedding_base_url,
            embedding_api_key: '',
            embedding_model: cfg.embedding_model,
            reranker_base_url: cfg.reranker_base_url,
            reranker_api_key: '',
            reranker_model: cfg.reranker_model,
          });
        }
      } catch {
        // 忽略异常
      }

      if (!isTenant) {
        try {
          const [tLogs, aLogs] = await Promise.all([fetchToolCallLogs(60), fetchAuditLogs(60)]);
          if (!active) return;
          setToolLogs(tLogs);
          setAuditLogs(aLogs);
        } catch {
          // 忽略异常
        }
      } else {
        setToolLogs([]);
        setAuditLogs([]);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [currentUser?.username, isTenant]);

  async function handleSaveSettings(e: React.FormEvent) {
    e.preventDefault();
    if (!isAdmin) return;
    setSaving(true);
    setMsg(null);
    try {
      const payload: Record<string, string> = {
        llm_base_url: formState.llm_base_url,
        llm_model: formState.llm_model,
        embedding_base_url: formState.embedding_base_url,
        embedding_model: formState.embedding_model,
        reranker_base_url: formState.reranker_base_url,
        reranker_model: formState.reranker_model,
      };
      if (formState.llm_api_key.trim()) payload.llm_api_key = formState.llm_api_key.trim();
      if (formState.embedding_api_key.trim()) {
        payload.embedding_api_key = formState.embedding_api_key.trim();
      }
      if (formState.reranker_api_key.trim()) {
        payload.reranker_api_key = formState.reranker_api_key.trim();
      }
      const updated = await updateRuntimeSettings(payload);
      setSettings(updated);
      setFormState((prev) => ({
        ...prev,
        llm_api_key: '',
        embedding_api_key: '',
        reranker_api_key: '',
      }));
      setMsg('模型与向量/精排引擎配置已保存并热生效。');
      onSettingsUpdated?.();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : '保存配置失败');
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
        {[
          { id: 'tools', label: `工具调用日志 (${toolLogs.length})`, icon: Terminal },
          { id: 'audits', label: `审批与应急审计账本 (${auditLogs.length})`, icon: FileClock },
          { id: 'settings', label: '模型与 RAG 引擎配置', icon: Settings2 },
        ].map((item) => {
          const Icon = item.icon;
          const active = subTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setSubTab(item.id as 'tools' | 'audits' | 'settings')}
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

      {(subTab === 'tools' || subTab === 'audits') && isTenant && (
        <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-800">
          <Lock className="h-5 w-5 shrink-0 text-amber-600" />
          受限入驻企业租户角色无权查阅园区后台工具调用日志与审计账本。
        </div>
      )}

      {subTab === 'tools' && !isTenant && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
                <th className="px-4 py-2.5 font-medium">时间 / 会话</th>
                <th className="px-4 py-2.5 font-medium">Agent / MCP 工具</th>
                <th className="px-4 py-2.5 font-medium">风险级别</th>
                <th className="px-4 py-2.5 font-medium">操作人</th>
                <th className="px-4 py-2.5 font-medium">状态与耗时</th>
                <th className="px-4 py-2.5 font-medium">返回摘要</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {toolLogs.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                    <div>{r.created_at.slice(0, 19).replace('T', ' ')}</div>
                    <div className="text-[10px] text-slate-400">{r.thread_id}</div>
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="font-mono font-semibold text-slate-900">{r.tool_name}</div>
                    <div className="text-[11px] text-slate-400">{r.agent_name}</div>
                  </td>
                  <td className="px-4 py-2.5">
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                      {r.risk_level}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-slate-700">
                    {r.operator_username} ({r.operator_role})
                  </td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                        r.status === 'success'
                          ? 'bg-emerald-100 text-emerald-700'
                          : 'bg-rose-100 text-rose-700'
                      }`}
                    >
                      {r.status}
                    </span>
                    <span className="ml-1.5 font-mono text-[11px] text-slate-500">
                      {r.latency_ms}ms
                    </span>
                  </td>
                  <td className="max-w-xs truncate px-4 py-2.5 text-slate-600">{r.result_summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {subTab === 'audits' && !isTenant && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
                <th className="px-4 py-2.5 font-medium">时间 / 线程</th>
                <th className="px-4 py-2.5 font-medium">审计动作 / 工具</th>
                <th className="px-4 py-2.5 font-medium">发起人 → 审批人</th>
                <th className="px-4 py-2.5 font-medium">决策 / 状态</th>
                <th className="px-4 py-2.5 font-medium">单号与原因说明</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {auditLogs.map((a) => (
                <tr key={a.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5 font-mono text-[11px] text-slate-500">
                    <div>{a.created_at.slice(0, 19).replace('T', ' ')}</div>
                    <div className="text-[10px] text-slate-400">{a.thread_id}</div>
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="font-semibold text-slate-900">{a.action_type}</div>
                    <div className="font-mono text-[11px] text-slate-400">
                      {a.risk_level} · {a.tool_name}
                    </div>
                  </td>
                  <td className="px-4 py-2.5 text-slate-700">
                    {a.operator_username} → <strong>{a.approver_username}</strong>
                  </td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
                        a.risk_level === 'EMERGENCY'
                          ? 'bg-rose-100 text-rose-700'
                          : a.decision === 'approve'
                            ? 'bg-emerald-100 text-emerald-700'
                            : 'bg-amber-100 text-amber-800'
                      }`}
                    >
                      {a.decision} / {a.execution_status}
                    </span>
                  </td>
                  <td className="max-w-sm px-4 py-2.5 text-slate-600">
                    <div className="font-mono text-[11px] text-indigo-700">{a.target_ref}</div>
                    <div className="truncate">{a.reason}</div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {subTab === 'settings' && (
        <form
          onSubmit={(e) => void handleSaveSettings(e)}
          className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-900">
                推理大模型 / BGE-M3 Embedding / BGE-Reranker-Large 外部 API 热配置
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                当前运行引擎：
                <strong className="text-indigo-700">{settings?.llm_engine_label ?? '—'}</strong> ·
                证据质检门槛：{settings?.rag_confidence_threshold ?? 0.35} · 未填写外部 Key 时自动使用内置本地确定性引擎。
              </p>
            </div>
            {!isAdmin && (
              <span className="inline-flex items-center gap-1 rounded-lg bg-amber-50 px-2.5 py-1 text-xs text-amber-800">
                <Lock className="h-3.5 w-3.5" />
                仅园区总经理（park_admin）可修改保存
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <div className="space-y-2 rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
              <div className="text-xs font-semibold text-slate-800">1. OpenAI 兼容大模型 API</div>
              <input
                value={formState.llm_base_url}
                onChange={(e) => setFormState((p) => ({ ...p, llm_base_url: e.target.value }))}
                placeholder="Base URL（如 https://api.deepseek.com/v1）"
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              <input
                value={formState.llm_model}
                onChange={(e) => setFormState((p) => ({ ...p, llm_model: e.target.value }))}
                placeholder="模型名（如 deepseek-chat / qwen-plus）"
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              <input
                type="password"
                value={formState.llm_api_key}
                onChange={(e) => setFormState((p) => ({ ...p, llm_api_key: e.target.value }))}
                placeholder={
                  settings?.llm_has_api_key
                    ? `已配置 (${settings.llm_api_key_masked})，留空不改`
                    : '输入 API Key（留空用本地引擎）'
                }
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
            </div>

            <div className="space-y-2 rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
              <div className="text-xs font-semibold text-slate-800">2. BGE-M3 Embedding API</div>
              <input
                value={formState.embedding_base_url}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, embedding_base_url: e.target.value }))
                }
                placeholder="Embedding Base URL"
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              <input
                value={formState.embedding_model}
                onChange={(e) => setFormState((p) => ({ ...p, embedding_model: e.target.value }))}
                placeholder="模型名（BAAI/bge-m3）"
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              <input
                type="password"
                value={formState.embedding_api_key}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, embedding_api_key: e.target.value }))
                }
                placeholder={
                  settings?.embedding_has_api_key
                    ? `已配置 (${settings.embedding_api_key_masked})`
                    : '输入 Embedding API Key'
                }
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
            </div>

            <div className="space-y-2 rounded-xl border border-slate-100 bg-slate-50/70 p-3.5">
              <div className="text-xs font-semibold text-slate-800">
                3. BGE-Reranker-Large 精排 API
              </div>
              <input
                value={formState.reranker_base_url}
                onChange={(e) => setFormState((p) => ({ ...p, reranker_base_url: e.target.value }))}
                placeholder="Rerank API URL"
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              <input
                value={formState.reranker_model}
                onChange={(e) => setFormState((p) => ({ ...p, reranker_model: e.target.value }))}
                placeholder="模型名（BAAI/bge-reranker-large）"
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
              <input
                type="password"
                value={formState.reranker_api_key}
                onChange={(e) => setFormState((p) => ({ ...p, reranker_api_key: e.target.value }))}
                placeholder={
                  settings?.reranker_has_api_key
                    ? `已配置 (${settings.reranker_api_key_masked})`
                    : '输入 Reranker API Key'
                }
                disabled={!isAdmin}
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          {msg && (
            <div className="flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
              <ShieldCheck className="h-4 w-4" />
              {msg}
            </div>
          )}

          {isAdmin && (
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              <Save className="h-3.5 w-3.5" />
              {saving ? '保存中…' : '保存模型运行配置'}
            </button>
          )}
        </form>
      )}
    </div>
  );
}
