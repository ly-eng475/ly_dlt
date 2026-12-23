export interface HealthResponse {
  status: 'ok';
  service: string;
  park_name: string;
  version: string;
  llm_mode: 'external' | 'local';
  timestamp: string;
}

export interface InfraServiceStatus {
  name: string;
  status: 'healthy' | 'unhealthy';
  latency_ms: number | null;
  endpoint: string;
  detail: string;
}

export interface InfraHealthResponse {
  overall_status: 'healthy' | 'degraded';
  checked_at: string;
  services: InfraServiceStatus[];
}

export interface AgentOverview {
  key: string;
  name: string;
  role: string;
  risk_badge: string;
  summary: string;
  tools: string[];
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
  emergency_hotline: string;
  mcp: McpEndpointOverview;
  agents: AgentOverview[];
}
