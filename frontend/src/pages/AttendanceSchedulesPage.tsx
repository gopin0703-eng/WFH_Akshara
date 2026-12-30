import React, { useEffect, useState } from 'react';
import { Badge, Card, EmptyState, fmtHours } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import { formatLocalDateTime } from '../utils/datetime';
import type { DashboardData } from '../types';

export function AttendanceSchedulesPage({ dash }: { dash: DashboardData | null }) {
  const { user, notify } = useAuth();
  const [attendance, setAttendance] = useState<any[]>([]);
  const [schedules, setSchedules] = useState<any[]>([]);
  const [holidays, setHolidays] = useState<any[]>([]);
  const [leaves, setLeaves] = useState<any[]>([]);
  const [leaveForm, setLeaveForm] = useState({ leave_type: 'Casual', start_date: '', end_date: '', reason: '' });

  async function loadAll() {
    try {
      const [att, sch, hol, lv] = await Promise.all([
        apiClient.get('/attendance'),
        apiClient.get('/schedules'),
        apiClient.get('/holidays'),
        apiClient.get('/leaves'),
      ]);
      setAttendance(att.data);
      setSchedules(sch.data);
      setHolidays(hol.data);
      setLeaves(lv.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadAll();
  }, []);

  async function submitLeave(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/leaves', leaveForm);
      notify('Leave request submitted', 'success');
      setLeaveForm({ leave_type: 'Casual', start_date: '', end_date: '', reason: '' });
      await loadAll();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function reviewLeave(id: number, approved: boolean) {
    try {
      await apiClient.post(`/leaves/${id}/review`, { approved, remarks: approved ? 'Approved' : 'Rejected' });
      notify(`Leave ${approved ? 'approved' : 'rejected'}`, 'success');
      await loadAll();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  return (
    <div className="space-y-6">
      <Card title="Today's Work Sessions" subtitle={`Reporting Date: ${dash?.date ?? ''}`}>
        {dash?.sessions.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-2">Employee</th>
                  <th className="py-2">Check-in (Local)</th>
                  <th className="py-2">Check-out (Local)</th>
                  <th className="py-2">Total</th>
                  <th className="py-2">Break</th>
                  <th className="py-2">Auto-Closed</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {dash.sessions.map((s) => (
                  <tr key={s.id}>
                    <td className="py-2.5 font-medium">{dash.people.find((p) => p.id === s.employee_id)?.name ?? s.employee_id}</td>
                    <td className="py-2.5 text-slate-600">{formatLocalDateTime(s.started)}</td>
                    <td className="py-2.5 text-slate-600">{s.ended ? formatLocalDateTime(s.ended) : 'Open'}</td>
                    <td className="py-2.5">{fmtHours(s.seconds)}</td>
                    <td className="py-2.5">{fmtHours(s.break_seconds)}</td>
                    <td className="py-2.5"><Badge tone={s.auto_closed ? 'blue' : 'slate'}>{s.auto_closed ? 'Yes' : 'No'}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState message="No active or completed sessions recorded today." />
        )}
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Configured Work Schedules" subtitle="Approved standard and flexible work schedules">
          <div className="space-y-2.5">
            {schedules.map((sc) => (
              <div key={sc.id} className="flex items-center justify-between rounded-lg border border-slate-100 bg-slate-50 p-3 text-sm">
                <div>
                  <p className="font-semibold text-slate-900">{sc.name}</p>
                  <p className="text-xs text-slate-500">
                    {sc.working_days} · {sc.start_time}–{sc.end_time} ({sc.timezone}) · Break {sc.break_allowance_minutes}m
                  </p>
                </div>
                <div className="flex gap-1.5">
                  {sc.is_default && <Badge tone="blue">Default</Badge>}
                  {sc.is_overnight && <Badge tone="amber">Overnight</Badge>}
                  {sc.is_flexible && <Badge tone="emerald">Flexible</Badge>}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card title="Leave Requests & Holidays">
          <form onSubmit={submitLeave} className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <select
              value={leaveForm.leave_type}
              onChange={(e) => setLeaveForm({ ...leaveForm, leave_type: e.target.value })}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            >
              <option>Casual</option>
              <option>Sick</option>
              <option>Earned</option>
            </select>
            <input
              type="date"
              required
              value={leaveForm.start_date}
              onChange={(e) => setLeaveForm({ ...leaveForm, start_date: e.target.value })}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
            <input
              type="date"
              required
              value={leaveForm.end_date}
              onChange={(e) => setLeaveForm({ ...leaveForm, end_date: e.target.value })}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
            <button className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800">
              Request Leave
            </button>
            <input
              type="text"
              required
              placeholder="Reason for leave"
              value={leaveForm.reason}
              onChange={(e) => setLeaveForm({ ...leaveForm, reason: e.target.value })}
              className="col-span-2 sm:col-span-4 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            />
          </form>

          <div className="max-h-48 space-y-2 overflow-y-auto">
            {leaves.map((lv) => (
              <div key={lv.id} className="flex items-center justify-between rounded-lg border border-slate-100 p-2.5 text-xs">
                <div>
                  <span className="font-semibold">{lv.leave_type}</span> ({lv.start_date} to {lv.end_date}) — {lv.reason}
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={lv.status === 'APPROVED' ? 'emerald' : lv.status === 'REJECTED' ? 'rose' : 'amber'}>
                    {lv.status}
                  </Badge>
                  {['MANAGER', 'ADMIN'].includes(user?.role || '') && lv.status === 'PENDING' && lv.employee_id !== user?.id && (
                    <>
                      <button onClick={() => reviewLeave(lv.id, true)} className="text-emerald-700 hover:underline">Approve</button>
                      <button onClick={() => reviewLeave(lv.id, false)} className="text-rose-700 hover:underline">Reject</button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="mt-4 border-t border-slate-100 pt-3">
            <p className="text-xs font-semibold uppercase text-slate-500">Upcoming Public Holidays</p>
            <div className="mt-1.5 flex flex-wrap gap-2">
              {holidays.map((h) => (
                <Badge key={h.id} tone="slate">{h.holiday_date}: {h.name}</Badge>
              ))}
            </div>
          </div>
        </Card>
      </div>

      {user?.role === 'ADMIN' && (
        <Card title="Historical Attendance Register" subtitle="Latest 50 finalized and active attendance records">
          {attendance.length ? (
            <div className="max-h-80 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 uppercase text-slate-500">
                  <tr>
                    <th className="py-2">Date</th>
                    <th className="py-2">Employee</th>
                    <th className="py-2">Emp ID</th>
                    <th className="py-2">Actual (m)</th>
                    <th className="py-2">Verified (m)</th>
                    <th className="py-2">Break (m)</th>
                    <th className="py-2">Compliance</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {attendance.slice(0, 50).map((a) => (
                    <tr key={a.id}>
                      <td className="py-2">{a.work_date}</td>
                      <td className="py-2 font-medium text-slate-900">
                        {dash?.people.find((p) => p.id === a.employee_id)?.name ?? '—'}
                      </td>
                      <td className="py-2">#{a.employee_id}</td>
                      <td className="py-2">{a.actual_work_minutes}</td>
                      <td className="py-2">{a.verified_productive_minutes}</td>
                      <td className="py-2">{a.break_minutes}</td>
                      <td className="py-2">{a.schedule_compliance_pct}%</td>
                      <td className="py-2"><Badge tone="emerald">{a.status}</Badge></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState message="No attendance records found." />
          )}
        </Card>
      )}
    </div>
  );
}
