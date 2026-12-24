import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';

function jsonResponse(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('园区智营罗盘 · 商业级智慧园区工作台', () => {
  beforeEach(() => {
    window.localStorage.clear();
    const sessionsStore = [
      {
        id: 1,
        thread_id: 'ops-hitl-01',
        username: 'wang_director',
        user_role: 'park_admin',
        user_role_label: '园区总经理',
        title: '为星云科技推荐房源并创建回访任务',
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
            content: '### 空间房源推荐与租赁方案测算\n- 已推荐 **A2-0802**（620㎡）并生成 36 个月测算方案。',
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
          risk_label: '待本人确认',
          initiator_username: 'wang_director',
          initiator_display_name: '王志远',
          required_approver_role: 'park_admin',
          required_approver_roles: ['park_admin', 'leasing_manager'],
          modify_round: 0,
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
        trace_events: [],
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
            app_name: '园区智营罗盘',
            park_name: '星河智谷产业园',
            app_env: 'development',
            dev_role_switch_enabled: true,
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
              is_active: true,
            },
          ]);
        }
        if (url.endsWith('/api/v1/auth/me') || (url.endsWith('/api/v1/auth/switch-role') && method === 'POST')) {
          const user = {
            id: 1,
            username: 'wang_director',
            display_name: '王志远',
            role: 'park_admin',
            role_label: '园区总经理',
            department: '园区管委会',
            tenant_id: null,
            is_active: true,
          };
          return url.endsWith('/api/v1/auth/me')
            ? jsonResponse(user)
            : jsonResponse({ access_token: 'tok-admin', token_type: 'bearer', user });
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
            app_name: '园区智营罗盘',
            park_name: '星河智谷产业园',
            version: '1.0.0',
            llm_mode: 'local',
            llm_engine_label: '内置引擎',
            emergency_hotline: '022-88669119 / 119',
            mcp: { path: '/mcp', transport: 'Streamable HTTP', planned_tool_count: 15, status: '运行中' },
            agents: [],
          });
        }
        if (url.endsWith('/api/v1/health/infra')) {
          return jsonResponse({
            status: 'healthy',
            checked_at: '2026-12-23T09:00:00Z',
            services: {
              postgres: { name: 'PostgreSQL', status: 'healthy', latency_ms: 5, detail: '已连通' },
              redis: { name: 'Redis', status: 'healthy', latency_ms: 2, detail: '已连通' },
              milvus: { name: 'Milvus', status: 'healthy', latency_ms: 9, detail: '已连通' },
            },
          });
        }
        if (url.endsWith('/api/v1/dashboard/summary')) {
          return jsonResponse({
            total_buildings: 6,
            total_units: 48,
            leased_units: 32,
            available_units: 16,
            vacant_over_30d_units: 11,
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
                name: '星河科创中心 A1 栋',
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
        if (url.endsWith('/api/v1/chat/sessions') || url.endsWith('/api/v1/approvals/pending')) {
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
                content: '### 业务已办理完成\n- **业务单号**：**LT-2026-0009**',
                timestamp: '2026-12-23T09:01:00Z',
              },
            ],
          });
        }
        if (url.endsWith('/api/v1/policies')) {
          return jsonResponse([
            {
              id: 1,
              policy_code: 'POL-2026-01',
              title: '2026 年人工智能与科技企业租金补贴实施办法',
              doc_type: '产业扶持政策',
              category: '租金补贴',
              visibility: 'public',
              version: 'v2026.2',
              applicable_industries: ['人工智能'],
              applicable_qualifications: ['高新技术企业'],
              applicable_building_types: ['研发办公'],
              max_subsidy_amount: 60,
              subsidy_rate: 0.3,
              effective_date: '2026-01-01',
              expiry_date: '2027-12-31',
              status: 'active',
              source_filename: 'pol_2026_01.md',
              content: '高新技术企业可享 30% 首年租金补贴。',
              parent_chunk_count: 3,
              child_chunk_count: 4,
            },
          ]);
        }
        if (url.endsWith('/api/v1/policies/search') && method === 'POST') {
          return jsonResponse({
            query: '高新技术企业租金补贴',
            rewritten_query: '高新技术企业租金补贴',
            evidence_sufficient: true,
            confidence_threshold: 0.35,
            top_score: 0.86,
            hits: [
              {
                policy_id: 1,
                policy_code: 'POL-2026-01',
                title: '2026 年人工智能与科技企业租金补贴实施办法',
                doc_type: '产业扶持政策',
                category: '租金补贴',
                visibility: 'public',
                version: 'v2026.2',
                section_title: '租金补贴标准',
                snippet: '首年给予 30% 补贴',
                parent_content: '经认定的高新技术企业首年给予 30% 租金补贴。',
                hybrid_score: 0.72,
                rerank_score: 0.86,
                max_subsidy_amount: 60,
                subsidy_rate: 0.3,
                effective_date: '2026-01-01',
                expiry_date: '2027-12-31',
                citation: '《2026 年人工智能与科技企业租金补贴实施办法》（POL-2026-01）',
              },
            ],
          });
        }
        if (url.endsWith('/api/v1/settings')) {
          return jsonResponse({
            config_source: '.env',
            llm_mode: 'external',
            llm_engine_label: '外部大模型 API',
            llm_base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
            llm_api_key_masked: 'sk-****927k',
            llm_has_api_key: true,
            llm_model: 'glm-5.4',
            llm_timeout_seconds: 60,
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
            overall_status: 'connected',
            results: [
              {
                service: 'llm',
                label: '推理大模型',
                mode: 'external',
                status: 'connected',
                model: 'glm-5.4',
                base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                latency_ms: 980,
                detail: '外部大模型连通成功',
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

  it('未登录展示双栏商务登录页，可展开开发者快捷登录进入经营总览并处理待确认业务单据', async () => {
    render(<App />);

    expect(await screen.findByText('欢迎登录')).toBeInTheDocument();
    // 快捷入口默认收起，保持界面严肃纯净
    expect(screen.queryByText('园区总经理')).not.toBeInTheDocument();

    fireEvent.click(await screen.findByRole('button', { name: /开发者快捷登录/ }));
    fireEvent.click(await screen.findByRole('button', { name: /园区总经理/ }));

    // 运营角色默认进入经营总览
    expect(await screen.findByText('70%')).toBeInTheDocument();
    expect(await screen.findByText(/星河科创中心 A1 栋/)).toBeInTheDocument();

    // 跳转智能协同助手确认待办业务单据
    fireEvent.click(await screen.findByRole('button', { name: '去审批' }));
    expect(await screen.findByText('单据明细核对')).toBeInTheDocument();

    fireEvent.click(await screen.findByRole('button', { name: /确认提交/ }));
    await waitFor(() => {
      expect(screen.getByText(/LT-2026-0009/)).toBeInTheDocument();
    });
  });

  it('支持切换政策知识库检索与系统管理模型连通性测试', async () => {
    window.localStorage.setItem('parkops_access_token', 'tok-admin');
    render(<App />);
    await screen.findByText('70%');

    fireEvent.click(screen.getAllByRole('button', { name: /政策与知识库/ })[0]);
    expect(await screen.findByText('POL-2026-01')).toBeInTheDocument();
    fireEvent.click(await screen.findByRole('button', { name: /高新技术企业入驻研发办公租金补贴条件/ }));
    expect(await screen.findByText(/相关度 86%/)).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole('button', { name: /系统管理/ })[0]);
    fireEvent.click(await screen.findByRole('button', { name: /模型服务状态/ }));
    fireEvent.click(await screen.findByRole('button', { name: /一键测试模型连通性/ }));
    expect(await screen.findByText(/实时连通性探测结果/)).toBeInTheDocument();
  });

  it('支持主侧边栏收起展开与智能协同助手历史会话栏折叠切换', async () => {
    window.localStorage.setItem('parkops_access_token', 'tok-admin');
    render(<App />);
    await screen.findByText('70%');

    // 侧边栏支持收起与展开
    fireEvent.click(screen.getByRole('button', { name: '收起导航栏' }));
    expect(screen.getByRole('button', { name: '展开导航栏' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '展开导航栏' }));
    expect(screen.getByRole('button', { name: '收起导航栏' })).toBeInTheDocument();

    // 进入智能协同助手，验证历史记录栏折叠与展开
    fireEvent.click(screen.getAllByRole('button', { name: /智能协同助手/ })[0]);
    expect(await screen.findByText(/最近协同记录/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '收起会话列表' }));
    expect(screen.queryByText(/最近协同记录/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '展开会话列表' }));
    expect(await screen.findByText(/最近协同记录/)).toBeInTheDocument();
  });
});
