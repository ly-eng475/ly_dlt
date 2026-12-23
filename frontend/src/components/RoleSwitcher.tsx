import { useState } from 'react';
import { ChevronDown, KeyRound, Lock, LogOut, Shield, UserCheck, X } from 'lucide-react';
import { changePassword } from '../api/client';
import type { UserInfo } from '../types/domain';

interface RoleSwitcherProps {
  currentUser: UserInfo | null;
  accounts: UserInfo[];
  devRoleSwitchEnabled: boolean;
  onSwitchRole: (role: string) => Promise<void>;
  onLogout: () => void;
}

const ROLE_BADGE_MAP: Record<string, string> = {
  park_admin: 'bg-indigo-50 text-indigo-700',
  leasing_manager: 'bg-sky-50 text-sky-700',
  ops_dispatcher: 'bg-emerald-50 text-emerald-700',
  tenant_user: 'bg-amber-50 text-amber-700',
};

export function RoleSwitcher({
  currentUser,
  accounts,
  devRoleSwitchEnabled,
  onSwitchRole,
  onLogout,
}: RoleSwitcherProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [pwdModalOpen, setPwdModalOpen] = useState(false);
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [pwdMsg, setPwdMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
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

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwdMsg(null);
    setBusy(true);
    try {
      const res = await changePassword(oldPassword, newPassword);
      setPwdMsg({ type: 'ok', text: res.message || '密码已更新' });
      setOldPassword('');
      setNewPassword('');
    } catch (err) {
      setPwdMsg({ type: 'err', text: err instanceof Error ? err.message : '修改密码失败' });
    } finally {
      setBusy(false);
    }
  }

  const isTenant = currentUser?.role === 'tenant_user';

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setMenuOpen((prev) => !prev)}
        disabled={busy}
        className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium shadow-sm transition-colors ${
          isTenant
            ? 'border-amber-200 bg-amber-50/70 text-amber-800 hover:bg-amber-50'
            : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
        }`}
      >
        {isTenant ? (
          <Lock className="h-3.5 w-3.5 text-amber-600" />
        ) : (
          <UserCheck className="h-3.5 w-3.5 text-indigo-600" />
        )}
        <span>
          {currentUser
            ? `${currentUser.role_label} · ${currentUser.display_name}`
            : '当前未登录'}
        </span>
        <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
      </button>

      {menuOpen && (
        <div className="absolute right-0 z-30 mt-2 w-72 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg">
          {devRoleSwitchEnabled && accounts.length > 0 && (
            <>
              <div className="px-2.5 py-1.5 text-[11px] font-semibold text-slate-400">
                开发态快捷切换角色（生产自动关闭）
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
                    <div className="min-w-0 pr-2">
                      <div className="flex items-center gap-1.5">
                        <span className="truncate">{acc.display_name}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                            ROLE_BADGE_MAP[acc.role] ?? 'bg-slate-100 text-slate-600'
                          }`}
                        >
                          {acc.role_label}
                        </span>
                      </div>
                      <div className="mt-0.5 truncate text-[11px] text-slate-400">
                        {acc.department}
                      </div>
                    </div>
                    {active && <Shield className="h-3.5 w-3.5 shrink-0 text-indigo-600" />}
                  </button>
                );
              })}
              <div className="my-1 border-t border-slate-100" />
            </>
          )}

          <button
            type="button"
            onClick={() => {
              setMenuOpen(false);
              setPwdMsg(null);
              setPwdModalOpen(true);
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-slate-600 hover:bg-slate-50"
          >
            <KeyRound className="h-3.5 w-3.5 text-slate-400" />
            修改个人登录密码
          </button>

          <button
            type="button"
            onClick={() => {
              setMenuOpen(false);
              onLogout();
            }}
            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs text-rose-600 hover:bg-rose-50"
          >
            <LogOut className="h-3.5 w-3.5" />
            安全退出登录
          </button>
        </div>
      )}

      {pwdModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/30 p-4 backdrop-blur-xs">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">修改个人登录密码</h3>
              <button
                type="button"
                onClick={() => setPwdModalOpen(false)}
                className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleChangePassword(e)} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">原密码</label>
                <input
                  type="password"
                  value={oldPassword}
                  onChange={(e) => setOldPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">
                  新密码（至少 8 位且含字母与数字）
                </label>
                <input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              {pwdMsg && (
                <p
                  className={`text-xs ${
                    pwdMsg.type === 'ok' ? 'text-emerald-700' : 'text-rose-600'
                  }`}
                >
                  {pwdMsg.text}
                </p>
              )}
              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-lg bg-indigo-600 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
              >
                确认修改密码
              </button>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
