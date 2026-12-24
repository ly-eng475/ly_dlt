import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BarChart3,
  BookOpen,
  Building2,
  ClipboardCheck,
  Compass,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  Settings2,
  Sparkles,
} from 'lucide-react';
import {
  fetchAccounts,
  fetchAuthConfig,
  fetchInfraHealth,
  fetchMe,
  fetchPendingApprovals,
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
  group: 'core' | 'business' | 'governance';
  icon: typeof Compass;
}

const NAV_GROUPS: { id: NavItem['group']; label: string }[] = [
  { id: 'core', label: '运营中枢' },
  { id: 'business', label: '业务台账' },
  { id: 'governance', label: '系统管理' },
];

const ALL_NAV_ITEMS: NavItem[] = [
  { id: 'insight', label: '经营总览', group: 'core', icon: BarChart3 },
  { id: 'chat', label: '智能协同助手', group: 'core', icon: MessageSquareText },
  { id: 'assets', label: '空间与招商', group: 'business', icon: Building2 },
  { id: 'policies', label: '政策与知识库', group: 'business', icon: BookOpen },
  { id: 'tickets', label: '企业服务工单', group: 'business', icon: ClipboardCheck },
  { id: 'settings', label: '系统管理', group: 'governance', icon: Settings2 },
];

function AppShell() {
  const [activeTab, setActiveTab] = useState<NavTab>('insight');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [authConfig, setAuthConfig] = useState<AuthConfigResponse | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [currentUser, setCurrentUser] = useState<UserInfo | null>(null);
  const [accounts, setAccounts] = useState<UserInfo[]>([]);
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [infra, setInfra] = useState<InfraHealthResponse | null>(null);
  const [pendingCount, setPendingCount] = useState(0);
  const [jumpThreadId, setJumpThreadId] = useState<string | null>(null);

  const loadSystemMeta = useCallback(async () => {
    try {
      const [ov, inf, pend] = await Promise.all([
        fetchSystemOverview(),
        fetchInfraHealth(),
        fetchPendingApprovals().catch(() => []),
      ]);
      setOverview(ov);
      setInfra(inf);
      setPendingCount(Array.isArray(pend) ? pend.length : 0);
    } catch {
      // 静默忽略非关键元信息加载异常
    }
  }, []);

  const applyDefaultTabForUser = useCallback(() => {
    setActiveTab('insight');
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
          applyDefaultTabForUser();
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
    applyDefaultTabForUser();
    await loadSystemMeta();
  }

  async function handleLogin(username: string, password: string) {
    const res = await loginWithPassword(username, password);
    setStoredToken(res.access_token);
    setCurrentUser(res.user);
    applyDefaultTabForUser();
    await loadSystemMeta();
  }

  function handleLogout() {
    setStoredToken(null);
    setCurrentUser(null);
    setPendingCount(0);
  }

  function handleJumpToSession(threadId: string) {
    setJumpThreadId(threadId);
    setActiveTab('chat');
  }

  const visibleNavItems = useMemo(() => ALL_NAV_ITEMS, []);

  if (!authReady) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-[#F4F6F9]">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#0B1120] text-white shadow-sm">
          <Compass className="h-5 w-5 animate-spin" style={{ animationDuration: '3s' }} />
        </div>
        <div className="text-xs font-medium text-slate-500">正在加载园区智慧运营平台…</div>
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
    <div className="flex min-h-screen bg-[#F4F6F9] text-slate-900">
      {/* 左侧可折叠深墨灰分组侧边栏 */}
      <aside
        className={`hidden shrink-0 flex-col border-r border-slate-800/80 bg-[#0B1120] text-slate-300 transition-[width] duration-200 ease-out lg:flex ${
          sidebarCollapsed ? 'w-[68px]' : 'w-[232px]'
        }`}
      >
        {/* 品牌头部 */}
        <div
          className={`flex h-14 items-center border-b border-white/[0.06] ${
            sidebarCollapsed ? 'justify-center px-2' : 'justify-between px-4'
          }`}
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#1E40AF] text-white shadow-[0_2px_8px_rgba(30,64,175,0.45)]">
              <Compass className="h-4 w-4" />
            </div>
            {!sidebarCollapsed && (
              <div className="min-w-0">
                <h1 className="truncate text-[13.5px] font-semibold tracking-tight text-white">
                  园区智营罗盘
                </h1>
                <p className="truncate text-[10.5px] text-slate-400">{parkName}</p>
              </div>
            )}
          </div>
          {!sidebarCollapsed && (
            <button
              type="button"
              title="收起导航栏"
              aria-label="收起导航栏"
              onClick={() => setSidebarCollapsed(true)}
              className="rounded-md p-1 text-slate-500 transition-colors hover:bg-white/[0.06] hover:text-slate-200"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* 分组导航 */}
        <nav className="flex-1 space-y-5 overflow-y-auto px-2.5 py-4">
          {NAV_GROUPS.map((group) => {
            const items = visibleNavItems.filter((item) => item.group === group.id);
            if (items.length === 0) return null;
            return (
              <div key={group.id}>
                {!sidebarCollapsed ? (
                  <div className="mb-1.5 px-2.5 text-[10.5px] font-medium tracking-wider text-slate-500">
                    {group.label}
                  </div>
                ) : (
                  <div className="mx-2 mb-2 border-t border-white/[0.06] first:hidden" />
                )}
                <div className="space-y-0.5">
                  {items.map((item) => {
                    const Icon = item.icon;
                    const active = activeTab === item.id;
                    const showBadge = item.id === 'tickets' && pendingCount > 0;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        title={sidebarCollapsed ? item.label : undefined}
                        onClick={() => setActiveTab(item.id)}
                        className={`group relative flex w-full items-center rounded-lg text-left text-[13px] transition-all duration-150 ${
                          sidebarCollapsed
                            ? 'justify-center px-0 py-2.5'
                            : 'gap-2.5 px-3 py-2'
                        } ${
                          active
                            ? 'bg-blue-500/[0.16] font-medium text-white'
                            : 'text-slate-400 hover:bg-white/[0.05] hover:text-slate-100'
                        }`}
                      >
                        {active && (
                          <span className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-blue-400" />
                        )}
                        <Icon
                          className={`h-[17px] w-[17px] shrink-0 transition-colors ${
                            active ? 'text-blue-400' : 'text-slate-500 group-hover:text-slate-300'
                          }`}
                        />
                        {!sidebarCollapsed && <span className="flex-1 truncate">{item.label}</span>}
                        {!sidebarCollapsed && showBadge && (
                          <span className="park-num rounded-full bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                            {pendingCount}
                          </span>
                        )}
                        {sidebarCollapsed && showBadge && (
                          <span className="absolute right-2.5 top-2 h-1.5 w-1.5 rounded-full bg-amber-400" />
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        {/* 底部部门信息与展开按钮 */}
        <div className="border-t border-white/[0.06] p-3">
          {sidebarCollapsed ? (
            <button
              type="button"
              title="展开导航栏"
              aria-label="展开导航栏"
              onClick={() => setSidebarCollapsed(false)}
              className="flex w-full items-center justify-center rounded-lg py-2 text-slate-400 transition-colors hover:bg-white/[0.06] hover:text-white"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          ) : (
            <div className="rounded-lg bg-white/[0.04] px-3 py-2.5">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_6px_rgba(52,211,153,0.6)]" />
                <span className="truncate text-xs font-medium text-slate-200">
                  {currentUser.department}
                </span>
              </div>
              <div className="mt-1 text-[10.5px] text-slate-500">
                内部运营专网 · {currentUser.role_label}
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* 右侧主内容区 */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* 极简薄顶栏 */}
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-3 border-b border-slate-200/80 bg-white/90 px-5 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-2 text-xs">
            <span className="hidden text-slate-400 sm:inline">{parkName}</span>
            <span className="hidden text-slate-300 sm:inline">/</span>
            <span className="truncate text-[14px] font-semibold tracking-tight text-slate-900">
              {currentNav?.label}
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            {pendingCount > 0 && activeTab !== 'tickets' && (
              <button
                type="button"
                onClick={() => setActiveTab('tickets')}
                className="hidden items-center gap-1.5 rounded-lg border border-amber-200/90 bg-amber-50/80 px-2.5 py-1.5 text-xs font-medium text-amber-800 transition-colors hover:bg-amber-100/80 sm:inline-flex"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                <span>待核准</span>
                <span className="park-num font-semibold">{pendingCount}</span>
              </button>
            )}

            {activeTab !== 'chat' && (
              <button
                type="button"
                onClick={() => setActiveTab('chat')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-blue-200/90 bg-blue-50/70 px-3 py-1.5 text-xs font-medium text-[#1E40AF] transition-all hover:border-blue-300 hover:bg-blue-100/70"
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>智能协同助手</span>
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
        <div className="flex gap-1.5 overflow-x-auto border-b border-slate-200/80 bg-[#0B1120] px-4 py-2 lg:hidden">
          {visibleNavItems.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                activeTab === item.id
                  ? 'bg-[#1E40AF] text-white'
                  : 'text-slate-400 hover:bg-white/[0.06] hover:text-white'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <main className="mx-auto w-full max-w-[1440px] flex-1 p-5 sm:p-6">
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
