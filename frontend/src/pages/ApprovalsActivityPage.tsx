import React, { useEffect, useState } from 'react';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Badge, Card, EmptyState } from '../components/ui';
import { EmployeeAuthenticityPanel } from '../components/EmployeeAuthenticityPanel';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import { formatLocalDateTime } from '../utils/datetime';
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
  const [hourlyDist, setHourlyDist] = useState<any>(null);
  const [webcamData, setWebcamData] = useState<any>(null);
  const [webcamEnabled, setWebcamEnabled] = useState(false);
  const [screenshotData, setScreenshotData] = useState<any>(null);
  const [screenshotEnabled, setScreenshotEnabled] = useState(false);
  const [activityDay, setActivityDay] = useState<string>(new Date().toISOString().slice(0, 10));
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
      const isAdmin = user?.role === 'ADMIN';
      const [ev, apps, hd, opts, cam, scr] = await Promise.all([
        apiClient.get('/activity/events'),
        apiClient.get('/applications'),
        apiClient.get(`/activity/hourly-distribution?day=${activityDay}`),
        apiClient.get('/privacy/monitoring-options'),
        isAdmin ? apiClient.get('/activity/webcam-signals') : Promise.resolve({ data: null }),
        isAdmin ? apiClient.get('/activity/screenshots') : Promise.resolve({ data: null }),
      ]);
      setActivityEvents(ev.data);
      setAppUsage(apps.data);
      setHourlyDist(hd.data);
      setWebcamData(cam.data);
      setScreenshotData(scr.data);
      setWebcamEnabled(Boolean(opts.data?.webcam_attention?.enabled));
      setScreenshotEnabled(Boolean(opts.data?.screenshot_verification?.enabled));
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function sendSimulatedScreenshot(triggerType: 'configurable_interval' | 'review_trigger') {
    try {
      await apiClient.post('/activity/screenshots', {
        trigger_type: triggerType,
        interval_minutes: 30,
        sensitive_redaction_applied: true,
        retention_days: 30,
        is_simulated: true,
      });
      notify('Simulated disclosed screenshot event logged', 'success');
      await loadActivity();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function sendSimulatedWebcam(present: boolean, gaze: boolean) {
    try {
      await apiClient.post('/activity/webcam-signals', {
        face_present: present,
        face_visible: present,
        screen_facing_gaze: gaze,
        workstation_absent: !present,
        is_simulated: true,
      });
      notify('Simulated supporting webcam attention signal recorded', 'success');
      await loadActivity();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadActivity();
  }, [activityDay]);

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
      {user?.role !== 'ADMIN' && (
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
      )}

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

      <Card
        title="Hourly Activity Distribution & Interaction Frequencies"
        subtitle="Interaction counts and timestamps only — no typed content, passwords, or clipboard contents are ever captured."
        action={
          <input
            type="date"
            value={activityDay}
            onChange={(e) => setActivityDay(e.target.value)}
            className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs"
          />
        }
      >
        {hourlyDist && (
          <div className="mb-4 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
            <div className="rounded-lg bg-slate-50 p-2.5">
              <p className="text-slate-500">Active Time</p>
              <p className="font-bold text-slate-900">{Math.round((hourlyDist.total_active_seconds || 0) / 60)} min</p>
            </div>
            <div className="rounded-lg bg-slate-50 p-2.5">
              <p className="text-slate-500">Inactive Time</p>
              <p className="font-bold text-slate-900">{Math.round((hourlyDist.total_idle_seconds || 0) / 60)} min</p>
            </div>
            <div className="rounded-lg bg-slate-50 p-2.5">
              <p className="text-slate-500">Max Continuous Inactivity</p>
              <p className="font-bold text-slate-900">{Math.round((hourlyDist.max_continuous_inactivity_seconds || 0) / 60)} min</p>
            </div>
            <div className="rounded-lg bg-slate-50 p-2.5">
              <p className="text-slate-500">Last Interaction (Local)</p>
              <p className="font-bold text-slate-900">{hourlyDist.last_interaction_at ? formatLocalDateTime(hourlyDist.last_interaction_at) : '—'}</p>
            </div>
          </div>
        )}
        {hourlyDist?.hours?.some((h: any) => h.active_seconds > 0 || h.idle_seconds > 0) ? (
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={hourlyDist.hours.map((h: any) => ({
                  hour: h.hour.slice(0, 2),
                  activeMin: Math.round(h.active_seconds / 60),
                  idleMin: Math.round(h.idle_seconds / 60),
                }))}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="hour" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend />
                <Bar dataKey="activeMin" name="Active (min)" stackId="a" fill="#10b981" />
                <Bar dataKey="idleMin" name="Inactive (min)" stackId="a" fill="#f59e0b" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <EmptyState message="No hourly activity intervals recorded for this date. Select yesterday for seeded demo telemetry." />
        )}
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Recorded Activity Telemetry" subtitle="Keyboard, mouse move/click, scroll counts, continuous inactivity, and last interaction">
          {activityEvents.length ? (
            <div className="max-h-64 overflow-auto text-xs">
              <table className="w-full text-left">
                <thead className="border-b border-slate-200 text-slate-500">
                  <tr>
                    <th className="py-1.5">Start</th>
                    <th className="py-1.5">KB</th>
                    <th className="py-1.5">Move</th>
                    <th className="py-1.5">Click</th>
                    <th className="py-1.5">Scroll</th>
                    <th className="py-1.5">Active/Idle</th>
                    <th className="py-1.5">Cont. Idle</th>
                    <th className="py-1.5">Last Int.</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {activityEvents.slice(0, 30).map((ev) => (
                    <tr key={ev.id}>
                      <td className="py-1.5">{formatLocalDateTime(ev.start_time)}</td>
                      <td className="py-1.5 font-semibold">{ev.keyboard_count ?? 0}</td>
                      <td className="py-1.5">{ev.mouse_move_count ?? 0}</td>
                      <td className="py-1.5 font-semibold">{ev.mouse_click_count ?? 0}</td>
                      <td className="py-1.5">{ev.scroll_count ?? 0}</td>
                      <td className="py-1.5">{ev.active_seconds}s / {ev.idle_seconds}s</td>
                      <td className="py-1.5">{ev.continuous_inactivity_seconds ?? 0}s</td>
                      <td className="py-1.5">{ev.last_interaction_at ? formatLocalDateTime(ev.last_interaction_at) : '—'}</td>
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

      {user?.role === 'ADMIN' && (
        <>
          <Card
            title="Optional Webcam Attention Signals (Supporting Indicator Only)"
        subtitle={webcamData?.supporting_indicator_note || 'Disabled by default; no facial identity recognition, emotion inference, or raw video retention.'}
        action={
          <div className="flex items-center gap-2">
            <Badge tone={webcamEnabled ? 'emerald' : 'slate'}>{webcamEnabled ? 'Consented (Simulated)' : 'Disabled by Default'}</Badge>
            {webcamEnabled && ['EMPLOYEE', 'MANAGER'].includes(user?.role || '') && (
              <>
                <button onClick={() => sendSimulatedWebcam(true, true)} className="rounded bg-blue-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-800">
                  Log Screen-Facing
                </button>
                <button onClick={() => sendSimulatedWebcam(false, false)} className="rounded bg-amber-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-amber-700">
                  Log Workstation Absent
                </button>
              </>
            )}
          </div>
        }
      >
        {webcamData?.events?.length ? (
          <div className="max-h-52 overflow-auto text-xs">
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-1.5">Timestamp (Local)</th>
                  <th className="py-1.5">Face Present</th>
                  <th className="py-1.5">Face Visible</th>
                  <th className="py-1.5">Screen-Facing Gaze</th>
                  <th className="py-1.5">Workstation Absent</th>
                  <th className="py-1.5">Mode</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {webcamData.events.slice(0, 20).map((w: any) => (
                  <tr key={w.id}>
                    <td className="py-1.5">{formatLocalDateTime(w.recorded_at)}</td>
                    <td className="py-1.5">{w.face_present ? 'Yes' : 'No'}</td>
                    <td className="py-1.5">{w.face_visible ? 'Yes' : 'No'}</td>
                    <td className="py-1.5">{w.screen_facing_gaze ? 'Yes' : 'No'}</td>
                    <td className="py-1.5">{w.workstation_absent ? 'Yes' : 'No'}</td>
                    <td className="py-1.5"><Badge tone="slate">{w.is_simulated ? 'Simulated' : 'Hardware'}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState message={webcamEnabled ? 'No webcam attention signals recorded yet during an active session.' : 'Disabled by default. Authorize under Directory & Privacy to test simulated supporting signals.'} />
        )}
      </Card>

      <Card
        title="Disclosed Screenshot Verification (Limited & Retention-Bound)"
        subtitle={screenshotData?.policy_note || 'No continuous recording; sensitive-info redaction, 30-day retention, and access audit logging.'}
        action={
          <div className="flex items-center gap-2">
            <Badge tone={screenshotEnabled ? 'emerald' : 'slate'}>{screenshotEnabled ? 'Disclosed Indicator Active' : 'Disabled by Default'}</Badge>
            {screenshotEnabled && ['EMPLOYEE', 'MANAGER'].includes(user?.role || '') && (
              <>
                <button onClick={() => sendSimulatedScreenshot('configurable_interval')} className="rounded bg-blue-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-800">
                  Log Interval Capture
                </button>
                <button onClick={() => sendSimulatedScreenshot('review_trigger')} className="rounded bg-amber-600 px-2.5 py-1 text-xs font-semibold text-white hover:bg-amber-700">
                  Log Review Trigger
                </button>
              </>
            )}
          </div>
        }
      >
        {screenshotData?.events?.length ? (
          <div className="max-h-52 overflow-auto text-xs">
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-1.5">Captured (Local)</th>
                  <th className="py-1.5">Trigger</th>
                  <th className="py-1.5">Interval</th>
                  <th className="py-1.5">Redacted</th>
                  <th className="py-1.5">Retention Expiry</th>
                  <th className="py-1.5">Mode</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {screenshotData.events.slice(0, 20).map((s: any) => (
                  <tr key={s.id}>
                    <td className="py-1.5">{formatLocalDateTime(s.captured_at)}</td>
                    <td className="py-1.5">{s.trigger_type}</td>
                    <td className="py-1.5">{s.interval_minutes}m</td>
                    <td className="py-1.5"><Badge tone="emerald">{s.sensitive_redaction_applied ? 'Yes' : 'No'}</Badge></td>
                    <td className="py-1.5">{s.expires_at.slice(0, 10)} ({s.retention_days}d)</td>
                    <td className="py-1.5"><Badge tone="slate">{s.is_simulated ? 'Simulated' : 'Hardware'}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState message={screenshotEnabled ? 'No disclosed screenshot captures logged yet during an active session.' : 'Disabled by default. Authorize under Directory & Privacy to test disclosed capture logging.'} />
        )}
      </Card>
        </>
      )}
      <EmployeeAuthenticityPanel />
    </div>
  );
}
