import { useEffect, useState } from 'react';
import { CheckCircle2, Send } from 'lucide-react';
import {
  dispatchServiceTicket,
  fetchTenants,
  fetchWorkOrders,
  updateWorkOrder,
} from '../api/client';
import type { Tenant, WorkOrder } from '../types/domain';

interface ServiceTicketsPageProps {
  onDataChanged: () => void;
}

export function ServiceTicketsPage({ onDataChanged }: ServiceTicketsPageProps) {
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [tickets, setTickets] = useState<WorkOrder[]>([]);
  const [tenantId, setTenantId] = useState<number>(0);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [tList, woList] = await Promise.all([fetchTenants(), fetchWorkOrders('service')]);
    setTenants(tList);
    setTickets(woList);
    if (tList.length > 0 && tenantId === 0) {
      setTenantId(tList[0].id);
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleDispatch(e: React.FormEvent) {
    e.preventDefault();
    if (!tenantId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await dispatchServiceTicket({ tenant_id: tenantId, title, description });
      setTitle('');
      setDescription('');
      setNotice(
        `企服运营 Agent 已智能分诊：归类【${res.workorder.category}】，派发至【${res.workorder.department}】，SLA ${res.workorder.sla_hours} 小时。`
      );
      await load();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '派单失败');
    } finally {
      setBusy(false);
    }
  }

  async function handleComplete(id: number) {
    await updateWorkOrder(id, { status: 'done' });
    await load();
    onDataChanged();
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5">
      <form
        onSubmit={(e) => void handleDispatch(e)}
        className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
      >
        <h2 className="text-sm font-semibold text-slate-900">
          提交在园企业诉求（企服运营 Agent 智能分诊派单）
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          自动识别设备报修、IT 门禁、政策申报或空间变更诉求，匹配园区 SOP / 政策并分配责任部门与 SLA。
        </p>

        <div className="mt-4 grid gap-3 text-xs md:grid-cols-3">
          <select
            value={tenantId}
            onChange={(e) => setTenantId(Number(e.target.value))}
            className="rounded-lg border border-slate-200 px-3 py-2"
          >
            {tenants.map((t) => (
              <option key={t.id} value={t.id}>
                {t.company_name}（{t.unit_code}）
              </option>
            ))}
          </select>
          <input
            placeholder="诉求标题，例如：申请高新技术企业研发补贴辅导"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="rounded-lg border border-slate-200 px-3 py-2 md:col-span-2"
            required
          />
          <textarea
            placeholder="请描述企业具体诉求细节..."
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            rows={2}
            className="rounded-lg border border-slate-200 px-3 py-2 md:col-span-3"
            required
          />
        </div>
        <div className="mt-3 flex justify-end">
          <button
            type="submit"
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            <Send className="h-3.5 w-3.5" />
            智能分诊并派单
          </button>
        </div>
      </form>

      {(notice || error) && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs font-medium ${
            error
              ? 'border-rose-200 bg-rose-50 text-rose-700'
              : 'border-emerald-200 bg-emerald-50 text-emerald-700'
          }`}
        >
          {error || notice}
        </div>
      )}

      <div className="space-y-3">
        {tickets.map((t) => (
          <div
            key={t.id}
            className="rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[11px] text-slate-400">{t.order_no}</span>
                <span className="font-semibold text-slate-900">{t.title}</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="rounded bg-indigo-50 px-2 py-0.5 font-medium text-indigo-700">
                  {t.category} · {t.department}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-slate-600">
                  SLA {t.sla_hours}h · {t.status}
                </span>
                {t.status !== 'done' && (
                  <button
                    type="button"
                    onClick={() => void handleComplete(t.id)}
                    className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-700"
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    标记办结
                  </button>
                )}
              </div>
            </div>
            <p className="mt-1.5 text-slate-600">{t.description}</p>
            <p className="mt-2 rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-500">
              SOP 指引：{t.sop_summary}（负责人：{t.assignee_name}）
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
