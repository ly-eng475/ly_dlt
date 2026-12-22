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
    status: '阶段 3 挂载就绪',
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

function stubApiResponses(infraQueue: InfraHealthResponse[]) {
  let infraIndex = 0;
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes('/api/v1/system/overview')) {
      return new Response(JSON.stringify(overviewFixture), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    if (url.includes('/api/v1/health/infra')) {
      const data = infraQueue[Math.min(infraIndex, infraQueue.length - 1)];
      infraIndex += 1;
      return new Response(JSON.stringify(data), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    return new Response('{}', { status: 404 });
  });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('星河智谷智能工作台主框架', () => {
  it('正确渲染工作台标题、导航栏、3 个核心 Agent 卡片与全部健康的基础设施状态', async () => {
    stubApiResponses([healthyInfraFixture]);

    render(<App />);

    expect(screen.getByText('星河智谷产业园')).toBeInTheDocument();
    expect(screen.getByText('招商智能工作台')).toBeInTheDocument();
    expect(screen.getByText('产业政策库')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('招商方案 Agent')).toBeInTheDocument();
    });

    expect(screen.getByText('合规风控 Agent')).toBeInTheDocument();
    expect(screen.getByText('企服运营 Agent')).toBeInTheDocument();
    expect(screen.getByText('/mcp')).toBeInTheDocument();
    expect(screen.getByText('全部健康')).toBeInTheDocument();
    expect(screen.getAllByText('正常')).toHaveLength(3);
  });

  it('在中间件不可用时正确展示降级状态，点击刷新按钮重新探测并恢复', async () => {
    const fetchMock = stubApiResponses([degradedInfraFixture, healthyInfraFixture]);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('部分降级')).toBeInTheDocument();
    });
    expect(screen.getByText('不可用')).toBeInTheDocument();
    expect(screen.getByText('连接失败：ConnectionError')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /刷新状态/ }));

    await waitFor(() => {
      expect(screen.getByText('全部健康')).toBeInTheDocument();
    });

    const infraCalls = fetchMock.mock.calls.filter(([url]) =>
      String(url).includes('/api/v1/health/infra')
    );
    expect(infraCalls).toHaveLength(2);
  });

  it('支持通过左侧导航切换业务模块视图', async () => {
    stubApiResponses([healthyInfraFixture]);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText('招商方案 Agent')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: 'MCP 工具中心' }));

    expect(screen.getByRole('heading', { name: 'MCP 工具中心', level: 1 })).toBeInTheDocument();
    expect(screen.getByText('阶段 3 交付')).toBeInTheDocument();
    expect(screen.getByText(/FastMCP 标准工具清单/)).toBeInTheDocument();
  });
});
