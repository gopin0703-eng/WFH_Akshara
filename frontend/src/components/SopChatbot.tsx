import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { MessageSquare, X, Send, BookOpen, ExternalLink, Download } from 'lucide-react';
import { apiClient, extractErrorMessage } from '../services/api';

interface Citation {
  id: number;
  title: string;
  category: string;
  content: string;
  publishedAt: string;
  updatedAt: string;
  link_path: string;
  external_slug?: string;
  has_pdf?: boolean;
}

interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  text: string;
  citations?: Citation[];
  engine?: string;
}

const QUICK_PROMPTS = [
  'What are the latest announcements?',
  'Show me the attendance / WFH SOP',
  'How do correction requests work?',
  'What is the privacy & monitoring policy?',
];

export function SopChatbot() {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState<'All' | 'SOP' | 'Announcement'>('All');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [selectedDoc, setSelectedDoc] = useState<Citation | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 1,
      role: 'assistant',
      text: 'Hi! Ask me anything about Akshara SOPs, attendance rules, privacy policies, or latest announcements.',
    },
  ]);

  async function askQuestion(queryText: string) {
    const q = queryText.trim();
    if (!q || busy) return;
    setMessages((prev) => [...prev, { id: Date.now(), role: 'user', text: q }]);
    setInput('');
    setBusy(true);
    try {
      const { data } = await apiClient.post('/chat', { query: q, category });
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now() + 1,
          role: 'assistant',
          text: data.answer,
          citations: data.citations || [],
          engine: data.engine,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { id: Date.now() + 1, role: 'assistant', text: `Error: ${extractErrorMessage(err)}` },
      ]);
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    askQuestion(input);
  }

  async function downloadExternalPdf(slug: string, title: string) {
    try {
      const res = await apiClient.get(`/sop-announcements/external-file/${encodeURIComponent(slug)}?download=true`, {
        responseType: 'blob',
      });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `${title.toLowerCase().replace(/[^a-z0-9]+/g, '-')}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { id: Date.now() + 2, role: 'assistant', text: `PDF download unavailable: ${extractErrorMessage(err)}` },
      ]);
    }
  }

  return (
    <>
      {/* Floating Launcher Button */}
      <button
        onClick={() => setOpen((o) => !o)}
        aria-label="Open SOP & Announcements Assistant"
        className="fixed bottom-5 right-5 z-40 flex items-center gap-2 rounded-full bg-blue-700 px-4 py-3 text-sm font-semibold text-white shadow-xl transition hover:bg-blue-800"
      >
        {open ? <X className="h-4 w-4" /> : <MessageSquare className="h-4 w-4" />}
        <span>{open ? 'Close Assistant' : 'SOP & Announcements'}</span>
      </button>

      {/* Floating Chat Panel */}
      {open && (
        <div className="fixed bottom-20 right-5 z-40 flex h-[520px] w-[380px] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
          {/* Header */}
          <div className="flex items-center justify-between bg-slate-900 px-4 py-3 text-white">
            <div>
              <h3 className="text-sm font-bold">SOP & Announcements Assistant</h3>
              <p className="text-[11px] text-slate-300">Instant answers with exact document citations</p>
            </div>
            <a
              href="https://akshara-internal-communication.vercel.app/"
              target="_blank"
              rel="noreferrer"
              title="Open Internal Communication Portal"
              className="inline-flex items-center gap-1 rounded bg-slate-800 px-2 py-1 text-[11px] text-blue-300 hover:text-white"
            >
              Portal <ExternalLink className="h-3 w-3" />
            </a>
          </div>

          {/* Filter Pills */}
          <div className="flex gap-1.5 border-b border-slate-100 bg-slate-50 px-3 py-2">
            {([
              ['All', 'All'],
              ['SOP', 'SOPs'],
              ['Announcement', 'Announcements'],
            ] as const).map(([val, label]) => (
              <button
                key={val}
                onClick={() => setCategory(val)}
                className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                  category === val ? 'bg-blue-700 text-white' : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {/* Quick Prompt Chips */}
          <div className="flex flex-wrap gap-1.5 border-b border-slate-100 px-3 py-2">
            {QUICK_PROMPTS.map((qp) => (
              <button
                key={qp}
                onClick={() => askQuestion(qp)}
                className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] text-slate-700 hover:border-blue-300 hover:bg-blue-50"
              >
                {qp}
              </button>
            ))}
          </div>

          {/* Message Thread */}
          <div className="flex-1 space-y-3 overflow-y-auto p-3 text-xs">
            {messages.map((m) => (
              <div key={m.id} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                <div
                  className={`max-w-[88%] whitespace-pre-line rounded-xl px-3 py-2 ${
                    m.role === 'user' ? 'bg-blue-700 text-white' : 'border border-slate-200 bg-slate-50 text-slate-800'
                  }`}
                >
                  {m.text}
                </div>
                {m.citations && m.citations.length > 0 && (
                  <div className="mt-1.5 flex max-w-[92%] flex-wrap gap-1">
                    {m.citations.map((c) => (
                      <button
                        key={c.id}
                        onClick={() => setSelectedDoc(c)}
                        className="inline-flex items-center gap-1 rounded border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-800 hover:bg-blue-100"
                      >
                        <BookOpen className="h-3 w-3" />
                        {c.title} ({c.updatedAt.slice(0, 10)})
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {busy && <p className="text-xs italic text-slate-400">Searching SOPs & announcements...</p>}
          </div>

          {/* Input Bar */}
          <form onSubmit={handleSubmit} className="flex items-center gap-2 border-t border-slate-200 p-2.5">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about an SOP or latest announcement..."
              className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs focus:border-blue-600 focus:outline-none"
            />
            <button
              type="submit"
              disabled={busy || !input.trim()}
              className="rounded-lg bg-blue-700 p-2 text-white hover:bg-blue-800 disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          </form>
        </div>
      )}

      {/* Citation Detail Modal */}
      {selectedDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className="inline-block rounded-full bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700">
                  {selectedDoc.category} · Updated {selectedDoc.updatedAt.slice(0, 10)}
                </span>
                <h3 className="mt-1.5 text-base font-bold text-slate-900">{selectedDoc.title}</h3>
              </div>
              <button onClick={() => setSelectedDoc(null)} className="text-slate-400 hover:text-slate-700">
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="mt-3 text-sm leading-relaxed text-slate-700">{selectedDoc.content}</p>
            <div className="mt-5 flex justify-end gap-2">
              {selectedDoc.has_pdf && selectedDoc.external_slug && (
                <button
                  onClick={() => downloadExternalPdf(selectedDoc.external_slug!, selectedDoc.title)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  <Download className="h-3.5 w-3.5" />
                  Download PDF
                </button>
              )}
              {selectedDoc.link_path && (
                <button
                  onClick={() => {
                    const p = selectedDoc.link_path;
                    setSelectedDoc(null);
                    setOpen(false);
                    navigate(p);
                  }}
                  className="rounded-lg bg-blue-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-blue-800"
                >
                  Go to Section
                </button>
              )}
              <button
                onClick={() => setSelectedDoc(null)}
                className="rounded-lg border border-slate-300 px-3.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
