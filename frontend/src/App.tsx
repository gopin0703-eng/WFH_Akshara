import { useCallback, useEffect, useRef, useState } from 'react';
import { BrowserRouter, NavLink, Navigate, Route, Routes } from 'react-router-dom';
import {
  LayoutDashboard,
  Clock,
  CheckSquare,
  Globe,
  FileCheck2,
  BarChart3,
  Settings,
  LogOut,
  Bell,
  ShieldAlert,
} from 'lucide-react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { apiClient, extractErrorMessage } from './services/api';
import { LoginPage } from './pages/LoginPage';
import { OverviewPage } from './pages/OverviewPage';
import { AttendanceSchedulesPage } from './pages/AttendanceSchedulesPage';
import { TasksPage } from './pages/TasksPage';
import { PortalsPage } from './pages/PortalsPage';
import { ApprovalsActivityPage } from './pages/ApprovalsActivityPage';
import { ReportsAnalyticsPage } from './pages/ReportsAnalyticsPage';
import { AdminOrgPage } from './pages/AdminOrgPage';
import { NotificationsPage } from './pages/NotificationsPage';
import { SopChatbot } from './components/SopChatbot';
import { PresenceCheckModal } from './components/PresenceCheckModal';
import { useBrowserAuthenticity } from './hooks/useBrowserAuthenticity';
import { ActivityAuthenticityPage } from './pages/ActivityAuthenticityPage';
import type { AnalyticsRow, ApprovalItem, DashboardData, NotificationItem, TaskItem } from './types';

function WorkspaceShell() {
  const { user, token, toasts, sessionPopup, dismissSessionPopup, dismissToast, logout, notify } = useAuth();
  const [dash, setDash] = useState<DashboardData | null>(null);
  const { pendingCheck, clearPendingCheck } = useBrowserAuthenticity(
    dash?.status === 'working',
    user?.role === 'EMPLOYEE'
  );
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsRow[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [day, setDay] = useState<string>(new Date().toISOString().slice(0, 10));

  const refresh = useCallback(async () => {
    if (!token) return;
    try {
      const [d, t, ap, an, nt] = await Promise.all([
        apiClient.get('/dashboard'),
        apiClient.get('/tasks'),
        apiClient.get('/approvals'),
        apiClient.get(`/analytics?day=${day}`),
        apiClient.get('/notifications'),
      ]);
      setDash(d.data);
      setTasks(t.data);
      setApprovals(ap.data);
      setAnalytics(an.data);
      setNotifications(nt.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }, [token, day]);

  useEffect(() => {
    if (!token) return;
    refresh();
    const timer = setInterval(refresh, 15000);
    return () => clearInterval(timer);
  }, [token, refresh]);

  // Privacy-preserving session activity counter (counts & timestamps only; never key values or text)
  const activityRef = useRef({
    kb: 0,
    mm: 0,
    mc: 0,
    sc: 0,
    lastIntIso: null as string | null,
    lastMoveMs: 0,
    lastAnyMs: Date.now(),
  });

  useEffect(() => {
    if (!token || !user || !['EMPLOYEE', 'MANAGER'].includes(user.role) || dash?.status !== 'working') {
      return;
    }
    const st = activityRef.current;
    st.lastAnyMs = Date.now();

    const onKey = () => {
      st.kb += 1;
      st.lastAnyMs = Date.now();
      st.lastIntIso = new Date(st.lastAnyMs).toISOString();
    };
    const onMove = () => {
      const now = Date.now();
      if (now - st.lastMoveMs < 250) return;
      st.lastMoveMs = now;
      st.mm += 1;
      st.lastAnyMs = now;
      st.lastIntIso = new Date(now).toISOString();
    };
    const onClick = () => {
      st.mc += 1;
      st.lastAnyMs = Date.now();
      st.lastIntIso = new Date(st.lastAnyMs).toISOString();
    };
    const onScroll = () => {
      st.sc += 1;
      st.lastAnyMs = Date.now();
      st.lastIntIso = new Date(st.lastAnyMs).toISOString();
    };

    window.addEventListener('keydown', onKey);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mousedown', onClick);
    window.addEventListener('wheel', onScroll);

    const flushTimer = setInterval(async () => {
      const nowMs = Date.now();
      const idleSec = Math.floor((nowMs - st.lastAnyMs) / 1000);
      const isIdle = idleSec >= 60;
      const payload = {
        device_uid: 'web-browser',
        events: [
          {
            event_uid: `web-${crypto.randomUUID()}`,
            event_type: 'heartbeat',
            start_time: new Date(nowMs - 15000).toISOString(),
            end_time: new Date(nowMs).toISOString(),
            active_seconds: isIdle ? 0 : 15,
            idle_seconds: isIdle ? 15 : 0,
            continuous_inactivity_seconds: isIdle ? idleSec : 0,
            keyboard_count: st.kb,
            mouse_move_count: st.mm,
            mouse_click_count: st.mc,
            scroll_count: st.sc,
            last_interaction_at: st.lastIntIso,
            app_name: 'Akshara Web Workspace',
            app_category: 'business_app',
            is_simulated: false,
          },
        ],
      };
      st.kb = 0;
      st.mm = 0;
      st.mc = 0;
      st.sc = 0;
      try {
        await apiClient.post('/activity/batch', payload);
      } catch {
        // Ignore transient errors
      }
    }, 15000);

    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mousedown', onClick);
      window.removeEventListener('wheel', onScroll);
      clearInterval(flushTimer);
    };
  }, [token, user, dash?.status]);

  // Automatic disclosed screenshot interval timer (runs only when consented & session is active)
  useEffect(() => {
    if (!token || !user || !['EMPLOYEE', 'MANAGER'].includes(user.role) || dash?.status !== 'working') {
      return;
    }
    let timerId: ReturnType<typeof setInterval> | null = null;
    let cancelled = false;

    apiClient.get('/privacy/monitoring-options').then(({ data }) => {
      if (cancelled) return;
      const scr = data?.screenshot_verification;
      if (!scr?.enabled) return;
      const intervalMin = Math.max(5, Number(scr.interval_minutes || 30));
      timerId = setInterval(async () => {
        try {
          await apiClient.post('/activity/screenshots', {
            trigger_type: 'configurable_interval',
            interval_minutes: intervalMin,
            retention_days: Number(scr.retention_days || 30),
            sensitive_redaction_applied: true,
            is_simulated: true,
          });
        } catch {
          // Ignore transient errors
        }
      }, intervalMin * 60 * 1000);
    }).catch(() => {});

    return () => {
      cancelled = true;
      if (timerId) clearInterval(timerId);
    };
  }, [token, user, dash?.status]);

  if (!user) {
    return (
      <>
        <LoginPage />
        {sessionPopup && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
            <div className="w-full max-w-sm rounded-2xl bg-white p-6 text-center shadow-2xl">
              <h2 className="text-lg font-bold text-slate-900">{sessionPopup.title}</h2>
              <p className="mt-2 text-sm text-slate-600">{sessionPopup.message}</p>
              <button
                onClick={dismissSessionPopup}
                className="mt-5 w-full rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800"
              >
                OK
              </button>
            </div>
          </div>
        )}
      </>
    );
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const navItems = [
    { to: '/', label: 'Overview', icon: LayoutDashboard },
    { to: '/attendance', label: 'Attendance & Schedules', icon: Clock },
    { to: '/tasks', label: 'Tasks & Sprints', icon: CheckSquare },
    { to: '/portals', label: 'Business Portals', icon: Globe },
    { to: '/approvals', label: 'Activity & Approvals', icon: FileCheck2 },
    { to: '/reports', label: 'Analytics & Reports', icon: BarChart3 },
    ...(user.role === 'ADMIN' || user.role === 'MANAGEMENT'
      ? [{ to: '/authenticity', label: 'Activity Authenticity', icon: ShieldAlert }]
      : []),
    { to: '/notifications', label: 'Notifications', icon: Bell },
    { to: '/organization', label: user.role === 'ADMIN' ? 'Admin Control Panel' : 'Directory & Privacy', icon: Settings },
  ];

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900">
      {/* Sidebar */}
      <aside className="flex w-64 shrink-0 flex-col bg-slate-900 text-slate-100">
        <div className="border-b border-slate-800 px-5 py-5">
          <p className="text-[11px] font-bold uppercase tracking-widest text-blue-400">Akshara Enterprises</p>
          <h1 className="mt-1 text-lg font-bold text-white">Work Intelligence</h1>
          <span className="mt-2 inline-block rounded bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-300">
            Role: {user.role}
          </span>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {navItems.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition ${
                  isActive ? 'bg-blue-700 text-white' : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800 p-4">
          <div className="mb-3 text-xs">
            <p className="font-semibold text-white">{user.name}</p>
            <p className="text-slate-400">{user.department}</p>
          </div>
          <button
            onClick={logout}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            <LogOut className="h-3.5 w-3.5" /> Sign out
          </button>
        </div>
      </aside>

      {/* Main content */}
      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex items-center justify-between border-b border-slate-200 bg-white px-6 py-3.5">
          <div>
            <p className="text-xs font-medium text-slate-500">
              Reporting Date: {dash?.date || day} (Local Time) · Evidence-Based Contribution Platform
            </p>
          </div>
          <div className="flex items-center gap-4">
            <NavLink to="/notifications" className="relative text-slate-600 hover:text-slate-900" title="Notifications">
              <Bell className="h-5 w-5" />
              {unreadCount > 0 && (
                <span className="absolute -right-1.5 -top-1.5 flex h-4 w-4 items-center justify-center rounded-full bg-rose-600 text-[10px] font-bold text-white">
                  {unreadCount}
                </span>
              )}
            </NavLink>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto p-6 pb-24">
          <Routes>
            <Route path="/" element={<OverviewPage dash={dash} analytics={analytics} tasks={tasks} approvals={approvals} onRefresh={refresh} />} />
            <Route path="/attendance" element={<AttendanceSchedulesPage dash={dash} />} />
            <Route path="/tasks" element={<TasksPage tasks={tasks} dash={dash} onRefresh={refresh} />} />
            <Route path="/portals" element={<PortalsPage />} />
            <Route path="/approvals" element={<ApprovalsActivityPage approvals={approvals} onRefresh={refresh} />} />
            <Route path="/reports" element={<ReportsAnalyticsPage day={day} onDayChange={setDay} analytics={analytics} onRefresh={refresh} />} />
            <Route
              path="/authenticity"
              element={
                user.role === 'ADMIN' || user.role === 'MANAGEMENT' ? (
                  <ActivityAuthenticityPage />
                ) : (
                  <Navigate to="/" replace />
                )
              }
            />
            <Route path="/notifications" element={<NotificationsPage notifications={notifications} onRefresh={refresh} />} />
            <Route path="/organization" element={<AdminOrgPage dash={dash} notifications={notifications} onRefresh={refresh} />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>

      <PresenceCheckModal prompt={pendingCheck} onDone={clearPendingCheck} />
      {/* Employee Login/Logout Pop-up */}
      {sessionPopup && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-sm rounded-2xl bg-white p-6 text-center shadow-2xl">
            <h2 className="text-lg font-bold text-slate-900">{sessionPopup.title}</h2>
            <p className="mt-2 text-sm text-slate-600">{sessionPopup.message}</p>
            <button
              onClick={dismissSessionPopup}
              className="mt-5 w-full rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700"
            >
              OK
            </button>
          </div>
        </div>
      )}

      {/* SOP & Announcements Assistant Chatbot */}
      <SopChatbot />

      {/* Toast stack */}
      <div className="fixed bottom-4 right-4 z-50 space-y-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            onClick={() => dismissToast(t.id)}
            className={`cursor-pointer rounded-lg px-4 py-2.5 text-xs font-medium text-white shadow-lg ${
              t.type === 'error' ? 'bg-rose-600' : t.type === 'success' ? 'bg-emerald-600' : 'bg-slate-800'
            }`}
          >
            {t.message}
          </div>
        ))}
      </div>
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <WorkspaceShell />
      </AuthProvider>
    </BrowserRouter>
  );
}
