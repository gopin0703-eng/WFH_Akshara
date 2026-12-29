import React, { useEffect, useRef, useState } from 'react';
import { Badge, Card, EmptyState } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';

const PORTAL_LIST = [
  { name: 'ERP', actions: ['Create record', 'Update record', 'Approval', 'Completed transaction', 'Error'] },
  { name: 'Workbook', actions: ['Lead created', 'Lead updated', 'Follow-up', 'Customer updated', 'Error', 'Rework'] },
  { name: 'Caller ID', actions: ['Outgoing call', 'Answered call', 'Missed call', 'Follow-up call'] },
  { name: 'Sale Point', actions: ['Sales entry', 'Sale conversion', 'Target update', 'Pending entry'] },
  { name: 'Employee Portal', actions: ['Profile update', 'Leave request', 'Correction request', 'Report download'] },
  { name: 'Sprint Board', actions: ['Task started', 'Deliverable submitted', 'Code review', 'Sprint update'] },
  { name: 'HRMS', actions: ['Candidate added', 'Interview scheduled', 'Candidate follow-up', 'Offer processed'] },
  { name: 'ATS', actions: ['Resume screened', 'Pipeline updated', 'Interview feedback', 'Hiring summary'] },
  { name: 'Communication', actions: ['Client meeting', 'Email sent', 'Business message', 'Follow-up'] },
];

export function PortalsPage() {
  const { user, notify } = useAuth();
  const [selectedPortal, setSelectedPortal] = useState(PORTAL_LIST[0].name);
  const [records, setRecords] = useState<any[]>([]);
  const [catalog, setCatalog] = useState<any[]>([]);
  const [search, setSearch] = useState('');
  const [syncing, setSyncing] = useState(false);
  const syncedThisVisit = useRef<Set<string>>(new Set());
  const [form, setForm] = useState({
    action: PORTAL_LIST[0].actions[0],
    reference: '',
    title: '',
    customer_or_candidate: '',
    amount: 0,
    duration_minutes: 15,
    outcome: 'completed',
  });

  async function loadRecords(portal = selectedPortal) {
    try {
      const [recRes, catRes] = await Promise.all([
        apiClient.get(`/portals/records?portal_name=${encodeURIComponent(portal)}`),
        apiClient.get('/portals/catalog'),
      ]);
      setRecords(recRes.data);
      setCatalog(catRes.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadRecords(selectedPortal);
  }, [selectedPortal]);

  const currentMeta = PORTAL_LIST.find((p) => p.name === selectedPortal) || PORTAL_LIST[0];
  const currentCatalog = catalog.find((c) => c.name === selectedPortal);
  const portalMode = currentCatalog?.mode || 'simulated';
  const isPrivileged = ['ADMIN', 'MANAGEMENT', 'MANAGER'].includes(user?.role || '');
  const hasExternalAdapter = Boolean(currentCatalog?.env_prefix) && isPrivileged;

  useEffect(() => {
    if (!hasExternalAdapter || syncedThisVisit.current.has(selectedPortal)) return;
    syncedThisVisit.current.add(selectedPortal);
    setSyncing(true);
    apiClient
      .post(`/portals/${encodeURIComponent(selectedPortal)}/sync`)
      .then(() => loadRecords())
      .catch((err) => notify(extractErrorMessage(err), 'error'))
      .finally(() => setSyncing(false));
  }, [selectedPortal, hasExternalAdapter]);

  async function submitRecord(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post(`/portals/${encodeURIComponent(selectedPortal)}/records`, form);
      notify(`Simulated ${selectedPortal} record saved to PostgreSQL`, 'success');
      setForm({ ...form, reference: '', title: '', customer_or_candidate: '' });
      await loadRecords();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  const filtered = records.filter(
    (r) =>
      r.portal_name === selectedPortal &&
      (r.title + ' ' + r.record_code + ' ' + r.customer_or_candidate).toLowerCase().includes(search.toLowerCase()),
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2">
        {PORTAL_LIST.map((p) => (
          <button
            key={p.name}
            onClick={() => {
              setSelectedPortal(p.name);
              setForm((f) => ({ ...f, action: p.actions[0] }));
            }}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              selectedPortal === p.name ? 'bg-blue-700 text-white' : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            {p.name}
          </button>
        ))}
      </div>

      <Card
        title={`${selectedPortal} — ${portalMode === 'live' ? 'Live Enterprise Integration' : portalMode === 'dummy' ? 'Dummy API Integration (Ready for Live Keys)' : 'Simulated Company Integration'}`}
        subtitle="Business records stored in PostgreSQL and linked to employee contribution evidence."
        action={
          <div className="flex items-center gap-2">
            <Badge tone={portalMode === 'live' ? 'emerald' : 'amber'}>
              {portalMode === 'live' ? 'Live API' : portalMode === 'dummy' ? 'Dummy API' : 'Simulated Portal'}
            </Badge>
            {hasExternalAdapter && (
              <Badge tone="blue">{syncing ? 'Auto-syncing...' : 'Auto-synced'}</Badge>
            )}
          </div>
        }
      >
        {['EMPLOYEE', 'MANAGER'].includes(user?.role || '') && (
          <form onSubmit={submitRecord} className="mb-5 grid grid-cols-1 gap-3 rounded-lg bg-slate-50 p-4 sm:grid-cols-6">
            <select
              value={form.action}
              onChange={(e) => setForm({ ...form, action: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
            >
              {currentMeta.actions.map((a) => <option key={a}>{a}</option>)}
            </select>
            <input
              required
              placeholder="Reference Code (e.g. REC-101)"
              value={form.reference}
              onChange={(e) => setForm({ ...form, reference: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
            />
            <input
              required
              placeholder="Title / Summary"
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              className="sm:col-span-2 rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
            />
            <input
              placeholder="Client / Candidate"
              value={form.customer_or_candidate}
              onChange={(e) => setForm({ ...form, customer_or_candidate: e.target.value })}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs"
            />
            <button className="rounded-lg bg-blue-700 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-800">
              Record Transaction
            </button>
          </form>
        )}

        <div className="mb-3 flex items-center justify-between">
          <input
            placeholder={`Search ${selectedPortal} records...`}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="w-64 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          />
          <span className="text-xs text-slate-500">{filtered.length} record(s)</span>
        </div>

        {filtered.length ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 uppercase text-slate-500">
                <tr>
                  <th className="py-2">Code</th>
                  <th className="py-2">Type</th>
                  <th className="py-2">Title</th>
                  {isPrivileged && <th className="py-2">Client / Candidate</th>}
                  <th className="py-2">Minutes</th>
                  <th className="py-2">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filtered.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 font-mono font-semibold">{r.record_code}</td>
                    <td className="py-2">{r.record_type}</td>
                    <td className="py-2">{r.title}</td>
                    {isPrivileged && <td className="py-2">{r.customer_or_candidate || '-'}</td>}
                    <td className="py-2">{r.duration_minutes}</td>
                    <td className="py-2"><Badge tone="emerald">{r.status}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            message={
              !isPrivileged && selectedPortal === 'Workbook'
                ? 'Client details in Workbook are restricted to Manager, Management, and Admin roles.'
                : `No records in ${selectedPortal} yet.`
            }
          />
        )}
      </Card>
    </div>
  );
}
