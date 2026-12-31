import React, { useEffect, useRef, useState } from 'react';
import { MessageSquare, X, Send } from 'lucide-react';
import { apiClient, extractErrorMessage } from '../services/api';

interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  text: string;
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
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 1,
      role: 'assistant',
      text: 'Hi! Ask me anything about Akshara HR policies, leave policy, POSH policy, WFH SOPs, or latest announcements.',
    },
  ]);

  useEffect(() => {
    if (open) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, busy, open]);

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

          {/* Quick Prompt Chips (only before first question so chat has full height) */}
          {showQuickPrompts && (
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

          {/* Message Thread */}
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
