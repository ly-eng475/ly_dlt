import { useEffect, useState } from 'react';
import { AlertTriangle, Radar, Sparkles, TrendingUp, Users } from 'lucide-react';
import {
  fetchAlerts,
  fetchTenants,
  generateRenewalFromAlert,
  triggerAlertScan,
} from '../api/client';
import type { Tenant, TenantAlert } from '../types/domain';

interface TenantsAlertsPageProps {
  onOpenWorkflow: (threadId: string) => void;
  onDataChanged: () => void;
}

const ALERT_TYPE_LABEL: Record<string, string> = {
  lease_expiring: '合同临期',
  expansion_signal: '扩租信号',
  policy_opportunity: '政策机会',
};

export function TenantsAlertsPage({ onOpenWorkflow, onDataChanged }: TenantsAlertsPageProps) {
  const [tenants, setTenants] = useState<Tenant[]>([]);
  const [alerts, setAlerts] = useState<TenantAlert[]>([]);
  const [scanning, setScanning] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [tList, aList] = await Promise.all([fetchTenants(), fetchAlerts()]);
    setTenants(tList);
    setAlerts(aList);
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleScanNow() {
    setScanning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await triggerAlertScan();
      setAlerts(res.alerts);
      setNotice(
        `企服运营 Agent 巡检完成：共扫描 ${String(res.scan_summary.scanned_tenants ?? tenants.length)} 家企业，新增 ${String(res.scan_summary.newly_created_count ?? 0)} 条预警。`
      );
      onDataChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : '巡检失败');
    } finally {
      setScanning(false);
    }
  }

  async function handleGenerateRenewal(alertId: number) {
    setError(null);
    try {
      const run = await generateRenewalFromAlert(alertId, {
        proposed_discount_pct: 5,
        proposed_free_months: 2,
      });
      onDataChanged();
      onOpenWorkflow(run.thread_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成续租审批流失败');
    }
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">在园企业档案与智能巡检预警</h2>
          <p className="text-xs text-slate-500">
            自动识别 90 天内临期合同、明确扩租需求与可申报产业政策机会，并可一键发起续约优惠 HITL 审批。
          </p>
        </div>
        <button
          type="button"
          disabled={scanning}
          onClick={() => void handleScanNow()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-medium text-white shadow-sm hover:bg-indigo-700 disabled:opacity-60"
        >
          <Radar className="h-3.5 w-3.5" />
          {scanning ? '巡检扫描中...' : '立即 AI 巡检'}
        </button>
      </div>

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

      {/* 预警中心 */}
      <section className="space-y-3">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-800">
          <AlertTriangle className="h-4 w-4 text-amber-500" />
          预警中心（{alerts.length}）
        </div>
        {alerts.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-xs text-slate-400">
            暂无预警记录，点击右上角「立即 AI 巡检」扫描在园租户状态。
          </div>
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {alerts.map((alert) => (
              <div
                key={alert.id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 text-xs shadow-sm"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">{alert.title}</span>
                    <span
                      className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                        alert.severity === 'high'
                          ? 'bg-rose-50 text-rose-700'
                          : alert.severity === 'medium'
                          ? 'bg-amber-50 text-amber-700'
                          : 'bg-indigo-50 text-indigo-700'
                      }`}
                    >
                      {ALERT_TYPE_LABEL[alert.alert_type] ?? alert.alert_type}
                    </span>
                  </div>
                  <p className="mt-1.5 text-slate-600">{alert.summary}</p>
                  <p className="mt-1.5 rounded-md bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                    建议动作：{alert.recommended_action}
                  </p>
                </div>

                <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-2.5">
                  <span className="text-[11px] text-slate-400">
                    房源：{alert.unit_code} · 状态：{alert.status}
                  </span>
                  {alert.workflow_thread_id ? (
                    <button
                      type="button"
                      onClick={() => onOpenWorkflow(alert.workflow_thread_id!)}
                      className="rounded-md bg-slate-100 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-200"
                    >
                      查看审批流
                    </button>
                  ) : (
                    alert.status === 'open' && (
                      <button
                        type="button"
                        onClick={() => void handleGenerateRenewal(alert.id)}
                        className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-700"
                      >
                        <Sparkles className="h-3 w-3" />
                        生成续租优惠方案
                      </button>
                    )
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 在园企业档案表 */}
      <section className="rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3 text-xs font-semibold text-slate-900">
          <Users className="h-4 w-4 text-indigo-600" />
          在园企业台账（{tenants.length} 家）
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-[11px] text-slate-500">
              <tr>
                <th className="px-4 py-2.5 font-medium">企业名称</th>
                <th className="px-4 py-2.5 font-medium">行业 / 资质</th>
                <th className="px-4 py-2.5 font-medium">承租房源</th>
                <th className="px-4 py-2.5 font-medium">月租金</th>
                <th className="px-4 py-2.5 font-medium">剩余租期</th>
                <th className="px-4 py-2.5 font-medium">信号 / 状态</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {tenants.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-medium text-slate-900">{t.company_name}</td>
                  <td className="px-4 py-3 text-slate-600">
                    <div>{t.industry}</div>
                    <div className="text-[11px] text-slate-400">
                      {t.qualifications.join(' / ') || '-'}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-slate-600">
                    {t.unit_code}（{t.area_sqm}㎡）
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-700">
                    ¥{t.monthly_rent.toLocaleString()}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        t.days_until_expiry <= 45
                          ? 'bg-rose-50 text-rose-700'
                          : t.days_until_expiry <= 90
                          ? 'bg-amber-50 text-amber-700'
                          : 'bg-emerald-50 text-emerald-700'
                      }`}
                    >
                      {t.days_until_expiry} 天（{t.lease_end_date}）
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5">
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                        {t.status}
                      </span>
                      {t.expansion_signal && (
                        <span className="inline-flex items-center gap-0.5 rounded bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                          <TrendingUp className="h-3 w-3" />
                          扩租意向
                        </span>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
