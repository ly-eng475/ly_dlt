import { useEffect, useState } from 'react';
import {
  Building2,
  ClipboardList,
  Download,
  Lock,
  Plus,
  Sparkles,
  Upload,
  Users,
} from 'lucide-react';
import {
  batchImportResource,
  createLead,
  createUnit,
  downloadAuthenticatedFile,
  fetchBuildings,
  fetchLeads,
  fetchLeasingTasks,
  fetchUnits,
  updateUnit,
} from '../api/client';
import type { Building, Lead, LeasingFollowupTask, Unit, UserInfo } from '../types/domain';

interface AssetsLeasingPageProps {
  currentUser: UserInfo | null;
}

export function AssetsLeasingPage({ currentUser }: AssetsLeasingPageProps) {
  const [subTab, setSubTab] = useState<'units' | 'leads' | 'tasks'>('units');
  const [buildings, setBuildings] = useState<Building[]>([]);
  const [units, setUnits] = useState<Unit[]>([]);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [tasks, setTasks] = useState<LeasingFollowupTask[]>([]);
  const [buildingFilter, setBuildingFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [over30Only, setOver30Only] = useState(false);
  const [restrictedInfo, setRestrictedInfo] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [showAddUnit, setShowAddUnit] = useState(false);
  const [unitForm, setUnitForm] = useState({
    building_id: '',
    unit_code: '',
    floor: '6',
    area_sqm: '450',
    list_rent_per_sqm: '90',
    floor_rent_per_sqm: '80',
    vacant_days: '15',
  });

  const [showAddLead, setShowAddLead] = useState(false);
  const [leadForm, setLeadForm] = useState({
    company_name: '',
    industry: '人工智能',
    contact_name: '',
    contact_phone: '',
    required_area_sqm: '500',
    budget_per_sqm: '88',
    desired_lease_months: '36',
    headcount: '45',
    expected_move_in_date: '2027-02-01',
    special_requirements: '',
  });

  const isTenant = currentUser?.role === 'tenant_user';
  const canManageLeasing =
    currentUser?.role === 'park_admin' || currentUser?.role === 'leasing_manager';

  async function loadAll() {
    setRestrictedInfo(null);
    try {
      const [bList, uList] = await Promise.all([
        fetchBuildings(),
        fetchUnits({
          building_code: buildingFilter || undefined,
          status: statusFilter || undefined,
          min_vacant_days: over30Only ? 31 : undefined,
        }),
      ]);
      setBuildings(bList);
      setUnits(uList);
      if (!unitForm.building_id && bList.length > 0) {
        setUnitForm((p) => ({ ...p, building_id: String(bList[0].id) }));
      }
    } catch {
      // 忽略瞬时错误
    }

    if (!isTenant) {
      try {
        const [ldList, tList] = await Promise.all([fetchLeads(), fetchLeasingTasks()]);
        setLeads(ldList);
        setTasks(tList);
      } catch (err) {
        setRestrictedInfo(err instanceof Error ? err.message : '无权查看招商线索');
      }
    } else {
      setLeads([]);
      setTasks([]);
      setRestrictedInfo('受限租户角色无权查看企业招商需求线索、招商跟进任务及空间内部底价');
    }
  }

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentUser?.username, buildingFilter, statusFilter, over30Only, isTenant]);

  async function handleCreateUnit(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setFeedback(null);
    try {
      await createUnit({
        building_id: Number(unitForm.building_id),
        unit_code: unitForm.unit_code.trim().toUpperCase(),
        floor: Number(unitForm.floor),
        area_sqm: Number(unitForm.area_sqm),
        floor_height_m: 4.2,
        load_kn: 4.0,
        list_rent_per_sqm: Number(unitForm.list_rent_per_sqm),
        floor_rent_per_sqm: Number(unitForm.floor_rent_per_sqm),
        vacant_days: Number(unitForm.vacant_days),
        tags: ['新录入可租'],
      });
      setUnitForm((p) => ({ ...p, unit_code: '' }));
      setShowAddUnit(false);
      setFeedback('新空间单元已入库。');
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '新增单元失败');
    }
  }

  async function handleCreateLead(e: React.FormEvent) {
    e.preventDefault();
    setErrorMsg(null);
    setFeedback(null);
    try {
      await createLead({
        company_name: leadForm.company_name.trim(),
        industry: leadForm.industry.trim(),
        contact_name: leadForm.contact_name.trim(),
        contact_phone: leadForm.contact_phone.trim(),
        required_area_sqm: Number(leadForm.required_area_sqm),
        budget_per_sqm: Number(leadForm.budget_per_sqm),
        desired_lease_months: Number(leadForm.desired_lease_months),
        headcount: Number(leadForm.headcount),
        expected_move_in_date: leadForm.expected_move_in_date,
        special_requirements: leadForm.special_requirements.trim(),
      });
      setLeadForm((p) => ({ ...p, company_name: '', contact_name: '', contact_phone: '' }));
      setShowAddLead(false);
      setFeedback('新企业招商需求已录入。');
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '录入线索失败');
    }
  }

  async function handleToggleUnitStatus(u: Unit) {
    setErrorMsg(null);
    try {
      const nextStatus = u.status === 'available' ? 'reserved' : 'available';
      await updateUnit(u.id, { status: nextStatus });
      setFeedback(`空间 ${u.unit_code} 状态已更新为 ${nextStatus}。`);
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '更新状态失败');
    }
  }

  async function handleBatchImport(resource: 'units' | 'leads', file: File | null) {
    if (!file) return;
    setErrorMsg(null);
    setFeedback(null);
    try {
      const res = await batchImportResource(resource, file);
      setFeedback(
        `批量导入完成：成功 ${res.imported_count} 条，跳过 ${res.skipped_count} 条${
          res.errors.length ? `（提示：${res.errors[0]}）` : ''
        }`,
      );
      await loadAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '批量导入失败');
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
        <div className="flex flex-wrap items-center gap-2">
          {[
            { id: 'units', label: `空间单元资产 (${units.length})`, icon: Building2 },
            { id: 'leads', label: `招商企业需求 (${leads.length})`, icon: Users },
            { id: 'tasks', label: `L1 已落库跟进任务 (${tasks.length})`, icon: ClipboardList },
          ].map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSubTab(item.id as 'units' | 'leads' | 'tasks')}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  active
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200/70'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {subTab === 'units' && (
            <>
              <select
                value={buildingFilter}
                onChange={(e) => setBuildingFilter(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
              >
                <option value="">全部楼宇</option>
                {buildings.map((b) => (
                  <option key={b.code} value={b.code}>
                    {b.code} · {b.name}
                  </option>
                ))}
              </select>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
              >
                <option value="">全部状态</option>
                <option value="available">空置可租</option>
                <option value="leased">已出租</option>
                <option value="reserved">已预留</option>
              </select>
              <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2 py-1.5 text-amber-800">
                <input
                  type="checkbox"
                  checked={over30Only}
                  onChange={(e) => setOver30Only(e.target.checked)}
                />
                空置超 30 天
              </label>
              <button
                type="button"
                onClick={() =>
                  void downloadAuthenticatedFile('/api/v1/export/units?format=xlsx', 'parkops_units.xlsx')
                }
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                导出 Excel
              </button>
              {canManageLeasing && (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      void downloadAuthenticatedFile('/api/v1/import/template/units', 'units_template.xlsx')
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-slate-600 hover:bg-slate-50"
                  >
                    模板
                  </button>
                  <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 font-medium text-indigo-700 hover:bg-indigo-100">
                    <Upload className="h-3.5 w-3.5" />
                    批量导入
                    <input
                      type="file"
                      accept=".xlsx,.csv"
                      className="hidden"
                      onChange={(e) => {
                        void handleBatchImport('units', e.target.files?.[0] ?? null);
                        e.target.value = '';
                      }}
                    />
                  </label>
                  <button
                    type="button"
                    onClick={() => setShowAddUnit((v) => !v)}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1.5 font-medium text-white hover:bg-indigo-700"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    新增单元
                  </button>
                </>
              )}
            </>
          )}

          {subTab === 'leads' && canManageLeasing && (
            <>
              <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1.5 font-medium text-indigo-700 hover:bg-indigo-100">
                <Upload className="h-3.5 w-3.5" />
                批量导入线索
                <input
                  type="file"
                  accept=".xlsx,.csv"
                  className="hidden"
                  onChange={(e) => {
                    void handleBatchImport('leads', e.target.files?.[0] ?? null);
                    e.target.value = '';
                  }}
                />
              </label>
              <button
                type="button"
                onClick={() => setShowAddLead((v) => !v)}
                className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1.5 font-medium text-white hover:bg-indigo-700"
              >
                <Plus className="h-3.5 w-3.5" />
                录入需求
              </button>
            </>
          )}
        </div>
      </div>

      {feedback && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs text-emerald-800">
          {feedback}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs text-rose-700">
          {errorMsg}
        </div>
      )}

      {/* 新增单元表单 */}
      {subTab === 'units' && showAddUnit && canManageLeasing && (
        <form
          onSubmit={(e) => void handleCreateUnit(e)}
          className="grid grid-cols-2 gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3.5 md:grid-cols-7"
        >
          <select
            value={unitForm.building_id}
            onChange={(e) => setUnitForm((p) => ({ ...p, building_id: e.target.value }))}
            className="rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs"
            required
          >
            {buildings.map((b) => (
              <option key={b.id} value={b.id}>
                {b.code} · {b.name}
              </option>
            ))}
          </select>
          <input
            value={unitForm.unit_code}
            onChange={(e) => setUnitForm((p) => ({ ...p, unit_code: e.target.value }))}
            placeholder="单元号（如 A1-1208）"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            type="number"
            value={unitForm.floor}
            onChange={(e) => setUnitForm((p) => ({ ...p, floor: e.target.value }))}
            placeholder="楼层"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            type="number"
            value={unitForm.area_sqm}
            onChange={(e) => setUnitForm((p) => ({ ...p, area_sqm: e.target.value }))}
            placeholder="面积(㎡)"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            type="number"
            value={unitForm.list_rent_per_sqm}
            onChange={(e) => setUnitForm((p) => ({ ...p, list_rent_per_sqm: e.target.value }))}
            placeholder="挂牌单价"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            type="number"
            value={unitForm.floor_rent_per_sqm}
            onChange={(e) => setUnitForm((p) => ({ ...p, floor_rent_per_sqm: e.target.value }))}
            placeholder="底价"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            保存单元
          </button>
        </form>
      )}

      {/* 录入招商需求表单 */}
      {subTab === 'leads' && showAddLead && canManageLeasing && (
        <form
          onSubmit={(e) => void handleCreateLead(e)}
          className="grid grid-cols-2 gap-2.5 rounded-xl border border-indigo-200 bg-indigo-50/40 p-3.5 md:grid-cols-6"
        >
          <input
            value={leadForm.company_name}
            onChange={(e) => setLeadForm((p) => ({ ...p, company_name: e.target.value }))}
            placeholder="企业名称"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            value={leadForm.industry}
            onChange={(e) => setLeadForm((p) => ({ ...p, industry: e.target.value }))}
            placeholder="所属行业"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            value={leadForm.contact_name}
            onChange={(e) => setLeadForm((p) => ({ ...p, contact_name: e.target.value }))}
            placeholder="联系人"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            value={leadForm.contact_phone}
            onChange={(e) => setLeadForm((p) => ({ ...p, contact_phone: e.target.value }))}
            placeholder="联系电话"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <input
            type="number"
            value={leadForm.required_area_sqm}
            onChange={(e) => setLeadForm((p) => ({ ...p, required_area_sqm: e.target.value }))}
            placeholder="需求面积(㎡)"
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs"
            required
          />
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            保存需求
          </button>
        </form>
      )}

      {/* 空间单元表 */}
      {subTab === 'units' && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
                <th className="px-4 py-2.5 font-medium">单元编号</th>
                <th className="px-4 py-2.5 font-medium">楼宇与业态</th>
                <th className="px-4 py-2.5 font-medium">面积 / 层高 / 承重</th>
                <th className="px-4 py-2.5 font-medium">挂牌单价</th>
                {!isTenant && <th className="px-4 py-2.5 font-medium">内部底价</th>}
                <th className="px-4 py-2.5 font-medium">状态与空置天数</th>
                {canManageLeasing && <th className="px-4 py-2.5 font-medium">管理</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {units.map((u) => (
                <tr key={u.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5 font-mono font-semibold text-slate-900">
                    {u.unit_code}
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-slate-800">{u.building_name}</div>
                    <div className="text-[11px] text-slate-400">
                      {u.building_type} · {u.floor}F
                    </div>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-slate-700">
                    {u.area_sqm}㎡ / {u.floor_height_m}m / {u.load_kn}kN
                  </td>
                  <td className="px-4 py-2.5 font-mono font-medium text-slate-900">
                    ¥{u.list_rent_per_sqm}/㎡·月
                  </td>
                  {!isTenant && (
                    <td className="px-4 py-2.5 font-mono text-slate-500">
                      {u.floor_rent_per_sqm ? `¥${u.floor_rent_per_sqm}` : '—'}
                    </td>
                  )}
                  <td className="px-4 py-2.5">
                    {u.status === 'available' ? (
                      <div className="flex items-center gap-1.5">
                        <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                          空置可租
                        </span>
                        {u.vacant_days > 30 && (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
                            空置 {u.vacant_days} 天
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                        {u.status === 'leased' ? '已出租' : '已预留'}
                      </span>
                    )}
                  </td>
                  {canManageLeasing && (
                    <td className="px-4 py-2.5">
                      {u.status !== 'leased' && (
                        <button
                          type="button"
                          onClick={() => void handleToggleUnitStatus(u)}
                          className="rounded border border-slate-200 px-2 py-0.5 text-[11px] text-slate-600 hover:bg-slate-100"
                        >
                          {u.status === 'available' ? '设为预留' : '恢复可租'}
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(subTab === 'leads' || subTab === 'tasks') && isTenant && (
        <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-800">
          <Lock className="h-5 w-5 shrink-0 text-amber-600" />
          <div>{restrictedInfo}</div>
        </div>
      )}

      {subTab === 'leads' && !isTenant && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
          {leads.map((ld) => (
            <div key={ld.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-sm font-semibold text-slate-900">{ld.company_name}</h4>
                <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-700">
                  {ld.industry}
                </span>
              </div>
              <div className="mt-2 grid grid-cols-2 gap-1.5 text-xs text-slate-600">
                <div>需求面积：{ld.required_area_sqm} ㎡</div>
                <div>单价预算：¥{ld.budget_per_sqm}/㎡</div>
                <div>拟签租期：{ld.desired_lease_months} 个月</div>
                <div>团队人数：{ld.headcount} 人</div>
              </div>
              <p className="mt-2 text-[11px] text-slate-500">{ld.special_requirements}</p>
            </div>
          ))}
        </div>
      )}

      {subTab === 'tasks' && !isTenant && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/80 text-[11px] text-slate-500">
                <th className="px-4 py-2.5 font-medium">任务编号</th>
                <th className="px-4 py-2.5 font-medium">目标企业</th>
                <th className="px-4 py-2.5 font-medium">意向单元</th>
                <th className="px-4 py-2.5 font-medium">计划回访时间</th>
                <th className="px-4 py-2.5 font-medium">测算方案</th>
                <th className="px-4 py-2.5 font-medium">负责人</th>
                <th className="px-4 py-2.5 font-medium">状态</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {tasks.map((tk) => (
                <tr key={tk.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-2.5 font-mono font-semibold text-indigo-700">
                    {tk.task_no}
                  </td>
                  <td className="px-4 py-2.5 font-medium text-slate-900">{tk.company_name}</td>
                  <td className="px-4 py-2.5 font-mono text-slate-700">{tk.unit_code}</td>
                  <td className="px-4 py-2.5 font-mono text-slate-700">{tk.followup_time}</td>
                  <td className="px-4 py-2.5 text-slate-600">
                    ¥{tk.proposed_rent_per_sqm}/㎡ · {tk.lease_months}月（免租{tk.free_months}月）
                  </td>
                  <td className="px-4 py-2.5 text-slate-700">{tk.assignee_name}</td>
                  <td className="px-4 py-2.5">
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                      <Sparkles className="h-3 w-3" />
                      {tk.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
