import { useEffect, useState } from 'react';
import { Building2, ClipboardList, Lock, Sparkles, Users } from 'lucide-react';
import { fetchBuildings, fetchLeads, fetchLeasingTasks, fetchUnits } from '../api/client';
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

  const isTenant = currentUser?.role === 'tenant_user';

  useEffect(() => {
    let active = true;
    async function load() {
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
        if (!active) return;
        setBuildings(bList);
        setUnits(uList);
      } catch {
        // 忽略瞬时错误
      }

      if (!isTenant) {
        try {
          const [ldList, tList] = await Promise.all([fetchLeads(), fetchLeasingTasks()]);
          if (!active) return;
          setLeads(ldList);
          setTasks(tList);
        } catch (err) {
          if (!active) return;
          setRestrictedInfo(err instanceof Error ? err.message : '无权查看招商线索');
        }
      } else {
        setLeads([]);
        setTasks([]);
        setRestrictedInfo('受限租户角色无权查看企业招商需求线索、招商跟进任务及空间内部底价');
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [currentUser?.username, buildingFilter, statusFilter, over30Only, isTenant]);

  return (
    <div className="space-y-4">
      {/* 顶部切换栏 */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs">
        <div className="flex items-center gap-2">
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

        {subTab === 'units' && (
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              value={buildingFilter}
              onChange={(e) => setBuildingFilter(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="">全部 6 栋楼宇</option>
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
            </select>
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-amber-800">
              <input
                type="checkbox"
                checked={over30Only}
                onChange={(e) => setOver30Only(e.target.checked)}
                className="rounded"
              />
              仅看空置超 30 天
            </label>
          </div>
        )}
      </div>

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
                <th className="px-4 py-2.5 font-medium">空间特征标签</th>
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
                        已出租
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2.5">
                    <div className="flex flex-wrap gap-1">
                      {u.tags.slice(0, 3).map((tag) => (
                        <span
                          key={tag}
                          className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600"
                        >
                          {tag}
                        </span>
                      ))}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* 招商线索 / 招商跟进任务（租户角色展示隔离提示） */}
      {(subTab === 'leads' || subTab === 'tasks') && isTenant && (
        <div className="flex items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-800">
          <Lock className="h-5 w-5 shrink-0 text-amber-600" />
          <div>{restrictedInfo}</div>
        </div>
      )}

      {subTab === 'leads' && !isTenant && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
          {leads.map((ld) => (
            <div
              key={ld.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs"
            >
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
              <div className="mt-2.5 flex flex-wrap gap-1">
                {ld.qualifications.map((q) => (
                  <span
                    key={q}
                    className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700"
                  >
                    {q}
                  </span>
                ))}
              </div>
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
