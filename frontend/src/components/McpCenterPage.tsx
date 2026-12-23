import { useEffect, useMemo, useState } from 'react';
import { Play, Server, ShieldAlert, ShieldCheck, Wrench } from 'lucide-react';
import { fetchMcpTools, invokeMcpTool } from '../api/client';
import type { McpToolInfo, McpToolsResponse } from '../types/domain';

const AGENT_GROUPS = [
  { key: 'ParkInsightAgent', title: '经营分析助手 · ParkInsightAgent（3 个纯 L0 只读工具）' },
  { key: 'AssetDecisionAgent', title: '招商匹配助手 · AssetDecisionAgent（4 个 L0 + 1 个 L1）' },
  { key: 'EnterpriseServiceAgent', title: '企业综合服务助手 · EnterpriseServiceAgent（3 个 L0 + 4 个写工具）' },
];

const DEFAULT_SAMPLE_ARGS: Record<string, Record<string, unknown>> = {
  query_park_kpis: {},
  query_occupancy_statistics: { min_vacant_days: 30 },
  query_enterprise_distribution: {},
  query_vacant_spaces: { min_vacant_days: 30, industry: '人工智能' },
  query_enterprise_requirements: { company_name: '星云科技' },
  match_enterprise_to_space: { company_name: '星云科技', top_k: 3 },
  calculate_lease_plan: { unit_code: 'A2-0802', lease_months: 36, free_months: 2 },
  retrieve_industry_policy: { query: '高新技术企业租金补贴', top_k: 3 },
  query_enterprise_profile: { unit_code: 'B2-305' },
  query_ticket_status: { limit: 5 },
};

export function McpCenterPage() {
  const [data, setData] = useState<McpToolsResponse | null>(null);
  const [selectedTool, setSelectedTool] = useState<McpToolInfo | null>(null);
  const [argsJson, setArgsJson] = useState('{}');
  const [outputJson, setOutputJson] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [invoking, setInvoking] = useState(false);

  async function loadTools() {
    try {
      const res = await fetchMcpTools();
      setData(res);
      if (!selectedTool && res.tools.length > 0) {
        const first = res.tools[0];
        setSelectedTool(first);
        setArgsJson(JSON.stringify(DEFAULT_SAMPLE_ARGS[first.name] ?? {}, null, 2));
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '加载 MCP 工具目录失败');
    }
  }

  useEffect(() => {
    void loadTools();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const grouped = useMemo(() => {
    const tools = data?.tools ?? [];
    return AGENT_GROUPS.map((g) => ({
      ...g,
      tools: tools.filter((t) => t.agent === g.key),
    }));
  }, [data]);

  function handleSelect(tool: McpToolInfo) {
    setSelectedTool(tool);
    setArgsJson(JSON.stringify(DEFAULT_SAMPLE_ARGS[tool.name] ?? {}, null, 2));
    setOutputJson(null);
    setErrorMsg(null);
  }

  async function handleInvoke() {
    if (!selectedTool) return;
    setInvoking(true);
    setErrorMsg(null);
    setOutputJson(null);
    try {
      const parsed = JSON.parse(argsJson) as Record<string, unknown>;
      const resp = await invokeMcpTool(selectedTool.name, parsed);
      setOutputJson(JSON.stringify(resp.result, null, 2));
      await loadTools();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '工具调用被拦截或失败');
    } finally {
      setInvoking(false);
    }
  }

  return (
    <div className="space-y-4">
      {/* 顶部协议概览 */}
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Server className="h-4 w-4 text-indigo-600" />
            FastMCP 15 业务工具标准目录与三道安检门调试台
          </h2>
          <p className="mt-0.5 text-xs text-slate-500">
            所有调用均经过：① Pydantic 参数强校验 → ② RBAC 与租户隔离鉴权 → ③ L0/L1/L2 风险分级，并持久化至 PostgreSQL `tool_call_logs`。
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className="rounded-lg bg-indigo-50 px-2.5 py-1 font-mono font-semibold text-indigo-700">
            {data?.endpoint ?? '/mcp'}
          </span>
          <span className="rounded-lg bg-slate-100 px-2.5 py-1 text-slate-600">
            {data?.transport ?? 'Streamable HTTP (FastMCP)'} · 共 {data?.total_tools ?? 15} 工具
          </span>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* 左侧 15 个工具分组列表 */}
        <div className="space-y-4 lg:col-span-7">
          {grouped.map((group) => (
            <section
              key={group.key}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
            >
              <h3 className="mb-3 text-xs font-semibold text-slate-800">{group.title}</h3>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {group.tools.map((tool) => {
                  const selected = selectedTool?.name === tool.name;
                  return (
                    <button
                      key={tool.name}
                      type="button"
                      onClick={() => handleSelect(tool)}
                      className={`rounded-xl border p-3 text-left transition-colors ${
                        selected
                          ? 'border-indigo-400 bg-indigo-50/70'
                          : 'border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-xs font-semibold text-slate-900">
                          {tool.name}
                        </span>
                        <span
                          className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-bold ${
                            tool.risk_level === 'L0'
                              ? 'bg-emerald-100 text-emerald-700'
                              : tool.risk_level === 'L1'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-rose-100 text-rose-700'
                          }`}
                        >
                          {tool.risk_level}
                          {tool.requires_hitl ? ' · HITL' : ''}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-[11px] text-slate-500">
                        {tool.description}
                      </p>
                      <div className="mt-2 flex items-center justify-between text-[10px] text-slate-400">
                        <span>调用 {tool.call_count} 次</span>
                        <span>均耗 {tool.avg_latency_ms} ms</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>
          ))}
        </div>

        {/* 右侧工具调试台 */}
        <aside className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs lg:col-span-5">
          {selectedTool ? (
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Wrench className="h-4 w-4 text-indigo-600" />
                  <h3 className="font-mono text-sm font-semibold text-slate-900">
                    {selectedTool.name}
                  </h3>
                </div>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                  {selectedTool.risk_level} · {selectedTool.agent}
                </span>
              </div>
              <p className="text-xs text-slate-600">{selectedTool.description}</p>

              <div className="rounded-lg bg-slate-50 p-2.5 text-[11px] text-slate-600">
                <div className="font-semibold text-slate-700">Pydantic 参数 Schema：</div>
                {Object.keys(selectedTool.parameters).length === 0 ? (
                  <div className="mt-1 text-slate-400">无必填入参（直接传入 {'{}'} 即可）</div>
                ) : (
                  <ul className="mt-1 space-y-0.5 font-mono text-[10px]">
                    {Object.entries(selectedTool.parameters).map(([k, desc]) => (
                      <li key={k}>
                        <span className="text-indigo-700">{k}</span>: {desc}
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  JSON 调用参数（将实时经三道安检门校验）
                </label>
                <textarea
                  value={argsJson}
                  onChange={(e) => setArgsJson(e.target.value)}
                  rows={6}
                  className="w-full rounded-lg border border-slate-200 bg-slate-50 p-2.5 font-mono text-xs focus:border-indigo-500 focus:bg-white focus:outline-none"
                />
              </div>

              <button
                type="button"
                disabled={invoking}
                onClick={() => void handleInvoke()}
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                {invoking ? '执行中…' : '通过三道安检门在线测试'}
              </button>

              {errorMsg && (
                <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                  <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <div className="font-semibold">安检门拦截响应</div>
                    <div className="mt-0.5">{errorMsg}</div>
                  </div>
                </div>
              )}

              {outputJson && (
                <div className="space-y-1">
                  <div className="flex items-center gap-1 text-xs font-semibold text-emerald-700">
                    <ShieldCheck className="h-4 w-4" />
                    FastMCP 真实返回结果（已写入 tool_call_logs）
                  </div>
                  <pre className="max-h-72 overflow-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                    {outputJson}
                  </pre>
                </div>
              )}
            </div>
          ) : (
            <div className="py-12 text-center text-xs text-slate-400">请从左侧选择任意 MCP 工具</div>
          )}
        </aside>
      </div>
    </div>
  );
}
