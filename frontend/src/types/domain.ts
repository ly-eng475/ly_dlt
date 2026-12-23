export interface UserInfo {
  id: number;
  username: string;
  display_name: string;
  role: string;
  role_label: string;
  department: string;
  tenant_id: number | null;
  is_active?: boolean;
}

export interface AuthConfigResponse {
  app_name: string;
  park_name: string;
  app_env: string;
  dev_role_switch_enabled: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: UserInfo;
}

export interface BuildingStat {
  code: string;
  name: string;
  building_type: string;
  total_units: number;
  vacant_units: number;
  vacant_over_30d: number;
  total_area_sqm: number;
  vacant_area_sqm: number;
  occupancy_rate: number;
}

export interface IndustryDistItem {
  industry: string;
  count: number;
}

export interface DashboardSummary {
  total_buildings: number;
  total_units: number;
  leased_units: number;
  available_units: number;
  vacant_over_30d_units: number;
  total_area_sqm: number;
  leased_area_sqm: number;
  vacant_area_sqm: number;
  occupancy_rate: number;
  vacancy_rate: number;
  monthly_rent_wan: number;
  active_tenants: number;
  active_leads: number;
  active_policies: number;
  open_tickets: number;
  pending_hitl: number;
  total_tool_calls: number;
  industry_distribution: IndustryDistItem[];
  building_stats: BuildingStat[];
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
  floor_rent_per_sqm: number | null;
  property_fee_per_sqm: number;
  status: string;
  vacant_days: number;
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
  desired_lease_months: number;
  qualifications: string[];
  headcount: number;
  expected_move_in_date: string;
  special_requirements: string;
  status: string;
}

export interface LeasingFollowupTask {
  id: number;
  task_no: string;
  lead_id: number | null;
  company_name: string;
  unit_code: string;
  followup_time: string;
  assignee_name: string;
  proposed_rent_per_sqm: number;
  lease_months: number;
  free_months: number;
  notes: string;
  status: string;
  created_by: string;
  created_at: string;
}

export interface Tenant {
  id: number;
  company_name: string;
  industry: string;
  qualifications: string[];
  enterprise_tier: string;
  contact_name: string;
  contact_phone: string;
  headcount: number;
  annual_revenue_wan: number;
  tax_contribution_wan: number;
  unit_id: number;
  unit_code: string;
  building_name: string;
  area_sqm: number;
  lease_start_date: string;
  lease_end_date: string;
  days_until_expiry: number;
  monthly_rent: number;
  property_fee_monthly: number;
  property_service_scope: string[];
  property_service_excluded: string[];
  expansion_signal: boolean;
  expansion_note: string;
  status: string;
}

export interface PolicyDocument {
  id: number;
  policy_code: string;
  title: string;
  doc_type: string;
  category: string;
  visibility: string;
  version: string;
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
  parent_chunk_count: number;
  child_chunk_count: number;
}

export interface PolicyHit {
  policy_id: number;
  policy_code: string;
  title: string;
  doc_type: string;
  category: string;
  visibility: string;
  version: string;
  section_title: string;
  snippet: string;
  parent_content: string;
  hybrid_score: number;
  rerank_score: number;
  max_subsidy_amount: number;
  subsidy_rate: number;
  effective_date: string;
  expiry_date: string;
  citation: string;
}

export interface PolicySearchResponse {
  query: string;
  rewritten_query: string;
  evidence_sufficient: boolean;
  confidence_threshold: number;
  top_score: number;
  disclaimer?: string;
  fallback_notice?: string;
  hits: PolicyHit[];
}

export interface ServiceTicket {
  id: number;
  ticket_no: string;
  ticket_type: 'policy_application' | 'enterprise_request' | 'repair_request' | string;
  enterprise_id: number | null;
  company_name: string;
  unit_code: string;
  category: string;
  title: string;
  description: string;
  priority: string;
  status: 'open' | 'assigned' | 'in_progress' | 'resolved' | 'closed' | 'cancelled' | string;
  assignee_name: string;
  assignee_group: string;
  sla_hours: number;
  due_at: string;
  verified_in_scope: boolean;
  verification_note: string;
  resolution_summary: string;
  created_by: string;
  assigned_by: string;
  closed_by: string;
  created_at: string;
}

export interface ChatMessageItem {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  sender_name?: string;
  sender_role?: string;
  agents?: string[];
  pipeline_stage?: string;
  is_emergency?: boolean;
  timestamp: string;
}

export interface TraceEvent {
  id?: string;
  event_type?: string;
  type?: string;
  agent: string;
  summary?: string;
  message?: string;
  payload: Record<string, unknown>;
  timestamp: string;
}

export interface PendingHitlPayload {
  thread_id?: string;
  agent?: string;
  tool_name?: string;
  action_label?: string;
  risk_level?: 'L1' | 'L2' | string;
  risk_label?: string;
  initiator_username?: string;
  initiator_display_name?: string;
  required_approver_role?: string;
  required_approver_roles?: string[];
  modify_round?: number;
  security_checks?: string[];
  preview_arguments?: Record<string, unknown>;
  hint?: string;
}

export interface ChatSession {
  id: number;
  thread_id: string;
  username: string;
  user_role: string;
  user_role_label: string;
  title: string;
  messages: ChatMessageItem[];
  active_agents: string[];
  pipeline_stage: string;
  status: 'running' | 'waiting_hitl' | 'completed' | 'rejected' | 'emergency' | string;
  pending_hitl: PendingHitlPayload;
  pending_risk_level: string | null;
  required_approver_role: string | null;
  required_approver_role_label: string;
  trace_events: TraceEvent[];
  created_at: string;
  updated_at: string;
}

export interface McpToolInfo {
  name: string;
  agent: string;
  domain: string;
  risk_level: 'L0' | 'L1' | 'L2' | string;
  requires_hitl: boolean;
  allowed_caller_roles: string[];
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

export interface ToolCallLogItem {
  id: number;
  thread_id: string;
  agent_name: string;
  tool_name: string;
  risk_level: string;
  operator_username: string;
  operator_role: string;
  arguments_json: Record<string, unknown>;
  result_summary: string;
  status: string;
  latency_ms: number;
  created_at: string;
}

export interface AuditLogItem {
  id: number;
  thread_id: string;
  action_type: string;
  risk_level: string;
  tool_name: string;
  operator_username: string;
  approver_username: string;
  decision: string;
  reason: string;
  idempotency_key: string;
  target_ref: string;
  arguments_snapshot: Record<string, unknown>;
  execution_status: string;
  created_at: string;
}

export interface RuntimeSettings {
  config_source: string;
  llm_mode: 'external' | 'local';
  llm_engine_label: string;
  llm_base_url: string;
  llm_api_key_masked: string;
  llm_has_api_key: boolean;
  llm_model: string;
  llm_timeout_seconds: number;
  llm_temperature: number;
  embedding_mode: 'external' | 'local';
  embedding_base_url: string;
  embedding_api_key_masked: string;
  embedding_has_api_key: boolean;
  embedding_model: string;
  embedding_dim: number;
  reranker_mode: 'external' | 'local';
  reranker_base_url: string;
  reranker_api_key_masked: string;
  reranker_has_api_key: boolean;
  reranker_model: string;
  rag_confidence_threshold: number;
}

export interface ModelConnectivityItem {
  service: 'llm' | 'embedding' | 'reranker';
  label: string;
  mode: 'external' | 'local';
  status: 'connected' | 'fallback_local' | 'error';
  model: string;
  base_url: string;
  latency_ms: number | null;
  detail: string;
}

export interface ModelConnectivityResponse {
  config_source: string;
  overall_status: 'connected' | 'local_only' | 'degraded';
  results: ModelConnectivityItem[];
}
