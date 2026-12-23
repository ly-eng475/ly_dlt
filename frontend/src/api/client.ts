import type {
  AuditLogItem,
  AuthConfigResponse,
  Building,
  ChatSession,
  DashboardSummary,
  Lead,
  LeasingFollowupTask,
  McpToolsResponse,
  ModelConnectivityResponse,
  PolicyDocument,
  PolicySearchResponse,
  RuntimeSettings,
  ServiceTicket,
  Tenant,
  TokenResponse,
  ToolCallLogItem,
  Unit,
  UserInfo,
} from '../types/domain';
import type {
  HealthResponse,
  InfraHealthResponse,
  SystemOverviewResponse,
} from '../types/system';

const TOKEN_STORAGE_KEY = 'parkops_access_token';

export function getStoredToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // 忽略无痕模式或受限存储异常
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init?.headers ?? {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(init?.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data?.detail) {
        detail = data.detail;
      }
    } catch {
      // 保留默认状态说明
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

// ---------- 系统状态与基础设施 ----------
export const fetchHealth = () => apiRequest<HealthResponse>('/api/v1/health');
export const fetchInfraHealth = () => apiRequest<InfraHealthResponse>('/api/v1/health/infra');
export const fetchSystemOverview = () =>
  apiRequest<SystemOverviewResponse>('/api/v1/system/overview');

// ---------- 认证、密码修改与企业账号管理 ----------
export const fetchAuthConfig = () => apiRequest<AuthConfigResponse>('/api/v1/auth/config');
export const fetchAccounts = () => apiRequest<UserInfo[]>('/api/v1/auth/accounts');
export const fetchMe = () => apiRequest<UserInfo>('/api/v1/auth/me');
export const loginWithPassword = (username: string, password: string) =>
  apiRequest<TokenResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
export const switchRole = (role: string) =>
  apiRequest<TokenResponse>('/api/v1/auth/switch-role', {
    method: 'POST',
    body: JSON.stringify({ role }),
  });
export const changePassword = (old_password: string, new_password: string) =>
  apiRequest<{ ok: boolean; message: string }>('/api/v1/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({ old_password, new_password }),
  });
export const fetchAllUsers = () => apiRequest<UserInfo[]>('/api/v1/auth/users');
export const createUserAccount = (payload: {
  username: string;
  password: string;
  display_name: string;
  role: string;
  department: string;
  tenant_id?: number | null;
}) =>
  apiRequest<UserInfo>('/api/v1/auth/users', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
export const updateUserAccount = (
  userId: number,
  payload: {
    display_name?: string;
    role?: string;
    department?: string;
    tenant_id?: number | null;
    is_active?: boolean;
  },
) =>
  apiRequest<UserInfo>(`/api/v1/auth/users/${userId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
export const resetUserPassword = (userId: number, new_password: string) =>
  apiRequest<{ ok: boolean; username: string }>(`/api/v1/auth/users/${userId}/reset-password`, {
    method: 'POST',
    body: JSON.stringify({ new_password }),
  });

// ---------- 经营分析与空间招商台账 ----------
export const fetchDashboardSummary = () =>
  apiRequest<DashboardSummary>('/api/v1/dashboard/summary');
export const fetchBuildings = () => apiRequest<Building[]>('/api/v1/buildings');
export const fetchUnits = (params?: {
  building_code?: string;
  status?: string;
  min_vacant_days?: number;
}) => {
  const qs = new URLSearchParams();
  if (params?.building_code) qs.set('building_code', params.building_code);
  if (params?.status) qs.set('status', params.status);
  if (params?.min_vacant_days !== undefined) {
    qs.set('min_vacant_days', String(params.min_vacant_days));
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return apiRequest<Unit[]>(`/api/v1/units${suffix}`);
};
export const fetchLeads = () => apiRequest<Lead[]>('/api/v1/leads');
export const fetchLeasingTasks = () =>
  apiRequest<LeasingFollowupTask[]>('/api/v1/leasing-tasks');
export const fetchTenants = () => apiRequest<Tenant[]>('/api/v1/tenants');

// ---------- 统一企业服务工单中心 ----------
export const fetchServiceTickets = (params?: { ticket_type?: string; status?: string }) => {
  const qs = new URLSearchParams();
  if (params?.ticket_type) qs.set('ticket_type', params.ticket_type);
  if (params?.status) qs.set('status', params.status);
  const suffix = qs.toString() ? `?${qs.toString()}` : '';
  return apiRequest<ServiceTicket[]>(`/api/v1/tickets${suffix}`);
};

// ---------- Policy RAG 知识库 ----------
export const fetchPolicies = () => apiRequest<PolicyDocument[]>('/api/v1/policies');
export const searchPolicies = (payload: {
  query: string;
  industry?: string;
  doc_type?: string;
  top_k?: number;
}) =>
  apiRequest<PolicySearchResponse>('/api/v1/policies/search', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
export const uploadPolicyFile = (formData: FormData) =>
  apiRequest<PolicyDocument>('/api/v1/policies/upload', {
    method: 'POST',
    body: formData,
  });

// ---------- 多轮 AI 协同对话与 L1/L2 HITL 审批 ----------
export const sendChatMessage = (payload: { message: string; thread_id?: string }) =>
  apiRequest<ChatSession>('/api/v1/chat/send', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
export const fetchChatSessions = () => apiRequest<ChatSession[]>('/api/v1/chat/sessions');
export const fetchChatSession = (threadId: string) =>
  apiRequest<ChatSession>(`/api/v1/chat/sessions/${encodeURIComponent(threadId)}`);
export const fetchPendingApprovals = () =>
  apiRequest<ChatSession[]>('/api/v1/approvals/pending');
export const decideHitlApproval = (
  threadId: string,
  payload: {
    action: 'approve' | 'modify' | 'reject';
    modified_args?: Record<string, unknown>;
    comment?: string;
  },
) =>
  apiRequest<ChatSession>(`/api/v1/approvals/${encodeURIComponent(threadId)}/decide`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });

// ---------- MCP 15 工具中心、日志与系统配置 ----------
export const fetchMcpTools = () => apiRequest<McpToolsResponse>('/api/v1/mcp/tools');
export const invokeMcpTool = (toolName: string, argumentsObj: Record<string, unknown>) =>
  apiRequest<{ tool_name: string; result: Record<string, unknown> }>(
    `/api/v1/mcp/tools/${encodeURIComponent(toolName)}/invoke`,
    {
      method: 'POST',
      body: JSON.stringify({ arguments: argumentsObj }),
    },
  );
export const fetchToolCallLogs = (limit = 60) =>
  apiRequest<ToolCallLogItem[]>(`/api/v1/tool-logs?limit=${limit}`);
export const fetchAuditLogs = (limit = 60) =>
  apiRequest<AuditLogItem[]>(`/api/v1/audit-logs?limit=${limit}`);
export const fetchRuntimeSettings = () => apiRequest<RuntimeSettings>('/api/v1/settings');
export const testModelsConnectivity = () =>
  apiRequest<ModelConnectivityResponse>('/api/v1/settings/test-models', {
    method: 'POST',
  });
