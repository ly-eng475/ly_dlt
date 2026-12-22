import type {
  HealthResponse,
  InfraHealthResponse,
  SystemOverviewResponse,
} from '../types/system';

async function requestJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) {
    throw new Error(`请求失败 (${response.status}): ${url}`);
  }
  return (await response.json()) as T;
}

/** 获取后端服务存活与运行模式状态 */
export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/v1/health');
}

/** 获取 PostgreSQL / Redis / Milvus 实时连通状态 */
export function fetchInfraHealth(): Promise<InfraHealthResponse> {
  return requestJson<InfraHealthResponse>('/api/v1/health/infra');
}

/** 获取平台概览、3 核心 Agent 与 MCP 端点规划 */
export function fetchSystemOverview(): Promise<SystemOverviewResponse> {
  return requestJson<SystemOverviewResponse>('/api/v1/system/overview');
}
