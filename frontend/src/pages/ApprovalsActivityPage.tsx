import React, { useEffect, useState } from 'react';
import { Badge, Card, EmptyState } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import type { ApprovalItem } from '../types';

const REQUEST_TYPES = [
  'Attendance correction',
  'Productive-time correction',
  'Missing work evidence',
  'Technical interruption',
  'Task completion review',
  'Break correction',
  'Schedule exception',
  'Leave request',
];

export function ApprovalsActivityPage({
  approvals,
  onRefresh,
}: {
  approvals: ApprovalItem[];
  onRefresh: () => Promise<void>;
}) {
  const { user, notify } = useAuth();
  const [activityEvents, setActivityEvents] = useState<any[]>([]);
  const [appUsage, setAppUsage] = useState<any[]>([]);
  const [form, setForm] = useState({
    request_type: 'Productive-time correction',
    target_date: new Date().toISOString().slice(0, 10),
    start_time: '',
    end_time: '',
    requested_category: 'verified',
    explanation: '',
  });

  async function loadActivity() {
    try {
      const [ev, apps] = await Promise.all([
        apiClient.get('/activity/events'),
        apiClient.get('/applications'),
      ]);
      setActivityEvents(ev.data);
      setAppUsage(apps.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadActivity();
  }, []);

  async function submitRequest(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/approvals', {
        ...form,
        start_time: form.start_time ? new Date(form.start_time).toISOString() : null,
        end_time: form.end_time ? new Date(form.end_time).toISOString() : null,
      });
      notify('Correction request submitted', 'success');
      setForm({ ...form, explanation: '' });
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function decide(id: number, approved: boolean, remarks: string) {
    try {
      await apiClient.post(`/approvals/${id}/decision`, { approved, remarks });
      notify(`Request ${approved ? 'approved' : 'rejected'} and productivity recalculated`, 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  return (
    <div className="space-y-6">
      <Card title="Submit Correction or Explanation Request" subtitle="Clarify unverified intervals, technical interruptions, or attendance">
        <form onSubmit={submitRequest} className="grid grid-cols-1 gap-3 sm:grid-cols-6">
          <select
            value={form.request_type}
            onChange={(e) => setForm({ ...form, request_type: e.target.value })}
            className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 text-xs"
          >
            {REQUEST_TYPES.map((t) => <option key={t}>{t}</option>)}
          </select>
          <input
            type="date"
            required
            value={form.target_date}
            onChange={(e) => setForm({ ...form, target_date: e.target.value })}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="datetime-local"
            value={form.start_time}
            onChange={(e) => setForm({ ...form, start_time: e.target.value })}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="datetime-local"
            value={form.end_time}
            onChange={(e) => setForm({ ...form, end_time: e.target.value })}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <select
            value={form.requested_category}
            onChange={(e) => setForm({ ...form, requested_category: e.target.value })}
            className="rounded-lg border border-slate-300 px-3 py-2 text-xs"
          >
            {['verified', 'client', 'task', 'indirect', 'business_app'].map((c) => <option key={c}>{c}</option>)}
          </select>
          <input
            required
            placeholder="Explanation and supporting context"
            value={form.explanation}
            onChange={(e) => setForm({ ...form, explanation: e.target.value })}
            className="sm:col-span-5 rounded-lg border border-slate-300 px-3 py-2 text-xs"
          />
          <button className="rounded-lg bg-blue-700 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-800">
            Submit Request
          </button>
        </form>
      </Card>

      <Card title={`Approval Queue & History (${approvals.length})`}>
        {approvals.length ? (
          <div className="space-y-3">
            {approvals.map((a) => (
              <div key={a.id} className="rounded-lg border border-slate-200 p-3.5 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-slate-900">{a.employee_name || `Employee #${a.employee_id}`}</span>
                    <span className="ml-2 text-xs text-slate-500">{a.request_type} · {a.target_date} · {a.requested_category}</span>
                  </div>
                  <Badge tone={a.status === 'APPROVED' ? 'emerald' : a.status === 'REJECTED' ? 'rose' : 'amber'}>
                    {a.status}
                  </Badge>
                </div>
                <p className="mt-1 text-xs text-slate-700">{a.explanation}</p>
                {a.decisions.length > 0 && (
                  <p className="mt-1 text-xs text-slate-500">
                    Decision: {a.decisions[0].decision} — {a.decisions[0].remarks}
                  </p>
                )}

                {['MANAGER', 'ADMIN'].includes(user?.role || '') && a.status === 'PENDING' && a.employee_id !== user?.id && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const fd = new FormData(e.currentTarget);
                      decide(a.id, fd.get('decision') === 'approve', String(fd.get('remarks')));
                    }}
                    className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-2.5"
                  >
                    <select name="decision" className="rounded border border-slate-300 px-2 py-1 text-xs">
                      <option value="approve">Approve</option>
                      <option value="reject">Reject</option>
                    </select>
                    <input name="remarks" required placeholder="Decision reason" className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs" />
                    <button className="rounded bg-emerald-600 px-3 py-1 text-xs font-semibold text-white hover:bg-emerald-700">
                      Record Decision
                    </button>
                  </form>
                )}
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message="No approval requests in your scope." />
        )}
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Recorded Activity Heartbeats" subtitle="Employee-visible aggregate counts and idle intervals">
          {activityEvents.length ? (
            <div className="max-h-64 overflow-auto text-xs">
              <table className="w-full text-left">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-1.5">Type</th>
                    <th className="py-1.5">Start</th>
                    <th className="py-1.5">Active (s)</th>
                    <th className="py-1.5">Idle (s)</th>
                    <th className="py-1.5">Offline Sync</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {activityEvents.slice(0, 30).map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-1.5">{ev.event_type}</td>
                      <td className="py-1.5">{ev.start_time.slice(11, 19)}</td>
                      <td className="py-1.5">{ev.active_seconds}</td>
                      <td className="py-1.5">{ev.idle_seconds}</td>
                      <td className="py-1.5">{ev.is_offline_synced ? 'Yes' : 'No'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState message="No activity heartbeats recorded yet." />
          )}
        </Card>

        <Card title="Approved Application Usage" subtitle="Foreground app categories without keystrokes or window contents">
          {appUsage.length ? (
            <div className="max-h-64 overflow-auto text-xs">
              <table className="w-full text-left">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-1.5">Application</th>
                    <th className="py-1.5">Category</th>
                    <th className="py-1.5">Duration (m)</th>
                    <th className="py-1.5">Approved</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {appUsage.slice(0, 30).map((ap) => (
                    <tr key={ap.id}>
                      <td className="py-1.5 font-medium">{ap.app_name}</td>
                      <td className="py-1.5">{ap.category}</td>
                      <td className="py-1.5">{Math.round(ap.duration_seconds / 60)}</td>
                      <td className="py-1.5"><Badge tone={ap.is_approved ? 'emerald' : 'amber'}>{ap.is_approved ? 'Yes' : 'No'}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState message="No application usage records yet." />
          )}
        </Card>
      </div>
    </div>
  );
}
