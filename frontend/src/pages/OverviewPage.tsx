import { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Play, Coffee, RotateCcw, Square, Shield, Download, RefreshCw } from 'lucide-react';
import { Badge, Card, EmptyState, StatCard, fmtHours } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import type { AnalyticsRow, ApprovalItem, DashboardData, TaskItem } from '../types';

export function OverviewPage({
  dash,
  analytics,
  tasks,
  approvals,
  onRefresh,
}: {
  dash: DashboardData | null;
  analytics: AnalyticsRow[];
  tasks: TaskItem[];
  approvals: ApprovalItem[];
  onRefresh: () => Promise<void>;
}) {
  const { user, notify } = useAuth();
  const [busy, setBusy] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [agentConnected, setAgentConnected] = useState<boolean | null>(null);
  const [probingAgent, setProbingAgent] = useState(false);
  const [showInstallHelp, setShowInstallHelp] = useState(false);

  const agentDownloadUrl = (import.meta.env.VITE_DESKTOP_AGENT_DOWNLOAD_URL as string | undefined)?.trim() || '';

  async function probeAgent(): Promise<boolean> {
    setProbingAgent(true);
    try {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 1200);
      const resp = await fetch('http://127.0.0.1:47821/health', { signal: ctrl.signal });
      clearTimeout(t);
      setAgentConnected(resp.ok);
      return resp.ok;
    } catch {
      setAgentConnected(false);
      return false;
    } finally {
      setProbingAgent(false);
    }
  }

  useEffect(() => {
    if (!['EMPLOYEE', 'MANAGER'].includes(user?.role || '')) return;
    let cancelled = false;
    const runProbe = async () => {
      if (!cancelled) await probeAgent();
    };
    void runProbe();
    const timer = setInterval(runProbe, 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [user?.role]);

  async function syncDesktopAgent(action: 'start' | 'break' | 'resume' | 'end') {
    const token = localStorage.getItem('akshara_token');
    if (!token) return;
    const rawBase = apiClient.defaults.baseURL || '/api/v1';
    const apiBase = rawBase.startsWith('http') ? rawBase : `${window.location.origin}${rawBase}`;
    try {
      const ctrl = new AbortController();
      const t = setTimeout(() => ctrl.abort(), 1500);
      const resp = await fetch('http://127.0.0.1:47821/sync-session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, apiBase, token, user }),
        signal: ctrl.signal,
      });
      clearTimeout(t);
      if (resp.ok) {
        setAgentConnected(true);
        return;
      }
    } catch {
      // Agent not listening yet; try custom protocol launch on session start
    }
    if (action === 'start') {
      const link = document.createElement('a');
      link.href = `akshara-agent://start?api=${encodeURIComponent(apiBase)}&token=${encodeURIComponent(token)}`;
      link.style.display = 'none';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    }
  }

  useEffect(() => {
    if (!dash || dash.status === 'stopped') {
      setElapsedSec(0);
      return;
    }
    const openSession = dash.sessions.find((s) => s.employee_id === user?.id && !s.ended);
    if (!openSession) return;
    const update = () => {
      const diff = Math.max(0, Math.floor((Date.now() - new Date(openSession.started).getTime()) / 1000));
      setElapsedSec(diff);
    };
    update();
    const t = setInterval(update, 1000);
    return () => clearInterval(t);
  }, [dash, user?.id]);

  async function sessionAction(action: 'start' | 'break' | 'resume' | 'end') {
    setBusy(true);
    try {
      await apiClient.post(`/sessions/${action}`);
      void syncDesktopAgent(action);
      notify(`Work session action '${action}' recorded`, 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    } finally {
      setBusy(false);
    }
  }

  const formatTimer = (sec: number) => {
    const h = String(Math.floor(sec / 3600)).padStart(2, '0');
    const m = String(Math.floor((sec % 3600) / 60)).padStart(2, '0');
    const s = String(sec % 60).padStart(2, '0');
    return `${h}:${m}:${s}`;
  };

  // Department aggregation for Management / Admin / Manager
  const deptMap: Record<string, { department: string; verified: number; unverified: number; app: number; count: number }> = {};
  for (const row of analytics) {
    if (!deptMap[row.department]) {
      deptMap[row.department] = { department: row.department, verified: 0, unverified: 0, app: 0, count: 0 };
    }
    deptMap[row.department].verified += Number((row.verified / 3600).toFixed(2));
    deptMap[row.department].unverified += Number((row.unverified_seconds / 3600).toFixed(2));
    deptMap[row.department].app += Number(((row.seconds.business_app || 0) / 3600).toFixed(2));
    deptMap[row.department].count += 1;
  }
  const deptChartData = Object.values(deptMap);

  const activeWorkers = new Set((dash?.sessions || []).filter((s) => !s.ended).map((s) => s.employee_id)).size;
  const pendingApprovals = approvals.filter((a) => a.status === 'PENDING').length;
  const completedTasks = tasks.filter((t) => t.status === 'COMPLETED').length;
  const verifiedContributors = analytics.filter((a) => a.verified > 0).length;

  return (
    <div className="space-y-6">
      {/* Top KPI Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {user?.role === 'EMPLOYEE' ? (
          <>
            <StatCard label="Verified Productive" value={fmtHours(dash?.verified_seconds ?? 0)} hint="Evidence-backed work" accent="emerald" />
            <StatCard label="Active Business App" value={fmtHours(dash?.active_app_seconds ?? 0)} hint="Approved tools" accent="blue" />
            <StatCard label="Unverified Session" value={fmtHours(dash?.unverified_seconds ?? 0)} hint="Available for clarification" accent="amber" />
            <StatCard label="Approved Breaks" value={fmtHours(dash?.break_seconds ?? 0)} hint={`Idle: ${fmtHours(dash?.idle_seconds ?? 0)}`} accent="slate" />
          </>
        ) : (
          <>
            <StatCard label="Visible Workforce" value={dash?.people.length ?? 0} hint={`${activeWorkers} currently active`} accent="blue" />
            <StatCard label="Verified Contributors" value={verifiedContributors} hint="With approved work evidence" accent="emerald" />
            <StatCard label="Tasks Completed" value={`${completedTasks} / ${tasks.length}`} hint="Across visible scope" accent="blue" />
            <StatCard label="Pending Approvals" value={pendingApprovals} hint="Correction & review queue" accent="amber" />
          </>
        )}
      </div>

      {/* Work Session Control & Schedule */}
      {['EMPLOYEE', 'MANAGER'].includes(user?.role || '') && (
        <Card
          title="Work Session & Monitoring Control"
          subtitle={
            dash?.schedule
              ? `Schedule: ${dash.schedule.name} (${dash.schedule.start_time}–${dash.schedule.end_time} ${dash.schedule.timezone})`
              : 'Default 09:00–18:00 Asia/Kolkata'
          }
          action={
            <Badge tone={dash?.status === 'working' ? 'emerald' : dash?.status === 'break' ? 'amber' : 'slate'}>
              {dash?.status === 'working' ? 'Session Active · Monitoring On' : dash?.status === 'break' ? 'On Approved Break' : 'Session Stopped'}
            </Badge>
          }
        >
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-4">
              <div className="rounded-xl bg-slate-900 px-4 py-2.5 font-mono text-xl font-bold text-white">
                {formatTimer(elapsedSec)}
              </div>
              <div className="text-xs text-slate-600">
                <p className="flex items-center gap-1.5 font-medium text-slate-800">
                  <Shield className="h-3.5 w-3.5 text-blue-600" />
                  Transparent Session Boundary
                </p>
                <p>Activity collection runs only while started and stops automatically at shift completion.</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px]">
                  <span>
                    Desktop Agent:{' '}
                    <span className={agentConnected ? 'font-semibold text-emerald-700' : 'font-medium text-amber-700'}>
                      {agentConnected ? 'Connected (Auto-sync active)' : 'Not detected on this PC'}
                    </span>
                  </span>
                  {agentConnected === false && (
                    <>
                      {agentDownloadUrl ? (
                        <a
                          href={agentDownloadUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 rounded-md bg-blue-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-blue-800"
                        >
                          <Download className="h-3 w-3" />
                          Download Desktop Agent (.exe)
                        </a>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setShowInstallHelp((v) => !v)}
                          className="inline-flex items-center gap-1 rounded-md bg-blue-700 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-blue-800"
                        >
                          <Download className="h-3 w-3" />
                          Download Desktop Agent
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => void probeAgent()}
                        disabled={probingAgent}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <RefreshCw className={`h-3 w-3 ${probingAgent ? 'animate-spin' : ''}`} />
                        {probingAgent ? 'Checking...' : 'Reconnect'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setShowInstallHelp((v) => !v)}
                        className="text-[11px] font-medium text-blue-700 underline hover:text-blue-800"
                      >
                        {showInstallHelp ? 'Hide setup guide' : 'Setup instructions'}
                      </button>
                    </>
                  )}
                </div>
                {agentConnected === false && showInstallHelp && (
                  <div className="mt-2 rounded-lg border border-blue-200 bg-blue-50/70 p-2.5 text-[11px] text-slate-700">
                    <p className="font-semibold text-slate-900">Windows Desktop Agent Installation:</p>
                    <ol className="mt-1 list-decimal space-y-0.5 pl-4">
                      <li>Run the <strong>Akshara Work Intelligence Agent Setup.exe</strong> installer (registers <code>akshara-agent://</code> and creates Desktop/Start Menu shortcuts).</li>
                      <li>Open the installed app once or click <strong>Start Work</strong> above to auto-launch and sync your session.</li>
                      <li>Click <strong>Reconnect</strong> to verify the companion status turns green.</li>
                    </ol>
                  </div>
                )}
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                disabled={busy || dash?.status !== 'stopped'}
                onClick={() => sessionAction('start')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-40"
              >
                <Play className="h-4 w-4" /> Start Work
              </button>
              <button
                disabled={busy || dash?.status !== 'working'}
                onClick={() => sessionAction('break')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-sm font-medium text-white hover:bg-amber-600 disabled:opacity-40"
              >
                <Coffee className="h-4 w-4" /> Start Break
              </button>
              <button
                disabled={busy || dash?.status !== 'break'}
                onClick={() => sessionAction('resume')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40"
              >
                <RotateCcw className="h-4 w-4" /> Resume
              </button>
              <button
                disabled={busy || dash?.status === 'stopped'}
                onClick={() => sessionAction('end')}
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-rose-700 disabled:opacity-40"
              >
                <Square className="h-4 w-4" /> End Work
              </button>
            </div>
          </div>
        </Card>
      )}

      {/* Charts Section */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card title="Department Productive Hours Breakdown" subtitle="Verified vs. Business App vs. Unverified (Hours)">
          {deptChartData.length ? (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={deptChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="department" tick={{ fontSize: 12 }} />
                  <YAxis tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Legend />
                  <Bar dataKey="verified" name="Verified (h)" stackId="a" fill="#10b981" />
                  <Bar dataKey="app" name="Business App (h)" stackId="a" fill="#3b82f6" />
                  <Bar dataKey="unverified" name="Unverified (h)" stackId="a" fill="#f59e0b" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState message="No productivity intervals recorded for today yet." />
          )}
        </Card>

        <Card title="Recent Observations & Evidence Summary" subtitle="Grounded in recorded tasks, sessions, and portal events">
          {analytics.length ? (
            <div className="max-h-72 space-y-3 overflow-y-auto pr-1">
              {analytics.slice(0, 8).map((row) => (
                <div key={row.employee_id} className="rounded-lg border border-slate-100 bg-slate-50 p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-slate-900">{row.name}</span>
                    <Badge tone={row.productive_pct >= 60 ? 'emerald' : 'amber'}>
                      {row.productive_pct}% Verified
                    </Badge>
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{row.observation}</p>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message="No employee analytics available for the selected day." />
          )}
        </Card>
      </div>
    </div>
  );
}
