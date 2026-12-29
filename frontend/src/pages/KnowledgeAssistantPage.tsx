import React, { useEffect, useState } from 'react';
import {
  Bot,
  FileText,
  Megaphone,
  Plus,
  Search,
  Send,
  Trash2,
  Upload,
  ExternalLink,
  X,
} from 'lucide-react';
import { Badge, Card, EmptyState } from '../components/ui';
import { useAuth } from '../context/AuthContext';
import { apiClient, extractErrorMessage } from '../services/api';

interface KnowledgeDoc {
  id: number;
  title: string;
  category: 'SOP' | 'ANNOUNCEMENT' | string;
  source_type: string;
  source_name: string;
  summary: string;
  tags: string;
  published_at: string;
  content?: string;
}

interface ChatSource {
  id: number;
  title: string;
  category: string;
  published_at: string;
  excerpt: string;
  score: number;
}

interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
  mode?: 'llm' | 'retrieval';
  sources?: ChatSource[];
}

const QUICK_PROMPTS = [
  'What are the latest company announcements?',
  'What is the WFH attendance and break SOP?',
  'How should we log records in Business Portals?',
];

export function KnowledgeAssistantPage() {
  const { user, notify } = useAuth();
  const canManage = ['ADMIN', 'MANAGEMENT', 'MANAGER'].includes(user?.role || '');

  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [docSearch, setDocSearch] = useState('');
  const [docCategory, setDocCategory] = useState<'ALL' | 'SOP' | 'ANNOUNCEMENT'>('ALL');
  const [selectedDoc, setSelectedDoc] = useState<KnowledgeDoc | null>(null);

  const [chatCategory, setChatCategory] = useState<'ALL' | 'SOP' | 'ANNOUNCEMENT'>('ALL');
  const [question, setQuestion] = useState('');
  const [asking, setAsking] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      role: 'assistant',
      content:
        'Hi! Ask me anything about Akshara SOPs or the latest company announcements. I will answer using the loaded documents and cite my sources.',
    },
  ]);

  const [showAddForm, setShowAddForm] = useState(false);
  const [manualForm, setManualForm] = useState({
    title: '',
    category: 'SOP',
    published_at: new Date().toISOString().slice(0, 10),
    tags: '',
    content: '',
  });
  const [uploading, setUploading] = useState(false);
  const [importCategory, setImportCategory] = useState<'SOP' | 'ANNOUNCEMENT'>('SOP');

  async function loadDocs() {
    try {
      const params = new URLSearchParams();
      if (docCategory !== 'ALL') params.set('category', docCategory);
      if (docSearch.trim()) params.set('q', docSearch.trim());
      const res = await apiClient.get(`/knowledge/documents?${params.toString()}`);
      setDocs(res.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  useEffect(() => {
    loadDocs();
  }, [docCategory, docSearch]);

  async function openDocument(id: number) {
    try {
      const res = await apiClient.get(`/knowledge/documents/${id}`);
      setSelectedDoc(res.data);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function sendQuestion(textOverride?: string) {
    const q = (textOverride ?? question).trim();
    if (!q || asking) return;

    const nextHistory = [...messages, { role: 'user' as const, content: q }];
    setMessages(nextHistory);
    if (!textOverride) setQuestion('');
    setAsking(true);

    try {
      const res = await apiClient.post('/knowledge/chat', {
        question: q,
        category: chatCategory,
        history: nextHistory.slice(-6).map((m) => ({ role: m.role, content: m.content })),
      });
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: res.data.answer,
          mode: res.data.mode,
          sources: res.data.sources,
        },
      ]);
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    } finally {
      setAsking(false);
    }
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('category', importCategory);
      formData.append('published_at', new Date().toISOString().slice(0, 10));
      const res = await apiClient.post('/knowledge/documents/import', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      notify(`Imported ${res.data.imported} document(s) from ${file.name}`, 'success');
      await loadDocs();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  }

  async function handleManualSubmit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await apiClient.post('/knowledge/documents', manualForm);
      notify('Knowledge document added', 'success');
      setShowAddForm(false);
      setManualForm({
        title: '',
        category: 'SOP',
        published_at: new Date().toISOString().slice(0, 10),
        tags: '',
        content: '',
      });
      await loadDocs();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  async function handleDelete(id: number) {
    try {
      await apiClient.delete(`/knowledge/documents/${id}`);
      notify('Document removed from Knowledge Base', 'success');
      if (selectedDoc?.id === id) setSelectedDoc(null);
      await loadDocs();
    } catch (err) {
      notify(extractErrorMessage(err), 'error');
    }
  }

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Chatbot Panel */}
      <div className="lg:col-span-7">
        <Card
          title="SOP & Announcements Assistant"
          subtitle="Ask questions across company SOPs and latest announcements without reading every document"
          action={
            <div className="flex items-center gap-1.5">
              {(['ALL', 'SOP', 'ANNOUNCEMENT'] as const).map((cat) => (
                <button
                  key={cat}
                  onClick={() => setChatCategory(cat)}
                  className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${
                    chatCategory === cat
                      ? 'bg-blue-700 text-white'
                      : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  {cat === 'ALL' ? 'All' : cat === 'SOP' ? 'SOPs' : 'Announcements'}
                </button>
              ))}
            </div>
          }
        >
          {/* Quick prompts */}
          <div className="mb-4 flex flex-wrap gap-2">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                onClick={() => sendQuestion(prompt)}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700"
              >
                {prompt}
              </button>
            ))}
          </div>

          {/* Messages */}
          <div className="h-[430px] space-y-3 overflow-y-auto rounded-xl border border-slate-200 bg-slate-50 p-4">
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'}`}
              >
                <div
                  className={`max-w-[88%] rounded-xl px-4 py-2.5 text-sm whitespace-pre-wrap ${
                    msg.role === 'user'
                      ? 'bg-blue-700 text-white'
                      : 'border border-slate-200 bg-white text-slate-800 shadow-sm'
                  }`}
                >
                  {msg.role === 'assistant' && (
                    <div className="mb-1 flex items-center gap-2 text-[11px] font-semibold text-slate-500">
                      <Bot className="h-3.5 w-3.5 text-blue-600" />
                      <span>Akshara Assistant</span>
                      {msg.mode && (
                        <Badge tone={msg.mode === 'llm' ? 'emerald' : 'slate'}>
                          {msg.mode === 'llm' ? 'AI Synthesis' : 'Document Retrieval'}
                        </Badge>
                      )}
                    </div>
                  )}
                  <div>{msg.content}</div>
                  {msg.sources && msg.sources.length > 0 && (
                    <div className="mt-3 border-t border-slate-100 pt-2">
                      <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                        Sources
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {msg.sources.map((src, sIdx) => (
                          <button
                            key={`${src.id}-${sIdx}`}
                            onClick={() => openDocument(src.id)}
                            className="inline-flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 hover:bg-blue-100 hover:text-blue-800"
                            title={src.excerpt}
                          >
                            {src.category === 'ANNOUNCEMENT' ? (
                              <Megaphone className="h-3 w-3 text-amber-600" />
                            ) : (
                              <FileText className="h-3 w-3 text-blue-600" />
                            )}
                            {src.title}
                            {src.published_at ? ` (${src.published_at})` : ''}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {asking && (
              <div className="text-xs italic text-slate-500">Searching SOPs & announcements...</div>
            )}
          </div>

          {/* Input */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendQuestion();
            }}
            className="mt-3 flex gap-2"
          >
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about an SOP, policy, or latest announcement..."
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-600 focus:outline-none"
            />
            <button
              type="submit"
              disabled={asking || !question.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-blue-700 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-800 disabled:opacity-50"
            >
              <Send className="h-4 w-4" /> Ask
            </button>
          </form>
        </Card>
      </div>

      {/* Knowledge Base Library & Import Panel */}
      <div className="space-y-6 lg:col-span-5">
        <Card
          title="SOPs & Announcements Library"
          subtitle={`${docs.length} document(s) indexed`}
          action={
            <a
              href="https://akshara-internal-communication.vercel.app/"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs font-semibold text-blue-700 hover:underline"
            >
              Internal Portal <ExternalLink className="h-3.5 w-3.5" />
            </a>
          }
        >
          {canManage && (
            <div className="mb-4 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <select
                    value={importCategory}
                    onChange={(e) => setImportCategory(e.target.value as 'SOP' | 'ANNOUNCEMENT')}
                    className="rounded border border-slate-300 bg-white px-2 py-1 text-xs font-medium"
                  >
                    <option value="SOP">Import as SOP</option>
                    <option value="ANNOUNCEMENT">Import as Announcement</option>
                  </select>
                  <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800">
                    <Upload className="h-3.5 w-3.5" />
                    {uploading ? 'Importing...' : 'Upload MD / PDF / JSON'}
                    <input
                      type="file"
                      accept=".md,.markdown,.pdf,.json,.txt"
                      onChange={handleFileUpload}
                      disabled={uploading}
                      className="hidden"
                    />
                  </label>
                </div>
                <button
                  onClick={() => setShowAddForm((v) => !v)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  <Plus className="h-3.5 w-3.5" /> Add Entry
                </button>
              </div>

              {showAddForm && (
                <form onSubmit={handleManualSubmit} className="mt-3 space-y-2 border-t border-slate-200 pt-3">
                  <input
                    required
                    placeholder="Title (e.g., SOP: Expense Reimbursement)"
                    value={manualForm.title}
                    onChange={(e) => setManualForm({ ...manualForm, title: e.target.value })}
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <select
                      value={manualForm.category}
                      onChange={(e) => setManualForm({ ...manualForm, category: e.target.value })}
                      className="rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    >
                      <option value="SOP">SOP</option>
                      <option value="ANNOUNCEMENT">Announcement</option>
                    </select>
                    <input
                      type="date"
                      value={manualForm.published_at}
                      onChange={(e) => setManualForm({ ...manualForm, published_at: e.target.value })}
                      className="rounded border border-slate-300 bg-white px-2 py-1.5 text-xs"
                    />
                  </div>
                  <input
                    placeholder="Tags (comma-separated, e.g. wfh,hr,policy)"
                    value={manualForm.tags}
                    onChange={(e) => setManualForm({ ...manualForm, tags: e.target.value })}
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                  <textarea
                    required
                    rows={4}
                    placeholder="Paste SOP or announcement content..."
                    value={manualForm.content}
                    onChange={(e) => setManualForm({ ...manualForm, content: e.target.value })}
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setShowAddForm(false)}
                      className="rounded px-3 py-1 text-xs text-slate-600 hover:bg-slate-200"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="rounded bg-blue-700 px-3 py-1 text-xs font-semibold text-white hover:bg-blue-800"
                    >
                      Save
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}

          {/* Filter & Search */}
          <div className="mb-3 flex gap-2">
            <div className="relative flex-1">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                value={docSearch}
                onChange={(e) => setDocSearch(e.target.value)}
                placeholder="Filter SOPs & announcements..."
                className="w-full rounded-lg border border-slate-300 py-1.5 pl-8 pr-2.5 text-xs focus:border-blue-600 focus:outline-none"
              />
            </div>
            <select
              value={docCategory}
              onChange={(e) => setDocCategory(e.target.value as 'ALL' | 'SOP' | 'ANNOUNCEMENT')}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium"
            >
              <option value="ALL">All</option>
              <option value="SOP">SOPs</option>
              <option value="ANNOUNCEMENT">Announcements</option>
            </select>
          </div>

          {docs.length ? (
            <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
              {docs.map((doc) => (
                <div
                  key={doc.id}
                  className="flex items-start justify-between gap-2 rounded-lg border border-slate-200 bg-white p-3 hover:border-blue-300"
                >
                  <div className="min-w-0 flex-1 cursor-pointer" onClick={() => openDocument(doc.id)}>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone={doc.category === 'ANNOUNCEMENT' ? 'amber' : 'blue'}>
                        {doc.category}
                      </Badge>
                      {doc.published_at && (
                        <span className="text-[11px] text-slate-400">{doc.published_at}</span>
                      )}
                    </div>
                    <p className="mt-1 truncate text-sm font-semibold text-slate-900">{doc.title}</p>
                    <p className="mt-0.5 line-clamp-2 text-xs text-slate-600">{doc.summary}</p>
                  </div>
                  {canManage && (
                    <button
                      onClick={() => handleDelete(doc.id)}
                      title="Remove document"
                      className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <EmptyState message="No documents found. Import Markdown, PDF, or JSON files from the internal workbook to populate the assistant." />
          )}
        </Card>
      </div>

      {/* Document Viewer Modal */}
      {selectedDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4">
          <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-2xl bg-white shadow-2xl">
            <div className="flex items-start justify-between border-b border-slate-200 px-6 py-4">
              <div>
                <div className="flex items-center gap-2">
                  <Badge tone={selectedDoc.category === 'ANNOUNCEMENT' ? 'amber' : 'blue'}>
                    {selectedDoc.category}
                  </Badge>
                  {selectedDoc.published_at && (
                    <span className="text-xs text-slate-500">Published {selectedDoc.published_at}</span>
                  )}
                </div>
                <h3 className="mt-1 text-lg font-bold text-slate-900">{selectedDoc.title}</h3>
              </div>
              <button
                onClick={() => setSelectedDoc(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="overflow-y-auto px-6 py-4 text-sm whitespace-pre-wrap text-slate-700">
              {selectedDoc.content}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
