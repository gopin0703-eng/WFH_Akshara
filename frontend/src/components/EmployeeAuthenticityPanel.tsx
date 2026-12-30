import { useEffect, useState } from 'react';
import { Card, EmptyState } from './ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';
import { formatLocalDateTime } from '../utils/datetime';

export function EmployeeAuthenticityPanel() {
  const { notify } = useAuth();
  const [data, setData] = useState<any>(null);
  const [selectedEventId, setSelectedEventId] = useState<number | null>(null);
  const [reasonCategory, setReasonCategory] = useState('Reading');
  const [explanation, setExplanation] = useState('');

  async function load() {
    try {
      const res = await apiClient.get('/authenticity/my');
      setData(res.data);
    } catch {
      // ignore if disabled
    }
  }

  useEffect(() => {
    void load();
    const t = window.setInterval(() => {
      void load();
    }, 15000);
    return () => window.clearInterval(t);
  }, []);

  async function submitDispute(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedEventId || !explanation.trim()) return;
    try {
      await apiClient.post(`/authenticity/events/${selectedEventId}/dispute`, {
        reason_category: reasonCategory,
        explanation: explanation.trim(),
      });
      notify('Explanation submitted for human review.', 'success');
      setSelectedEventId(null);
      setExplanation('');
      void load();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  if (!data || !data.enabled) return null;

  return (
    <Card
      title="My Activity Authenticity & Explanations"
      subtitle="Browser-tab tracking has limited visibility; missing browser activity is never treated as system-wide inactivity."
      action={
        <button
          onClick={() => void load()}
          className="rounded-lg border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          Refresh
        </button>
      }
    >
      <p className="mb-3 rounded-lg bg-slate-50 p-2.5 text-xs text-slate-600">{data.privacy_notice}</p>
      {selectedEventId && (
        <form onSubmit={submitDispute} className="mb-4 flex flex-wrap items-center gap-2 rounded-lg border border-blue-200 bg-blue-50/50 p-3 text-xs">
          <select
            value={reasonCategory}
            onChange={(e) => setReasonCategory(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5"
          >
            <option value="Reading">Reading</option>
            <option value="Meeting">Meeting</option>
            <option value="Call">Call</option>
            <option value="Training Video">Training Video</option>
            <option value="Accessibility">Accessibility</option>
            <option value="Offline Work">Offline Work</option>
            <option value="Technical">Technical</option>
            <option value="Other">Other</option>
          </select>
          <input
            value={explanation}
            onChange={(e) => setExplanation(e.target.value)}
            placeholder="Explain legitimate work context..."
            className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5"
          />
          <button type="submit" className="rounded-lg bg-blue-700 px-3 py-1.5 font-semibold text-white hover:bg-blue-800">
            Submit
          </button>
          <button
            type="button"
            onClick={() => setSelectedEventId(null)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
        </form>
      )}
      {data.events?.length ? (
        <div className="max-h-56 overflow-auto text-xs">
          <table className="w-full text-left">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-1.5">Window (Local)</th>
                <th className="py-1.5">Source</th>
                <th className="py-1.5">Status</th>
                <th className="py-1.5">Variety</th>
                <th className="py-1.5">Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {data.events.slice(0, 15).map((ev: any) => (
                <tr key={ev.id}>
                  <td className="py-1.5">{formatLocalDateTime(ev.window_start, false)}</td>
                  <td className="py-1.5">{ev.source_mode}</td>
                  <td className="py-1.5 font-semibold">{ev.classification}</td>
                  <td className="py-1.5">{ev.variety_score}</td>
                  <td className="py-1.5">
                    {ev.explanation_status === 'NONE' || ev.explanation_status === 'REQUESTED' ? (
                      <div className="flex items-center gap-1.5">
                        {ev.explanation_status === 'REQUESTED' && (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                            Clarification Requested
                          </span>
                        )}
                        <button
                          onClick={() => setSelectedEventId(ev.id)}
                          className="rounded bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700 hover:bg-blue-100"
                        >
                          Explain / Dispute
                        </button>
                      </div>
                    ) : (
                      ev.explanation_status
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <EmptyState message="No authenticity windows recorded yet for your active session." />
      )}
    </Card>
  );
}
