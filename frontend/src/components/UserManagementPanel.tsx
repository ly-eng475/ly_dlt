import { useEffect, useState } from 'react';
import { KeyRound, Lock, Plus, ShieldCheck, UserCog } from 'lucide-react';
import {
  createUserAccount,
  fetchAllUsers,
  fetchTenants,
  resetUserPassword,
  updateUserAccount,
} from '../api/client';
import type { Tenant, UserInfo } from '../types/domain';

interface UserManagementPanelProps {
  currentUser: UserInfo | null;
}

export function UserManagementPanel({ currentUser }: UserManagementPanelProps) {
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
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isAdmin = currentUser?.role === 'park_admin';

  async function loadData() {
    if (!isAdmin) return;
    try {
      const [uList, tList] = await Promise.all([fetchAllUsers(), fetchTenants()]);
      setUsers(uList);
      setTenants(tList);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '加载账号列表失败');
    }
  }

  useEffect(() => {
    void loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.username, isAdmin]);

  if (!isAdmin) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-800">
        <Lock className="h-5 w-5 shrink-0 text-amber-600" />
        仅园区总经理（park_admin）可执行企业员工与租户账号管理操作。
      </div>
    );
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrorMsg(null);
    setFeedback(null);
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
      setFeedback('新账号已创建并写入审计日志。');
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '创建账号失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleActive(u: UserInfo) {
    setBusy(true);
    setErrorMsg(null);
    try {
      await updateUserAccount(u.id, { is_active: !(u.is_active ?? true) });
      setFeedback(`已更新账号 ${u.username} 启停状态。`);
      await loadData();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '更新状态失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleResetPassword(u: UserInfo) {
    const pwd = window.prompt(`为账号 ${u.username} 设置新密码（至少 8 位且含字母与数字）：`);
    if (!pwd) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      await resetUserPassword(u.id, pwd);
      setFeedback(`账号 ${u.username} 密码已重置。`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '重置密码失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <UserCog className="h-4 w-4 text-indigo-600" />
            企业员工与入驻企业租户账号管理（共 {users.length} 个账号）
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            支持新增工作人员/企业租户账号、绑定租户隔离范围、启停用及密码重置，全过程留痕审计账本。
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <Plus className="h-3.5 w-3.5" />
          新增账号
        </button>
      </div>

      {feedback && (
        <div className="flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          <ShieldCheck className="h-4 w-4" />
          {feedback}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {errorMsg}
        </div>
      )}

      {showCreate && (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="grid grid-cols-1 gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 md:grid-cols-6"
        >
          <input
            value={form.username}
            onChange={(e) => setForm((p) => ({ ...p, username: e.target.value }))}
            placeholder="登录名（字母数字下划线）"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            type="password"
            value={form.password}
            onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))}
            placeholder="初始密码（>=8位含字母数字）"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            value={form.display_name}
            onChange={(e) => setForm((p) => ({ ...p, display_name: e.target.value }))}
            placeholder="姓名 / 显示名"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <select
            value={form.role}
            onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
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
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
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
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            />
          )}
          <button
            type="submit"
            disabled={busy}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            确认创建
          </button>
        </form>
      )}

      <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
              <th className="px-4 py-2.5 font-medium">登录名 / 姓名</th>
              <th className="px-4 py-2.5 font-medium">RBAC 角色</th>
              <th className="px-4 py-2.5 font-medium">所属部门 / 租户绑定</th>
              <th className="px-4 py-2.5 font-medium">状态</th>
              <th className="px-4 py-2.5 font-medium">管理操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => {
              const active = u.is_active ?? true;
              return (
                <tr key={u.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5">
                    <div className="font-semibold text-slate-900">{u.display_name}</div>
                    <div className="font-mono text-[11px] text-slate-400">{u.username}</div>
                  </td>
                  <td className="px-4 py-2.5">
                    <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                      {u.role_label}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-slate-600">
                    {u.department}
                    {u.tenant_id ? ` · 租户ID #${u.tenant_id}` : ''}
                  </td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        active ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-200 text-slate-600'
                      }`}
                    >
                      {active ? '正常启用' : '已停用'}
                    </span>
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleResetPassword(u)}
                        className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] text-slate-700 hover:bg-slate-50"
                      >
                        <KeyRound className="h-3 w-3" />
                        重置密码
                      </button>
                      {u.id !== currentUser?.id && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleToggleActive(u)}
                          className={`rounded px-2 py-1 text-[11px] font-medium ${
                            active
                              ? 'border border-rose-200 text-rose-700 hover:bg-rose-50'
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
    </div>
  );
}
