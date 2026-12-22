import { useEffect, useState } from 'react';
import { ArrowRight, Clock, Link2 } from 'lucide-react';
import { fetchWorkOrders, updateWorkOrder } from '../api/client';
import type { WorkOrder } from '../types/domain';

interface OnboardingKanbanPageProps {
  onDataChanged: () => void;
}

const COLUMNS = [
  { key: 'todo', label: '待处理', badge: 'bg-slate-100 text-slate-700' },
  { key: 'in_progress', label: '进行中', badge: 'bg-indigo-50 text-indigo-700' },
  { key: 'blocked', label: '阻塞中', badge: 'bg-amber-50 text-amber-700' },
  { key: 'done', label: '已完成', badge: 'bg-emerald-50 text-emerald-700' },
];

const NEXT_STATUS: Record<string, string | null> = {
  todo: 'in_progress',
  in_progress: 'done',
  blocked: 'in_progress',
  done: null,
};

export function OnboardingKanbanPage({ onDataChanged }: OnboardingKanbanPageProps) {
  const [orders, setOrders] = useState<WorkOrder[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    try {
      const data = await fetchWorkOrders('onboarding');
      setOrders(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载入驻工单失败');
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function moveOrder(orderId: number, status: string) {
    setError(null);
    try {
      await updateWorkOrder(orderId, { status });
      await load();
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '更新工单状态失败');
    }
  }

  return (
    <div className="mx-auto max-w-7xl space-y-4">
      <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600 shadow-sm">
        招商方案经企服专员确认拆单后，企服运营 Agent 自动按 <strong>法务签约 → 物业验房 → IT网络门禁 / 工商企服</strong> 拆解跨部门交付工单并设定 SLA。
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-4">
        {COLUMNS.map((col) => {
          const colOrders = orders.filter((o) => o.status === col.key);
          return (
            <div
              key={col.key}
              className="flex flex-col rounded-xl border border-slate-200 bg-slate-100/60 p-3"
            >
              <div className="mb-3 flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-800">{col.label}</span>
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${col.badge}`}>
                  {colOrders.length}
                </span>
              </div>

              <div className="space-y-2.5">
                {colOrders.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 bg-white/60 p-4 text-center text-xs text-slate-400">
                    暂无工单
                  </div>
                ) : (
                  colOrders.map((o) => {
                    const next = NEXT_STATUS[o.status];
                    return (
                      <div
                        key={o.id}
                        className="rounded-lg border border-slate-200 bg-white p-3 text-xs shadow-sm"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono text-[10px] text-slate-400">{o.order_no}</span>
                          <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                            {o.department}
                          </span>
                        </div>
                        <div className="mt-1.5 font-semibold text-slate-900">{o.title}</div>
                        <div className="mt-1 text-[11px] text-slate-500">
                          负责人：{o.assignee_name || '待指派'}
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-2 text-[10px] text-slate-500">
                          <span className="inline-flex items-center gap-1">
                            <Clock className="h-3 w-3" />
                            SLA {o.sla_hours}h
                          </span>
                          {o.depends_on_order_no && (
                            <span className="inline-flex items-center gap-1 text-amber-700">
                              <Link2 className="h-3 w-3" />
                              前置 {o.depends_on_order_no}
                            </span>
                          )}
                        </div>
                        {next && (
                          <button
                            type="button"
                            onClick={() => void moveOrder(o.id, next)}
                            className="mt-2.5 inline-flex w-full items-center justify-center gap-1 rounded-md border border-slate-200 bg-slate-50 py-1 text-[11px] font-medium text-slate-700 hover:bg-indigo-50 hover:text-indigo-700"
                          >
                            推进至{next === 'in_progress' ? '进行中' : '已完成'}
                            <ArrowRight className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
