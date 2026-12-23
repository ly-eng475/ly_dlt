import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('园区智营罗盘（ParkOps Agent）前端工作台', () => {
  beforeEach(() => {
    window.localStorage.clear();
    const sessionsStore = [
      {
        id: 1,
        thread_id: 'ops-hitl-01',
        username: 'wang_director',
        user_role: 'park_admin',
        user_role_label: '园区总经理',
        title: '给星云科技筛房并建明天回访任务',
        messages: [
          {
            id: 'm1',
            role: 'user',
            content: '给星云科技筛房、算3年租金方案，并建明天回访任务',
            sender_name: '王志远',
            timestamp: '2026-12-23T09:00:00Z',
          },
          {
            id: 'm2',
            role: 'assistant',
            content: '已完成房源匹配与 36 个月租赁测算，待确认后创建招商跟进任务。',
            agents: ['AssetDecisionAgent'],
            pipeline_stage: 'step4_hitl',
            timestamp: '2026-12-23T09:00:02Z',
          },
        ],
        active_agents: ['AssetDecisionAgent'],
        pipeline_stage: 'step4_hitl',
        status: 'waiting_hitl',
        pending_hitl: {
          thread_id: 'ops-hitl-01',
          agent: 'AssetDecisionAgent',
          tool_name: 'create_leasing_followup_task',
          action_label: '创建招商跟进任务',
          risk_level: 'L1',
          risk_label: 'L1 本人确认写入',
          initiator_username: 'wang_director',
          initiator_display_name: '王志远',
          required_approver_role: 'park_admin',
          required_approver_roles: ['park_admin', 'leasing_manager'],
          modify_round: 0,
          security_checks: ['Pydantic 入参校验通过', 'RBAC 角色鉴权通过', '风险分级 L1'],
          preview_arguments: {
            company_name: '星云科技',
            unit_code: 'A2-0802',
            followup_time: '2026-12-24 10:00',
            assignee_name: '陈明远',
          },
        },
        pending_risk_level: 'L1',
        required_approver_role: 'park_admin',
        required_approver_role_label: '园区总经理',
        trace_events: [
          {
            type: 'supervisor_route',
            agent: 'Supervisor',
            message: '第 1 步按需唤醒 AssetDecisionAgent',
            payload: {},
            timestamp: '2026-12-23T09:00:01Z',
          },
        ],
        created_at: '2026-12-23T09:00:00Z',
        updated_at: '2026-12-23T09:00:02Z',
      },
    ];

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === 'string' ? input : input.toString();
        const method = (init?.method ?? 'GET').toUpperCase();

        if (url.endsWith('/api/v1/auth/config')) {
          return jsonResponse({
            app_name: '园区智营罗盘（ParkOps Agent）',
            park_name: '星河智谷产业园',
            app_env: 'development',
            dev_role_switch_enabled: true,
          });
        }
        if (url.endsWith('/api/v1/auth/me')) {
          return jsonResponse({
            id: 1,
            username: 'wang_director',
            display_name: '王志远',
            role: 'park_admin',
            role_label: '园区总经理',
            department: '园区管委会',
            tenant_id: null,
            is_active: true,
          });
        }
        if (url.endsWith('/api/v1/auth/users')) {
          return jsonResponse([
            {
              id: 1,
              username: 'wang_director',
              display_name: '王志远',
              role: 'park_admin',
              role_label: '园区总经理',
              department: '园区管委会',
              tenant_id: null,
              is_active: true,
            },
          ]);
        }
        if (url.endsWith('/api/v1/system/overview')) {
          return jsonResponse({
            app_name: '园区智营罗盘（ParkOps Agent）',
            park_name: '天开智创产业园',
            version: '1.0.0',
            llm_mode: 'local',
            llm_engine_label: '内置本地引擎',
            emergency_hotline: '022-88669119 / 119',
            mcp: {
              path: '/mcp',
              transport: 'Streamable HTTP (FastMCP)',
              planned_tool_count: 15,
              status: '运行中（15 个业务工具已注册）',
            },
            agents: [
              {
                key: 'ParkInsightAgent',
                name: '经营分析助手',
                role: '园区出租率、空置率与企业分布分析',
                risk_badge: '纯只读 L0',
                summary: '查询经营 KPI、楼宇空置时长与企业分布。',
                tools: ['query_park_kpis', 'query_occupancy_statistics', 'query_enterprise_distribution'],
                hitl_gates: [],
              },
              {
                key: 'AssetDecisionAgent',
                name: '招商匹配助手',
                role: '空置房源检索、需求匹配与租赁测算',
                risk_badge: '4 L0 + 1 L1',
                summary: '筛房匹配与租赁测算草稿。',
                tools: ['query_vacant_spaces', 'create_leasing_followup_task'],
                hitl_gates: ['L1 招商跟进任务创建确认'],
              },
              {
                key: 'EnterpriseServiceAgent',
                name: '企业综合服务助手',
                role: '政策咨询(RAG)、企服申请与故障报修三合一',
                risk_badge: 'L0 + L1 + L2',
                summary: 'Policy RAG 政策问答与统一工单闭环。',
                tools: ['retrieve_industry_policy', 'create_service_ticket', 'assign_ticket'],
                hitl_gates: ['L1 工单提交确认', 'L2 工单派单审批'],
              },
            ],
          });
        }
        if (url.endsWith('/api/v1/health/infra')) {
          return jsonResponse({
            status: 'healthy',
            checked_at: '2026-12-23T09:00:00Z',
            services: {
              postgres: { name: 'PostgreSQL', status: 'healthy', latency_ms: 6, detail: '已连通' },
              redis: { name: 'Redis', status: 'healthy', latency_ms: 2, detail: '已连通' },
              milvus: { name: 'Milvus', status: 'healthy', latency_ms: 11, detail: '已连通' },
            },
          });
        }
        if (url.endsWith('/api/v1/auth/accounts')) {
          return jsonResponse([
            {
              id: 1,
              username: 'wang_director',
              display_name: '王志远',
              role: 'park_admin',
              role_label: '园区总经理',
              department: '园区管委会',
              tenant_id: null,
            },
            {
              id: 4,
              username: 'tenant_xingyun',
              display_name: '李明（星云智联）',
              role: 'tenant_user',
              role_label: '入驻企业租户',
              department: '星云智联科技有限公司',
              tenant_id: 1,
            },
          ]);
        }
        if (url.endsWith('/api/v1/auth/switch-role') && method === 'POST') {
          return jsonResponse({
            access_token: 'tok-admin',
            token_type: 'bearer',
            user: {
              id: 1,
              username: 'wang_director',
              display_name: '王志远',
              role: 'park_admin',
              role_label: '园区总经理',
              department: '园区管委会',
              tenant_id: null,
            },
          });
        }
        if (url.endsWith('/api/v1/chat/sessions')) {
          return jsonResponse(sessionsStore);
        }
        if (url.endsWith('/api/v1/approvals/ops-hitl-01/decide') && method === 'POST') {
          return jsonResponse({
            ...sessionsStore[0],
            status: 'completed',
            pipeline_stage: 'step5_completed',
            pending_hitl: {},
            pending_risk_level: null,
            messages: [
              ...sessionsStore[0].messages,
              {
                id: 'm3',
                role: 'assistant',
                content: '二次复查通过，已成功创建招商跟进任务 LT-2026-0009。',
                timestamp: '2026-12-23T09:01:00Z',
              },
            ],
          });
        }
        if (url.endsWith('/api/v1/dashboard/summary')) {
          return jsonResponse({
            total_buildings: 6,
            total_units: 48,
            leased_units: 32,
            available_units: 16,
            vacant_over_30d_units: 9,
            total_area_sqm: 42000,
            leased_area_sqm: 29400,
            vacant_area_sqm: 12600,
            occupancy_rate: 70.0,
            vacancy_rate: 30.0,
            monthly_rent_wan: 268.5,
            active_tenants: 32,
            active_leads: 12,
            active_policies: 8,
            open_tickets: 14,
            pending_hitl: 1,
            total_tool_calls: 24,
            industry_distribution: [{ industry: '人工智能', count: 8 }],
            building_stats: [
              {
                code: 'A1',
                name: '智创研发 A1 栋',
                building_type: '研发办公',
                total_units: 8,
                vacant_units: 2,
                vacant_over_30d: 1,
                total_area_sqm: 7200,
                vacant_area_sqm: 1600,
                occupancy_rate: 77.8,
              },
            ],
          });
        }
        if (url.endsWith('/api/v1/approvals/pending')) {
          return jsonResponse(sessionsStore);
        }
        if (url.endsWith('/api/v1/policies')) {
          return jsonResponse([
            {
              id: 1,
              policy_code: 'POL-2026-01',
              title: '2026 年人工智能与软件信息产业租金补贴办法',
              doc_type: '产业扶持政策',
              category: '租金补贴',
              visibility: 'public',
              version: 'v2026.1',
              applicable_industries: ['人工智能'],
              applicable_qualifications: ['高新技术企业'],
              applicable_building_types: ['研发办公'],
              max_subsidy_amount: 80,
              subsidy_rate: 0.25,
              effective_date: '2026-01-01',
              expiry_date: '2027-12-31',
              status: 'active',
              source_filename: 'pol_2026_01.md',
              content: '高新技术企业可享受最高 25% 租金补贴。',
              parent_chunk_count: 3,
              child_chunk_count: 4,
            },
          ]);
        }
        if (url.endsWith('/api/v1/policies/search') && method === 'POST') {
          return jsonResponse({
            query: '火星殖民地宇宙飞船燃料采购补贴',
            rewritten_query: '火星殖民地宇宙飞船燃料采购补贴',
            evidence_sufficient: false,
            confidence_threshold: 0.35,
            top_score: 0.14,
            fallback_notice: '当前有效政策知识库中未检索到足够依据，建议转人工企服专员核实。',
            hits: [],
          });
        }
        if (url.endsWith('/api/v1/mcp/tools')) {
          return jsonResponse({
            endpoint: '/mcp',
            transport: 'Streamable HTTP (FastMCP)',
            total_tools: 15,
            tools: [
              {
                name: 'query_park_kpis',
                agent: 'ParkInsightAgent',
                domain: '经营分析',
                risk_level: 'L0',
                requires_hitl: false,
                allowed_caller_roles: ['park_admin', 'leasing_manager'],
                description: '查询园区整体出租率、空置率与月度租金营收',
                parameters: {},
                call_count: 5,
                avg_latency_ms: 4.2,
                last_called_at: '2026-12-23T09:00:00Z',
              },
            ],
          });
        }
        if (url.endsWith('/api/v1/settings')) {
          return jsonResponse({
            config_source: '.env',
            llm_mode: 'local',
            llm_engine_label: '内置本地引擎',
            llm_base_url: '',
            llm_api_key_masked: '',
            llm_has_api_key: false,
            llm_model: 'deepseek-chat',
            llm_timeout_seconds: 25,
            llm_temperature: 0.2,
            embedding_mode: 'local',
            embedding_base_url: '',
            embedding_api_key_masked: '',
            embedding_has_api_key: false,
            embedding_model: 'BAAI/bge-m3',
            embedding_dim: 256,
            reranker_mode: 'local',
            reranker_base_url: '',
            reranker_api_key_masked: '',
            reranker_has_api_key: false,
            reranker_model: 'BAAI/bge-reranker-large',
            rag_confidence_threshold: 0.35,
          });
        }
        if (url.endsWith('/api/v1/settings/test-models') && method === 'POST') {
          return jsonResponse({
            config_source: '.env',
            overall_status: 'local_only',
            results: [
              {
                service: 'llm',
                label: '推理大模型（OpenAI 兼容）',
                mode: 'local',
                status: 'fallback_local',
                model: 'deepseek-chat',
                base_url: '',
                latency_ms: null,
                detail: '未在根目录 .env 填写 LLM_BASE_URL 与 LLM_API_KEY，当前正常运行内置本地引擎。',
              },
            ],
          });
        }
        return jsonResponse([]);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('未登录时展示正式登录页，快捷或密码登录后进入五步流水线并支持 L1 HITL 决策确认', async () => {
    render(<App />);

    expect(await screen.findByText('账号密码登录')).toBeInTheDocument();
    fireEvent.click(await screen.findByRole('button', { name: /园区总经理/ }));

    expect(await screen.findByText('园区智营罗盘')).toBeInTheDocument();
    expect(await screen.findByText(/ParkOps Agent 五步全景协同流水线/)).toBeInTheDocument();
    expect(await screen.findByText(/L1 本人确认写入 · 创建招商跟进任务/)).toBeInTheDocument();

    const approveBtn = await screen.findByRole('button', { name: /决策 A：确认并写入系统/ });
    fireEvent.click(approveBtn);

    await waitFor(() => {
      expect(screen.getByText(/LT-2026-0009/)).toBeInTheDocument();
    });
  });

  it('可切换经营分析看板、Policy RAG 证据质检拒答、MCP 15 工具中心与账号管理', async () => {
    window.localStorage.setItem('parkops_access_token', 'tok-admin');
    render(<App />);
    await screen.findByText('园区智营罗盘');

    fireEvent.click(screen.getAllByRole('button', { name: /经营分析看板/ })[0]);
    expect(await screen.findByText('70%')).toBeInTheDocument();
    expect(await screen.findByText(/智创研发 A1 栋/)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole('button', { name: /Policy RAG 知识库/ })[0]);
    expect(await screen.findByText('POL-2026-01')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '混合检索' }));
    expect(await screen.findByText(/证据质检拦截 · 已触发安全拒答兜底/)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole('button', { name: /MCP 15 工具中心/ })[0]);
    expect(await screen.findByText(/FastMCP 15 业务工具标准目录/)).toBeInTheDocument();
    expect(await screen.findAllByText('query_park_kpis')).not.toHaveLength(0);

    fireEvent.click(screen.getAllByRole('button', { name: /审计日志与设置/ })[0]);
    fireEvent.click(await screen.findByRole('button', { name: /模型与 RAG 引擎配置/ }));
    expect(await screen.findByText(/唯一配置源：根目录/)).toBeInTheDocument();
    fireEvent.click(await screen.findByRole('button', { name: /一键测试模型连通性/ }));
    expect(await screen.findByText(/实时连通性测试结果/)).toBeInTheDocument();
  });
});
