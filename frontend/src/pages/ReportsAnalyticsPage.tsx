import { useEffect, useState } from 'react';
import { Download, PlayCircle } from 'lucide-react';
import { Badge, Card, EmptyState, fmtHours } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, downloadFile, extractErrorMessage } from '../services/api';
import type { AnalyticsRow } from '../types';

export function ReportsAnalyticsPage({
  day,
  onDayChange,
  analytics,
  onRefresh,
}: {
  day: string;
  onDayChange: (d: string) => void;
  analytics: AnalyticsRow[];
  onRefresh: () => Promise<void>;
}) {
  const { user, notify } = useAuth();
  const [deptFilter, setDeptFilter] = useState('');
  const [search, setSearch] = useState('');
  const [reports, setReports] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);

  async function loadReports() {
    try {
      const { data } = await apiClient.get('/reports');
      setReports(data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadReports();
  }, [day]);

  async function handleDownload(path: string, filename: string) {
    try {
      await downloadFile(path, filename);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function triggerDaily() {
    setBusy(true);
    try {
      const { data } = await apiClient.post('/reports/trigger-daily', {
        report_date: day,
        force_close_sessions: true,
        force_regenerate: true,
      });
      notify(`Generated reports for ${data.processed} employees`, 'success');
      await onRefresh();
      await loadReports();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    } finally {
      setBusy(false);
    }
  }

  const departments = Array.from(new Set(analytics.map((a) => a.department))).sort();
  const filtered = analytics.filter(
    (a) =>
      (!deptFilter || a.department === deptFilter) &&
      (a.name + ' ' + a.department).toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <div className="space-y-6">
      <Card
        title="Productivity Analytics & Report Exports"
        subtitle="Filter by date, department, or employee; export individual PDFs or consolidated PDF/Excel reports."
        action={
          <div className="flex flex-wrap items-center gap-2">
            {user?.role === 'ADMIN' && (
              <button
                disabled={busy}
                onClick={triggerDaily}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                <PlayCircle className="h-4 w-4" /> Trigger Daily Closeout & Reports
              </button>
            )}
            <button
              onClick={() => void handleDownload(`/reports/pdf?day=${day}`, `akshara-report-${day}.pdf`)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
            >
              <Download className="h-4 w-4" /> Consolidated PDF
            </button>
            <button
              onClick={() => void handleDownload(`/reports/xlsx?day=${day}`, `akshara-report-${day}.xlsx`)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-800 hover:bg-slate-50"
            >
              <Download className="h-4 w-4" /> Excel (.xlsx)
            </button>
          </div>
        }
      >
        <div className="mb-4 flex flex-wrap gap-3">
          <input
            type="date"
            value={day}
            onChange={(e) => onDayChange(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          />
          <select
            value={deptFilter}
            onChange={(e) => setDeptFilter(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          >
            <option value="">All Departments</option>
            {departments.map((d) => <option key={d}>{d}</option>)}
          </select>
          <input
            placeholder="Search employee..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-56 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          />
        </div>

        {filtered.length ? (
          <div className="space-y-3">
            {filtered.map((r) => (
              <div key={r.employee_id} className="rounded-lg border border-slate-200 p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-slate-900">{r.name} · <span className="text-slate-500">{r.department}</span></h3>
                    <p className="mt-0.5 text-xs text-slate-600">{r.observation}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone="emerald">Verified: {fmtHours(r.verified)}</Badge>
                    <Badge tone="amber">Unverified: {fmtHours(r.unverified_seconds)}</Badge>
                    <Badge tone="blue">Score: {r.contribution_score ?? 'N/A'}</Badge>
                    <button
                      onClick={() => void handleDownload(`/reports/daily/${r.employee_id}?day=${day}`, `akshara-daily-${r.employee_id}-${day}.pdf`)}
                      className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium hover:bg-slate-50"
                    >
                      PDF
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message="No analytics records match your filter." />
        )}
      </Card>

      <Card title="Generated Report Archive & Versions" subtitle="Persisted daily PDF and Excel reports">
        {reports.length ? (
          <div className="max-h-64 overflow-auto text-xs">
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="py-2">Date</th>
                  <th className="py-2">Scope / Employee</th>
                  <th className="py-2">Type</th>
                  <th className="py-2">Status</th>
                  <th className="py-2">Versions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reports.slice(0, 40).map((rep) => (
                  <tr key={rep.id}>
                    <td className="py-2">{rep.report_date}</td>
                    <td className="py-2">{rep.employee_name}</td>
                    <td className="py-2">{rep.report_type}</td>
                    <td className="py-2"><Badge tone="emerald">{rep.status}</Badge></td>
                    <td className="py-2">{rep.versions?.length || 1}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState message="No archived reports generated yet." />
        )}
      </Card>
    </div>
  );
}
