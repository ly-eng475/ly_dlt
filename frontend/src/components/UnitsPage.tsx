import { useEffect, useState } from 'react';
import { Building2, Plus } from 'lucide-react';
import { createUnit, fetchBuildings, fetchUnits } from '../api/client';
import type { Building, Unit } from '../types/domain';

interface UnitsPageProps {
  onDataChanged: () => void;
}

const STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  available: { label: '可租', cls: 'bg-emerald-50 text-emerald-700 ring-emerald-200' },
  reserved: { label: '意向锁定', cls: 'bg-amber-50 text-amber-700 ring-amber-200' },
  leased: { label: '已签约出租', cls: 'bg-slate-100 text-slate-600 ring-slate-200' },
};

export function UnitsPage({ onDataChanged }: UnitsPageProps) {
  const [buildings, setBuildings] = useState<Building[]>([]);
  const [units, setUnits] = useState<Unit[]>([]);
  const [selectedBuilding, setSelectedBuilding] = useState<string>('ALL');
  const [showForm, setShowForm] = useState(false);
  const [unitCode, setUnitCode] = useState('');
  const [buildingId, setBuildingId] = useState<number>(1);
  const [floor, setFloor] = useState('8');
  const [area, setArea] = useState('480');
  const [listRent, setListRent] = useState('96');
  const [floorRent, setFloorRent] = useState('82');
  const [error, setError] = useState<string | null>(null);

  async function load(code = selectedBuilding) {
    const [bList, uList] = await Promise.all([
      fetchBuildings(),
      fetchUnits(code === 'ALL' ? undefined : code),
    ]);
    setBuildings(bList);
    setUnits(uList);
    if (bList.length > 0 && !bList.some((b) => b.id === buildingId)) {
      setBuildingId(bList[0].id);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleFilter(code: string) {
    setSelectedBuilding(code);
    await load(code);
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const b = buildings.find((item) => item.id === buildingId);
    try {
      await createUnit({
        building_id: buildingId,
        unit_code: unitCode,
        floor: Number(floor),
        area_sqm: Number(area),
        floor_height_m: b?.standard_floor_height_m ?? 4.2,
        load_kn: b?.floor_load_kn ?? 3.5,
        list_rent_per_sqm: Number(listRent),
        floor_rent_per_sqm: Number(floorRent),
        tags: ['新增可租'],
      });
      setUnitCode('');
      setShowForm(false);
      await load();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '新增房源失败');
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleFilter('ALL')}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
              selectedBuilding === 'ALL'
                ? 'bg-indigo-600 text-white'
                : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
            }`}
          >
            全部楼宇
          </button>
          {buildings.map((b) => (
            <button
              key={b.code}
              type="button"
              onClick={() => void handleFilter(b.code)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium ${
                selectedBuilding === b.code
                  ? 'bg-indigo-600 text-white'
                  : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              {b.name}（{b.building_type}）
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={() => setShowForm((v) => !v)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
        >
          <Plus className="h-3.5 w-3.5" />
          新增房源
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {error}
        </div>
      )}

      {showForm && (
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="grid gap-3 rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm md:grid-cols-6"
        >
          <select
            value={buildingId}
            onChange={(e) => setBuildingId(Number(e.target.value))}
            className="rounded-lg border border-slate-200 px-2.5 py-2"
          >
            {buildings.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
          <input
            placeholder="房源编号如 A1-0808"
            value={unitCode}
            onChange={(e) => setUnitCode(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-2"
            required
          />
          <input
            type="number"
            placeholder="楼层"
            value={floor}
            onChange={(e) => setFloor(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-2"
            required
          />
          <input
            type="number"
            placeholder="面积㎡"
            value={area}
            onChange={(e) => setArea(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-2"
            required
          />
          <input
            type="number"
            placeholder="挂牌价/底价"
            value={listRent}
            onChange={(e) => setListRent(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-2"
            required
          />
          <div className="flex gap-2">
            <input
              type="number"
              placeholder="底价"
              value={floorRent}
              onChange={(e) => setFloorRent(e.target.value)}
              className="w-20 rounded-lg border border-slate-200 px-2 py-2"
              required
            />
            <button
              type="submit"
              className="flex-1 rounded-lg bg-indigo-600 font-medium text-white hover:bg-indigo-700"
            >
              提交
            </button>
          </div>
        </form>
      )}

      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {units.map((u) => {
          const badge = STATUS_STYLE[u.status] ?? STATUS_STYLE.available;
          return (
            <div
              key={u.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Building2 className="h-4 w-4 text-indigo-600" />
                  <span className="text-sm font-semibold text-slate-900">{u.unit_code}</span>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${badge.cls}`}
                >
                  {badge.label}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-500">
                {u.building_name} · {u.building_type} · {u.floor} 层
              </p>
              <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg bg-slate-50 p-2.5 text-xs">
                <div>
                  <div className="text-[10px] text-slate-400">面积</div>
                  <div className="font-semibold text-slate-800">{u.area_sqm} ㎡</div>
                </div>
                <div>
                  <div className="text-[10px] text-slate-400">层高 / 承重</div>
                  <div className="font-semibold text-slate-800">
                    {u.floor_height_m}m / {u.load_kn}kN
                  </div>
                </div>
                <div>
                  <div className="text-[10px] text-slate-400">挂牌 / 底价</div>
                  <div className="font-semibold text-indigo-700">
                    ¥{u.list_rent_per_sqm} / ¥{u.floor_rent_per_sqm}
                  </div>
                </div>
              </div>
              {u.tags.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {u.tags.map((tag) => (
                    <span
                      key={tag}
                      className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
