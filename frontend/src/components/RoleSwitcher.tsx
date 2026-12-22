import { useState } from 'react';
import { ChevronDown, KeyRound, Shield, UserCheck, X } from 'lucide-react';
import type { UserInfo } from '../types/domain';

interface RoleSwitcherProps {
  currentUser: UserInfo | null;
  accounts: UserInfo[];
  onSwitchRole: (role: string) => Promise<void>;
  onLogin: (username: string, password: string) => Promise<void>;
}

export function RoleSwitcher({
  currentUser,
  accounts,
  onSwitchRole,
  onLogin,
}: RoleSwitcherProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [loginModalOpen, setLoginModalOpen] = useState(false);
  const [username, setUsername] = useState('chen_leasing');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSelectRole(role: string) {
    setBusy(true);
    try {
      await onSwitchRole(role);
      setMenuOpen(false);
    } finally {
      setBusy(false);
    }
  }

  async function handleLoginSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoginError(null);
    setBusy(true);
    try {
      await onLogin(username, password);
      setPassword('');
      setLoginModalOpen(false);
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : '登录失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setMenuOpen((prev) => !prev)}
        disabled={busy}
        className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-sm transition-colors hover:bg-slate-50"
      >
        <UserCheck className="h-3.5 w-3.5 text-indigo-600" />
        <span>
          {currentUser
            ? `${currentUser.role_label} · ${currentUser.display_name}`
            : '选择工作角色'}
        </span>
        <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
      </button>

      {menuOpen && (
        <div className="absolute right-0 z-30 mt-2 w-64 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg">
          <div className="px-2.5 py-1.5 text-[11px] font-semibold text-slate-400">
            快速切换工作角色（JWT RBAC）
          </div>
          {accounts.map((acc) => {
            const active = currentUser?.role === acc.role;
            return (
              <button
                key={acc.username}
                type="button"
                onClick={() => void handleSelectRole(acc.role)}
                className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${
                  active
                    ? 'bg-indigo-50 font-medium text-indigo-700'
                    : 'text-slate-700 hover:bg-slate-50'
                }`}
              >
                <div>
                  <div>
                    {acc.role_label} · {acc.display_name}
                  </div>
                  <div className="text-[11px] text-slate-400">{acc.department}</div>
                </div>
                {active && <Shield className="h-3.5 w-3.5 text-indigo-600" />}
              </button>
            );
          })}

          <div className="mt-1 border-t border-slate-100 pt-1">
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                setLoginModalOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-slate-600 hover:bg-slate-50"
            >
              <KeyRound className="h-3.5 w-3.5 text-slate-400" />
              使用账号密码重新登录
            </button>
          </div>
        </div>
      )}

      {loginModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/30 p-4 backdrop-blur-xs">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">园区工作人员账号登录</h3>
              <button
                type="button"
                onClick={() => setLoginModalOpen(false)}
                className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleLoginSubmit(e)} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">用户名</label>
                <input
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">密码</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="请输入工作人员密码"
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              {loginError && <p className="text-xs text-rose-600">{loginError}</p>}
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-lg bg-indigo-600 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                登录并获取令牌
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
