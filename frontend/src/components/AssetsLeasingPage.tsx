import { useEffect, useState } from 'react';
import {
  Building2,
  ClipboardList,
  Download,
  Plus,
  Search,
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
  fetchLeadsPaged,
  fetchLeasingTasksPaged,
  fetchUnitsPaged,
  updateUnit,
} from '../api/client';
import type { Building, Lead, LeasingFollowupTask, Unit, UserInfo } from '../types/domain';
import { PaginationBar } from './PaginationBar';
import { useToast } from './ToastProvider';

interface AssetsLeasingPageProps {
  currentUser: UserInfo | null;
}

const UNIT_PAGE_SIZE = 20;
const LEAD_PAGE_SIZE = 18;
const TASK_PAGE_SIZE = 20;

export function AssetsLeasingPage({ currentUser }: AssetsLeasingPageProps) {
  const { pushToast } = useToast();
  const [subTab, setSubTab] = useState<'units' | 'leads' | 'tasks'>('units');
  const [buildings, setBuildings] = useState<Building[]>([]);

  const [units, setUnits] = useState<Unit[]>([]);
  const [unitsTotal, setUnitsTotal] = useState(0);
  const [unitsPage, setUnitsPage] = useState(1);

  const [leads, setLeads] = useState<Lead[]>([]);
  const [leadsTotal, setLeadsTotal] = useState(0);
  const [leadsPage, setLeadsPage] = useState(1);

  const [tasks, setTasks] = useState<LeasingFollowupTask[]>([]);
  const [tasksTotal, setTasksTotal] = useState(0);
  const [tasksPage, setTasksPage] = useState(1);

  const [buildingFilter, setBuildingFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [over30Only, setOver30Only] = useState(false);
  const [searchText, setSearchText] = useState('');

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

  const canManageLeasing =
    currentUser?.role === 'park_admin' || currentUser?.role === 'leasing_manager';

  async function loadAll() {
    try {
      const [bList, uPaged, lPaged, tPaged] = await Promise.all([
        fetchBuildings(),
        fetchUnitsPaged({
          building_code: buildingFilter || undefined,
          status: statusFilter || undefined,
          min_vacant_days: over30Only ? 31 : undefined,
          search: subTab === 'units' && searchText.trim() ? searchText.trim() : undefined,
          limit: UNIT_PAGE_SIZE,
          offset: (unitsPage - 1) * UNIT_PAGE_SIZE,
        }),
        fetchLeadsPaged({
          search: subTab === 'leads' && searchText.trim() ? searchText.trim() : undefined,
          limit: LEAD_PAGE_SIZE,
          offset: (leadsPage - 1) * LEAD_PAGE_SIZE,
        }).catch(() => ({ items: [] as Lead[], total: 0 })),
        fetchLeasingTasksPaged({
          search: subTab === 'tasks' && searchText.trim() ? searchText.trim() : undefined,
          limit: TASK_PAGE_SIZE,
          offset: (tasksPage - 1) * TASK_PAGE_SIZE,
        }).catch(() => ({ items: [] as LeasingFollowupTask[], total: 0 })),
      ]);
      setBuildings(bList);
      setUnits(uPaged.items);
      setUnitsTotal(uPaged.total);
      setLeads(lPaged.items);
      setLeadsTotal(lPaged.total);
      setTasks(tPaged.items);
      setTasksTotal(tPaged.total);
      if (!unitForm.building_id && bList.length > 0) {
        setUnitForm((p) => ({ ...p, building_id: String(bList[0].id) }));
      }
    } catch {
      // 忽略瞬时错误
    }
  }

  useEffect(() => {
    void loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    currentUser?.username,
    subTab,
    buildingFilter,
    statusFilter,
    over30Only,
    searchText,
    unitsPage,
    leadsPage,
    tasksPage,
  ]);

  async function handleCreateUnit(e: React.FormEvent) {
    e.preventDefault();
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
      pushToast('新空间单元已成功入库');
      await loadAll();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '新增单元失败', 'error');
    }
  }

  async function handleCreateLead(e: React.FormEvent) {
    e.preventDefault();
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
      pushToast('新企业招商需求已录入');
      await loadAll();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '录入线索失败', 'error');
    }
  }

  async function handleToggleUnitStatus(u: Unit) {
    try {
      const nextStatus = u.status === 'available' ? 'reserved' : 'available';
      await updateUnit(u.id, { status: nextStatus });
      pushToast(`空间 ${u.unit_code} 状态已更新为${nextStatus === 'reserved' ? '已预留' : '空置可租'}`);
      await loadAll();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '更新状态失败', 'error');
    }
  }

  async function handleBatchImport(resource: 'units' | 'leads', file: File | null) {
    if (!file) return;
    try {
      const res = await batchImportResource(resource, file);
      pushToast(
        `批量导入完成：成功 ${res.imported_count} 条，跳过 ${res.skipped_count} 条${
          res.errors.length ? `（提示：${res.errors[0]}）` : ''
        }`,
      );
      await loadAll();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : '批量导入失败', 'error');
    }
  }

  return (
    <div className="space-y-5">
      {/* 顶部工具栏：分段切换 + 搜索筛选与操作 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="park-segmented">
          {[
            { id: 'units', label: '空间单元资产', count: unitsTotal, icon: Building2 },
            { id: 'leads', label: '招商企业需求', count: leadsTotal, icon: Users },
            { id: 'tasks', label: '招商跟进任务', count: tasksTotal, icon: ClipboardList },
          ].map((item) => {
            const Icon = item.icon;
            const active = subTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setSubTab(item.id as 'units' | 'leads' | 'tasks');
                  setSearchText('');
                }}
                className={`park-segmented-btn ${
                  active ? 'park-segmented-btn-active' : 'park-segmented-btn-idle'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{item.label}</span>
                <span
                  className={`park-num rounded-full px-1.5 py-0.5 text-[10.5px] ${
                    active ? 'bg-blue-50 text-[#1E40AF]' : 'bg-slate-200/70 text-slate-600'
                  }`}
                >
                  {item.count.toLocaleString()}
                </span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              value={searchText}
              onChange={(e) => {
                setSearchText(e.target.value);
                setUnitsPage(1);
                setLeadsPage(1);
                setTasksPage(1);
              }}
              placeholder={
                subTab === 'units'
                  ? '搜索单元号 / 楼宇…'
                  : subTab === 'leads'
                    ? '搜索企业 / 行业…'
                    : '搜索任务号 / 企业…'
              }
              className="park-input w-44 py-1.5 pl-8"
            />
          </div>

          {subTab === 'units' && (
            <>
              <select
                value={buildingFilter}
                onChange={(e) => {
                  setBuildingFilter(e.target.value);
                  setUnitsPage(1);
                }}
                className="park-input py-1.5"
              >
                <option value="">全部楼宇 ({buildings.length})</option>
                {buildings.map((b) => (
                  <option key={b.code} value={b.code}>
                    {b.code} · {b.name}
                  </option>
                ))}
              </select>
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value);
                  setUnitsPage(1);
                }}
                className="park-input py-1.5"
              >
                <option value="">全部状态</option>
                <option value="available">空置可租</option>
                <option value="leased">已出租</option>
                <option value="reserved">已预留</option>
              </select>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-amber-200/90 bg-amber-50/80 px-2.5 py-1.5 font-medium text-amber-800 transition-colors hover:bg-amber-100/70">
                <input
                  type="checkbox"
                  checked={over30Only}
                  onChange={(e) => {
                    setOver30Only(e.target.checked);
                    setUnitsPage(1);
                  }}
                  className="accent-amber-600"
                />
                空置超 30 天
              </label>
              <button
                type="button"
                onClick={() =>
                  void downloadAuthenticatedFile('/api/v1/export/units?format=xlsx', 'parkops_units.xlsx')
                }
                className="park-btn-secondary py-1.5"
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
                    className="park-btn-secondary py-1.5"
                  >
                    模板
                  </button>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-1.5 font-medium text-[#1E40AF] transition-colors hover:bg-blue-100/70">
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
                    className="park-btn-primary py-1.5"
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
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50/70 px-3 py-1.5 font-medium text-[#1E40AF] transition-colors hover:bg-blue-100/70">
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
                className="park-btn-primary py-1.5"
              >
                <Plus className="h-3.5 w-3.5" />
                录入需求
              </button>
            </>
          )}
        </div>
      </div>

      {/* 新增单元表单 */}
      {subTab === 'units' && showAddUnit && canManageLeasing && (
        <form
          onSubmit={(e) => void handleCreateUnit(e)}
          className="park-card grid grid-cols-2 gap-3 border-blue-200/80 bg-blue-50/30 p-4 md:grid-cols-7"
        >
          <select
            value={unitForm.building_id}
            onChange={(e) => setUnitForm((p) => ({ ...p, building_id: e.target.value }))}
            className="park-input"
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
            className="park-input"
            required
          />
          <input
            type="number"
            value={unitForm.floor}
            onChange={(e) => setUnitForm((p) => ({ ...p, floor: e.target.value }))}
            placeholder="楼层"
            className="park-input"
            required
          />
          <input
            type="number"
            value={unitForm.area_sqm}
            onChange={(e) => setUnitForm((p) => ({ ...p, area_sqm: e.target.value }))}
            placeholder="面积(㎡)"
            className="park-input"
            required
          />
          <input
            type="number"
            value={unitForm.list_rent_per_sqm}
            onChange={(e) => setUnitForm((p) => ({ ...p, list_rent_per_sqm: e.target.value }))}
            placeholder="挂牌单价"
            className="park-input"
            required
          />
          <input
            type="number"
            value={unitForm.floor_rent_per_sqm}
            onChange={(e) => setUnitForm((p) => ({ ...p, floor_rent_per_sqm: e.target.value }))}
            placeholder="内部底价"
            className="park-input"
            required
          />
          <button type="submit" className="park-btn-primary">
            保存单元
          </button>
        </form>
      )}

      {/* 录入招商需求表单 */}
      {subTab === 'leads' && showAddLead && canManageLeasing && (
        <form
          onSubmit={(e) => void handleCreateLead(e)}
          className="park-card grid grid-cols-2 gap-3 border-blue-200/80 bg-blue-50/30 p-4 md:grid-cols-6"
        >
          <input
            value={leadForm.company_name}
            onChange={(e) => setLeadForm((p) => ({ ...p, company_name: e.target.value }))}
            placeholder="企业名称"
            className="park-input"
            required
          />
          <input
            value={leadForm.industry}
            onChange={(e) => setLeadForm((p) => ({ ...p, industry: e.target.value }))}
            placeholder="所属行业"
            className="park-input"
            required
          />
          <input
            value={leadForm.contact_name}
            onChange={(e) => setLeadForm((p) => ({ ...p, contact_name: e.target.value }))}
            placeholder="联系人"
            className="park-input"
            required
          />
          <input
            value={leadForm.contact_phone}
            onChange={(e) => setLeadForm((p) => ({ ...p, contact_phone: e.target.value }))}
            placeholder="联系电话"
            className="park-input"
            required
          />
          <input
            type="number"
            value={leadForm.required_area_sqm}
            onChange={(e) => setLeadForm((p) => ({ ...p, required_area_sqm: e.target.value }))}
            placeholder="需求面积(㎡)"
            className="park-input"
            required
          />
          <button type="submit" className="park-btn-primary">
            保存需求
          </button>
        </form>
      )}

      {/* 空间单元表 */}
      {subTab === 'units' && (
        <div className="park-card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/90 text-[11px] font-medium text-slate-500">
                  <th className="px-5 py-3">单元编号</th>
                  <th className="px-4 py-3">楼宇与业态</th>
                  <th className="px-4 py-3">面积 / 层高 / 承重</th>
                  <th className="px-4 py-3">挂牌单价</th>
                  <th className="px-4 py-3">内部底价</th>
                  <th className="px-4 py-3">状态与空置周期</th>
                  {canManageLeasing && <th className="px-5 py-3 text-right">管理</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {units.map((u) => (
                  <tr key={u.id} className="transition-colors hover:bg-slate-50/70">
                    <td className="px-5 py-3">
                      <span className="park-num rounded bg-slate-100 px-2 py-0.5 font-mono text-[11.5px] font-semibold text-slate-800">
                        {u.unit_code}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{u.building_name}</div>
                      <div className="mt-0.5 text-[11px] text-slate-400">
                        {u.building_type} · {u.floor}F
                      </div>
                    </td>
                    <td className="park-num px-4 py-3 font-mono text-slate-700">
                      {u.area_sqm}㎡ / {u.floor_height_m}m / {u.load_kn}kN
                    </td>
                    <td className="park-num px-4 py-3 font-mono font-semibold text-slate-900">
                      ¥{u.list_rent_per_sqm}/㎡·月
                    </td>
                    <td className="park-num px-4 py-3 font-mono text-slate-500">
                      {u.floor_rent_per_sqm ? `¥${u.floor_rent_per_sqm}` : '—'}
                    </td>
                    <td className="px-4 py-3">
                      {u.status === 'available' ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="park-badge bg-emerald-50 text-emerald-700">
                            <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                            空置可租
                          </span>
                          {u.vacant_days > 30 && (
                            <span className="park-badge park-num bg-amber-50 text-amber-800">
                              空置 {u.vacant_days} 天
                            </span>
                          )}
                        </div>
                      ) : (
                        <span className="park-badge bg-slate-100 text-slate-600">
                          <span className="h-1.5 w-1.5 rounded-full bg-slate-400" />
                          {u.status === 'leased' ? '已出租' : '已预留'}
                        </span>
                      )}
                    </td>
                    {canManageLeasing && (
                      <td className="px-5 py-3 text-right">
                        {u.status !== 'leased' && (
                          <button
                            type="button"
                            onClick={() => void handleToggleUnitStatus(u)}
                            className="park-btn-secondary px-2.5 py-1 text-[11px]"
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
          <PaginationBar
            total={unitsTotal}
            page={unitsPage}
            pageSize={UNIT_PAGE_SIZE}
            onPageChange={setUnitsPage}
          />
        </div>
      )}

      {/* 招商企业需求卡片网格 */}
      {subTab === 'leads' && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {leads.map((ld) => (
              <div key={ld.id} className="park-card-hover p-5">
                <div className="flex items-start justify-between gap-2">
                  <h4 className="truncate text-sm font-semibold text-slate-900">
                    {ld.company_name}
                  </h4>
                  <span className="park-badge shrink-0 bg-blue-50 text-[#1E40AF]">
                    {ld.industry}
                  </span>
                </div>
                <div className="park-num mt-3.5 grid grid-cols-2 gap-2 rounded-lg bg-slate-50/90 p-3 text-xs">
                  <div>
                    <span className="text-[11px] text-slate-400">需求面积</span>
                    <div className="mt-0.5 font-semibold text-slate-800">
                      {ld.required_area_sqm} ㎡
                    </div>
                  </div>
                  <div>
                    <span className="text-[11px] text-slate-400">单价预算</span>
                    <div className="mt-0.5 font-semibold text-slate-800">
                      ¥{ld.budget_per_sqm}/㎡
                    </div>
                  </div>
                  <div>
                    <span className="text-[11px] text-slate-400">拟签租期</span>
                    <div className="mt-0.5 font-semibold text-slate-800">
                      {ld.desired_lease_months} 个月
                    </div>
                  </div>
                  <div>
                    <span className="text-[11px] text-slate-400">团队规模</span>
                    <div className="mt-0.5 font-semibold text-slate-800">{ld.headcount} 人</div>
                  </div>
                </div>
                {ld.special_requirements && (
                  <p className="mt-3 line-clamp-2 text-[11.5px] leading-relaxed text-slate-500">
                    {ld.special_requirements}
                  </p>
                )}
              </div>
            ))}
          </div>
          <div className="park-card overflow-hidden">
            <PaginationBar
              total={leadsTotal}
              page={leadsPage}
              pageSize={LEAD_PAGE_SIZE}
              onPageChange={setLeadsPage}
            />
          </div>
        </div>
      )}

      {/* 招商跟进任务表 */}
      {subTab === 'tasks' && (
        <div className="park-card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/90 text-[11px] font-medium text-slate-500">
                  <th className="px-5 py-3">任务编号</th>
                  <th className="px-4 py-3">目标企业</th>
                  <th className="px-4 py-3">意向单元</th>
                  <th className="px-4 py-3">计划回访时间</th>
                  <th className="px-4 py-3">测算方案</th>
                  <th className="px-4 py-3">负责人</th>
                  <th className="px-5 py-3">状态</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {tasks.map((tk) => (
                  <tr key={tk.id} className="transition-colors hover:bg-slate-50/70">
                    <td className="park-num px-5 py-3 font-mono font-semibold text-[#1E40AF]">
                      {tk.task_no}
                    </td>
                    <td className="px-4 py-3 font-medium text-slate-900">{tk.company_name}</td>
                    <td className="park-num px-4 py-3 font-mono text-slate-700">{tk.unit_code}</td>
                    <td className="park-num px-4 py-3 font-mono text-slate-600">{tk.followup_time}</td>
                    <td className="park-num px-4 py-3 text-slate-600">
                      ¥{tk.proposed_rent_per_sqm}/㎡ · {tk.lease_months}月（免租{tk.free_months}月）
                    </td>
                    <td className="px-4 py-3 text-slate-700">{tk.assignee_name}</td>
                    <td className="px-5 py-3">
                      <span className="park-badge bg-emerald-50 text-emerald-700">
                        <Sparkles className="h-3 w-3" />
                        {tk.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <PaginationBar
            total={tasksTotal}
            page={tasksPage}
            pageSize={TASK_PAGE_SIZE}
            onPageChange={setTasksPage}
          />
        </div>
      )}
    </div>
  );
}
