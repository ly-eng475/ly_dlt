import { useState } from 'react';
import {
  ArrowRight,
  Building2,
  ChevronDown,
  ChevronUp,
  Compass,
  FileCheck2,
  KeyRound,
  ShieldCheck,
  Sparkles,
  User,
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
    <div className="grid min-h-screen bg-[#F4F6F9] lg:grid-cols-12">
      {/* 左侧深墨蓝建筑网格品牌区 */}
      <div className="park-arch-grid relative hidden flex-col justify-between overflow-hidden bg-[#0B1120] p-12 text-white lg:col-span-6 lg:flex xl:col-span-7">
        {/* 克制的深海蓝与暖琥珀环境微光 */}
        <div
          className="pointer-events-none absolute inset-0"
          style={{
            background:
              'radial-gradient(620px circle at 85% 12%, rgba(30, 64, 175, 0.34), transparent 60%), radial-gradient(460px circle at 10% 92%, rgba(217, 119, 6, 0.14), transparent 55%)',
          }}
        />

        {/* 顶部品牌标识 */}
        <div className="relative flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#1E40AF] text-white shadow-[0_4px_14px_rgba(30,64,175,0.45)]">
              <Compass className="h-5 w-5" />
            </div>
            <div>
              <div className="text-[15px] font-semibold tracking-tight text-white">园区智营罗盘</div>
              <div className="text-xs text-slate-400">{parkName} · 内部智慧运营平台</div>
            </div>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.04] px-3 py-1 text-[11px] font-medium text-slate-300">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            内部运营专网
          </span>
        </div>

        {/* 中部核心价值主张 */}
        <div className="relative my-auto max-w-xl space-y-7 py-10">
          <div className="space-y-3.5">
            <div className="inline-flex items-center gap-2 rounded-md border border-blue-400/20 bg-blue-500/10 px-2.5 py-1 text-[11px] font-medium text-blue-300">
              <span>PARKOPS INTELLIGENCE WORKSPACE</span>
            </div>
            <h2 className="text-[34px] font-semibold leading-[1.24] tracking-tight text-white">
              以实时资产数据与智能协同
              <br />
              驱动产业园区精细化运营
            </h2>
            <p className="max-w-lg text-[14px] leading-relaxed text-slate-400">
              面向园区经营管理层、产业招商团队与物业企服调度中心，统一整合楼宇去化态势、空置选址测算、现行政策检索与企业服务工单闭环。
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-3">
            {[
              {
                icon: Building2,
                tag: '资产去化',
                title: '空间与招商协同',
                desc: '实时监测楼宇空置周期与智能选址报价',
              },
              {
                icon: FileCheck2,
                tag: '合规追溯',
                title: '政策与工单闭环',
                desc: '现行扶持条款精准检索与分级派单留痕',
              },
              {
                icon: Sparkles,
                tag: '人机协同',
                title: '智能协同助手',
                desc: '自然语言查数、拟单与关键写操作核准',
              },
            ].map((feat) => {
              const Icon = feat.icon;
              return (
                <div
                  key={feat.title}
                  className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4 backdrop-blur-xs transition-colors hover:border-white/15 hover:bg-white/[0.05]"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-500/15 text-blue-300">
                      <Icon className="h-4 w-4" />
                    </div>
                    <span className="text-[10px] font-medium text-slate-500">{feat.tag}</span>
                  </div>
                  <div className="mt-3 text-[13px] font-semibold text-slate-100">{feat.title}</div>
                  <div className="mt-1 text-[11.5px] leading-relaxed text-slate-400">
                    {feat.desc}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* 底部版权与安全基线 */}
        <div className="relative flex items-center justify-between border-t border-white/[0.08] pt-5 text-[11.5px] text-slate-500">
          <span>© 2026 {parkName}运营管理中心</span>
          <div className="flex items-center gap-4">
            <span>岗位权限硬隔离</span>
            <span>·</span>
            <span>全流程审计留痕</span>
          </div>
        </div>
      </div>

      {/* 右侧纯净商务登录卡片区 */}
      <div className="flex flex-col items-center justify-center px-6 py-12 lg:col-span-6 xl:col-span-5">
        <div className="w-full max-w-[400px]">
          {/* 移动端品牌标识 */}
          <div className="mb-7 flex items-center gap-2.5 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#1E40AF] text-white">
              <Compass className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold text-slate-900">园区智营罗盘</div>
              <div className="text-[11px] text-slate-500">{parkName}</div>
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200/90 bg-white p-8 shadow-[0_8px_30px_rgba(15,23,42,0.06)]">
            <div className="mb-6">
              <h1 className="text-[22px] font-semibold tracking-tight text-slate-900">欢迎登录</h1>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
                仅限园区内部运营工作人员使用，请输入您的工作账号与密码
              </p>
            </div>

            <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">工作账号</label>
                <div className="relative">
                  <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    placeholder="请输入登录账号"
                    autoComplete="username"
                    className="park-input w-full py-2.5 pl-9 pr-3.5 text-sm"
                    required
                  />
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">登录密码</label>
                <div className="relative">
                  <KeyRound className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="请输入登录密码"
                    autoComplete="current-password"
                    className="park-input w-full py-2.5 pl-9 pr-3.5 text-sm"
                    required
                  />
                </div>
              </div>

              {error && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="park-btn-primary mt-1 w-full py-2.5 text-sm"
              >
                <ShieldCheck className="h-4 w-4" />
                <span>{busy ? '正在验证身份…' : '登录系统'}</span>
                {!busy && <ArrowRight className="h-4 w-4 opacity-80" />}
              </button>
            </form>

            {/* 仅本地开发环境提供默认收起的低调折叠入口，生产环境自动隐藏 */}
            {authConfig?.dev_role_switch_enabled && devAccounts.length > 0 && (
              <div className="mt-6 border-t border-slate-100 pt-4">
                <button
                  type="button"
                  onClick={() => setShowDevQuick((v) => !v)}
                  className="flex w-full items-center justify-center gap-1 text-[11.5px] font-medium text-slate-400 transition-colors hover:text-slate-600"
                >
                  <span>开发者快捷登录</span>
                  {showDevQuick ? (
                    <ChevronUp className="h-3.5 w-3.5" />
                  ) : (
                    <ChevronDown className="h-3.5 w-3.5" />
                  )}
                </button>

                {showDevQuick && (
                  <div className="mt-3 space-y-1.5">
                    {devAccounts.map((acc) => (
                      <button
                        key={acc.username}
                        type="button"
                        disabled={busy}
                        onClick={() => void handleQuickEnter(acc.role)}
                        className="flex w-full items-center justify-between rounded-lg border border-slate-200/80 bg-slate-50/70 px-3 py-2 text-left text-xs transition-all hover:border-blue-300 hover:bg-blue-50/60"
                      >
                        <div className="flex min-w-0 items-center gap-2.5">
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-blue-100/80 text-[#1E40AF]">
                            <UserCheck className="h-3.5 w-3.5" />
                          </span>
                          <div className="min-w-0">
                            <div className="truncate font-semibold text-slate-800">
                              {acc.role_label}
                            </div>
                            <div className="truncate text-[10.5px] text-slate-500">
                              {acc.display_name} · {acc.department}
                            </div>
                          </div>
                        </div>
                        <ArrowRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
