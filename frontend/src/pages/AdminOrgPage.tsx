import React, { useEffect, useState } from 'react';
import { Badge, Card, EmptyState } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import type { DashboardData, NotificationItem } from '../types';

export function AdminOrgPage({
  dash,
  notifications,
  onRefresh,
}: {
  dash: DashboardData | null;
  notifications: NotificationItem[];
  onRefresh: () => Promise<void>;
}) {
  const { user, notify } = useAuth();
  const [search, setSearch] = useState('');
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [policies, setPolicies] = useState<any[]>([]);
  const [privacy, setPrivacy] = useState<any>(null);
  const [monOpts, setMonOpts] = useState<any>(null);
  const [scrInterval, setScrInterval] = useState<number>(30);
  const [scrRetention, setScrRetention] = useState<number>(30);
  const [approvedAppsText, setApprovedAppsText] = useState<string>('');
  const [reportSched, setReportSched] = useState<{ hour: number; minute: number }>({ hour: 18, minute: 5 });
  const [rolePerms, setRolePerms] = useState<Record<string, string[]>>({});
  const [alertRules, setAlertRules] = useState<Record<string, string[]>>({});
  const [newDept, setNewDept] = useState({ name: '', code: '', description: '' });
  const [newSched, setNewSched] = useState({ name: '', start_time: '09:00', end_time: '18:00', break_allowance_minutes: 60 });
  const [newEmp, setNewEmp] = useState({
    name: '',
    email: '',
    password: 'DemoOnly!2026',
    department: 'Development',
    designation: 'Software Engineer',
    role: 'EMPLOYEE',
    manager_id: '',
  });

  async function loadMeta() {
    try {
      const [pol, priv, opts] = await Promise.all([
        apiClient.get('/productivity/policies'),
        apiClient.get('/privacy/notice'),
        apiClient.get('/privacy/monitoring-options'),
      ]);
      setPolicies(pol.data);
      setPrivacy(priv.data);
      setMonOpts(opts.data);
      if (opts.data?.screenshot_verification?.interval_minutes) {
        setScrInterval(opts.data.screenshot_verification.interval_minutes);
      }
      if (opts.data?.screenshot_verification?.retention_days) {
        setScrRetention(opts.data.screenshot_verification.retention_days);
      }
      if (['ADMIN', 'MANAGEMENT'].includes(user?.role || '')) {
        const [aud, apps, rsch, ar] = await Promise.all([
          apiClient.get('/audit'),
          apiClient.get('/admin/approved-apps'),
          apiClient.get('/admin/report-schedule'),
          apiClient.get('/notifications/rules'),
        ]);
        setAuditLogs(aud.data);
        setApprovedAppsText((apps.data?.apps || []).join(', '));
        if (rsch.data) setReportSched({ hour: rsch.data.hour ?? 18, minute: rsch.data.minute ?? 5 });
        if (ar.data?.rules) setAlertRules(ar.data.rules);
      }
      if (user?.role === 'ADMIN') {
        const rp = await apiClient.get('/roles/permissions');
        setRolePerms(rp.data);
      }
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function saveApprovedApps(e: React.FormEvent) {
    e.preventDefault();
    try {
      const apps = approvedAppsText.split(',').map((s) => s.trim()).filter(Boolean);
      await apiClient.post('/admin/approved-apps', { apps });
      notify('Approved applications updated', 'success');
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function saveReportSchedule(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/admin/report-schedule', { ...reportSched, timezone: 'Asia/Kolkata' });
      notify(`Daily report schedule set to ${String(reportSched.hour).padStart(2, '0')}:${String(reportSched.minute).padStart(2, '0')} IST`, 'success');
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function createDepartment(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/departments', newDept);
      notify(`Department ${newDept.name} created`, 'success');
      setNewDept({ name: '', code: '', description: '' });
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function createSchedule(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/schedules', newSched);
      notify(`Work schedule ${newSched.name} created`, 'success');
      setNewSched({ name: '', start_time: '09:00', end_time: '18:00', break_allowance_minutes: 60 });
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function evaluateAlertsNow() {
    try {
      const { data } = await apiClient.post('/notifications/evaluate-alerts', {});
      notify(`Evaluated alerts: ${data.notifications_created} notification(s) routed`, 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function toggleAlertRole(ruleKey: string, roleName: string) {
    const current = alertRules[ruleKey] || [];
    const next = current.includes(roleName) ? current.filter((r) => r !== roleName) : [...current, roleName];
    const updated = { ...alertRules, [ruleKey]: next };
    setAlertRules(updated);
    try {
      await apiClient.post('/notifications/rules', { rules: updated });
      notify(`Updated routing for ${ruleKey}`, 'success');
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function saveScreenshotTimer(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/privacy/screenshot-config', {
        interval_minutes: Number(scrInterval),
        retention_days: Number(scrRetention),
      });
      notify(`Screenshot timer set to every ${scrInterval} minutes for all employees`, 'success');
      await loadMeta();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function toggleFeatureConsent(featureName: 'webcam_attention' | 'screenshot_verification', authorized: boolean) {
    try {
      await apiClient.post('/privacy/consent', {
        feature_name: featureName,
        authorized,
        notice_version: privacy?.notice?.version || '1.0',
      });
      notify(`${featureName.replace('_', ' ')} ${authorized ? 'authorized' : 'disabled'}`, 'success');
      await loadMeta();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadMeta();
  }, [user?.role]);

  async function createEmployee(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/employees', {
        ...newEmp,
        manager_id: newEmp.manager_id ? Number(newEmp.manager_id) : null,
      });
      notify(`Employee ${newEmp.name} created`, 'success');
      setNewEmp({ ...newEmp, name: '', email: '' });
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function toggleActive(id: number, active: boolean) {
    try {
      await apiClient.patch(`/employees/${id}`, { active: !active });
      notify(`Account ${!active ? 'activated' : 'deactivated'}`, 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function markAllRead() {
    try {
      await apiClient.post('/notifications/read-all');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  const managers = (dash?.people || []).filter((p) => p.role === 'MANAGER');
  const filteredPeople = (dash?.people || []).filter((p) =>
    (p.name + ' ' + p.email + ' ' + p.department).toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <div className="space-y-6">
      <Card
        title="Employee Directory & Account Management"
        subtitle="Role-scoped directory; Administrators can create, assign managers, and activate/deactivate accounts."
      >
        {user?.role === 'ADMIN' && (
          <form onSubmit={createEmployee} className="mb-5 grid grid-cols-1 gap-3 rounded-lg bg-slate-50 p-4 sm:grid-cols-6">
            <input required placeholder="Full name" value={newEmp.name} onChange={(e) => setNewEmp({ ...newEmp, name: e.target.value })} className="rounded border border-slate-300 bg-white px-2.5 py-2 text-xs" />
            <input required type="email" placeholder="Email" value={newEmp.email} onChange={(e) => setNewEmp({ ...newEmp, email: e.target.value })} className="rounded border border-slate-300 bg-white px-2.5 py-2 text-xs" />
            <select value={newEmp.department} onChange={(e) => setNewEmp({ ...newEmp, department: e.target.value })} className="rounded border border-slate-300 bg-white px-2.5 py-2 text-xs">
              {['Development', 'Sales', 'Recruitment', 'Operations', 'Customer Support'].map((d) => <option key={d}>{d}</option>)}
            </select>
            <select value={newEmp.role} onChange={(e) => setNewEmp({ ...newEmp, role: e.target.value })} className="rounded border border-slate-300 bg-white px-2.5 py-2 text-xs">
              {['EMPLOYEE', 'MANAGER', 'MANAGEMENT', 'ADMIN'].map((r) => <option key={r}>{r}</option>)}
            </select>
            <select value={newEmp.manager_id} onChange={(e) => setNewEmp({ ...newEmp, manager_id: e.target.value })} className="rounded border border-slate-300 bg-white px-2.5 py-2 text-xs">
              <option value="">Reporting Manager...</option>
              {managers.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
            <button className="rounded bg-blue-700 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-800">Create Employee</button>
          </form>
        )}

        <input
          placeholder="Search name, email, or department..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="mb-3 w-72 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
        />

        <div className="max-h-72 overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 uppercase text-slate-500">
              <tr>
                <th className="py-2">Code</th>
                <th className="py-2">Name</th>
                <th className="py-2">Department</th>
                <th className="py-2">Role</th>
                <th className="py-2">Status</th>
                {user?.role === 'ADMIN' && <th className="py-2">Action</th>}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredPeople.map((p) => (
                <tr key={p.id}>
                  <td className="py-2 font-mono">{p.employee_code || `#${p.id}`}</td>
                  <td className="py-2 font-medium">{p.name}</td>
                  <td className="py-2">{p.department}</td>
                  <td className="py-2"><Badge tone="blue">{p.role}</Badge></td>
                  <td className="py-2"><Badge tone={p.active ? 'emerald' : 'rose'}>{p.active ? 'Active' : 'Inactive'}</Badge></td>
                  {user?.role === 'ADMIN' && (
                    <td className="py-2">
                      {p.id !== user.id && (
                        <button onClick={() => toggleActive(p.id, p.active)} className="text-blue-700 hover:underline">
                          {p.active ? 'Deactivate' : 'Activate'}
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Notifications" action={<button onClick={markAllRead} className="text-xs text-blue-700 hover:underline">Mark all read</button>}>
          {notifications.length ? (
            <div className="max-h-56 space-y-2 overflow-y-auto">
              {notifications.map((n) => (
                <div key={n.id} className={`rounded-lg border p-2.5 text-xs ${n.is_read ? 'border-slate-100 bg-white' : 'border-blue-200 bg-blue-50'}`}>
                  <p className="font-semibold text-slate-900">{n.title}</p>
                  <p className="text-slate-600">{n.message}</p>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message="No notifications." />
          )}
        </Card>

        <Card title="Monitoring & Privacy Policy" subtitle="Transparent boundary & consent status">
          {privacy?.notice ? (
            <div className="space-y-3 text-xs text-slate-700">
              <p className="font-semibold text-slate-900">{privacy.notice.title} (v{privacy.notice.version})</p>
              <p>{privacy.notice.content}</p>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-slate-900">Optional Webcam Attention Signals (Disabled by Default)</p>
                    <p className="text-slate-600">
                      Face presence, visibility, approximate screen-facing gaze, and workstation absence only.
                      No facial identity recognition, no emotion/mental-state inference, and no video recording. Supporting indicator only.
                    </p>
                  </div>
                  <button
                    onClick={() => toggleFeatureConsent('webcam_attention', !monOpts?.webcam_attention?.enabled)}
                    className={`rounded-lg px-3 py-1.5 font-semibold text-white ${
                      monOpts?.webcam_attention?.enabled ? 'bg-rose-600 hover:bg-rose-700' : 'bg-blue-700 hover:bg-blue-800'
                    }`}
                  >
                    {monOpts?.webcam_attention?.enabled ? 'Revoke Consent' : 'Authorize Simulated Signals'}
                  </button>
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-slate-900">Disclosed Screenshot Verification (Disabled by Default)</p>
                    <p className="text-slate-600">
                      Limited disclosed captures every {monOpts?.screenshot_verification?.interval_minutes ?? 30}m or on review triggers. No continuous recording;
                      sensitive-info redaction, {monOpts?.screenshot_verification?.retention_days ?? 30}-day retention, and access audit logging enforced.
                    </p>
                  </div>
                  <button
                    onClick={() => toggleFeatureConsent('screenshot_verification', !monOpts?.screenshot_verification?.enabled)}
                    className={`rounded-lg px-3 py-1.5 font-semibold text-white ${
                      monOpts?.screenshot_verification?.enabled ? 'bg-rose-600 hover:bg-rose-700' : 'bg-blue-700 hover:bg-blue-800'
                    }`}
                  >
                    {monOpts?.screenshot_verification?.enabled ? 'Revoke Consent' : 'Authorize Disclosed Captures'}
                  </button>
                </div>
                {user?.role === 'ADMIN' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card title="Configure Departments & Work Schedules" subtitle="Create departments, shift timings, and break allowances">
            <form onSubmit={createDepartment} className="mb-4 grid grid-cols-3 gap-2 text-xs">
              <input required placeholder="Department Name" value={newDept.name} onChange={(e) => setNewDept({ ...newDept, name: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <input required placeholder="Code (e.g. QA)" value={newDept.code} onChange={(e) => setNewDept({ ...newDept, code: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <button className="rounded bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800">Add Department</button>
            </form>
            <form onSubmit={createSchedule} className="grid grid-cols-2 gap-2 border-t border-slate-100 pt-3 text-xs sm:grid-cols-4">
              <input required placeholder="Schedule Name" value={newSched.name} onChange={(e) => setNewSched({ ...newSched, name: e.target.value })} className="col-span-2 rounded border border-slate-300 px-2.5 py-1.5" />
              <input type="time" value={newSched.start_time} onChange={(e) => setNewSched({ ...newSched, start_time: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <input type="time" value={newSched.end_time} onChange={(e) => setNewSched({ ...newSched, end_time: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <input type="number" min={0} max={180} value={newSched.break_allowance_minutes} onChange={(e) => setNewSched({ ...newSched, break_allowance_minutes: Number(e.target.value) })} placeholder="Break (m)" className="rounded border border-slate-300 px-2.5 py-1.5" />
              <button className="col-span-2 sm:col-span-3 rounded bg-slate-900 px-3 py-1.5 font-semibold text-white hover:bg-slate-800">Create Schedule</button>
            </form>
          </Card>

          <Card title="Approved Applications & Report Schedule" subtitle="Define approved tools and automated daily report generation time (IST)">
            <form onSubmit={saveApprovedApps} className="mb-4 space-y-2 text-xs">
              <label className="block font-semibold text-slate-700">Approved Applications (comma separated)</label>
              <input value={approvedAppsText} onChange={(e) => setApprovedAppsText(e.target.value)} className="w-full rounded border border-slate-300 px-2.5 py-1.5" />
              <button className="rounded bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800">Save Approved Apps</button>
            </form>
            <form onSubmit={saveReportSchedule} className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3 text-xs">
              <span className="font-semibold text-slate-700">Daily Report Time (IST):</span>
              <input type="number" min={0} max={23} value={reportSched.hour} onChange={(e) => setReportSched({ ...reportSched, hour: Number(e.target.value) })} className="w-16 rounded border border-slate-300 px-2 py-1" />
              <span>:</span>
              <input type="number" min={0} max={59} value={reportSched.minute} onChange={(e) => setReportSched({ ...reportSched, minute: Number(e.target.value) })} className="w-16 rounded border border-slate-300 px-2 py-1" />
              <button className="rounded bg-slate-900 px-3 py-1.5 font-semibold text-white hover:bg-slate-800">Save Report Schedule</button>
            </form>
          </Card>
        </div>
      )}

      {user?.role === 'ADMIN' && Object.keys(rolePerms).length > 0 && (
        <Card title="Role-Based Permissions" subtitle="RBAC permission scopes configured per role">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            {Object.entries(rolePerms).map(([rname, perms]) => (
              <div key={rname} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="font-bold text-slate-900">{rname}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {perms.map((p) => <Badge key={p} tone="blue">{p}</Badge>)}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {['ADMIN', 'MANAGEMENT'].includes(user?.role || '') && Object.keys(alertRules).length > 0 && (
        <Card
          title="Configurable Alert & Notification Routing"
          subtitle="Route operational and productivity alerts to Employee, Manager, or Admin"
          action={
            <button onClick={evaluateAlertsNow} className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800">
              Evaluate & Route Alerts Now
            </button>
          }
        >
          <div className="overflow-x-auto text-xs">
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="py-2">Alert Condition</th>
                  <th className="py-2">Employee</th>
                  <th className="py-2">Manager</th>
                  <th className="py-2">Admin</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {Object.entries(alertRules).map(([ruleKey, roles]) => (
                  <tr key={ruleKey}>
                    <td className="py-2 font-medium">{ruleKey.replace(/_/g, ' ')}</td>
                    {['EMPLOYEE', 'MANAGER', 'ADMIN'].map((r) => (
                      <td key={r} className="py-2">
                        <input
                          type="checkbox"
                          disabled={user?.role !== 'ADMIN'}
                          checked={roles.includes(r)}
                          onChange={() => toggleAlertRole(ruleKey, r)}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {['ADMIN', 'MANAGEMENT'].includes(user?.role || '') && (
                  <form onSubmit={saveScreenshotTimer} className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-2.5">
                    <label className="text-slate-600">Timer (min):</label>
                    <input
                      type="number"
                      min={5}
                      max={240}
                      value={scrInterval}
                      onChange={(e) => setScrInterval(Number(e.target.value))}
                      className="w-20 rounded border border-slate-300 bg-white px-2 py-1"
                    />
                    <label className="text-slate-600">Retention (days):</label>
                    <input
                      type="number"
                      min={1}
                      max={365}
                      value={scrRetention}
                      onChange={(e) => setScrRetention(Number(e.target.value))}
                      className="w-20 rounded border border-slate-300 bg-white px-2 py-1"
                    />
                    <button className="rounded bg-slate-900 px-3 py-1 font-semibold text-white hover:bg-slate-800">
                      Set Org-Wide Timer
                    </button>
                  </form>
                )}
              </div>
            </div>
          ) : (
            <EmptyState message="Loading privacy notice..." />
          )}
        </Card>
      </div>

      {policies.length > 0 && (
        <Card title="Role-Specific Contribution Scoring Policies" subtitle="Configurable weights (validated to sum to 100%)">
          <div className="overflow-x-auto text-xs">
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="py-2">Role Category</th>
                  <th className="py-2">Tasks %</th>
                  <th className="py-2">Quality %</th>
                  <th className="py-2">ERP/CRM %</th>
                  <th className="py-2">Client %</th>
                  <th className="py-2">Compliance %</th>
                  <th className="py-2">Activity %</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {policies.map((pol) => (
                  <tr key={pol.id}>
                    <td className="py-2 font-semibold">{pol.role_category}</td>
                    <td className="py-2">{pol.task_weight}%</td>
                    <td className="py-2">{pol.quality_weight}%</td>
                    <td className="py-2">{pol.erp_crm_weight}%</td>
                    <td className="py-2">{pol.client_weight}%</td>
                    <td className="py-2">{pol.compliance_weight}%</td>
                    <td className="py-2">{pol.activity_weight}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {user?.role === 'ADMIN' && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card title="Configure Departments & Work Schedules" subtitle="Create departments, shift timings, and break allowances">
            <form onSubmit={createDepartment} className="mb-4 grid grid-cols-3 gap-2 text-xs">
              <input required placeholder="Department Name" value={newDept.name} onChange={(e) => setNewDept({ ...newDept, name: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <input required placeholder="Code (e.g. QA)" value={newDept.code} onChange={(e) => setNewDept({ ...newDept, code: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <button className="rounded bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800">Add Department</button>
            </form>
            <form onSubmit={createSchedule} className="grid grid-cols-2 gap-2 border-t border-slate-100 pt-3 text-xs sm:grid-cols-4">
              <input required placeholder="Schedule Name" value={newSched.name} onChange={(e) => setNewSched({ ...newSched, name: e.target.value })} className="col-span-2 rounded border border-slate-300 px-2.5 py-1.5" />
              <input type="time" value={newSched.start_time} onChange={(e) => setNewSched({ ...newSched, start_time: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <input type="time" value={newSched.end_time} onChange={(e) => setNewSched({ ...newSched, end_time: e.target.value })} className="rounded border border-slate-300 px-2.5 py-1.5" />
              <input type="number" min={0} max={180} value={newSched.break_allowance_minutes} onChange={(e) => setNewSched({ ...newSched, break_allowance_minutes: Number(e.target.value) })} placeholder="Break (m)" className="rounded border border-slate-300 px-2.5 py-1.5" />
              <button className="col-span-2 sm:col-span-3 rounded bg-slate-900 px-3 py-1.5 font-semibold text-white hover:bg-slate-800">Create Schedule</button>
            </form>
          </Card>

          <Card title="Approved Applications & Report Schedule" subtitle="Define approved tools and automated daily report generation time (IST)">
            <form onSubmit={saveApprovedApps} className="mb-4 space-y-2 text-xs">
              <label className="block font-semibold text-slate-700">Approved Applications (comma separated)</label>
              <input value={approvedAppsText} onChange={(e) => setApprovedAppsText(e.target.value)} className="w-full rounded border border-slate-300 px-2.5 py-1.5" />
              <button className="rounded bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800">Save Approved Apps</button>
            </form>
            <form onSubmit={saveReportSchedule} className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3 text-xs">
              <span className="font-semibold text-slate-700">Daily Report Time (IST):</span>
              <input type="number" min={0} max={23} value={reportSched.hour} onChange={(e) => setReportSched({ ...reportSched, hour: Number(e.target.value) })} className="w-16 rounded border border-slate-300 px-2 py-1" />
              <span>:</span>
              <input type="number" min={0} max={59} value={reportSched.minute} onChange={(e) => setReportSched({ ...reportSched, minute: Number(e.target.value) })} className="w-16 rounded border border-slate-300 px-2 py-1" />
              <button className="rounded bg-slate-900 px-3 py-1.5 font-semibold text-white hover:bg-slate-800">Save Report Schedule</button>
            </form>
          </Card>
        </div>
      )}

      {user?.role === 'ADMIN' && Object.keys(rolePerms).length > 0 && (
        <Card title="Role-Based Permissions" subtitle="RBAC permission scopes configured per role">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 text-xs">
            {Object.entries(rolePerms).map(([rname, perms]) => (
              <div key={rname} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="font-bold text-slate-900">{rname}</p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {perms.map((p) => <Badge key={p} tone="blue">{p}</Badge>)}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {['ADMIN', 'MANAGEMENT'].includes(user?.role || '') && Object.keys(alertRules).length > 0 && (
        <Card
          title="Configurable Alert & Notification Routing"
          subtitle="Route operational and productivity alerts to Employee, Manager, or Admin"
          action={
            <button onClick={evaluateAlertsNow} className="rounded-lg bg-blue-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-800">
              Evaluate & Route Alerts Now
            </button>
          }
        >
          <div className="overflow-x-auto text-xs">
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="py-2">Alert Condition</th>
                  <th className="py-2">Employee</th>
                  <th className="py-2">Manager</th>
                  <th className="py-2">Admin</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {Object.entries(alertRules).map(([ruleKey, roles]) => (
                  <tr key={ruleKey}>
                    <td className="py-2 font-medium">{ruleKey.replace(/_/g, ' ')}</td>
                    {['EMPLOYEE', 'MANAGER', 'ADMIN'].map((r) => (
                      <td key={r} className="py-2">
                        <input
                          type="checkbox"
                          disabled={user?.role !== 'ADMIN'}
                          checked={roles.includes(r)}
                          onChange={() => toggleAlertRole(ruleKey, r)}
                        />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {['ADMIN', 'MANAGEMENT'].includes(user?.role || '') && (
        <Card title="Security & Approval Audit Trail" subtitle="Immutable log of authentication, reviews, and administrative actions">
          {auditLogs.length ? (
            <div className="max-h-60 overflow-auto text-xs">
              <table className="w-full text-left">
                <thead className="border-b border-slate-200 uppercase text-slate-500">
                  <tr>
                    <th className="py-1.5">Timestamp</th>
                    <th className="py-1.5">Actor</th>
                    <th className="py-1.5">Action</th>
                    <th className="py-1.5">Entity</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {auditLogs.slice(0, 40).map((al) => (
                    <tr key={al.id}>
                      <td className="py-1.5">{al.created_at.slice(0, 19).replace('T', ' ')}</td>
                      <td className="py-1.5">#{al.actor_id ?? 'system'}</td>
                      <td className="py-1.5 font-medium">{al.action}</td>
                      <td className="py-1.5">{al.entity_type} ({al.entity_id})</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState message="No audit logs recorded yet." />
          )}
        </Card>
      )}
    </div>
  );
}
