import { useEffect, useState } from 'react';
import { KeyRound, Lock, Plus, UserCog, X } from 'lucide-react';
import {
  createUserAccount,
  fetchAllUsers,
  fetchTenants,
  resetUserPassword,
  updateUserAccount,
} from '../api/client';
import type { Tenant, UserInfo } from '../types/domain';
import { useToast } from './ToastProvider';

interface UserManagementPanelProps {
  currentUser: UserInfo | null;
}

export function UserManagementPanel({ currentUser }: UserManagementPanelProps) {
  const { pushToast } = useToast();
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({
    username: '',
    password: '',
    display_name: '',
    role: 'leasing_manager',
    department: '招商运营部',
    tenant_id: '',
  });
  const [resetTarget, setResetTarget] = useState<UserInfo | null>(null);
  const [resetPwd, setResetPwd] = useState('');
  const [busy, setBusy] = useState(false);

  const isAdmin = currentUser?.role === 'park_admin';

  async function loadData() {
    if (!isAdmin) return;
    try {
      const [uList, tList] = await Promise.all([fetchAllUsers(), fetchTenants()]);
      setUsers(uList);
      setTenants(tList);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '加载账号列表失败', 'error');
    }
  }

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.username, isAdmin]);

  if (!isAdmin) {
    return (
      <div className="flex items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-800">
        <Lock className="h-5 w-5 shrink-0 text-amber-600" />
        仅园区总经理可执行企业员工与入驻企业账号管理操作。
      </div>
    );
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await createUserAccount({
        username: form.username.trim(),
        password: form.password,
        display_name: form.display_name.trim(),
        role: form.role,
        department: form.department.trim(),
        tenant_id: form.role === 'tenant_user' && form.tenant_id ? Number(form.tenant_id) : null,
      });
      setForm({
        username: '',
        password: '',
        display_name: '',
        role: 'leasing_manager',
        department: '招商运营部',
        tenant_id: '',
      });
      setShowCreate(false);
      pushToast('新账号已创建并启用');
      await loadData();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '创建账号失败', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleActive(u: UserInfo) {
    setBusy(true);
    try {
      await updateUserAccount(u.id, { is_active: !(u.is_active ?? true) });
      pushToast(`账号 ${u.display_name} 已${u.is_active ? '停用' : '重新启用'}`);
      await loadData();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '更新状态失败', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function handleConfirmReset(e: React.FormEvent) {
    e.preventDefault();
    if (!resetTarget || !resetPwd) return;
    setBusy(true);
    try {
      await resetUserPassword(resetTarget.id, resetPwd);
      pushToast(`账号 ${resetTarget.display_name} 的登录密码已重置`);
      setResetTarget(null);
      setResetPwd('');
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '重置密码失败', 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200/80 bg-white p-4 shadow-2xs">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <UserCog className="h-4 w-4 text-indigo-600" />
            组织成员与企业账号（共 {users.length} 个）
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            统一管理园区工作人员及入驻企业服务账号的权限与启停状态。
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <Plus className="h-3.5 w-3.5" />
          新增账号
        </button>
      </div>

      {showCreate && (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="grid grid-cols-1 gap-2.5 rounded-2xl border border-indigo-200 bg-indigo-50/40 p-4 md:grid-cols-6"
        >
          <input
            value={form.username}
            onChange={(e) => setForm((p) => ({ ...p, username: e.target.value }))}
            placeholder="登录账号"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            required
          />
          <input
            type="password"
            value={form.password}
            onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))}
            placeholder="初始密码（>=8位含字母数字）"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            required
          />
          <input
            value={form.display_name}
            onChange={(e) => setForm((p) => ({ ...p, display_name: e.target.value }))}
            placeholder="姓名 / 名称"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            required
          />
          <select
            value={form.role}
            onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
          >
            <option value="park_admin">园区总经理</option>
            <option value="leasing_manager">招商经理</option>
            <option value="ops_dispatcher">物业企服调度员</option>
            <option value="tenant_user">入驻企业租户</option>
          </select>
          {form.role === 'tenant_user' ? (
            <select
              value={form.tenant_id}
              onChange={(e) => setForm((p) => ({ ...p, tenant_id: e.target.value }))}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
              required
            >
              <option value="">选择绑定企业…</option>
              {tenants.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.company_name} ({t.unit_code})
                </option>
              ))}
            </select>
          ) : (
            <input
              value={form.department}
              onChange={(e) => setForm((p) => ({ ...p, department: e.target.value }))}
              placeholder="所属部门"
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-2 text-xs"
            />
          )}
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            确认创建
          </button>
        </form>
      )}

      <div className="overflow-x-auto rounded-2xl border border-slate-200/80 bg-white shadow-2xs">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-100 bg-slate-50/70 text-[11px] text-slate-500">
              <th className="px-5 py-2.5 font-medium">姓名与账号</th>
              <th className="px-5 py-2.5 font-medium">岗位角色</th>
              <th className="px-5 py-2.5 font-medium">所属部门</th>
              <th className="px-5 py-2.5 font-medium">账号状态</th>
              <th className="px-5 py-2.5 font-medium">操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => {
              const active = u.is_active ?? true;
              return (
                <tr key={u.id} className="hover:bg-slate-50/60">
                  <td className="px-5 py-3">
                    <div className="font-semibold text-slate-900">{u.display_name}</div>
                    <div className="font-mono text-[11px] text-slate-400">{u.username}</div>
                  </td>
                  <td className="px-5 py-3">
                    <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-medium text-indigo-700">
                      {u.role_label}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-slate-600">{u.department}</td>
                  <td className="px-5 py-3">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                        active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
                      }`}
                    >
                      {active ? '正常' : '已停用'}
                    </span>
                  </td>
                  <td className="px-5 py-3">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          setResetTarget(u);
                          setResetPwd('');
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] text-slate-700 hover:bg-slate-50"
                      >
                        <KeyRound className="h-3 w-3" />
                        重置密码
                      </button>
                      {u.id !== currentUser?.id && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleToggleActive(u)}
                          className={`rounded-lg px-2.5 py-1 text-[11px] font-medium ${
                            active
                              ? 'border border-rose-200 text-rose-600 hover:bg-rose-50'
                              : 'border border-emerald-200 text-emerald-700 hover:bg-emerald-50'
                          }`}
                        >
                          {active ? '停用' : '启用'}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* 精致重置密码模态框 */}
      {resetTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/35 p-4 backdrop-blur-xs">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                重置密码 · {resetTarget.display_name}
              </h3>
              <button
                type="button"
                onClick={() => setResetTarget(null)}
                className="rounded-md p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleConfirmReset(e)} className="mt-4 space-y-3">
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600">
                  新密码（至少 8 位且包含字母与数字）
                </label>
                <input
                  type="password"
                  value={resetPwd}
                  onChange={(e) => setResetPwd(e.target.value)}
                  className="w-full rounded-xl border border-slate-200 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none"
                  required
                />
              </div>
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setResetTarget(null)}
                  className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
                >
                  取消
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                >
                  确认重置
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
