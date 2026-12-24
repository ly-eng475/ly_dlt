import { useEffect, useState } from 'react';
import { KeyRound, Lock, Plus, UserCog, X } from 'lucide-react';
import {
  createUserAccount,
  fetchAllUsers,
  resetUserPassword,
  updateUserAccount,
} from '../api/client';
import type { UserInfo } from '../types/domain';
import { useToast } from './ToastProvider';

interface UserManagementPanelProps {
  currentUser: UserInfo | null;
}

export function UserManagementPanel({ currentUser }: UserManagementPanelProps) {
  const { pushToast } = useToast();
  const [users, setUsers] = useState<UserInfo[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({
    username: '',
    password: '',
    display_name: '',
    role: 'leasing_manager',
    department: '产业招商部',
  });
  const [resetTarget, setResetTarget] = useState<UserInfo | null>(null);
  const [resetPwd, setResetPwd] = useState('');
  const [busy, setBusy] = useState(false);

  const isAdmin = currentUser?.role === 'park_admin';

  async function loadData() {
    if (!isAdmin) return;
    try {
      setUsers(await fetchAllUsers());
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
      <div className="park-card flex items-center gap-3 border-amber-200 bg-amber-50/70 p-5 text-xs text-amber-800">
        <Lock className="h-5 w-5 shrink-0 text-amber-600" />
        仅园区总经理可执行内部运营人员账号管理操作。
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
      });
      setForm({
        username: '',
        password: '',
        display_name: '',
        role: 'leasing_manager',
        department: '产业招商部',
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
      <div className="park-card flex flex-wrap items-center justify-between gap-3 p-5">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <UserCog className="h-4 w-4 text-[#1E40AF]" />
            <span>园区运营团队账号</span>
            <span className="park-num rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-600">
              共 {users.length} 个
            </span>
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            统一管理园区经营管理层、产业招商团队及物业企服调度人员的系统账号与岗位权限。
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate((v) => !v)}
          className="park-btn-primary"
        >
          <Plus className="h-3.5 w-3.5" />
          新增账号
        </button>
      </div>

      {showCreate && (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="park-card grid grid-cols-1 gap-3 border-blue-200/80 bg-blue-50/30 p-4 md:grid-cols-6"
        >
          <input
            value={form.username}
            onChange={(e) => setForm((p) => ({ ...p, username: e.target.value }))}
            placeholder="登录账号"
            className="park-input"
            required
          />
          <input
            type="password"
            value={form.password}
            onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))}
            placeholder="初始密码（>=8位含字母数字）"
            className="park-input"
            required
          />
          <input
            value={form.display_name}
            onChange={(e) => setForm((p) => ({ ...p, display_name: e.target.value }))}
            placeholder="姓名 / 名称"
            className="park-input"
            required
          />
          <select
            value={form.role}
            onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
            className="park-input"
          >
            <option value="park_admin">园区总经理</option>
            <option value="leasing_manager">招商经理</option>
            <option value="ops_dispatcher">物业企服调度员</option>
          </select>
          <input
            value={form.department}
            onChange={(e) => setForm((p) => ({ ...p, department: e.target.value }))}
            placeholder="所属部门"
            className="park-input"
          />
          <button type="submit" disabled={busy} className="park-btn-primary">
            确认创建
          </button>
        </form>
      )}

      <div className="park-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/90 text-[11px] font-medium text-slate-500">
                <th className="px-5 py-3">姓名与账号</th>
                <th className="px-4 py-3">岗位角色</th>
                <th className="px-4 py-3">所属部门</th>
                <th className="px-4 py-3">账号状态</th>
                <th className="px-5 py-3 text-right">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {users.map((u) => {
                const active = u.is_active ?? true;
                return (
                  <tr key={u.id} className="transition-colors hover:bg-slate-50/70">
                    <td className="px-5 py-3.5">
                      <div className="font-semibold text-slate-900">{u.display_name}</div>
                      <div className="mt-0.5 font-mono text-[11px] text-slate-400">{u.username}</div>
                    </td>
                    <td className="px-4 py-3.5">
                      <span className="park-badge bg-blue-50 text-[#1E40AF]">{u.role_label}</span>
                    </td>
                    <td className="px-4 py-3.5 text-slate-600">{u.department}</td>
                    <td className="px-4 py-3.5">
                      <span
                        className={`park-badge ${
                          active ? 'bg-emerald-50 text-emerald-700' : 'bg-slate-100 text-slate-500'
                        }`}
                      >
                        <span
                          className={`h-1.5 w-1.5 rounded-full ${
                            active ? 'bg-emerald-500' : 'bg-slate-400'
                          }`}
                        />
                        {active ? '正常' : '已停用'}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => {
                            setResetTarget(u);
                            setResetPwd('');
                          }}
                          className="park-btn-secondary px-2.5 py-1 text-[11px]"
                        >
                          <KeyRound className="h-3 w-3" />
                          重置密码
                        </button>
                        {u.id !== currentUser?.id && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleToggleActive(u)}
                            className={`rounded-lg px-2.5 py-1 text-[11px] font-medium transition-colors ${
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
      </div>

      {/* 精致重置密码模态框 */}
      {resetTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[2px]">
          <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-900">
                重置密码 · {resetTarget.display_name}
              </h3>
              <button
                type="button"
                aria-label="关闭弹窗"
                onClick={() => setResetTarget(null)}
                className="rounded-lg p-1 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={(e) => void handleConfirmReset(e)} className="mt-4 space-y-3.5">
              <div>
                <label className="mb-1.5 block text-xs font-medium text-slate-700">
                  新密码（至少 8 位且包含字母与数字）
                </label>
                <input
                  type="password"
                  value={resetPwd}
                  onChange={(e) => setResetPwd(e.target.value)}
                  className="park-input w-full text-sm"
                  required
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setResetTarget(null)}
                  className="park-btn-secondary"
                >
                  取消
                </button>
                <button type="submit" disabled={busy} className="park-btn-primary">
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
