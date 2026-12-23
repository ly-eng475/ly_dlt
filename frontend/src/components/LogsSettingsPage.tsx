import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  FileClock,
  FileCode2,
  Lock,
  PlugZap,
  Settings2,
  Terminal,
  UserCog,
} from 'lucide-react';
import {
  fetchAuditLogs,
  fetchRuntimeSettings,
  fetchToolCallLogs,
  testModelsConnectivity,
} from '../api/client';
import type {
  AuditLogItem,
  ModelConnectivityResponse,
  RuntimeSettings,
  ToolCallLogItem,
  UserInfo,
} from '../types/domain';
import { UserManagementPanel } from './UserManagementPanel';

interface LogsSettingsPageProps {
  currentUser: UserInfo | null;
  onSettingsUpdated?: () => void;
}

export function LogsSettingsPage({ currentUser, onSettingsUpdated }: LogsSettingsPageProps) {
  const [subTab, setSubTab] = useState<'tools' | 'audits' | 'settings' | 'users'>('tools');
  const [toolLogs, setToolLogs] = useState<ToolCallLogItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [probeResult, setProbeResult] = useState<ModelConnectivityResponse | null>(null);
  const [testing, setTesting] = useState(false);
  const [probeError, setProbeError] = useState<string | null>(null);

  const isTenant = currentUser?.role === 'tenant_user';

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const cfg = await fetchRuntimeSettings();
        if (active) {
          setSettings(cfg);
        }
      } catch {
        // 忽略瞬时异常
      }

      if (!isTenant) {
        try {
          const [tLogs, aLogs] = await Promise.all([fetchToolCallLogs(60), fetchAuditLogs(60)]);
          if (!active) return;
          setToolLogs(tLogs);
          setAuditLogs(aLogs);
        } catch {
          // 忽略瞬时异常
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

  async function handleTestConnectivity() {
    if (isTenant || testing) return;
    setTesting(true);
    setProbeError(null);
    try {
      const res = await testModelsConnectivity();
      setProbeResult(res);
      onSettingsUpdated?.();
    } catch (err) {
      setProbeError(err instanceof Error ? err.message : '模型连通性测试失败');
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
        {[
          { id: 'tools', label: `工具调用日志 (${toolLogs.length})`, icon: Terminal },
          { id: 'audits', label: `审批与应急审计账本 (${auditLogs.length})`, icon: FileClock },
          { id: 'settings', label: '模型与 RAG 引擎配置（.env 只读）', icon: Settings2 },
          { id: 'users', label: '账号与权限管理', icon: UserCog },
        ].map((item) => {
          const Icon = item.icon;
          const active = subTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setSubTab(item.id as 'tools' | 'audits' | 'settings' | 'users')}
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
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <FileCode2 className="h-4 w-4 text-indigo-600" />
                模型与 RAG 引擎当前生效配置（唯一配置源：根目录 `.env`）
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                本页为只读状态看板。如需接入或切换 DeepSeek / 通义千问 / 硅基流动 / Ollama，请直接编辑项目根目录{' '}
                <code className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-slate-700">.env</code>{' '}
                后重启后端服务（`.env` 已受 `.gitignore` 保护，不会泄露密钥）。
              </p>
            </div>
            {!isTenant && (
              <button
                type="button"
                disabled={testing}
                onClick={() => void handleTestConnectivity()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                <PlugZap className="h-3.5 w-3.5" />
                {testing ? '正在探测接口…' : '一键测试模型连通性'}
              </button>
            )}
          </div>

          {/* 三组模型只读卡片 */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {[
              {
                title: '1. 推理大模型（Supervisor 路由 + 答复生成）',
                mode: settings?.llm_mode ?? 'local',
                model: settings?.llm_model ?? 'deepseek-chat',
                baseUrl: settings?.llm_base_url || '未配置（自动走内置本地引擎）',
                keyState: settings?.llm_has_api_key
                  ? `已配置 (${settings.llm_api_key_masked})`
                  : '未填写 LLM_API_KEY',
                extra: `超时 ${settings?.llm_timeout_seconds ?? 25}s · 温度 ${settings?.llm_temperature ?? 0.2}`,
              },
              {
                title: '2. 向量模型（BGE-M3 Embedding）',
                mode: settings?.embedding_mode ?? 'local',
                model: settings?.embedding_model ?? 'BAAI/bge-m3',
                baseUrl: settings?.embedding_base_url || '未配置（自动走本地 Dense+Sparse）',
                keyState: settings?.embedding_has_api_key
                  ? `已配置 (${settings.embedding_api_key_masked})`
                  : '未填写 EMBEDDING_API_KEY',
                extra: `Milvus 集合向量维度：${settings?.embedding_dim ?? 256}`,
              },
              {
                title: '3. 精排模型（BGE-Reranker-Large）',
                mode: settings?.reranker_mode ?? 'local',
                model: settings?.reranker_model ?? 'BAAI/bge-reranker-large',
                baseUrl: settings?.reranker_base_url || '未配置（自动走本地交叉精排）',
                keyState: settings?.reranker_has_api_key
                  ? `已配置 (${settings.reranker_api_key_masked})`
                  : '未填写 RERANKER_API_KEY',
                extra: `证据质检拒答门槛：${settings?.rag_confidence_threshold ?? 0.35}`,
              },
            ].map((card) => (
              <div
                key={card.title}
                className="space-y-2 rounded-xl border border-slate-200 bg-slate-50/60 p-4 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">{card.title}</div>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      card.mode === 'external'
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-slate-200 text-slate-700'
                    }`}
                  >
                    {card.mode === 'external' ? '外部 API' : '本地引擎'}
                  </span>
                </div>
                <div className="space-y-1 text-[11px] text-slate-600">
                  <div>
                    模型名称：<code className="font-mono text-slate-900">{card.model}</code>
                  </div>
                  <div className="break-all">
                    接口地址：<span className="font-mono text-slate-700">{card.baseUrl}</span>
                  </div>
                  <div>
                    密钥状态：<span className="font-mono text-slate-700">{card.keyState}</span>
                  </div>
                  <div className="text-slate-400">{card.extra}</div>
                </div>
              </div>
            ))}
          </div>

          {probeError && (
            <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {probeError}
            </div>
          )}

          {/* 实测连通性结果 */}
          {probeResult && (
            <div className="space-y-2.5 rounded-xl border border-indigo-100 bg-indigo-50/40 p-4">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-indigo-950">
                  实时连通性测试结果（配置源：{probeResult.config_source}）
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                    probeResult.overall_status === 'connected'
                      ? 'bg-emerald-100 text-emerald-800'
                      : probeResult.overall_status === 'degraded'
                        ? 'bg-rose-100 text-rose-700'
                        : 'bg-slate-200 text-slate-700'
                  }`}
                >
                  {probeResult.overall_status === 'connected'
                    ? '外部 API 已连通'
                    : probeResult.overall_status === 'degraded'
                      ? '部分外部接口异常（已启用自动降级）'
                      : '当前全本地引擎运行'}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                {probeResult.results.map((item) => (
                  <div
                    key={item.service}
                    className="rounded-lg border border-white bg-white p-3 text-xs shadow-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{item.label}</span>
                      <span
                        className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          item.status === 'connected'
                            ? 'bg-emerald-100 text-emerald-700'
                            : item.status === 'error'
                              ? 'bg-rose-100 text-rose-700'
                              : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {item.status === 'connected' ? (
                          <CheckCircle2 className="h-3 w-3" />
                        ) : item.status === 'error' ? (
                          <AlertTriangle className="h-3 w-3" />
                        ) : null}
                        {item.status === 'connected'
                          ? `已连通 (${item.latency_ms}ms)`
                          : item.status === 'error'
                            ? '连接失败'
                            : '本地引擎'}
                      </span>
                    </div>
                    <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600">
                      {item.detail}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {subTab === 'users' && <UserManagementPanel currentUser={currentUser} />}
    </div>
  );
}
