import { useEffect, useState } from 'react';
import { Play, Wrench } from 'lucide-react';
import { fetchMcpTools, invokeMcpTool } from '../api/client';
import type { McpToolInfo, McpToolsResponse } from '../types/domain';

const DEFAULT_ARGS: Record<string, Record<string, unknown>> = {
  search_units: { required_area_sqm: 550, industry: '人工智能', budget_per_sqm: 92 },
  get_unit_detail: { unit_id: 1 },
  update_unit_lock: { unit_id: 1, action: 'lock', lead_id: 1 },
  search_policies: { query: '人工智能 高新技术企业 租金补贴', industry: '人工智能', top_k: 3 },
  estimate_policy_subsidy: {
    policy_codes: ['XH-POL-2026-01'],
    area_sqm: 580,
    rent_per_sqm: 92,
    qualifications: ['高新技术企业'],
  },
  calculate_lease_quote: {
    unit_id: 2,
    proposed_rent_per_sqm: 92,
    free_months: 1,
    estimated_annual_subsidy_wan: 18,
  },
  check_compliance_rules: {
    unit_id: 4,
    industry: '机器人',
    proposed_rent_per_sqm: 50,
    free_months: 1,
    policy_codes: ['XH-POL-2026-02'],
  },
  create_onboarding_workorders: { company_name: '领航智算科技有限公司', unit_code: 'A1-0902' },
  scan_tenant_alerts: { expiring_days_threshold: 90 },
  dispatch_service_ticket: {
    tenant_id: 1,
    title: '咨询高新补贴政策',
    description: '请协助核对今年高新研发资助申报条件。',
  },
  get_tenant_profile: { tenant_id: 1 },
};

export function McpCenterPage() {
  const [catalog, setCatalog] = useState<McpToolsResponse | null>(null);
  const [selectedTool, setSelectedTool] = useState<McpToolInfo | null>(null);
  const [argsJson, setArgsJson] = useState<string>('{}');
  const [invokeOutput, setInvokeOutput] = useState<string>('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const data = await fetchMcpTools();
    setCatalog(data);
    if (!selectedTool && data.tools.length > 0) {
      const first = data.tools[0];
      setSelectedTool(first);
      setArgsJson(JSON.stringify(DEFAULT_ARGS[first.name] ?? {}, null, 2));
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleInvoke() {
    if (!selectedTool) return;
    setBusy(true);
    setError(null);
    try {
      const parsed = JSON.parse(argsJson) as Record<string, unknown>;
      const res = await invokeMcpTool(selectedTool.name, parsed);
      setInvokeOutput(JSON.stringify(res.result, null, 2));
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : '调用失败，请检查 JSON 参数');
    } finally {
      setBusy(false);
    }
  }

  const domains = Array.from(new Set((catalog?.tools ?? []).map((t) => t.domain)));

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
            <Wrench className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-semibold text-slate-900">
              标准 FastMCP 工具服务端点：{catalog?.endpoint ?? '/mcp'}
            </div>
            <div className="text-xs text-slate-500">
              传输协议：{catalog?.transport ?? 'Streamable HTTP (FastMCP)'} · 已注册{' '}
              {catalog?.total_tools ?? 11} 个确定性业务工具
            </div>
          </div>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-12">
        <div className="space-y-4 lg:col-span-7">
          {domains.map((domain) => (
            <div key={domain} className="space-y-2">
              <h3 className="text-xs font-semibold text-slate-500">{domain}</h3>
              <div className="grid gap-2.5 sm:grid-cols-2">
                {(catalog?.tools ?? [])
                  .filter((t) => t.domain === domain)
                  .map((tool) => {
                    const active = selectedTool?.name === tool.name;
                    return (
                      <button
                        key={tool.name}
                        type="button"
                        onClick={() => {
                          setSelectedTool(tool);
                          setArgsJson(JSON.stringify(DEFAULT_ARGS[tool.name] ?? {}, null, 2));
                          setInvokeOutput('');
                          setError(null);
                        }}
                        className={`rounded-xl border p-3.5 text-left text-xs transition-colors ${
                          active
                            ? 'border-indigo-400 bg-indigo-50/70'
                            : 'border-slate-200 bg-white hover:bg-slate-50'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-slate-900">{tool.name}</span>
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                            调用 {tool.call_count} 次
                          </span>
                        </div>
                        <p className="mt-1.5 text-[11px] leading-relaxed text-slate-600">
                          {tool.description}
                        </p>
                        <div className="mt-2 text-[10px] text-slate-400">
                          平均耗时：{tool.avg_latency_ms} ms
                        </div>
                      </button>
                    );
                  })}
              </div>
            </div>
          ))}
        </div>

        <div className="lg:col-span-5">
          <div className="sticky top-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold text-slate-900">
                在线调用调试：{selectedTool?.name ?? '-'}
              </h3>
              <button
                type="button"
                disabled={busy || !selectedTool}
                onClick={() => void handleInvoke()}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                执行工具
              </button>
            </div>
            {selectedTool && (
              <div className="mt-2 space-y-1 text-[11px] text-slate-500">
                {Object.entries(selectedTool.parameters).map(([k, v]) => (
                  <div key={k}>
                    <code className="rounded bg-slate-100 px-1 text-slate-700">{k}</code>：{v}
                  </div>
                ))}
              </div>
            )}
            <textarea
              value={argsJson}
              onChange={(e) => setArgsJson(e.target.value)}
              rows={8}
              className="mt-3 w-full rounded-lg border border-slate-200 bg-slate-50 p-2.5 font-mono text-xs"
            />
            {error && <p className="mt-2 text-xs text-rose-600">{error}</p>}
            {invokeOutput && (
              <pre className="mt-3 max-h-72 overflow-auto rounded-lg bg-slate-900 p-3 font-mono text-[11px] text-slate-100">
                {invokeOutput}
              </pre>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
