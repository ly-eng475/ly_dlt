import { useState } from 'react';
import { Compass, KeyRound, Lock, ShieldCheck, UserCheck } from 'lucide-react';
import type { AuthConfigResponse, UserInfo } from '../types/domain';

interface LoginPageProps {
  authConfig: AuthConfigResponse | null;
  devAccounts: UserInfo[];
  onLogin: (username: string, password: string) => Promise<void>;
  onSwitchRole: (role: string) => Promise<void>;
}

export function LoginPage({
  authConfig,
  devAccounts,
  onLogin,
  onSwitchRole,
}: LoginPageProps) {
  const [username, setUsername] = useState('wang_director');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await onLogin(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : '登录失败，请核对账号与密码');
    } finally {
      setBusy(false);
    }
  }

  async function handleQuickEnter(role: string) {
    setError(null);
    setBusy(true);
    try {
      await onSwitchRole(role);
    } catch (err) {
      setError(err instanceof Error ? err.message : '快捷登录失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-600 text-white shadow-sm">
            <Compass className="h-6 w-6" />
          </div>
          <h1 className="mt-3 text-xl font-bold tracking-tight text-slate-900">
            园区智营罗盘（ParkOps Agent）
          </h1>
          <p className="mt-1 text-xs text-slate-500">
            {authConfig?.park_name ?? '星河智谷产业园'} · 企业级 AI 智慧运营与服务协同平台
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-slate-900">
              <KeyRound className="h-4 w-4 text-indigo-600" />
              账号密码登录
            </h2>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                authConfig?.app_env === 'production'
                  ? 'bg-emerald-50 text-emerald-700'
                  : 'bg-indigo-50 text-indigo-700'
              }`}
            >
              {authConfig?.app_env === 'production' ? '生产认证模式' : '开发运行模式'}
            </span>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">登录账号</label>
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入工作人员或企业租户账号"
                autoComplete="username"
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
                required
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">登录密码</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="请输入登录密码"
                autoComplete="current-password"
                className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
                required
              />
            </div>

            {error && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 py-2.5 text-xs font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700 disabled:opacity-60"
            >
              <ShieldCheck className="h-4 w-4" />
              {busy ? '正在验证身份…' : '安全登录工作台'}
            </button>
          </form>

          {authConfig?.dev_role_switch_enabled && devAccounts.length > 0 && (
            <div className="mt-5 border-t border-slate-100 pt-4">
              <div className="mb-2.5 flex items-center justify-between text-[11px] text-slate-500">
                <span className="font-medium">本地开发快捷角色入口（生产环境自动关闭）</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                {devAccounts.map((acc) => (
                  <button
                    key={acc.username}
                    type="button"
                    disabled={busy}
                    onClick={() => void handleQuickEnter(acc.role)}
                    className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50/70 px-2.5 py-2 text-left text-xs transition-colors hover:border-indigo-300 hover:bg-indigo-50/60"
                  >
                    {acc.role === 'tenant_user' ? (
                      <Lock className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                    ) : (
                      <UserCheck className="h-3.5 w-3.5 shrink-0 text-indigo-600" />
                    )}
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-slate-800">{acc.role_label}</div>
                      <div className="truncate text-[10px] text-slate-400">{acc.display_name}</div>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        <p className="text-center text-[11px] text-slate-400">
          全接口强制 JWT 鉴权 · PBKDF2 密码哈希 · 四角色服务端硬隔离
        </p>
      </div>
    </div>
  );
}
