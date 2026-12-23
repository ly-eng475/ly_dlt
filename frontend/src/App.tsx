import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  BookOpen,
  Building2,
  ClipboardCheck,
  Compass,
  MessageSquareText,
  RefreshCw,
  Server,
  Settings2,
} from 'lucide-react';
import {
  fetchAccounts,
  fetchAuthConfig,
  fetchInfraHealth,
  fetchMe,
  fetchSystemOverview,
  getStoredToken,
  loginWithPassword,
  setStoredToken,
  switchRole,
} from './api/client';
import { AssetsLeasingPage } from './components/AssetsLeasingPage';
import { ChatWorkbenchPage } from './components/ChatWorkbenchPage';
import { InsightDashboardPage } from './components/InsightDashboardPage';
import { LoginPage } from './components/LoginPage';
import { LogsSettingsPage } from './components/LogsSettingsPage';
import { McpCenterPage } from './components/McpCenterPage';
import { PoliciesPage } from './components/PoliciesPage';
import { RoleSwitcher } from './components/RoleSwitcher';
import { TicketsApprovalsPage } from './components/TicketsApprovalsPage';
import type { AuthConfigResponse, UserInfo } from './types/domain';
import type { InfraHealthResponse, SystemOverviewResponse } from './types/system';

type NavTab = 'chat' | 'insight' | 'assets' | 'policies' | 'tickets' | 'mcp' | 'logs';

const NAV_ITEMS: { id: NavTab; label: string; desc: string; icon: typeof Compass }[] = [
  { id: 'chat', label: 'AI 协同工作台', desc: '五步流水线与 HITL', icon: MessageSquareText },
  { id: 'insight', label: '经营分析看板', desc: '出租率与空置态势', icon: BarChart3 },
  { id: 'assets', label: '空间资产与招商', desc: '空间单元与招商台账', icon: Building2 },
  { id: 'policies', label: 'Policy RAG 知识库', desc: 'Milvus 双路混合检索', icon: BookOpen },
  { id: 'tickets', label: '统一工单与审批', desc: '三合一工单与企业档案', icon: ClipboardCheck },
  { id: 'mcp', label: 'MCP 15 工具中心', desc: 'FastMCP 与安检门调试', icon: Server },
  { id: 'logs', label: '审计日志与设置', desc: '日志、模型与账号管理', icon: Settings2 },
];

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('chat');
  const [authConfig, setAuthConfig] = useState<AuthConfigResponse | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [currentUser, setCurrentUser] = useState<UserInfo | null>(null);
  const [accounts, setAccounts] = useState<UserInfo[]>([]);
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [infra, setInfra] = useState<InfraHealthResponse | null>(null);
  const [jumpThreadId, setJumpThreadId] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const loadSystemMeta = useCallback(async () => {
    setRefreshing(true);
    try {
      const [ov, inf] = await Promise.all([fetchSystemOverview(), fetchInfraHealth()]);
      setOverview(ov);
      setInfra(inf);
    } catch {
      // 后端尚未就绪时保持静默
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    async function bootstrap() {
      let cfg: AuthConfigResponse | null = null;
      try {
        cfg = await fetchAuthConfig();
        setAuthConfig(cfg);
      } catch {
        // 兼容早期测试桩未提供 /auth/config 时的平滑退化
        cfg = {
          app_name: '园区智营罗盘（ParkOps Agent）',
          park_name: '星河智谷产业园',
          app_env: 'development',
          dev_role_switch_enabled: true,
        };
        setAuthConfig(cfg);
      }

      if (cfg.dev_role_switch_enabled) {
        try {
          const accs = await fetchAccounts();
          setAccounts(accs);
        } catch {
          setAccounts([]);
        }
      }

      const existingToken = getStoredToken();
      if (existingToken) {
        try {
          const me = await fetchMe();
          setCurrentUser(me);
          await loadSystemMeta();
          setAuthReady(true);
          return;
        } catch {
          setStoredToken(null);
        }
      }

      setAuthReady(true);
    }
    void bootstrap();
  }, [loadSystemMeta]);

  async function handleSwitchRole(role: string) {
    const res = await switchRole(role);
    setStoredToken(res.access_token);
    setCurrentUser(res.user);
    await loadSystemMeta();
  }

  async function handleLogin(username: string, password: string) {
    const res = await loginWithPassword(username, password);
    setStoredToken(res.access_token);
    setCurrentUser(res.user);
    await loadSystemMeta();
  }

  function handleLogout() {
    setStoredToken(null);
    setCurrentUser(null);
    setActiveTab('chat');
  }

  function handleJumpToSession(threadId: string) {
    setJumpThreadId(threadId);
    setActiveTab('chat');
  }

  if (!authReady) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-xs text-slate-500">
        正在验证身份与加载园区智营罗盘…
      </div>
    );
  }

  if (!currentUser) {
    return (
      <LoginPage
        authConfig={authConfig}
        devAccounts={accounts}
        onLogin={handleLogin}
        onSwitchRole={handleSwitchRole}
      />
    );
  }

  const serviceList = Object.values(infra?.services ?? {});
  const healthyCount = serviceList.filter((s) => s.status === 'healthy').length;
  const totalSvc = serviceList.length || 3;

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* 左侧浅色现代 SaaS 侧边栏 */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-100 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-xs">
            <Compass className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-bold tracking-tight text-slate-900">
              园区智营罗盘
            </h1>
            <p className="truncate text-[11px] text-slate-400">ParkOps Agent · AI 协同平台</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors ${
                  active
                    ? 'bg-indigo-50 text-indigo-700'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                }`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 ${active ? 'text-indigo-600' : 'text-slate-400'}`}
                />
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold">{item.label}</div>
                  <div className="truncate text-[10px] opacity-75">{item.desc}</div>
                </div>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-100 p-4 text-[11px] text-slate-500">
          <div className="font-medium text-slate-700">
            {overview?.park_name ?? authConfig?.park_name ?? '星河智谷产业园'}
          </div>
          <div className="mt-0.5 text-[10px] text-slate-400">
            {overview?.llm_engine_label ?? '内置本地引擎'} · v{overview?.version ?? '1.0.0'}
          </div>
        </div>
      </aside>

      {/* 右侧主内容区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white/95 px-5 py-3 backdrop-blur-xs">
          <div className="flex items-center gap-3">
            <div>
              <div className="text-sm font-semibold text-slate-900">
                {NAV_ITEMS.find((n) => n.id === activeTab)?.label}
              </div>
              <div className="text-[11px] text-slate-500">
                Supervisor + 3 专业 Agent + 15 FastMCP 工具 + Milvus 双路 Policy RAG
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-medium ${
                infra?.status === 'healthy'
                  ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                  : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              PG / Redis / Milvus ({healthyCount}/{totalSvc})
            </span>

            <button
              type="button"
              onClick={() => void loadSystemMeta()}
              disabled={refreshing}
              title="刷新基础设施探针"
              className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-500 hover:bg-slate-50 hover:text-slate-700"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            </button>

            <RoleSwitcher
              currentUser={currentUser}
              accounts={accounts}
              devRoleSwitchEnabled={Boolean(authConfig?.dev_role_switch_enabled)}
              onSwitchRole={handleSwitchRole}
              onLogout={handleLogout}
            />
          </div>
        </header>

        {/* 移动端顶部快捷导航 */}
        <div className="flex gap-1.5 overflow-x-auto border-b border-slate-200 bg-white px-4 py-2 lg:hidden">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`shrink-0 rounded-lg px-2.5 py-1.5 text-xs font-medium ${
                activeTab === item.id
                  ? 'bg-indigo-600 text-white'
                  : 'bg-slate-100 text-slate-600'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <main className="mx-auto w-full max-w-[1440px] flex-1 p-5">
          {activeTab === 'chat' && (
            <ChatWorkbenchPage
              currentUser={currentUser}
              emergencyHotline={overview?.emergency_hotline ?? '022-88669119 / 119'}
              initialThreadId={jumpThreadId}
              onConsumeInitialThread={() => setJumpThreadId(null)}
              onDataChanged={() => void loadSystemMeta()}
            />
          )}
          {activeTab === 'insight' && (
            <InsightDashboardPage
              currentUser={currentUser}
              overview={overview}
              infra={infra}
              onJumpToSession={handleJumpToSession}
              onNavigate={(tab) => setActiveTab(tab as NavTab)}
            />
          )}
          {activeTab === 'assets' && <AssetsLeasingPage currentUser={currentUser} />}
          {activeTab === 'policies' && <PoliciesPage currentUser={currentUser} />}
          {activeTab === 'tickets' && (
            <TicketsApprovalsPage
              currentUser={currentUser}
              onJumpToSession={handleJumpToSession}
            />
          )}
          {activeTab === 'mcp' && <McpCenterPage />}
          {activeTab === 'logs' && (
            <LogsSettingsPage
              currentUser={currentUser}
              onSettingsUpdated={() => void loadSystemMeta()}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
