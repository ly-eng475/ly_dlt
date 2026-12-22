import { useCallback, useEffect, useState } from 'react';
import {
  Building2,
  ClipboardList,
  Cpu,
  FileText,
  Kanban,
  LayoutDashboard,
  RefreshCw,
  Settings,
  Sparkles,
  Users,
  Wrench,
} from 'lucide-react';
import {
  fetchCurrentUser,
  fetchDashboardSummary,
  fetchInfraHealth,
  fetchPendingApprovals,
  fetchStaffAccounts,
  fetchSystemOverview,
  getStoredToken,
  loginWithPassword,
  switchWorkRole,
} from './api/client';
import { LeasingWorkbenchPage } from './components/LeasingWorkbenchPage';
import { McpCenterPage } from './components/McpCenterPage';
import { OnboardingKanbanPage } from './components/OnboardingKanbanPage';
import { OverviewPage } from './components/OverviewPage';
import { PoliciesPage } from './components/PoliciesPage';
import { RoleSwitcher } from './components/RoleSwitcher';
import { ServiceTicketsPage } from './components/ServiceTicketsPage';
import { SettingsPage } from './components/SettingsPage';
import { TenantsAlertsPage } from './components/TenantsAlertsPage';
import { UnitsPage } from './components/UnitsPage';
import type { DashboardSummary, UserInfo, WorkflowRun } from './types/domain';
import type { InfraHealthResponse, SystemOverviewResponse } from './types/system';

type NavKey =
  | 'overview'
  | 'leasing'
  | 'units'
  | 'policies'
  | 'onboarding'
  | 'tenants'
  | 'tickets'
  | 'mcp'
  | 'settings';

interface NavItem {
  key: NavKey;
  label: string;
  group: string;
  icon: typeof LayoutDashboard;
}

const NAV_ITEMS: NavItem[] = [
  { key: 'overview', label: '运营总览', group: '工作台', icon: LayoutDashboard },
  { key: 'leasing', label: '招商智能工作台', group: '招商转化', icon: Sparkles },
  { key: 'units', label: '房源资产', group: '招商转化', icon: Building2 },
  { key: 'policies', label: '产业政策库', group: '招商转化', icon: FileText },
  { key: 'onboarding', label: '入驻交付看板', group: '在园企服', icon: Kanban },
  { key: 'tenants', label: '在园租户与预警', group: '在园企服', icon: Users },
  { key: 'tickets', label: '企服工单', group: '在园企服', icon: ClipboardList },
  { key: 'mcp', label: 'MCP 工具中心', group: '平台架构', icon: Wrench },
  { key: 'settings', label: '系统设置', group: '平台架构', icon: Settings },
];

const NAV_GROUPS = ['工作台', '招商转化', '在园企服', '平台架构'];

export function App() {
  const [activeNav, setActiveNav] = useState<NavKey>('overview');
  const [focusedThreadId, setFocusedThreadId] = useState<string | null>(null);
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [infra, setInfra] = useState<InfraHealthResponse | null>(null);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [pendingApprovals, setPendingApprovals] = useState<WorkflowRun[]>([]);
  const [accounts, setAccounts] = useState<UserInfo[]>([]);
  const [currentUser, setCurrentUser] = useState<UserInfo | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshingInfra, setRefreshingInfra] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadCoreDashboard = useCallback(async () => {
    setErrorMessage(null);
    try {
      const [overviewData, infraData] = await Promise.all([
        fetchSystemOverview(),
        fetchInfraHealth(),
      ]);
      setOverview(overviewData);
      setInfra(infraData);

      // 容错加载扩展数据，兼容精简测试桩
      const [summaryRes, approvalsRes, accountsRes] = await Promise.allSettled([
        fetchDashboardSummary(),
        fetchPendingApprovals(),
        fetchStaffAccounts(),
      ]);
      if (summaryRes.status === 'fulfilled') setSummary(summaryRes.value);
      if (approvalsRes.status === 'fulfilled') setPendingApprovals(approvalsRes.value);
      if (accountsRes.status === 'fulfilled') setAccounts(accountsRes.value);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : '无法连接后端服务');
    } finally {
      setLoading(false);
    }
  }, []);

  const bootstrapSession = useCallback(async () => {
    try {
      if (getStoredToken()) {
        const me = await fetchCurrentUser();
        setCurrentUser(me);
        return;
      }
      const res = await switchWorkRole('leasing_manager');
      setCurrentUser(res.user);
    } catch {
      // 忽略测试环境无鉴权路由时的静默回退
    }
  }, []);

  const handleRefreshInfra = useCallback(async () => {
    setRefreshingInfra(true);
    setErrorMessage(null);
    try {
      const infraData = await fetchInfraHealth();
      setInfra(infraData);
      const [summaryRes, approvalsRes] = await Promise.allSettled([
        fetchDashboardSummary(),
        fetchPendingApprovals(),
      ]);
      if (summaryRes.status === 'fulfilled') setSummary(summaryRes.value);
      if (approvalsRes.status === 'fulfilled') setPendingApprovals(approvalsRes.value);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : '基础设施状态刷新失败');
    } finally {
      setRefreshingInfra(false);
    }
  }, []);

  useEffect(() => {
    void loadCoreDashboard();
    void bootstrapSession();
  }, [loadCoreDashboard, bootstrapSession]);

  async function handleSwitchRole(role: string) {
    const res = await switchWorkRole(role);
    setCurrentUser(res.user);
  }

  async function handleLogin(username: string, password: string) {
    const res = await loginWithPassword(username, password);
    setCurrentUser(res.user);
  }

  function handleOpenWorkflow(threadId: string) {
    setFocusedThreadId(threadId);
    setActiveNav('leasing');
  }

  const currentNav = NAV_ITEMS.find((item) => item.key === activeNav) ?? NAV_ITEMS[0];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* 左侧导航栏 */}
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-200 bg-white print:hidden">
        <div className="flex items-center gap-3 border-b border-slate-200 px-5 py-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
            <Building2 className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-slate-900">
              {overview?.park_name ?? '星河智谷产业园'}
            </div>
            <div className="truncate text-xs text-slate-500">招商与企服智能工作台</div>
          </div>
        </div>

        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4" aria-label="主导航">
          {NAV_GROUPS.map((group) => (
            <div key={group}>
              <div className="mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {group}
              </div>
              <ul className="space-y-0.5">
                {NAV_ITEMS.filter((item) => item.group === group).map((item) => {
                  const Icon = item.icon;
                  const isActive = item.key === activeNav;
                  return (
                    <li key={item.key}>
                      <button
                        type="button"
                        onClick={() => setActiveNav(item.key)}
                        className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
                          isActive
                            ? 'bg-indigo-50 font-medium text-indigo-700'
                            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                        }`}
                      >
                        <Icon
                          className={`h-4 w-4 shrink-0 ${
                            isActive ? 'text-indigo-600' : 'text-slate-400'
                          }`}
                        />
                        <span className="truncate">{item.label}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>

        <div className="border-t border-slate-200 px-4 py-3 text-xs text-slate-500">
          <div className="flex items-center justify-between">
            <span>平台版本</span>
            <span className="font-mono font-medium text-slate-700">
              v{overview?.version ?? '0.1.0'}
            </span>
          </div>
        </div>
      </aside>

      {/* 右侧主内容区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-6 py-3.5 print:hidden">
          <div>
            <h1 className="text-lg font-semibold text-slate-900">{currentNav.label}</h1>
            <p className="text-xs text-slate-500">
              {overview?.app_name ?? '星河智谷 · 园区招商与企服智能工作台'}
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700">
              <Cpu className="h-3.5 w-3.5 text-indigo-600" />
              {overview?.llm_engine_label ?? '内置本地引擎'}
            </span>

            <RoleSwitcher
              currentUser={currentUser}
              accounts={accounts}
              onSwitchRole={handleSwitchRole}
              onLogin={handleLogin}
            />

            <button
              type="button"
              onClick={() => void handleRefreshInfra()}
              disabled={refreshingInfra}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshingInfra ? 'animate-spin' : ''}`} />
              刷新状态
            </button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-6">
          {errorMessage && (
            <div
              role="alert"
              className="mb-5 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
            >
              <span>{errorMessage}</span>
              <button
                type="button"
                onClick={() => void loadCoreDashboard()}
                className="rounded-md bg-white px-3 py-1 text-xs font-medium text-rose-700 ring-1 ring-inset ring-rose-200 hover:bg-rose-100"
              >
                重试连接
              </button>
            </div>
          )}

          {activeNav === 'overview' && (
            <OverviewPage
              overview={overview}
              infra={infra}
              summary={summary}
              pendingApprovals={pendingApprovals}
              loading={loading}
              onOpenWorkflow={handleOpenWorkflow}
              onNavigate={(nav) => setActiveNav(nav as NavKey)}
            />
          )}

          {activeNav === 'leasing' && (
            <LeasingWorkbenchPage
              currentUser={currentUser}
              initialThreadId={focusedThreadId}
              onDataChanged={() => void loadCoreDashboard()}
            />
          )}

          {activeNav === 'units' && (
            <UnitsPage onDataChanged={() => void loadCoreDashboard()} />
          )}

          {activeNav === 'policies' && (
            <PoliciesPage
              currentUser={currentUser}
              onDataChanged={() => void loadCoreDashboard()}
            />
          )}

          {activeNav === 'onboarding' && (
            <OnboardingKanbanPage onDataChanged={() => void loadCoreDashboard()} />
          )}

          {activeNav === 'tenants' && (
            <TenantsAlertsPage
              onOpenWorkflow={handleOpenWorkflow}
              onDataChanged={() => void loadCoreDashboard()}
            />
          )}

          {activeNav === 'tickets' && (
            <ServiceTicketsPage onDataChanged={() => void loadCoreDashboard()} />
          )}

          {activeNav === 'mcp' && <McpCenterPage />}

          {activeNav === 'settings' && (
            <SettingsPage
              currentUser={currentUser}
              onSettingsUpdated={() => void loadCoreDashboard()}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
