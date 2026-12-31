import React, { useEffect, useRef, useState } from 'react';
import { MessageSquare, X, Send, FileText, ExternalLink, Megaphone } from 'lucide-react';
import { apiClient, extractErrorMessage } from '../services/api';

interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  text: string;
}

interface PortalItem {
  id: number;
  title: string;
  category: string;
  content: string;
  tags: string[];
  external_slug?: string;
  has_pdf?: boolean;
  publishedAt: string;
  updatedAt: string;
}

const QUICK_PROMPTS = [
  'What are the latest announcements?',
  'What is the leave policy of the company?',
  'Show me the attendance / WFH SOP',
  'What is the POSH / sexual harassment policy?',
];

export function SopChatbot() {
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState<'All' | 'SOP' | 'Announcement'>('All');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [portalDocs, setPortalDocs] = useState<PortalItem[]>([]);
  const [portalAnnouncements, setPortalAnnouncements] = useState<PortalItem[]>([]);
  const [loadingLibrary, setLoadingLibrary] = useState(false);
  const [openingSlug, setOpeningSlug] = useState<string | null>(null);
  const [libraryError, setLibraryError] = useState('');
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 1,
      role: 'assistant',
      text: 'Hi! Ask me anything about Akshara HR policies, leave policy, POSH policy, WFH SOPs, or latest announcements.',
    },
  ]);

  useEffect(() => {
    if (open && category === 'All') {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, busy, open, category]);

  useEffect(() => {
    if (!open || category === 'All') return;
    let cancelled = false;
    async function loadLibrary() {
      setLoadingLibrary(true);
      setLibraryError('');
      try {
        const { data } = await apiClient.get<PortalItem[]>('/sop-announcements', {
          params: { category },
        });
        if (cancelled) return;
        if (category === 'SOP') {
          setPortalDocs(data.filter((d) => d.has_pdf || d.external_slug));
        } else {
          setPortalAnnouncements(data);
        }
      } catch (err) {
        if (!cancelled) setLibraryError(extractErrorMessage(err));
      } finally {
        if (!cancelled) setLoadingLibrary(false);
      }
    }
    loadLibrary();
    return () => {
      cancelled = true;
    };
  }, [open, category]);

  async function openDocumentPdf(doc: PortalItem) {
    if (!doc.external_slug || openingSlug) return;
    setOpeningSlug(doc.external_slug);
    setLibraryError('');
    try {
      const resp = await apiClient.get(`/sop-announcements/external-file/${encodeURIComponent(doc.external_slug)}`, {
        responseType: 'blob',
      });
      const blobUrl = URL.createObjectURL(new Blob([resp.data], { type: 'application/pdf' }));
      window.open(blobUrl, '_blank', 'noopener,noreferrer');
    } catch (err) {
      setLibraryError(`Unable to open PDF: ${extractErrorMessage(err)}`);
    } finally {
      setOpeningSlug(null);
    }
  }

  async function askQuestion(queryText: string) {
    const q = queryText.trim();
    if (!q || busy) return;
    setCategory('All');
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
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        { id: Date.now() + 1, role: 'assistant', text: `Sorry, I couldn't fetch that right now: ${extractErrorMessage(err)}` },
      ]);
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    askQuestion(input);
  }

  const showQuickPrompts = messages.length <= 1;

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
              <h3 className="text-sm font-bold">Akshara Policy & SOP Assistant</h3>
              <p className="text-[11px] text-slate-300">Ask about HR policies, SOPs, or announcements</p>
            </div>
            <button
              onClick={() => setOpen(false)}
              aria-label="Minimize chat"
              className="rounded p-1 text-slate-300 hover:bg-slate-800 hover:text-white"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {/* Filter Pills */}
          <div className="flex gap-1.5 border-b border-slate-100 bg-slate-50 px-3 py-2">
            {([
              ['All', 'All'],
              ['SOP', 'SOPs & Policies'],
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

          {/* Quick Prompt Chips (only in All/Chat view before first question) */}
          {category === 'All' && showQuickPrompts && (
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
          )}

          {/* Main Content: Chat Thread OR SOPs & Policies PDF Links OR Stacked Announcements */}
          {category === 'SOP' ? (
            <div className="flex-1 space-y-2 overflow-y-auto p-3 text-xs">
              <div className="flex items-center justify-between pb-1">
                <span className="font-semibold text-slate-700">Portal Documents ({portalDocs.length})</span>
                <span className="text-[10px] text-slate-400">Click to open PDF</span>
              </div>
              {libraryError && <p className="rounded bg-rose-50 p-2 text-[11px] text-rose-700">{libraryError}</p>}
              {loadingLibrary ? (
                <p className="py-4 text-center italic text-slate-400">Loading documents from portal...</p>
              ) : portalDocs.length === 0 ? (
                <p className="py-4 text-center text-slate-400">No uploaded documents found in the portal.</p>
              ) : (
                portalDocs.map((doc) => (
                  <button
                    key={doc.id}
                    type="button"
                    onClick={() => openDocumentPdf(doc)}
                    disabled={openingSlug === doc.external_slug}
                    className="flex w-full items-start justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-left transition hover:border-blue-300 hover:bg-blue-50/60 disabled:opacity-60"
                  >
                    <div className="flex items-start gap-2">
                      <FileText className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
                      <div>
                        <p className="font-semibold text-slate-800">{doc.title}</p>
                        <p className="mt-0.5 text-[10px] text-slate-500">
                          Updated: {(doc.updatedAt || doc.publishedAt || '').slice(0, 10)}
                        </p>
                      </div>
                    </div>
                    <span className="flex shrink-0 items-center gap-1 rounded bg-white px-2 py-0.5 text-[10px] font-medium text-blue-700 border border-blue-200">
                      {openingSlug === doc.external_slug ? 'Opening...' : 'PDF'}
                      <ExternalLink className="h-3 w-3" />
                    </span>
                  </button>
                ))
              )}
            </div>
          ) : category === 'Announcement' ? (
            <div className="flex-1 space-y-2.5 overflow-y-auto p-3 text-xs">
              <div className="flex items-center justify-between pb-1">
                <span className="font-semibold text-slate-700">Latest Announcements ({portalAnnouncements.length})</span>
                <span className="text-[10px] text-slate-400">Newest first</span>
              </div>
              {libraryError && <p className="rounded bg-rose-50 p-2 text-[11px] text-rose-700">{libraryError}</p>}
              {loadingLibrary ? (
                <p className="py-4 text-center italic text-slate-400">Loading announcements from portal...</p>
              ) : portalAnnouncements.length === 0 ? (
                <p className="py-4 text-center text-slate-400">No announcements published yet.</p>
              ) : (
                portalAnnouncements.map((ann) => (
                  <div
                    key={ann.id}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-left"
                  >
                    <div className="flex items-start gap-2">
                      <Megaphone className="mt-0.5 h-4 w-4 shrink-0 text-blue-700" />
                      <div className="min-w-0 flex-1">
                        <p className="font-semibold text-slate-900">{ann.title}</p>
                        <p className="mt-0.5 text-[10px] text-slate-500">
                          {(ann.updatedAt || ann.publishedAt || '').slice(0, 10)}
                        </p>
                        <p className="mt-1.5 whitespace-pre-line leading-relaxed text-slate-700">
                          {ann.content}
                        </p>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          ) : (
            <div className="flex-1 space-y-3 overflow-y-auto p-3 text-xs">
              {messages.map((m) => (
                <div key={m.id} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                  <div
                    className={`max-w-[90%] whitespace-pre-line rounded-2xl px-3.5 py-2.5 leading-relaxed ${
                      m.role === 'user'
                        ? 'rounded-br-sm bg-blue-700 text-white'
                        : 'rounded-bl-sm border border-slate-200 bg-slate-50 text-slate-800'
                    }`}
                  >
                    {m.text}
                  </div>
                </div>
              ))}
              {busy && <p className="text-xs italic text-slate-400">Reading company policies & SOPs...</p>}
              <div ref={messagesEndRef} />
            </div>
          )}

          {/* Input Bar */}
          <form onSubmit={handleSubmit} className="flex items-center gap-2 border-t border-slate-200 p-2.5">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about leave policy, POSH, WFH SOP..."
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
    </>
  );
}
