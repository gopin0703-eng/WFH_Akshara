import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Eye,
  FileSearch,
  Settings2,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react';
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import { formatLocalDateTime } from '../utils/datetime';

interface DashboardSummary {
  total_monitored_employees: number;
  currently_active_employees: number;
  idle_employees: number;
  employees_with_anomalies: number;
  unverified_employees: number;
  presence_checks_triggered: number;
  presence_checks_completed: number;
  pending_disputes: number;
}

interface EmployeeActivityRow {
  employee_id: number;
  employee_code: string;
  employee_name: string;
  department: string;
  online_minutes: number;
  validated_active_minutes: number;
  idle_minutes: number;
  suspicious_minutes: number;
  unverified_minutes: number;
  latest_status: string;
  anomaly_count: number;
  presence_status: string;
}

interface AuthenticityEventItem {
  id: number;
  event_uid: string;
  employee_id: number;
  employee_name: string;
  employee_code: string;
  department: string;
  window_start: string;
  window_end: string;
  source_mode: string;
  telemetry_complete: boolean;
  capability_status: string;
  classification: string;
  anomaly_category: string;
  anomaly_flags: string[];
  variety_score: number;
  mouse_move_count: number;
  mouse_click_count: number;
  scroll_count: number;
  keyboard_count: number;
  window_switch_count: number;
  stuck_touch_seconds: number;
  stationary_pointer_seconds: number;
  held_key_seconds: number;
  corroborated_portal: string | null;
  explanation_status: string;
}

interface DisputeItem {
  id: number;
  authenticity_event_id: number;
  employee_id: number;
  employee_name: string;
  reason_category: string;
  explanation: string;
  status: string;
  review_remarks: string;
  created_at: string;
}

const STATUS_BADGE: Record<string, string> = {
  ACTIVE: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  IDLE: 'bg-slate-100 text-slate-700 border-slate-200',
  SUSPICIOUS: 'bg-amber-50 text-amber-800 border-amber-200',
  UNVERIFIED: 'bg-indigo-50 text-indigo-700 border-indigo-200',
};

export function ActivityAuthenticityPage() {
  const { user, notify } = useAuth();
  const [tab, setTab] = useState<'overview' | 'anomalies' | 'presence' | 'disputes' | 'config'>('overview');
  const [loading, setLoading] = useState(true);
  const [enabled, setEnabled] = useState(false);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [employees, setEmployees] = useState<EmployeeActivityRow[]>([]);
  const [anomalies, setAnomalies] = useState<AuthenticityEventItem[]>([]);
  const [presenceChecks, setPresenceChecks] = useState<any[]>([]);
  const [disputes, setDisputes] = useState<DisputeItem[]>([]);

  // Filters
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [deptFilter, setDeptFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [anomalyFilter, setAnomalyFilter] = useState('');

  // Drill-downs
  const [selectedEmpReport, setSelectedEmpReport] = useState<any | null>(null);
  const [selectedAnomaly, setSelectedAnomaly] = useState<any | null>(null);
  const [reviewRemarks, setReviewRemarks] = useState('');

  // Admin Config
  const [cfg, setCfg] = useState<any>(null);

  const isAuthorized = Boolean(user && (user.role === 'ADMIN' || user.role === 'MANAGEMENT'));

  const loadAll = useCallback(async () => {
    if (!isAuthorized) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (startDate) params.set('start_date', startDate);
      if (endDate) params.set('end_date', endDate);
      if (deptFilter) params.set('department', deptFilter);
      if (statusFilter) params.set('classification', statusFilter);
      if (anomalyFilter) params.set('anomaly_category', anomalyFilter);

      const [dashRes, cfgRes] = await Promise.all([
        apiClient.get(`/authenticity/dashboard?${params.toString()}`),
        apiClient.get('/authenticity/config'),
      ]);
      setEnabled(Boolean(dashRes.data.enabled));
      setSummary(dashRes.data.summary);
      setEmployees(dashRes.data.employees || []);
      setAnomalies(dashRes.data.anomalies || []);
      setPresenceChecks(dashRes.data.presence_checks || []);
      setDisputes(dashRes.data.disputes || []);
      setCfg(cfgRes.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    } finally {
      setLoading(false);
    }
  }, [isAuthorized, startDate, endDate, deptFilter, statusFilter, anomalyFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  if (!user || (user.role !== 'ADMIN' && user.role !== 'MANAGEMENT')) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
        Access denied. Activity Authenticity dashboards are restricted to Administrators and Management.
      </div>
    );
  }

  async function openEmployeeReport(empId: number) {
    try {
      const { data } = await apiClient.get(`/authenticity/employees/${empId}/report`);
      setSelectedEmpReport(data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function openAnomalyDetail(eventId: number) {
    try {
      const { data } = await apiClient.get(`/authenticity/events/${eventId}`);
      setSelectedAnomaly(data);
      setReviewRemarks('');
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function requestExplanation(eventId: number) {
    try {
      await apiClient.post(`/authenticity/events/${eventId}/request-explanation`);
      setSelectedAnomaly(null);
      notify('Explanation request sent to employee.', 'success');
      void loadAll();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function reviewDispute(disputeId: number, decision: 'APPROVED' | 'REJECTED' | 'ACKNOWLEDGED') {
    if (!reviewRemarks.trim()) {
      notify('Please enter review remarks before submitting.', 'error');
      return;
    }
    try {
      await apiClient.post(`/authenticity/disputes/${disputeId}/review`, {
        decision,
        remarks: reviewRemarks.trim(),
      });
      notify(`Dispute ${decision.toLowerCase()} and productivity recalculated.`, 'success');
      setReviewRemarks('');
      setSelectedAnomaly(null);
      void loadAll();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function saveConfig() {
    if (!cfg) return;
    try {
      const { data } = await apiClient.put('/authenticity/config', cfg);
      setCfg(data);
      setEnabled(Boolean(data.enabled));
      notify('Activity Authenticity configuration saved.', 'success');
      void loadAll();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  const departments = Array.from(new Set(employees.map((e) => e.department).filter(Boolean)));
  const statusRank: Record<string, number> = { ACTIVE: 0, SUSPICIOUS: 1, IDLE: 2, UNVERIFIED: 3 };
  const sortedEmployees = [...employees].sort((a, b) => {
    const rDiff = (statusRank[a.latest_status] ?? 9) - (statusRank[b.latest_status] ?? 9);
    if (rDiff !== 0) return rDiff;
    if (b.validated_active_minutes !== a.validated_active_minutes) {
      return b.validated_active_minutes - a.validated_active_minutes;
    }
    if (b.online_minutes !== a.online_minutes) {
      return b.online_minutes - a.online_minutes;
    }
    return a.employee_name.localeCompare(b.employee_name);
  });
  const activeEmployeeNames = sortedEmployees
    .filter((e) => e.latest_status === 'ACTIVE')
    .map((e) => e.employee_name);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Activity Authenticity Detection</h1>
          <p className="text-xs text-slate-500">
            Privacy-preserving aggregate interaction signals, presence verification, and human-reviewed anomaly workflows.
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
            enabled ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-slate-200 bg-slate-100 text-slate-600'
          }`}
        >
          {enabled ? <ShieldCheck className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
          {enabled ? 'Feature Flag: Enabled' : 'Feature Flag: Disabled (Default Safe Mode)'}
        </span>
      </div>

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {[
          ['overview', 'Activity Overview'],
          ['anomalies', `Detected Anomalies (${anomalies.length})`],
          ['presence', `Presence Verification (${presenceChecks.length})`],
          ['disputes', `Disputes & Reviews (${disputes.length})`],
          ...(user.role === 'ADMIN' ? [['config', 'Thresholds & Feature Flag']] : []),
        ].map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key as any)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              tab === key ? 'bg-blue-700 text-white' : 'bg-white text-slate-600 hover:bg-slate-100'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Summary Cards */}
      {summary && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {[
            ['Monitored Employees', summary.total_monitored_employees, Activity],
            ['Currently Active', summary.currently_active_employees, CheckCircle2],
            ['Idle Employees', summary.idle_employees, Clock],
            ['With Input Anomalies', summary.employees_with_anomalies, AlertTriangle],
            ['Unverified Employees', summary.unverified_employees, FileSearch],
            ['Presence Checks Triggered', summary.presence_checks_triggered, ShieldAlert],
            ['Presence Checks Completed', summary.presence_checks_completed, ShieldCheck],
            ['Pending Disputes', summary.pending_disputes, Settings2],
          ].map(([label, val, Icon]: any) => (
            <div key={label} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between text-xs text-slate-500">
                <span>{label}</span>
                <Icon className="h-4 w-4 text-blue-600" />
              </div>
              <p className="mt-1.5 text-2xl font-bold text-slate-900">{val}</p>
              {label === 'Currently Active' && activeEmployeeNames.length > 0 && (
                <p className="mt-1 truncate text-[11px] font-medium text-emerald-700" title={activeEmployeeNames.join(', ')}>
                  {activeEmployeeNames.join(', ')}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3">
        <input
          type="date"
          value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
        <input
          type="date"
          value={endDate}
          onChange={(e) => setEndDate(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        />
        <select
          value={deptFilter}
          onChange={(e) => setDeptFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Departments</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Statuses</option>
          <option value="ACTIVE">ACTIVE</option>
          <option value="IDLE">IDLE</option>
          <option value="SUSPICIOUS">SUSPICIOUS</option>
          <option value="UNVERIFIED">UNVERIFIED</option>
        </select>
        <select
          value={anomalyFilter}
          onChange={(e) => setAnomalyFilter(e.target.value)}
          className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
        >
          <option value="">All Anomaly Types</option>
          <option value="STUCK_TOUCH">STUCK_TOUCH</option>
          <option value="HELD_KEY">HELD_KEY</option>
          <option value="STATIONARY_POINTER">STATIONARY_POINTER</option>
          <option value="REPETITIVE_MOVEMENT">REPETITIVE_MOVEMENT</option>
          <option value="REPETITIVE_CLICKING">REPETITIVE_CLICKING</option>
        </select>
      </div>

      {/* Overview Tab */}
      {tab === 'overview' && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Employee</th>
                <th className="px-4 py-3">Department</th>
                <th className="px-4 py-3">Online (m)</th>
                <th className="px-4 py-3">Active (m)</th>
                <th className="px-4 py-3">Idle (m)</th>
                <th className="px-4 py-3">Suspicious (m)</th>
                <th className="px-4 py-3">Unverified (m)</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Anomalies</th>
                <th className="px-4 py-3">Presence</th>
                <th className="px-4 py-3">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading ? (
                <tr>
                  <td colSpan={11} className="px-4 py-6 text-center text-slate-400">
                    Loading activity authenticity records...
                  </td>
                </tr>
              ) : sortedEmployees.length === 0 ? (
                <tr>
                  <td colSpan={11} className="px-4 py-6 text-center text-slate-400">
                    No monitored employees match the current filters.
                  </td>
                </tr>
              ) : (
                sortedEmployees.map((row) => (
                  <tr key={row.employee_id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-medium text-slate-900">
                      {row.employee_name}{' '}
                      <span className="text-[11px] text-slate-400">({row.employee_code})</span>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{row.department}</td>
                    <td className="px-4 py-3">{row.online_minutes}</td>
                    <td className="px-4 py-3 font-semibold text-emerald-700">{row.validated_active_minutes}</td>
                    <td className="px-4 py-3">{row.idle_minutes}</td>
                    <td className="px-4 py-3 font-semibold text-amber-700">{row.suspicious_minutes}</td>
                    <td className="px-4 py-3 text-indigo-700">{row.unverified_minutes}</td>
                    <td className="px-4 py-3">
                      <span className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${STATUS_BADGE[row.latest_status] || ''}`}>
                        {row.latest_status}
                      </span>
                    </td>
                    <td className="px-4 py-3">{row.anomaly_count}</td>
                    <td className="px-4 py-3 text-slate-600">{row.presence_status}</td>
                    <td className="px-4 py-3">
                      <button
                        onClick={() => openEmployeeReport(row.employee_id)}
                        className="inline-flex items-center gap-1 rounded bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                      >
                        <Eye className="h-3 w-3" /> View Details
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Anomalies Tab */}
      {tab === 'anomalies' && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Employee</th>
                <th className="px-4 py-3">Window (Local)</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Variety Score</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Explanation</th>
                <th className="px-4 py-3">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {anomalies.map((a) => (
                <tr key={a.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3 font-medium text-slate-900">{a.employee_name}</td>
                  <td className="px-4 py-3 text-slate-600">{formatLocalDateTime(a.window_start, false)}</td>
                  <td className="px-4 py-3 font-semibold text-amber-800">{a.anomaly_category}</td>
                  <td className="px-4 py-3">{a.variety_score}</td>
                  <td className="px-4 py-3">{a.source_mode}</td>
                  <td className="px-4 py-3">{a.explanation_status}</td>
                  <td className="px-4 py-3">
                    <button
                      onClick={() => openAnomalyDetail(a.id)}
                      className="rounded bg-slate-900 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-slate-800"
                    >
                      Inspect & Review
                    </button>
                  </td>
                </tr>
              ))}
              {anomalies.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-slate-400">
                    No input anomalies detected in the selected range.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {/* Presence Tab */}
      {tab === 'presence' && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Employee</th>
                <th className="px-4 py-3">Trigger Reason</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Prompted At</th>
                <th className="px-4 py-3">Responded At</th>
                <th className="px-4 py-3">Deferral Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {presenceChecks.map((p) => (
                <tr key={p.id}>
                  <td className="px-4 py-3 font-medium">{p.employee_name}</td>
                  <td className="px-4 py-3">{p.trigger_reason}</td>
                  <td className="px-4 py-3 font-semibold">{p.status}</td>
                  <td className="px-4 py-3 text-slate-500">{formatLocalDateTime(p.prompted_at)}</td>
                  <td className="px-4 py-3 text-slate-500">{p.responded_at ? formatLocalDateTime(p.responded_at) : '—'}</td>
                  <td className="px-4 py-3 text-slate-600">{p.deferral_reason || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Disputes Tab */}
      {tab === 'disputes' && (
        <div className="space-y-3">
          {disputes.map((d) => (
            <div key={d.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold text-slate-900">{d.employee_name}</span> ·{' '}
                  <span className="rounded bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700">
                    {d.reason_category}
                  </span>
                </div>
                <span className="text-xs font-semibold text-slate-600">Status: {d.status}</span>
              </div>
              <p className="mt-2 text-xs text-slate-700">{d.explanation}</p>
              {d.status === 'PENDING' && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <input
                    value={reviewRemarks}
                    onChange={(e) => setReviewRemarks(e.target.value)}
                    placeholder="Enter human review remarks..."
                    className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                  <button
                    onClick={() => reviewDispute(d.id, 'APPROVED')}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    Approve / False Positive
                  </button>
                  <button
                    onClick={() => reviewDispute(d.id, 'ACKNOWLEDGED')}
                    className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
                  >
                    Acknowledge Legitimate Work
                  </button>
                  <button
                    onClick={() => reviewDispute(d.id, 'REJECTED')}
                    className="rounded-lg bg-rose-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-700"
                  >
                    Reject
                  </button>
                </div>
              )}
            </div>
          ))}
          {disputes.length === 0 && (
            <div className="rounded-xl border border-slate-200 bg-white p-6 text-center text-xs text-slate-400">
              No employee explanations or disputes submitted yet.
            </div>
          )}
        </div>
      )}

      {/* Admin Config Tab */}
      {tab === 'config' && user.role === 'ADMIN' && cfg && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-bold text-slate-900">Detection Thresholds & Feature Flag (Admin Only)</h2>
          <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
            <label className="flex items-center gap-2 text-xs font-semibold text-slate-800">
              <input
                type="checkbox"
                checked={Boolean(cfg.enabled)}
                onChange={(e) => setCfg({ ...cfg, enabled: e.target.checked })}
              />
              Enable Activity Authenticity Detection
            </label>
            <label className="text-xs text-slate-700">
              Stuck-Touch Threshold (sec)
              <input
                type="number"
                value={cfg.stuck_touch_threshold_sec}
                onChange={(e) => setCfg({ ...cfg, stuck_touch_threshold_sec: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="text-xs text-slate-700">
              Stationary Tolerance (px)
              <input
                type="number"
                value={cfg.stationary_tolerance_px}
                onChange={(e) => setCfg({ ...cfg, stationary_tolerance_px: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="text-xs text-slate-700">
              Stationary Duration (sec)
              <input
                type="number"
                value={cfg.stationary_duration_sec}
                onChange={(e) => setCfg({ ...cfg, stationary_duration_sec: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="text-xs text-slate-700">
              Presence Timeout (sec)
              <input
                type="number"
                value={cfg.presence_timeout_sec}
                onChange={(e) => setCfg({ ...cfg, presence_timeout_sec: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </label>
            <label className="text-xs text-slate-700">
              Presence Cooldown (min)
              <input
                type="number"
                value={cfg.presence_cooldown_min}
                onChange={(e) => setCfg({ ...cfg, presence_cooldown_min: Number(e.target.value) })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-1.5"
              />
            </label>
          </div>
          <button
            onClick={saveConfig}
            className="mt-4 rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800"
          >
            Save Configuration
          </button>
        </div>
      )}

      {/* Individual Employee Report Modal */}
      {selectedEmpReport && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  {selectedEmpReport.employee.name} — Activity Authenticity Report
                </h3>
                <p className="text-xs text-slate-500">{selectedEmpReport.employee.department}</p>
              </div>
              <button onClick={() => setSelectedEmpReport(null)}>
                <X className="h-5 w-5 text-slate-500" />
              </button>
            </div>
            <div className="mt-4 grid grid-cols-4 gap-2 text-center text-xs">
              <div className="rounded-lg bg-slate-50 p-2.5">
                <p className="text-slate-500">Online</p>
                <p className="text-lg font-bold">{selectedEmpReport.online_minutes}m</p>
              </div>
              <div className="rounded-lg bg-emerald-50 p-2.5">
                <p className="text-emerald-700">Validated Active</p>
                <p className="text-lg font-bold text-emerald-800">{selectedEmpReport.validated_active_minutes}m</p>
              </div>
              <div className="rounded-lg bg-amber-50 p-2.5">
                <p className="text-amber-700">Suspicious</p>
                <p className="text-lg font-bold text-amber-800">{selectedEmpReport.suspicious_minutes}m</p>
              </div>
              <div className="rounded-lg bg-indigo-50 p-2.5">
                <p className="text-indigo-700">Unverified</p>
                <p className="text-lg font-bold text-indigo-800">{selectedEmpReport.unverified_minutes}m</p>
              </div>
            </div>

            {selectedEmpReport.hourly_variety_chart?.length > 0 && (
              <div className="mt-4 h-48 w-full">
                <p className="mb-1 text-xs font-semibold text-slate-700">Hourly Interaction Variety Score</p>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={selectedEmpReport.hourly_variety_chart}>
                    <XAxis dataKey="hour" tick={{ fontSize: 10 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 10 }} />
                    <Tooltip />
                    <Bar dataKey="avg_variety_score" fill="#1d4ed8" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}

            <div className="mt-4 grid gap-3 md:grid-cols-2 text-xs">
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="font-semibold text-slate-800">Work-Output Evidence</p>
                {selectedEmpReport.work_output_evidence?.slice(0, 5).map((w: any) => (
                  <p key={w.id} className="mt-1 text-slate-600">
                    [{w.portal}] {w.title} ({w.status})
                  </p>
                ))}
                {(!selectedEmpReport.work_output_evidence || selectedEmpReport.work_output_evidence.length === 0) && (
                  <p className="mt-1 text-slate-400">No recent portal records.</p>
                )}
              </div>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="font-semibold text-slate-800">Presence & Anomaly History</p>
                <p className="mt-1 text-slate-600">Stuck-Touch Events: {selectedEmpReport.stuck_touch_history?.length || 0}</p>
                <p className="text-slate-600">Stationary Pointer Events: {selectedEmpReport.stationary_pointer_history?.length || 0}</p>
                <p className="text-slate-600">Repetitive Input Events: {selectedEmpReport.repetitive_input_history?.length || 0}</p>
                <p className="text-slate-600">Presence Checks: {selectedEmpReport.presence_history?.length || 0}</p>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Anomaly Detail & Review Modal */}
      {selectedAnomaly && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-xl rounded-2xl bg-white p-6 shadow-2xl text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-slate-900">Anomaly Detail & Review</h3>
              <button onClick={() => setSelectedAnomaly(null)}>
                <X className="h-5 w-5 text-slate-500" />
              </button>
            </div>
            <div className="mt-3 grid grid-cols-2 gap-2 rounded-lg bg-slate-50 p-3">
              <p><strong>Employee:</strong> {selectedAnomaly.event.employee_name}</p>
              <p><strong>Category:</strong> {selectedAnomaly.event.anomaly_category}</p>
              <p><strong>Held Touch:</strong> {selectedAnomaly.event.stuck_touch_seconds}s</p>
              <p><strong>Stationary Pointer:</strong> {selectedAnomaly.event.stationary_pointer_seconds}s</p>
              <p><strong>Variety Score:</strong> {selectedAnomaly.event.variety_score}</p>
              <p><strong>Source:</strong> {selectedAnomaly.event.source_mode} ({selectedAnomaly.event.capability_status})</p>
              <p><strong>Counts:</strong> M:{selectedAnomaly.event.mouse_move_count} C:{selectedAnomaly.event.mouse_click_count} S:{selectedAnomaly.event.scroll_count} K:{selectedAnomaly.event.keyboard_count}</p>
              <p><strong>Work Evidence:</strong> {selectedAnomaly.event.corroborated_portal || 'None recorded'}</p>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <button
                onClick={() => requestExplanation(selectedAnomaly.event.id)}
                className="rounded-lg bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800"
              >
                Request Employee Explanation
              </button>
              <button
                onClick={() => setSelectedAnomaly(null)}
                className="rounded-lg border border-slate-300 px-3 py-1.5 font-semibold text-slate-700"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
