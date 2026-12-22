import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import App from './App';
import type { InfraHealthResponse, SystemOverviewResponse } from './types/system';

const overviewFixture: SystemOverviewResponse = {
  app_name: '星河智谷 · 园区招商与企服智能工作台',
  park_name: '星河智谷产业园',
  version: '0.1.0',
  llm_mode: 'local',
  llm_engine_label: '内置本地引擎',
  mcp: {
    path: '/mcp',
    transport: 'Streamable HTTP (FastMCP)',
    planned_tool_count: 11,
    status: '运行中（11 个工具已注册）',
  },
  agents: [
    {
      key: 'LeasingAdvisor',
      name: '招商方案 Agent',
      role: '招商选址与方案策划',
      summary: '解析企业画像并协同空间、政策与测算工具输出定制方案书。',
      tool_domains: ['空间房源工具', '政策 RAG 工具'],
      hitl_gates: ['方案书定稿确认'],
    },
    {
      key: 'ComplianceReview',
      name: '合规风控 Agent',
      role: '独立合规审查与红线把关',
      summary: '核验准入与底价红线，越权项触发审批主管特批。',
      tool_domains: ['测算与合规工具'],
      hitl_gates: ['超底价特批卡点'],
    },
    {
      key: 'TenantOps',
      name: '企服运营 Agent',
      role: '入驻交付拆单与在园运营',
      summary: '负责跨部门入驻拆单、在园巡检预警与企服工单派发。',
      tool_domains: ['租户与工单工具'],
      hitl_gates: ['跨部门入驻拆单确认'],
    },
  ],
};

const healthyInfraFixture: InfraHealthResponse = {
  status: 'healthy',
  checked_at: '2026-12-22T14:00:00Z',
  services: {
    postgres: {
      name: 'PostgreSQL',
      status: 'healthy',
      latency_ms: 3.2,
      detail: 'localhost:5432/park_platform 连接正常',
    },
    redis: {
      name: 'Redis',
      status: 'healthy',
      latency_ms: 1.4,
      detail: 'localhost:6379 PING 正常',
    },
    milvus: {
      name: 'Milvus',
      status: 'healthy',
      latency_ms: 5.1,
      detail: 'localhost:19530 向量服务就绪',
    },
  },
};

const degradedInfraFixture: InfraHealthResponse = {
  status: 'degraded',
  checked_at: '2026-12-22T14:01:00Z',
  services: {
    postgres: {
      name: 'PostgreSQL',
      status: 'healthy',
      latency_ms: 2.8,
      detail: 'localhost:5432/park_platform 连接正常',
    },
    redis: {
      name: 'Redis',
      status: 'unavailable',
      latency_ms: 12.0,
      detail: '连接失败：ConnectionError',
    },
    milvus: {
      name: 'Milvus',
      status: 'healthy',
      latency_ms: 4.9,
      detail: 'localhost:19530 向量服务就绪',
    },
  },
};

const accountsFixture = [
  {
    id: 1,
    username: 'chen_leasing',
    display_name: '陈明远',
    role: 'leasing_manager',
    role_label: '招商专员',
    department: '产业招商部',
  },
  {
    id: 2,
    username: 'lin_director',
    display_name: '林致远',
    role: 'approval_director',
    role_label: '审批主管',
    department: '园区运营管理中心',
  },
];

const summaryFixture = {
  total_units: 11,
  available_units: 6,
  leased_units: 5,
  occupancy_rate: 45.5,
  active_leads: 3,
  total_policies: 6,
  active_tenants: 5,
  pending_approvals: 1,
  open_alerts: 3,
  open_workorders: 2,
};

const workflowFixture = {
  id: 1,
  thread_id: 'lease-2-abc12345',
  workflow_type: 'leasing',
  target_id: 2,
  status: 'waiting_approval',
  current_node: 'compliance_review',
  pending_gate: 'discount_approval',
  required_role: 'approval_director',
  required_role_label: '审批主管',
  pending_payload: {
    gate: 'discount_approval',
    gate_label: '超底价 / 合规风控特批',
    company_name: '擎天精密机器人有限公司',
    summary: '报价 50 元低于底价 54 元，需审批主管特批。',
  },
  result_payload: {},
  proposal_markdown: '# 星河智谷产业园定制招商入驻方案书\n\n目标企业：擎天精密机器人有限公司',
  trace_events: [
    {
      id: 'ev1',
      timestamp: '2026-12-22T14:00:00Z',
      thread_id: 'lease-2-abc12345',
      event_type: 'mcp_tool_call',
      agent: 'LeasingAdvisor',
      summary: '调用 MCP 工具 search_units',
      payload: { tool_name: 'search_units' },
    },
  ],
  created_by: '陈明远',
  created_at: '2026-12-22T14:00:00Z',
  updated_at: '2026-12-22T14:00:00Z',
};

function stubApiResponses(infraQueue: InfraHealthResponse[]) {
  let infraIndex = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const jsonResp = (data: unknown) =>
      new Response(JSON.stringify(data), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });

    if (url.includes('/api/v1/system/overview')) return jsonResp(overviewFixture);
    if (url.includes('/api/v1/health/infra')) {
      const data = infraQueue[Math.min(infraIndex, infraQueue.length - 1)];
      infraIndex += 1;
      return jsonResp(data);
    }
    if (url.includes('/api/v1/dashboard/summary')) return jsonResp(summaryFixture);
    if (url.includes('/api/v1/approvals/pending')) return jsonResp([workflowFixture]);
    if (url.includes('/api/v1/auth/accounts')) return jsonResp(accountsFixture);
    if (url.includes('/api/v1/auth/switch-role')) {
      const body = JSON.parse(String(init?.body ?? '{}')) as { role?: string };
      const user =
        accountsFixture.find((a) => a.role === body.role) ?? accountsFixture[0];
      return jsonResp({ access_token: 'jwt-token', token_type: 'bearer', user });
    }
    if (url.includes('/api/v1/auth/me')) return jsonResp(accountsFixture[0]);
    if (url.includes('/api/v1/leads')) {
      return jsonResp([
        {
          id: 2,
          company_name: '擎天精密机器人有限公司',
          industry: '机器人',
          contact_name: '顾振华',
          contact_phone: '13910965520',
          required_area_sqm: 820,
          budget_per_sqm: 50,
          min_floor_height_m: 6,
          min_load_kn: 10,
          qualifications: ['专精特新'],
          headcount: 95,
          expected_move_in_date: '2027-02-20',
          special_requirements: '',
          status: 'pending_approval',
          assigned_user_id: 1,
        },
      ]);
    }
    if (url.includes('/api/v1/workflows')) return jsonResp([workflowFixture]);
    if (url.includes('/api/v1/mcp/tools')) {
      return jsonResp({
        endpoint: '/mcp',
        transport: 'Streamable HTTP (FastMCP)',
        total_tools: 11,
        tools: [
          {
            name: 'search_units',
            domain: '空间房源工具',
            description: '筛选园区可租房源并多维评分。',
            parameters: { required_area_sqm: '需求面积' },
            call_count: 5,
            avg_latency_ms: 4.2,
            last_called_at: null,
          },
        ],
      });
    }
    if (url.includes('/api/v1/policies')) return jsonResp([]);
    if (url.includes('/api/v1/workorders')) return jsonResp([]);
    if (url.includes('/api/v1/tenants')) return jsonResp([]);
    if (url.includes('/api/v1/alerts')) return jsonResp([]);
    return jsonResp({});
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('星河智谷全生命周期多 Agent 工作台', () => {
  it('正确渲染运营总览 KPI、待审批卡点、3 核心 Agent 与全部健康基础设施状态', async () => {
    stubApiResponses([healthyInfraFixture]);

    render(<App />);

    expect(screen.getByText('星河智谷产业园')).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText('招商方案 Agent')).toBeInTheDocument();
    });
    expect(screen.getByText('合规风控 Agent')).toBeInTheDocument();
    expect(screen.getByText('企服运营 Agent')).toBeInTheDocument();
    expect(screen.getByText('6 / 11')).toBeInTheDocument();
    expect(screen.getByText(/待处理人工审批卡点/)).toBeInTheDocument();
    expect(screen.getByText('全部健康')).toBeInTheDocument();
    expect(screen.getAllByText('正常')).toHaveLength(3);
  });

  it('在中间件不可用时展示降级状态，点击刷新按钮重新探测并恢复', async () => {
    const fetchMock = stubApiResponses([degradedInfraFixture, healthyInfraFixture]);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('部分降级')).toBeInTheDocument();
    });
    expect(screen.getByText('不可用')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /刷新状态/ }));

    await waitFor(() => {
      expect(screen.getByText('全部健康')).toBeInTheDocument();
    });
    const infraCalls = fetchMock.mock.calls.filter(([url]) =>
      String(url).includes('/api/v1/health/infra')
    );
    expect(infraCalls).toHaveLength(2);
  });

  it('支持切换至招商智能工作台查看 3 Agent 拓扑、HITL 卡点与 MCP 调用轨迹', async () => {
    stubApiResponses([healthyInfraFixture]);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('招商方案 Agent')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: '招商智能工作台' }));

    await waitFor(() => {
      expect(screen.getByText(/多 Agent 协作拓扑/)).toBeInTheDocument();
    });
    expect(screen.getByText(/人工审批卡点：超底价/)).toBeInTheDocument();
    expect(screen.getByText('调用 MCP 工具 search_units')).toBeInTheDocument();
    expect(screen.getByText('导出 Markdown')).toBeInTheDocument();
  });

  it('支持切换至 MCP 工具中心查看已注册标准工具与调用次数', async () => {
    stubApiResponses([healthyInfraFixture]);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('招商方案 Agent')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'MCP 工具中心' }));

    await waitFor(() => {
      expect(screen.getByText(/标准 FastMCP 工具服务端点/)).toBeInTheDocument();
    });
    expect(screen.getByText('search_units')).toBeInTheDocument();
    expect(screen.getByText('调用 5 次')).toBeInTheDocument();
  });
});
