import React, { useState } from 'react';
import { Badge, Card, EmptyState } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import type { DashboardData, TaskItem } from '../types';

const STATUS_COLUMNS: TaskItem['status'][] = ['TODO', 'IN_PROGRESS', 'IN_REVIEW', 'COMPLETED', 'REWORK_REQUIRED'];

export function TasksPage({
  tasks,
  dash,
  onRefresh,
}: {
  tasks: TaskItem[];
  dash: DashboardData | null;
  onRefresh: () => Promise<void>;
}) {
  const { user, notify } = useAuth();
  const [view, setView] = useState<'table' | 'kanban'>('table');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [newTask, setNewTask] = useState({
    employee_id: '',
    title: '',
    priority: 'Medium',
    due_date: new Date().toISOString().slice(0, 10),
    estimated_hours: 4,
    subtasks: '',
  });

  const filtered = tasks.filter((t) => statusFilter === 'ALL' || t.status === statusFilter);

  async function createTask(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/tasks', {
        employee_id: Number(newTask.employee_id || dash?.people.find((p) => p.role === 'EMPLOYEE')?.id),
        title: newTask.title,
        priority: newTask.priority,
        due_date: newTask.due_date,
        estimated_hours: Number(newTask.estimated_hours),
        subtasks: newTask.subtasks.split(',').map((s) => s.trim()).filter(Boolean),
      });
      notify('Task assigned successfully', 'success');
      setNewTask({ ...newTask, title: '', subtasks: '' });
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function updateProgress(taskId: number, progress: number, deliverable: string) {
    try {
      await apiClient.patch(`/tasks/${taskId}`, { progress, deliverable });
      notify('Task updated', 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function reviewTask(taskId: number, approved: boolean, quality: number, remarks: string) {
    try {
      await apiClient.post(`/tasks/${taskId}/review`, { approved, quality_rating: quality, remarks });
      notify(approved ? 'Task approved' : 'Rework requested', 'success');
      await onRefresh();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  const toneForStatus = (st: string) =>
    st === 'COMPLETED' ? 'emerald' : st === 'REWORK_REQUIRED' ? 'rose' : st === 'IN_REVIEW' ? 'blue' : 'amber';

  return (
    <div className="space-y-6">
      {['MANAGER', 'ADMIN'].includes(user?.role || '') && (
        <Card title="Assign New Task" subtitle="Assign deliverables, deadlines, and subtasks to team members">
          <form onSubmit={createTask} className="grid grid-cols-1 gap-3 sm:grid-cols-6">
            <select
              value={newTask.employee_id}
              onChange={(e) => setNewTask({ ...newTask, employee_id: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Select Employee...</option>
              {dash?.people.filter((p) => p.role === 'EMPLOYEE').map((p) => (
                <option key={p.id} value={p.id}>{p.name} ({p.department})</option>
              ))}
            </select>
            <input
              required
              placeholder="Task title"
              value={newTask.title}
              onChange={(e) => setNewTask({ ...newTask, title: e.target.value })}
              className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="date"
              required
              value={newTask.due_date}
              onChange={(e) => setNewTask({ ...newTask, due_date: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              placeholder="Subtasks (comma separated)"
              value={newTask.subtasks}
              onChange={(e) => setNewTask({ ...newTask, subtasks: e.target.value })}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button className="rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800">
              Assign Task
            </button>
          </form>
        </Card>
      )}

      <Card
        title={`Tasks & Sprint Deliverables (${filtered.length})`}
        action={
          <div className="flex items-center gap-2">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs"
            >
              <option value="ALL">All Statuses</option>
              {STATUS_COLUMNS.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <button
              onClick={() => setView(view === 'table' ? 'kanban' : 'table')}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-50"
            >
              {view === 'table' ? 'Kanban View' : 'Table View'}
            </button>
          </div>
        }
      >
        {!filtered.length ? (
          <EmptyState message="No tasks match the current filter." />
        ) : view === 'kanban' ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
            {STATUS_COLUMNS.map((col) => (
              <div key={col} className="rounded-lg bg-slate-50 p-3">
                <p className="mb-2 text-xs font-bold uppercase text-slate-600">{col.replace('_', ' ')}</p>
                <div className="space-y-2">
                  {filtered.filter((t) => t.status === col).slice(0, 12).map((t) => (
                    <div key={t.id} className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs shadow-2xs">
                      <p className="font-semibold text-slate-900">{t.title}</p>
                      <p className="mt-1 text-slate-500">Due {t.due_date} · {t.progress}%</p>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="space-y-3">
            {filtered.slice(0, 40).map((t) => (
              <div key={t.id} className="rounded-lg border border-slate-200 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="font-semibold text-slate-900">{t.title}</span>
                    <span className="ml-2 text-xs text-slate-500">
                      {t.project_name} / {t.sprint_name} · Due {t.due_date} · Assignee #{t.employee_id}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge tone={toneForStatus(t.status)}>{t.status}</Badge>
                    <Badge tone="slate">{t.progress}%</Badge>
                    {t.quality_rating !== null && <Badge tone="blue">Quality: {t.quality_rating}</Badge>}
                  </div>
                </div>

                {t.deliverable && <p className="mt-1.5 text-xs text-slate-600">Deliverable: {t.deliverable}</p>}

                {t.employee_id === user?.id && t.status !== 'COMPLETED' && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const fd = new FormData(e.currentTarget);
                      updateProgress(t.id, Number(fd.get('progress')), String(fd.get('deliverable') || ''));
                    }}
                    className="mt-3 flex flex-wrap items-center gap-2"
                  >
                    <input name="progress" type="number" min={0} max={100} defaultValue={t.progress} className="w-20 rounded border border-slate-300 px-2 py-1 text-xs" />
                    <input name="deliverable" placeholder="Deliverable link or notes" defaultValue={t.deliverable} className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs" />
                    <button className="rounded bg-blue-700 px-3 py-1 text-xs font-medium text-white hover:bg-blue-800">Update & Submit</button>
                  </form>
                )}

                {['MANAGER', 'ADMIN'].includes(user?.role || '') && t.employee_id !== user?.id && t.status === 'IN_REVIEW' && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const fd = new FormData(e.currentTarget);
                      reviewTask(t.id, fd.get('decision') === 'approve', Number(fd.get('quality')), String(fd.get('remarks')));
                    }}
                    className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-2.5"
                  >
                    <select name="decision" className="rounded border border-slate-300 px-2 py-1 text-xs">
                      <option value="approve">Approve</option>
                      <option value="rework">Request Rework</option>
                    </select>
                    <input name="quality" type="number" min={0} max={100} defaultValue={85} className="w-20 rounded border border-slate-300 px-2 py-1 text-xs" />
                    <input name="remarks" required placeholder="Review remarks" className="flex-1 rounded border border-slate-300 px-2 py-1 text-xs" />
                    <button className="rounded bg-emerald-600 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-700">Submit Review</button>
                  </form>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
