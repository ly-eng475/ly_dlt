export type HealthState = 'healthy' | 'degraded' | 'unavailable';

export interface HealthResponse {
  status: 'ok';
  service: string;
  park_name: string;
  version: string;
  llm_mode: 'external' | 'local';
  timestamp: string;
}

export interface ServiceHealth {
  name: string;
  status: HealthState;
  latency_ms: number;
  detail: string;
}

export interface InfraHealthResponse {
  status: 'healthy' | 'degraded';
  checked_at: string;
  services: {
    postgres: ServiceHealth;
    redis: ServiceHealth;
    milvus: ServiceHealth;
  };
}

export interface AgentOverview {
  key: string;
  name: string;
  role: string;
  summary: string;
  tool_domains: string[];
  hitl_gates: string[];
}

export interface McpEndpointOverview {
  path: string;
  transport: string;
  planned_tool_count: number;
  status: string;
}

export interface SystemOverviewResponse {
  app_name: string;
  park_name: string;
  version: string;
  llm_mode: 'external' | 'local';
  llm_engine_label: string;
  mcp: McpEndpointOverview;
  agents: AgentOverview[];
}
