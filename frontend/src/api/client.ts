import type {
  Building,
  DashboardSummary,
  Lead,
  McpToolsResponse,
  PolicyDocument,
  PolicySearchHit,
  RuntimeSettings,
  Tenant,
  TenantAlert,
  TokenResponse,
  UserInfo,
  WorkOrder,
  WorkflowRun,
} from '../types/domain';
import type {
  HealthResponse,
  InfraHealthResponse,
  SystemOverviewResponse,
} from '../types/system';

const TOKEN_STORAGE_KEY = 'xinghe_park_jwt_token';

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
    // 忽略受限存储环境错误
  }
}

async function requestJson<T>(url: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  headers.set('Accept', 'application/json');
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(url, { ...init, headers });
  if (!response.ok) {
    let detail = `请求失败 (${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) {
        detail = errBody.detail;
      }
    } catch {
      // 忽略非 JSON 错误体
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

// ==================== 系统状态与鉴权 ====================

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/v1/health');
}

export function fetchInfraHealth(): Promise<InfraHealthResponse> {
  return requestJson<InfraHealthResponse>('/api/v1/health/infra');
}

export function fetchSystemOverview(): Promise<SystemOverviewResponse> {
  return requestJson<SystemOverviewResponse>('/api/v1/system/overview');
}

export function fetchDashboardSummary(): Promise<DashboardSummary> {
  return requestJson<DashboardSummary>('/api/v1/dashboard/summary');
}

export function fetchStaffAccounts(): Promise<UserInfo[]> {
  return requestJson<UserInfo[]>('/api/v1/auth/accounts');
}

export async function loginWithPassword(
  username: string,
  password: string
): Promise<TokenResponse> {
  const data = await requestJson<TokenResponse>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
  setStoredToken(data.access_token);
  return data;
}

export async function switchWorkRole(role: string): Promise<TokenResponse> {
  const data = await requestJson<TokenResponse>('/api/v1/auth/switch-role', {
    method: 'POST',
    body: JSON.stringify({ role }),
  });
  setStoredToken(data.access_token);
  return data;
}

export function fetchCurrentUser(): Promise<UserInfo> {
  return requestJson<UserInfo>('/api/v1/auth/me');
}

// ==================== 楼宇、房源与线索 ====================

export function fetchBuildings(): Promise<Building[]> {
  return requestJson<Building[]>('/api/v1/buildings');
}

export function fetchUnits(buildingCode?: string): Promise<import('../types/domain').Unit[]> {
  const query = buildingCode ? `?building_code=${encodeURIComponent(buildingCode)}` : '';
  return requestJson(`/api/v1/units${query}`);
}

export function createUnit(payload: Record<string, unknown>) {
  return requestJson('/api/v1/units', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchLeads(): Promise<Lead[]> {
  return requestJson<Lead[]>('/api/v1/leads');
}

export function createLead(payload: Record<string, unknown>): Promise<Lead> {
  return requestJson<Lead>('/api/v1/leads', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

// ==================== 产业政策知识库 ====================

export function fetchPolicies(): Promise<PolicyDocument[]> {
  return requestJson<PolicyDocument[]>('/api/v1/policies');
}

export function searchPolicies(payload: {
  query: string;
  industry?: string;
  building_type?: string;
  top_k?: number;
}): Promise<{ query: string; count: number; hits: PolicySearchHit[] }> {
  return requestJson('/api/v1/policies/search', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function uploadPolicyDocument(formData: FormData): Promise<PolicyDocument> {
  return requestJson<PolicyDocument>('/api/v1/policies/upload', {
    method: 'POST',
    body: formData,
  });
}

export function deletePolicyDocument(policyId: number): Promise<{ deleted: boolean }> {
  return requestJson(`/api/v1/policies/${policyId}`, { method: 'DELETE' });
}

// ==================== 多 Agent 工作流与审批 ====================

export function fetchWorkflows(workflowType?: string): Promise<WorkflowRun[]> {
  const q = workflowType ? `?workflow_type=${encodeURIComponent(workflowType)}` : '';
  return requestJson<WorkflowRun[]>(`/api/v1/workflows${q}`);
}

export function fetchWorkflowDetail(threadId: string): Promise<WorkflowRun> {
  return requestJson<WorkflowRun>(`/api/v1/workflows/${encodeURIComponent(threadId)}`);
}

export function startLeasingWorkflow(payload: {
  lead_id: number;
  unit_id?: number;
  proposed_rent_per_sqm?: number;
  free_months?: number;
}): Promise<WorkflowRun> {
  return requestJson<WorkflowRun>('/api/v1/workflows/leasing/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function saveWorkflowProposal(
  threadId: string,
  proposalMarkdown: string
): Promise<WorkflowRun> {
  return requestJson<WorkflowRun>(`/api/v1/workflows/${encodeURIComponent(threadId)}/proposal`, {
    method: 'PATCH',
    body: JSON.stringify({ proposal_markdown: proposalMarkdown }),
  });
}

export function fetchPendingApprovals(role?: string): Promise<WorkflowRun[]> {
  const q = role ? `?role=${encodeURIComponent(role)}` : '';
  return requestJson<WorkflowRun[]>(`/api/v1/approvals/pending${q}`);
}

export function submitApprovalDecision(
  threadId: string,
  payload: {
    decision: 'approve' | 'reject';
    comment?: string;
    adjusted_rent_per_sqm?: number;
    adjusted_free_months?: number;
    proposal_markdown?: string;
  }
): Promise<WorkflowRun> {
  return requestJson<WorkflowRun>(`/api/v1/approvals/${encodeURIComponent(threadId)}/decide`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function getProposalExportUrl(threadId: string): string {
  return `/api/v1/workflows/${encodeURIComponent(threadId)}/proposal/export`;
}

// ==================== 工单看板、租户与巡检预警 ====================

export function fetchWorkOrders(orderType?: string): Promise<WorkOrder[]> {
  const q = orderType ? `?order_type=${encodeURIComponent(orderType)}` : '';
  return requestJson<WorkOrder[]>(`/api/v1/workorders${q}`);
}

export function updateWorkOrder(
  orderId: number,
  payload: { status?: string; assignee_name?: string; priority?: string }
): Promise<WorkOrder> {
  return requestJson<WorkOrder>(`/api/v1/workorders/${orderId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  });
}

export function dispatchServiceTicket(payload: {
  tenant_id: number;
  title: string;
  description: string;
}): Promise<{ ok: boolean; workorder: WorkOrder }> {
  return requestJson('/api/v1/tickets/dispatch', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchTenants(): Promise<Tenant[]> {
  return requestJson<Tenant[]>('/api/v1/tenants');
}

export function fetchAlerts(): Promise<TenantAlert[]> {
  return requestJson<TenantAlert[]>('/api/v1/alerts');
}

export function triggerAlertScan(): Promise<{
  scan_summary: Record<string, unknown>;
  alerts: TenantAlert[];
}> {
  return requestJson('/api/v1/alerts/scan', {
    method: 'POST',
    body: JSON.stringify({ expiring_days_threshold: 90 }),
  });
}

export function generateRenewalFromAlert(
  alertId: number,
  payload: { proposed_discount_pct?: number; proposed_free_months?: number } = {}
): Promise<WorkflowRun> {
  return requestJson<WorkflowRun>(`/api/v1/alerts/${alertId}/generate-renewal`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

// ==================== MCP 工具中心与系统设置 ====================

export function fetchMcpTools(): Promise<McpToolsResponse> {
  return requestJson<McpToolsResponse>('/api/v1/mcp/tools');
}

export function invokeMcpTool(
  toolName: string,
  argumentsPayload: Record<string, unknown>
): Promise<{ tool_name: string; result: Record<string, unknown> }> {
  return requestJson(`/api/v1/mcp/tools/${encodeURIComponent(toolName)}/invoke`, {
    method: 'POST',
    body: JSON.stringify({ arguments: argumentsPayload }),
  });
}

export function fetchRuntimeSettings(): Promise<RuntimeSettings> {
  return requestJson<RuntimeSettings>('/api/v1/settings');
}

export function updateRuntimeSettings(
  payload: Record<string, string>
): Promise<RuntimeSettings> {
  return requestJson<RuntimeSettings>('/api/v1/settings', {
    method: 'PUT',
    body: JSON.stringify(payload),
  });
}
