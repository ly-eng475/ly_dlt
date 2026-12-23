import { useState } from 'react';
import {
  Building2,
  ChevronDown,
  ChevronUp,
  Compass,
  FileCheck2,
  Lock,
  ShieldCheck,
  Sparkles,
  UserCheck,
} from 'lucide-react';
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
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showDevQuick, setShowDevQuick] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await onLogin(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : '账号或密码不正确，请重新输入');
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
      setError(err instanceof Error ? err.message : '登录失败');
    } finally {
      setBusy(false);
    }
  }

  const parkName = authConfig?.park_name ?? '星河智谷产业园';

  return (
    <div className="grid min-h-screen bg-slate-50 lg:grid-cols-12">
      {/* 左侧品牌视觉展示区 */}
      <div className="relative hidden flex-col justify-between overflow-hidden bg-slate-900 p-12 text-white lg:col-span-6 lg:flex">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top_right,_rgba(79,70,229,0.28),_transparent_55%),radial-gradient(circle_at_bottom_left,_rgba(14,165,233,0.18),_transparent_50%)]" />

        <div className="relative flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm">
            <Compass className="h-5 w-5" />
          </div>
          <div>
            <div className="text-base font-bold tracking-tight">园区智营罗盘</div>
            <div className="text-xs text-slate-400">{parkName} · 智慧运营平台</div>
          </div>
        </div>

        <div className="relative max-w-lg space-y-6">
          <h2 className="text-3xl font-bold leading-snug tracking-tight text-white">
            连接资产、招商与企业服务的
            <br />
            一体化园区数字运营中枢
          </h2>
          <p className="text-sm leading-relaxed text-slate-300">
            专为园区经营管理层、产业招商团队及物业企服调度中心打造，整合实时经营看板、空间去化决策、现行政策检索与在园企业服务工单闭环。
          </p>

          <div className="grid grid-cols-1 gap-3 pt-2 sm:grid-cols-3">
            {[
              { icon: Building2, title: '资产与招商协同', desc: '全楼宇空置监测与智能选址测算' },
              { icon: FileCheck2, title: '政策与企服闭环', desc: '现行扶持条款精准检索与工单流转' },
              { icon: Sparkles, title: '智能协同助手', desc: '自然语言查数、拟单与分级核准' },
            ].map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="rounded-xl border border-white/10 bg-white/5 p-3.5 backdrop-blur-xs"
                >
                  <Icon className="h-4 w-4 text-indigo-400" />
                  <div className="mt-2 text-xs font-semibold text-white">{feat.title}</div>
                  <div className="mt-0.5 text-[11px] leading-relaxed text-slate-400">
                    {feat.desc}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="relative flex items-center justify-between text-xs text-slate-400">
          <span>© 2026 {parkName}运营管理中心</span>
          <span>数据分级隔离 · 全流程操作留痕</span>
        </div>
      </div>

      {/* 右侧纯净商务登录表单 */}
      <div className="flex flex-col items-center justify-center px-6 py-12 lg:col-span-6">
        <div className="w-full max-w-[380px] space-y-6">
          <div className="flex items-center gap-2.5 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white">
              <Compass className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-900">园区智营罗盘</div>
              <div className="text-[11px] text-slate-500">{parkName}</div>
            </div>
          </div>

          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">欢迎登录</h1>
            <p className="mt-1 text-xs text-slate-500">
              仅限园区内部运营工作人员使用，请输入您的工作账号与密码
            </p>
          </div>

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">账号</label>
              <input
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="请输入登录账号"
                autoComplete="username"
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition-colors focus:border-indigo-500 focus:outline-none"
                required
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">密码</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="请输入登录密码"
                autoComplete="current-password"
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-2xs transition-colors focus:border-indigo-500 focus:outline-none"
                required
              />
            </div>

            {error && (
              <div className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-indigo-600 py-2.5 text-sm font-semibold text-white shadow-xs transition-colors hover:bg-indigo-700 disabled:opacity-60"
            >
              <ShieldCheck className="h-4 w-4" />
              {busy ? '正在验证身份…' : '登录系统'}
            </button>
          </form>

          {/* 仅本地开发环境提供默认收起的低调折叠入口，生产环境自动完全隐藏 */}
          {authConfig?.dev_role_switch_enabled && devAccounts.length > 0 && (
            <div className="pt-2">
              <button
                type="button"
                onClick={() => setShowDevQuick((v) => !v)}
                className="flex w-full items-center justify-center gap-1 text-[11px] text-slate-400 transition-colors hover:text-slate-600"
              >
                <span>开发者快捷登录</span>
                {showDevQuick ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
              </button>

              {showDevQuick && (
                <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl border border-slate-200 bg-white p-2.5 shadow-2xs">
                  {devAccounts.map((acc) => (
                    <button
                      key={acc.username}
                      type="button"
                      disabled={busy}
                      onClick={() => void handleQuickEnter(acc.role)}
                      className="flex items-center gap-2 rounded-lg border border-slate-100 bg-slate-50/80 px-2.5 py-2 text-left text-xs transition-colors hover:border-indigo-200 hover:bg-indigo-50/70"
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
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
