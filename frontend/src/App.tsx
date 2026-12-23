import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BarChart3,
  BookOpen,
  Building2,
  ClipboardCheck,
  Compass,
  MessageSquareText,
  Settings2,
  Sparkles,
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
import { PoliciesPage } from './components/PoliciesPage';
import { RoleSwitcher } from './components/RoleSwitcher';
import { TicketsApprovalsPage } from './components/TicketsApprovalsPage';
import { ToastProvider } from './components/ToastProvider';
import type { AuthConfigResponse, UserInfo } from './types/domain';
import type { InfraHealthResponse, SystemOverviewResponse } from './types/system';

type NavTab = 'insight' | 'chat' | 'assets' | 'policies' | 'tickets' | 'settings';

interface NavItem {
  id: NavTab;
  label: string;
  icon: typeof Compass;
  hideForTenant?: boolean;
}

const ALL_NAV_ITEMS: NavItem[] = [
  { id: 'insight', label: '经营总览', icon: BarChart3, hideForTenant: true },
  { id: 'chat', label: '智能协同助手', icon: MessageSquareText },
  { id: 'assets', label: '空间与招商', icon: Building2 },
  { id: 'policies', label: '政策与知识库', icon: BookOpen },
  { id: 'tickets', label: '企业服务工单', icon: ClipboardCheck },
  { id: 'settings', label: '系统管理', icon: Settings2, hideForTenant: true },
];

function AppShell() {
  const [activeTab, setActiveTab] = useState<NavTab>('insight');
  const [authConfig, setAuthConfig] = useState<AuthConfigResponse | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [currentUser, setCurrentUser] = useState<UserInfo | null>(null);
  const [accounts, setAccounts] = useState<UserInfo[]>([]);
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [infra, setInfra] = useState<InfraHealthResponse | null>(null);
  const [jumpThreadId, setJumpThreadId] = useState<string | null>(null);

  const loadSystemMeta = useCallback(async () => {
    try {
      const [ov, inf] = await Promise.all([fetchSystemOverview(), fetchInfraHealth()]);
      setOverview(ov);
      setInfra(inf);
    } catch {
      // 静默忽略非关键元信息加载异常
    }
  }, []);

  const applyDefaultTabForUser = useCallback((user: UserInfo) => {
    setActiveTab(user.role === 'tenant_user' ? 'chat' : 'insight');
  }, []);

  useEffect(() => {
    async function bootstrap() {
      let cfg: AuthConfigResponse;
      try {
        cfg = await fetchAuthConfig();
      } catch {
        cfg = {
          app_name: '园区智营罗盘',
          park_name: '星河智谷产业园',
          app_env: 'development',
          dev_role_switch_enabled: true,
        };
      }
      setAuthConfig(cfg);

      if (cfg.dev_role_switch_enabled) {
        try {
          setAccounts(await fetchAccounts());
        } catch {
          setAccounts([]);
        }
      }

      const existingToken = getStoredToken();
      if (existingToken) {
        try {
          const me = await fetchMe();
          setCurrentUser(me);
          applyDefaultTabForUser(me);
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
  }, [applyDefaultTabForUser, loadSystemMeta]);

  async function handleSwitchRole(role: string) {
    const res = await switchRole(role);
    setStoredToken(res.access_token);
    setCurrentUser(res.user);
    applyDefaultTabForUser(res.user);
    await loadSystemMeta();
  }

  async function handleLogin(username: string, password: string) {
    const res = await loginWithPassword(username, password);
    setStoredToken(res.access_token);
    setCurrentUser(res.user);
    applyDefaultTabForUser(res.user);
    await loadSystemMeta();
  }

  function handleLogout() {
    setStoredToken(null);
    setCurrentUser(null);
  }

  function handleJumpToSession(threadId: string) {
    setJumpThreadId(threadId);
    setActiveTab('chat');
  }

  const visibleNavItems = useMemo(() => {
    const isTenant = currentUser?.role === 'tenant_user';
    return ALL_NAV_ITEMS.filter((item) => !(isTenant && item.hideForTenant));
  }, [currentUser?.role]);

  if (!authReady) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-xs text-slate-400">
        正在加载星河智谷智慧运营平台…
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

  const parkName = overview?.park_name ?? authConfig?.park_name ?? '星河智谷产业园';
  const currentNav = visibleNavItems.find((n) => n.id === activeTab) ?? visibleNavItems[0];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* 左侧精简业务侧边栏 */}
      <aside className="hidden w-60 shrink-0 flex-col border-r border-slate-200/80 bg-white lg:flex">
        <div className="flex items-center gap-2.5 border-b border-slate-100 px-5 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-2xs">
            <Compass className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <h1 className="truncate text-sm font-bold tracking-tight text-slate-900">
              园区智营罗盘
            </h1>
            <p className="truncate text-[11px] text-slate-400">{parkName}</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {visibleNavItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-left text-xs font-medium transition-colors ${
                  active
                    ? 'bg-indigo-50 font-semibold text-indigo-700'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                }`}
              >
                <Icon
                  className={`h-4 w-4 shrink-0 ${active ? 'text-indigo-600' : 'text-slate-400'}`}
                />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-100 p-4 text-[11px] text-slate-400">
          <div className="font-medium text-slate-600">{currentUser.department}</div>
          <div className="mt-0.5 text-[10px]">智慧园区运营管理系统</div>
        </div>
      </aside>

      {/* 右侧主内容区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex items-center justify-between gap-3 border-b border-slate-200/80 bg-white/95 px-6 py-3 backdrop-blur-xs">
          <div className="text-sm font-semibold text-slate-900">{currentNav?.label}</div>

          <div className="flex items-center gap-2.5">
            {activeTab !== 'chat' && (
              <button
                type="button"
                onClick={() => setActiveTab('chat')}
                className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50/70 px-3 py-1.5 text-xs font-medium text-indigo-700 transition-colors hover:bg-indigo-100"
              >
                <Sparkles className="h-3.5 w-3.5" />
                问问智能助手
              </button>
            )}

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
          {visibleNavItems.map((item) => (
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

        <main className="mx-auto w-full max-w-[1400px] flex-1 p-5 sm:p-6">
          {activeTab === 'insight' && (
            <InsightDashboardPage
              currentUser={currentUser}
              onJumpToSession={handleJumpToSession}
              onNavigate={(tab) => setActiveTab(tab as NavTab)}
            />
          )}
          {activeTab === 'chat' && (
            <ChatWorkbenchPage
              currentUser={currentUser}
              emergencyHotline={overview?.emergency_hotline ?? '022-88669119 / 119'}
              initialThreadId={jumpThreadId}
              onConsumeInitialThread={() => setJumpThreadId(null)}
              onDataChanged={() => void loadSystemMeta()}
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
          {activeTab === 'settings' && (
            <LogsSettingsPage
              currentUser={currentUser}
              infra={infra}
              overview={overview}
              onSettingsUpdated={() => void loadSystemMeta()}
            />
          )}
        </main>
      </div>
    </div>
  );
}

export function App() {
  return (
    <ToastProvider>
      <AppShell />
    </ToastProvider>
  );
}

export default App;
