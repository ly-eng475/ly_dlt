import { useState } from 'react';
import { ChevronDown, ChevronRight, KeyRound, LogOut, Shield, X } from 'lucide-react';
import { changePassword } from '../api/client';
import type { UserInfo } from '../types/domain';
import { useToast } from './ToastProvider';

interface RoleSwitcherProps {
  currentUser: UserInfo | null;
  accounts: UserInfo[];
  devRoleSwitchEnabled: boolean;
  onSwitchRole: (role: string) => Promise<void>;
  onLogout: () => void;
}

export function RoleSwitcher({
  currentUser,
  accounts,
  devRoleSwitchEnabled,
  onSwitchRole,
  onLogout,
}: RoleSwitcherProps) {
  const { pushToast } = useToast();
  const [menuOpen, setMenuOpen] = useState(false);
  const [devSwitchOpen, setDevSwitchOpen] = useState(false);
  const [pwdModalOpen, setPwdModalOpen] = useState(false);
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [pwdError, setPwdError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSelectRole(role: string) {
    setBusy(true);
    try {
      await onSwitchRole(role);
      setMenuOpen(false);
      setDevSwitchOpen(false);
    } finally {
      setBusy(false);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwdError(null);
    setBusy(true);
    try {
      const res = await changePassword(oldPassword, newPassword);
      setOldPassword('');
      setNewPassword('');
      setPwdModalOpen(false);
      pushToast(res.message || '登录密码已更新');
    } catch (err) {
      setPwdError(err instanceof Error ? err.message : '修改密码失败');
    } finally {
      setBusy(false);
    }
  }

  const avatarChar = (currentUser?.display_name ?? '用').slice(0, 1);

  return (
    <div className="relative">
      <button
        type="button"
        onClick={() => setMenuOpen((prev) => !prev)}
        disabled={busy}
        className="inline-flex items-center gap-2.5 rounded-xl border border-slate-200 bg-white px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-slate-50"
      >
        <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-indigo-600 text-[11px] font-semibold text-white">
          {avatarChar}
        </span>
        <div className="hidden leading-tight sm:block">
          <div className="font-semibold text-slate-800">{currentUser?.display_name ?? '用户'}</div>
          <div className="text-[10px] text-slate-400">{currentUser?.role_label ?? ''}</div>
        </div>
        <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
      </button>

      {menuOpen && (
        <div className="absolute right-0 z-30 mt-2 w-60 rounded-xl border border-slate-200 bg-white p-1.5 shadow-lg">
          <div className="border-b border-slate-100 px-3 py-2">
            <div className="text-xs font-semibold text-slate-900">{currentUser?.display_name}</div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              {currentUser?.department} · {currentUser?.role_label}
            </div>
          </div>

          <div className="py-1">
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                setPwdError(null);
                setPwdModalOpen(true);
              }}
              className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs text-slate-700 hover:bg-slate-50"
            >
              <KeyRound className="h-3.5 w-3.5 text-slate-400" />
              修改个人密码
            </button>

            {devRoleSwitchEnabled && accounts.length > 0 && (
              <div>
                <button
                  type="button"
                  onClick={() => setDevSwitchOpen((v) => !v)}
                  className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-xs text-slate-500 hover:bg-slate-50"
                >
                  <span>切换本地测试身份</span>
                  <ChevronRight
                    className={`h-3.5 w-3.5 transition-transform ${devSwitchOpen ? 'rotate-90' : ''}`}
                  />
                </button>
                {devSwitchOpen && (
                  <div className="mt-0.5 space-y-0.5 rounded-lg bg-slate-50 p-1">
                    {accounts.map((acc) => {
                      const active = currentUser?.role === acc.role;
                      return (
                        <button
                          key={acc.username}
                          type="button"
                          onClick={() => void handleSelectRole(acc.role)}
                          className={`flex w-full items-center justify-between rounded-md px-2.5 py-1.5 text-left text-[11px] ${
                            active
                              ? 'bg-indigo-50 font-semibold text-indigo-700'
                              : 'text-slate-600 hover:bg-white'
                          }`}
                        >
                          <span className="truncate">
                            {acc.role_label} · {acc.display_name}
                          </span>
                          {active && <Shield className="h-3 w-3 shrink-0 text-indigo-600" />}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="border-t border-slate-100 pt-1">
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false);
                onLogout();
              }}
              className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-xs text-rose-600 hover:bg-rose-50"
            >
              <LogOut className="h-3.5 w-3.5" />
              退出登录
            </button>
          </div>
        </div>
      )}

      {pwdModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-xs">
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
                <label className="mb-1 block text-xs font-medium text-slate-600">当前原密码</label>
                <input
                  type="password"
                  value={oldPassword}
                  onChange={(e) => setOldPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">
                  新密码（至少 8 位且包含字母与数字）
                </label>
                <input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              {pwdError && <p className="text-xs text-rose-600">{pwdError}</p>}
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setPwdModalOpen(false)}
                  className="rounded-lg border border-slate-200 px-3.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  保存新密码
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
