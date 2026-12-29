"""Retrieval + optional LLM synthesis for the Akshara SOP & Announcements chatbot."""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from typing import Sequence

import httpx

from ..core.config import settings
from ..models.entities import KnowledgeDocument

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "can", "to", "of", "in", "for", "on", "with",
    "at", "by", "from", "as", "into", "about", "like", "through", "after",
    "over", "between", "out", "against", "during", "without", "before",
    "under", "around", "among", "and", "but", "or", "nor", "not", "so",
    "yet", "both", "either", "neither", "what", "which", "who", "whom",
    "this", "that", "these", "those", "am", "i", "me", "my", "we", "our",
    "you", "your", "it", "its", "they", "them", "their", "how", "when",
    "where", "why", "all", "any", "please", "tell", "show", "read",
}

RECENCY_TERMS = {"latest", "recent", "newest", "new", "announcement", "announcements", "update", "updates", "news"}


@dataclass
class RetrievedChunk:
    doc_id: int
    title: str
    category: str
    published_at: str
    excerpt: str
    score: float


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


def _chunk_document(content: str, max_chars: int = 750) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", content) if p.strip()]
    if not paragraphs:
        return [content[:max_chars]] if content.strip() else []

    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            for start in range(0, len(para), max_chars - 100):
                chunks.append(para[start : start + max_chars].strip())
            continue
        candidate = f"{current}\n\n{para}".strip() if current else para
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = para
    if current:
        chunks.append(current)
    return chunks


def retrieve_relevant_chunks(
    question: str,
    documents: Sequence[KnowledgeDocument],
    category_filter: str = "ALL",
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Rank document chunks by BM25-like term overlap + title/tag/recency boost."""
    filtered_docs = [
        d for d in documents
        if d.is_active and (category_filter == "ALL" or d.category.upper() == category_filter.upper())
    ]
    if not filtered_docs:
        return []

    raw_q_tokens = set(re.findall(r"[a-z0-9]+", question.lower()))
    q_tokens = _tokenize(question)
    wants_latest = bool(raw_q_tokens & RECENCY_TERMS)

    all_chunks: list[tuple[KnowledgeDocument, str, list[str]]] = []
    doc_freq: dict[str, int] = {}
    for doc in filtered_docs:
        for chunk in _chunk_document(doc.content):
            tokens = _tokenize(f"{doc.title} {doc.tags} {chunk}")
            all_chunks.append((doc, chunk, tokens))
            for tok in set(tokens):
                doc_freq[tok] = doc_freq.get(tok, 0) + 1

    total_chunks = max(len(all_chunks), 1)
    avg_len = sum(len(t) for _, _, t in all_chunks) / total_chunks or 1.0

    # Sort announcements by published_at descending so recency rank is deterministic
    ann_dates = sorted(
        {d.published_at for d in filtered_docs if d.category == "ANNOUNCEMENT" and d.published_at},
        reverse=True,
    )

    scored: list[RetrievedChunk] = []
    for doc, chunk, tokens in all_chunks:
        tf: dict[str, int] = {}
        for tok in tokens:
            tf[tok] = tf.get(tok, 0) + 1

        score = 0.0
        title_tokens = set(_tokenize(f"{doc.title} {doc.tags}"))
        for qt in q_tokens:
            if qt in tf:
                idf = math.log((total_chunks - doc_freq.get(qt, 0) + 0.5) / (doc_freq.get(qt, 0) + 0.5) + 1.0)
                freq = tf[qt]
                denom = freq + 1.5 * (1 - 0.75 + 0.75 * (len(tokens) / avg_len))
                score += idf * (freq * 2.5) / max(denom, 0.1)
            if qt in title_tokens:
                score += 1.2

        if wants_latest and doc.category == "ANNOUNCEMENT":
            score += 2.0
            if doc.published_at in ann_dates:
                rank_idx = ann_dates.index(doc.published_at)
                score += max(0.0, 1.5 - rank_idx * 0.4)

        if not q_tokens and doc.published_at:
            score += 0.5

        if score > 0 or wants_latest:
            scored.append(
                RetrievedChunk(
                    doc_id=doc.id,
                    title=doc.title,
                    category=doc.category,
                    published_at=doc.published_at or doc.created_at[:10],
                    excerpt=chunk,
                    score=round(score, 3),
                )
            )

    scored.sort(key=lambda c: (c.score, c.published_at), reverse=True)

    # Deduplicate so we cover diverse documents first, up to 2 chunks per doc
    selected: list[RetrievedChunk] = []
    per_doc_count: dict[int, int] = {}
    for chunk in scored:
        cnt = per_doc_count.get(chunk.doc_id, 0)
        if cnt >= 2:
            continue
        selected.append(chunk)
        per_doc_count[chunk.doc_id] = cnt + 1
        if len(selected) >= top_k:
            break

    # If nothing matched keywords, return the most recent documents as fallback context
    if not selected:
        recent_docs = sorted(
            filtered_docs,
            key=lambda d: (d.published_at or "", d.id),
            reverse=True,
        )[:top_k]
        for doc in recent_docs:
            selected.append(
                RetrievedChunk(
                    doc_id=doc.id,
                    title=doc.title,
                    category=doc.category,
                    published_at=doc.published_at or doc.created_at[:10],
                    excerpt=_chunk_document(doc.content)[0] if doc.content else doc.summary,
                    score=0.0,
                )
            )
    return selected


def _resolve_llm_config() -> tuple[str | None, str, str]:
    api_key = settings.LLM_API_KEY or os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")
    model = settings.LLM_MODEL
    base_url = settings.LLM_BASE_URL.rstrip("/")
    if not settings.LLM_API_KEY and os.getenv("GEMINI_API_KEY") and not os.getenv("OPENAI_API_KEY"):
        base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        if model == "gpt-4o-mini":
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    return api_key, model, base_url


def _call_llm(
    question: str,
    chunks: list[RetrievedChunk],
    history: list[dict[str, str]],
) -> str | None:
    api_key, model, base_url = _resolve_llm_config()
    if not api_key:
        return None

    context_blocks = []
    for idx, ch in enumerate(chunks, start=1):
        date_str = f" ({ch.published_at})" if ch.published_at else ""
        context_blocks.append(f"[{idx}] {ch.category}: {ch.title}{date_str}\n{ch.excerpt}")
    context_text = "\n\n---\n\n".join(context_blocks)

    system_prompt = (
        "You are the Akshara Work Intelligence Knowledge Assistant. "
        "Answer the employee's question clearly and concisely using ONLY the provided company SOPs and announcements. "
        "Always cite the document title (and date for announcements). "
        "If the provided documents do not contain the answer, say so honestly and suggest which SOP or team to check."
    )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for msg in history[-6:]:
        role = msg.get("role", "")
        content = (msg.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})

    messages.append(
        {
            "role": "user",
            "content": f"Company SOPs & Announcements Context:\n\n{context_text}\n\nQuestion: {question}",
        }
    )

    try:
        resp = httpx.post(
            f"{base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 700,
            },
            timeout=20.0,
        )
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices") or []
        if choices and isinstance(choices[0], dict):
            content = choices[0].get("message", {}).get("content", "")
            if content and content.strip():
                return content.strip()
    except Exception:
        return None
    return None


def _build_retrieval_answer(question: str, chunks: list[RetrievedChunk]) -> str:
    if not chunks:
        return (
            "No SOPs or announcements are currently loaded in the Knowledge Base. "
            "Ask an Admin, Management, or Manager to import Markdown, PDF, or JSON documents."
        )

    matched = [c for c in chunks if c.score > 0]
    if not matched:
        titles = "\n".join(
            f"- **{c.title}** ({c.category}{', ' + c.published_at if c.published_at else ''})"
            for c in chunks[:3]
        )
        return (
            f"I couldn't find an exact match for \"{question}\" in the loaded SOPs and announcements. "
            f"Here are the most recent documents available:\n\n{titles}"
        )

    lines = [f"Based on Akshara's SOPs and announcements, here is what I found for \"{question}\":\n"]
    for c in matched[:3]:
        date_str = f" · {c.published_at}" if c.published_at else ""
        snippet = c.excerpt.strip()
        if len(snippet) > 420:
            snippet = snippet[:417].rstrip() + "..."
        lines.append(f"**{c.title}** ({c.category}{date_str})\n{snippet}\n")
    return "\n".join(lines).strip()


def answer_question(
    question: str,
    documents: Sequence[KnowledgeDocument],
    category_filter: str = "ALL",
    history: list[dict[str, str]] | None = None,
) -> dict:
    """Retrieve relevant SOP/announcement chunks and synthesize an answer."""
    chunks = retrieve_relevant_chunks(question, documents, category_filter=category_filter, top_k=5)
    llm_answer = _call_llm(question, chunks, history or []) if chunks else None

    if llm_answer:
        answer = llm_answer
        mode = "llm"
    else:
        answer = _build_retrieval_answer(question, chunks)
        mode = "retrieval"

    return {
        "answer": answer,
        "mode": mode,
        "sources": [
            {
                "id": c.doc_id,
                "title": c.title,
                "category": c.category,
                "published_at": c.published_at,
                "excerpt": c.excerpt[:260] + ("..." if len(c.excerpt) > 260 else ""),
                "score": c.score,
            }
            for c in chunks
        ],
    }
