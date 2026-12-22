export interface UserInfo {
  id: number;
  username: string;
  display_name: string;
  role: 'leasing_manager' | 'approval_director' | 'service_specialist' | 'admin' | string;
  role_label: string;
  department: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserInfo;
}

export interface DashboardSummary {
  total_units: number;
  available_units: number;
  leased_units: number;
  occupancy_rate: number;
  active_leads: number;
  total_policies: number;
  active_tenants: number;
  pending_approvals: number;
  open_alerts: number;
  open_workorders: number;
}

export interface Building {
  id: number;
  code: string;
  name: string;
  building_type: string;
  total_floors: number;
  standard_floor_height_m: number;
  floor_load_kn: number;
  allowed_industries: string[];
  property_fee_per_sqm: number;
  base_rent_floor: number;
  address: string;
  amenities: string[];
}

export interface Unit {
  id: number;
  building_id: number;
  building_code: string;
  building_name: string;
  building_type: string;
  unit_code: string;
  floor: number;
  area_sqm: number;
  floor_height_m: number;
  load_kn: number;
  list_rent_per_sqm: number;
  floor_rent_per_sqm: number;
  property_fee_per_sqm: number;
  status: string;
  locked_by_lead_id: number | null;
  tags: string[];
}

export interface Lead {
  id: number;
  company_name: string;
  industry: string;
  contact_name: string;
  contact_phone: string;
  required_area_sqm: number;
  budget_per_sqm: number;
  min_floor_height_m: number;
  min_load_kn: number;
  qualifications: string[];
  headcount: number;
  expected_move_in_date: string;
  special_requirements: string;
  status: string;
  assigned_user_id: number | null;
}

export interface PolicyDocument {
  id: number;
  policy_code: string;
  title: string;
  category: string;
  applicable_industries: string[];
  applicable_qualifications: string[];
  applicable_building_types: string[];
  max_subsidy_amount: number;
  subsidy_rate: number;
  effective_date: string;
  expiry_date: string;
  status: string;
  source_filename: string;
  content: string;
  chunk_count: number;
}

export interface PolicySearchHit {
  policy_id: number;
  policy_code: string;
  title: string;
  category: string;
  snippet: string;
  chunk_index: number;
  score: number;
  max_subsidy_amount: number;
  subsidy_rate: number;
}

export interface TraceEvent {
  id: string;
  timestamp: string;
  thread_id: string;
  event_type: string;
  agent: string;
  summary: string;
  payload: Record<string, unknown>;
}

export interface WorkflowRun {
  id: number;
  thread_id: string;
  workflow_type: 'leasing' | 'renewal' | string;
  target_id: number;
  status: 'running' | 'waiting_approval' | 'completed' | 'rejected' | 'failed' | string;
  current_node: string;
  pending_gate: string | null;
  required_role: string | null;
  required_role_label: string;
  pending_payload: Record<string, unknown>;
  result_payload: Record<string, unknown>;
  proposal_markdown: string;
  trace_events: TraceEvent[];
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface Tenant {
  id: number;
  company_name: string;
  industry: string;
  qualifications: string[];
  contact_name: string;
  contact_phone: string;
  headcount: number;
  annual_revenue_wan: number;
  unit_id: number;
  unit_code: string;
  building_name: string;
  area_sqm: number;
  lease_start_date: string;
  lease_end_date: string;
  days_until_expiry: number;
  monthly_rent: number;
  property_fee_monthly: number;
  expansion_signal: boolean;
  expansion_note: string;
  status: string;
}

export interface TenantAlert {
  id: number;
  tenant_id: number;
  company_name: string;
  unit_code: string;
  alert_type: 'lease_expiring' | 'policy_opportunity' | 'expansion_signal' | string;
  severity: 'high' | 'medium' | 'low' | string;
  title: string;
  summary: string;
  recommended_action: string;
  status: 'open' | 'in_review' | 'resolved' | 'dismissed' | string;
  workflow_thread_id: string | null;
  created_at: string;
}

export interface WorkOrder {
  id: number;
  order_no: string;
  order_type: 'onboarding' | 'service' | string;
  category: string;
  department: string;
  title: string;
  description: string;
  priority: 'high' | 'medium' | 'low' | string;
  status: 'todo' | 'in_progress' | 'blocked' | 'done' | string;
  sla_hours: number;
  due_at: string;
  depends_on_order_no: string | null;
  lead_id: number | null;
  tenant_id: number | null;
  company_name: string;
  assignee_name: string;
  sop_summary: string;
  created_at: string;
}

export interface McpToolInfo {
  name: string;
  domain: string;
  description: string;
  parameters: Record<string, string>;
  call_count: number;
  avg_latency_ms: number;
  last_called_at: string | null;
}

export interface McpToolsResponse {
  endpoint: string;
  transport: string;
  total_tools: number;
  tools: McpToolInfo[];
}

export interface RuntimeSettings {
  llm_mode: 'external' | 'local';
  llm_engine_label: string;
  llm_base_url: string;
  llm_api_key_masked: string;
  llm_has_api_key: boolean;
  llm_model: string;
  embedding_base_url: string;
  embedding_api_key_masked: string;
  embedding_has_api_key: boolean;
  embedding_model: string;
  embedding_dim: number;
}
