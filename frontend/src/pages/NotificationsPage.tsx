import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bell, CheckCheck } from 'lucide-react';
import { Badge, Card, EmptyState } from '../components/ui';
import { formatLocalDateTime, formatNotificationMessage } from '../utils/datetime';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import type { NotificationItem } from '../types';

export function NotificationsPage({
  notifications,
  onRefresh,
}: {
  notifications: NotificationItem[];
  onRefresh: () => Promise<void>;
}) {
  const { notify } = useAuth();
  const navigate = useNavigate();
  const [filter, setFilter] = useState<'all' | 'unread'>('all');

  useEffect(() => {
    void onRefresh();
    const timer = window.setInterval(() => {
      void onRefresh();
    }, 15000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function markOneRead(id: number) {
    try {
      await apiClient.post(`/notifications/${id}/read`);
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function markAllRead() {
    try {
      await apiClient.post('/notifications/read-all');
      notify('All notifications marked as read', 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  const unreadCount = notifications.filter((n) => !n.is_read).length;
  const displayed = filter === 'unread' ? notifications.filter((n) => !n.is_read) : notifications;

  return (
    <div className="space-y-6">
      <Card
        title="Notifications & Alerts"
        subtitle={`${unreadCount} unread notification(s) · Total ${notifications.length}`}
        action={
          <div className="flex items-center gap-2">
            <button
              onClick={() => void onRefresh()}
              className="rounded-lg border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Refresh
            </button>
            <button
              onClick={() => setFilter('all')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                filter === 'all' ? 'bg-blue-700 text-white' : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              All ({notifications.length})
            </button>
            <button
              onClick={() => setFilter('unread')}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${
                filter === 'unread' ? 'bg-blue-700 text-white' : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              Unread ({unreadCount})
            </button>
            {unreadCount > 0 && (
              <button
                onClick={markAllRead}
                className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
              >
                <CheckCheck className="h-3.5 w-3.5" /> Mark all read
              </button>
            )}
          </div>
        }
      >
        {displayed.length ? (
          <div className="space-y-2.5">
            {displayed.map((n) => (
              <div
                key={n.id}
                className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border p-3.5 text-sm ${
                  n.is_read ? 'border-slate-200 bg-white' : 'border-blue-200 bg-blue-50/70'
                }`}
              >
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <Bell className={`h-4 w-4 ${n.is_read ? 'text-slate-400' : 'text-blue-600'}`} />
                    <span className="font-semibold text-slate-900">{n.title}</span>
                    <Badge tone={n.category === 'alert' ? 'amber' : n.category === 'report' ? 'emerald' : 'blue'}>
                      {n.category}
                    </Badge>
                    {!n.is_read && <Badge tone="rose">Unread</Badge>}
                  </div>
                  <p className="text-xs text-slate-700">{formatNotificationMessage(n.message)}</p>
                  <p className="text-[11px] text-slate-400">{formatLocalDateTime(n.created_at)}</p>
                </div>

                <div className="flex items-center gap-2">
                  {n.link_path && (
                    <button
                      onClick={() => navigate(n.link_path)}
                      className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Open
                    </button>
                  )}
                  {!n.is_read && (
                    <button
                      onClick={() => markOneRead(n.id)}
                      className="rounded bg-blue-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-blue-800"
                    >
                      Mark read
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState message={filter === 'unread' ? 'No unread notifications.' : 'No notifications yet.'} />
        )}
      </Card>
    </div>
  );
}
