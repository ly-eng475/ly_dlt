import { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  FileClock,
  FileCode2,
  PlugZap,
  Server,
  Settings2,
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
import type { InfraHealthResponse, SystemOverviewResponse } from '../types/system';
import { McpCenterPage } from './McpCenterPage';
import { UserManagementPanel } from './UserManagementPanel';

interface LogsSettingsPageProps {
  currentUser: UserInfo | null;
  infra?: InfraHealthResponse | null;
  overview?: SystemOverviewResponse | null;
  onSettingsUpdated?: () => void;
}

export function LogsSettingsPage({
  currentUser,
  infra,
  overview,
  onSettingsUpdated,
}: LogsSettingsPageProps) {
  const isAdmin = currentUser?.role === 'park_admin';
  const [subTab, setSubTab] = useState<'users' | 'audits' | 'settings' | 'ops'>(
    isAdmin ? 'users' : 'audits',
  );
  const [toolLogs, setToolLogs] = useState<ToolCallLogItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[]>([]);
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [probeResult, setProbeResult] = useState<ModelConnectivityResponse | null>(null);
  const [testing, setTesting] = useState(false);
  const [probeError, setProbeError] = useState<string | null>(null);
  const [showMcpConsole, setShowMcpConsole] = useState(false);

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        const cfg = await fetchRuntimeSettings();
        if (active) setSettings(cfg);
      } catch {
        // 忽略异常
      }

      try {
        const [tLogs, aLogs] = await Promise.all([fetchToolCallLogs(50), fetchAuditLogs(50)]);
        if (!active) return;
        setToolLogs(tLogs);
        setAuditLogs(aLogs);
      } catch {
        // 忽略异常
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [currentUser?.username]);

  async function handleTestConnectivity() {
    if (testing) return;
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
    <div className="space-y-5">
      {/* 分段导航条 */}
      <div className="park-segmented">
        {[
          { id: 'users', label: '账号与权限管理', icon: UserCog, adminOnly: true },
          { id: 'audits', label: `审批与操作审计 (${auditLogs.length})`, icon: FileClock },
          { id: 'settings', label: '模型服务状态', icon: Settings2 },
          { id: 'ops', label: '系统运维与开放能力', icon: Server, adminOnly: true },
        ]
          .filter((t) => !t.adminOnly || isAdmin)
          .map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSubTab(item.id as 'users' | 'audits' | 'settings' | 'ops')}
                className={`park-segmented-btn ${
                  active ? 'park-segmented-btn-active' : 'park-segmented-btn-idle'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
      </div>

      {subTab === 'users' && <UserManagementPanel currentUser={currentUser} />}

      {subTab === 'audits' && (
        <div className="park-card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/90 text-[11px] font-medium text-slate-500">
                  <th className="px-5 py-3">时间</th>
                  <th className="px-4 py-3">操作事项</th>
                  <th className="px-4 py-3">经办人 → 核准人</th>
                  <th className="px-4 py-3">处理结果</th>
                  <th className="px-5 py-3">单号与说明</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {auditLogs.map((a) => (
                  <tr key={a.id} className="transition-colors hover:bg-slate-50/70">
                    <td className="park-num px-5 py-3 font-mono text-[11px] text-slate-500">
                      {a.created_at.slice(0, 19).replace('T', ' ')}
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-900">{a.action_type}</td>
                    <td className="px-4 py-3 text-slate-700">
                      {a.operator_username} → <strong className="text-slate-900">{a.approver_username}</strong>
                    </td>
                    <td className="px-4 py-3">
                      <span
                        className={`park-badge ${
                          a.risk_level === 'EMERGENCY'
                            ? 'bg-rose-50 text-rose-700'
                            : a.decision === 'approve'
                              ? 'bg-emerald-50 text-emerald-700'
                              : 'bg-amber-50 text-amber-800'
                        }`}
                      >
                        {a.decision} / {a.execution_status}
                      </span>
                    </td>
                    <td className="max-w-sm px-5 py-3 text-slate-600">
                      <div className="park-num font-mono text-[11px] font-semibold text-[#1E40AF]">
                        {a.target_ref}
                      </div>
                      <div className="truncate text-[11.5px] text-slate-500">{a.reason}</div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {subTab === 'settings' && (
        <div className="park-card space-y-5 p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <FileCode2 className="h-4 w-4 text-[#1E40AF]" />
                智能模型与检索引擎配置（只读 · 配置源 `.env`）
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                出于密钥安全规范，接口地址与 API Key 统一由服务器环境文件 `.env` 管理，修改后重启后端服务即可生效。
              </p>
            </div>
            <button
              type="button"
              disabled={testing}
              onClick={() => void handleTestConnectivity()}
              className="park-btn-primary"
            >
              <PlugZap className="h-3.5 w-3.5" />
              {testing ? '正在探测…' : '一键测试模型连通性'}
            </button>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            {[
              {
                title: '推理大模型',
                mode: settings?.llm_mode ?? 'local',
                model: settings?.llm_model ?? 'deepseek-chat',
                baseUrl: settings?.llm_base_url || '未配置（使用内置引擎）',
                keyState: settings?.llm_has_api_key
                  ? `已配置 (${settings.llm_api_key_masked})`
                  : '未配置密钥',
                extra: `超时 ${settings?.llm_timeout_seconds ?? 60}s`,
              },
              {
                title: '语义向量引擎',
                mode: settings?.embedding_mode ?? 'local',
                model: settings?.embedding_model ?? 'BAAI/bge-m3',
                baseUrl: settings?.embedding_base_url || '未配置（使用内置向量）',
                keyState: settings?.embedding_has_api_key
                  ? `已配置 (${settings.embedding_api_key_masked})`
                  : '未配置密钥',
                extra: `向量维度 ${settings?.embedding_dim ?? 256}`,
              },
              {
                title: '政策精排引擎',
                mode: settings?.reranker_mode ?? 'local',
                model: settings?.reranker_model ?? 'BAAI/bge-reranker-large',
                baseUrl: settings?.reranker_base_url || '未配置（使用内置精排）',
                keyState: settings?.reranker_has_api_key
                  ? `已配置 (${settings.reranker_api_key_masked})`
                  : '未配置密钥',
                extra: `置信度阈值 ${settings?.rag_confidence_threshold ?? 0.35}`,
              },
            ].map((card) => (
              <div
                key={card.title}
                className="space-y-2.5 rounded-xl border border-slate-200/80 bg-[#F8FAFC] p-4 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="font-semibold text-slate-900">{card.title}</div>
                  <span
                    className={`park-badge ${
                      card.mode === 'external'
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-slate-200/80 text-slate-600'
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        card.mode === 'external' ? 'bg-emerald-500' : 'bg-slate-400'
                      }`}
                    />
                    {card.mode === 'external' ? '外部云端 API' : '本地引擎'}
                  </span>
                </div>
                <div className="space-y-1.5 text-[11.5px] text-slate-600">
                  <div>
                    模型：<code className="font-mono font-medium text-slate-900">{card.model}</code>
                  </div>
                  <div className="break-all text-slate-500">地址：{card.baseUrl}</div>
                  <div>密钥：{card.keyState}</div>
                  <div className="park-num text-slate-400">{card.extra}</div>
                </div>
              </div>
            ))}
          </div>

          {probeError && (
            <div className="flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              {probeError}
            </div>
          )}

          {probeResult && (
            <div className="space-y-3 rounded-xl border border-blue-200/80 bg-blue-50/40 p-4">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-[#1E3A8A]">实时连通性探测结果</span>
                <span className="park-badge bg-white text-[#1E40AF] shadow-2xs">
                  {probeResult.overall_status === 'connected'
                    ? '外部模型已连通'
                    : probeResult.overall_status === 'degraded'
                      ? '部分接口异常'
                      : '本地模式运行中'}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {probeResult.results.map((item) => (
                  <div
                    key={item.service}
                    className="rounded-xl border border-slate-200/80 bg-white p-3.5 text-xs shadow-2xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{item.label}</span>
                      <span
                        className={`park-badge park-num ${
                          item.status === 'connected'
                            ? 'bg-emerald-50 text-emerald-700'
                            : item.status === 'error'
                              ? 'bg-rose-50 text-rose-700'
                              : 'bg-slate-100 text-slate-600'
                        }`}
                      >
                        {item.status === 'connected' && <CheckCircle2 className="h-3 w-3" />}
                        {item.status === 'connected'
                          ? `${item.latency_ms}ms`
                          : item.status === 'error'
                            ? '失败'
                            : '本地'}
                      </span>
                    </div>
                    <p className="mt-2 text-[11px] leading-relaxed text-slate-500">{item.detail}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {subTab === 'ops' && isAdmin && (
        <div className="space-y-5">
          {/* 基础设施运行监控 */}
          <section className="park-card p-5">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <Activity className="h-4 w-4 text-emerald-600" />
                基础设施运行监控
              </h3>
              <span className="park-num text-xs text-slate-400">
                版本 v{overview?.version ?? '1.0.0'} · 开放协议 {overview?.mcp.path ?? '/mcp'}
              </span>
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {Object.values(infra?.services ?? {}).map((svc) => (
                <div
                  key={svc.name}
                  className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-[#F8FAFC] px-4 py-3.5 text-xs"
                >
                  <div>
                    <div className="flex items-center gap-2 font-semibold text-slate-900">
                      <span
                        className={`h-2 w-2 rounded-full ${
                          svc.status === 'healthy' ? 'bg-emerald-500' : 'bg-rose-500'
                        }`}
                      />
                      {svc.name}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-500">{svc.detail}</div>
                  </div>
                  <span className="park-num font-mono text-[11.5px] font-medium text-slate-600">
                    {svc.latency_ms !== null ? `${svc.latency_ms} ms` : svc.status}
                  </span>
                </div>
              ))}
            </div>
          </section>

          {/* 开放能力调用日志与按需展开的 MCP 调试台 */}
          <section className="park-card p-5">
            <div className="mb-4 flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                开放能力调用记录（最近 {toolLogs.length} 条）
              </h3>
              <button
                type="button"
                onClick={() => setShowMcpConsole((v) => !v)}
                className="park-btn-secondary"
              >
                {showMcpConsole ? '收起接口调试台' : '展开开放接口调试台'}
              </button>
            </div>

            {showMcpConsole ? (
              <McpCenterPage />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 bg-slate-50/90 text-[11px] font-medium text-slate-500">
                      <th className="px-4 py-2.5">时间</th>
                      <th className="px-4 py-2.5">接口名称</th>
                      <th className="px-4 py-2.5">调用人</th>
                      <th className="px-4 py-2.5">状态与耗时</th>
                      <th className="px-4 py-2.5">结果摘要</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {toolLogs.slice(0, 15).map((r) => (
                      <tr key={r.id} className="transition-colors hover:bg-slate-50/70">
                        <td className="park-num px-4 py-2.5 font-mono text-[11px] text-slate-500">
                          {r.created_at.slice(0, 19).replace('T', ' ')}
                        </td>
                        <td className="px-4 py-2.5 font-mono font-medium text-slate-800">
                          {r.tool_name}
                        </td>
                        <td className="px-4 py-2.5 text-slate-600">{r.operator_username}</td>
                        <td className="px-4 py-2.5">
                          <span
                            className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                              r.status === 'success'
                                ? 'bg-emerald-50 text-emerald-700'
                                : 'bg-rose-50 text-rose-700'
                            }`}
                          >
                            {r.status}
                          </span>
                          <span className="park-num ml-1.5 font-mono text-[11px] text-slate-500">
                            {r.latency_ms}ms
                          </span>
                        </td>
                        <td className="max-w-xs truncate px-4 py-2.5 text-slate-600">
                          {r.result_summary}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
