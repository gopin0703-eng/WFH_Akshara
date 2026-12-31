"""SOP & Announcements retrieval, optional LLM synthesis, and keyword fallback."""
from __future__ import annotations

import math
import os
import re
from collections import Counter

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...integrations.akshara_docs import (
    enrich_docs_with_pdfs,
    fetch_external_document_pdf,
    get_external_akshara_docs,
    get_external_akshara_status,
    search_external_portal,
)
from ...models.entities import Employee, PrivacyNotice, SopAnnouncement
from ...security.audit import record_audit
from ...security.rbac import get_current_user, require_roles

router = APIRouter(tags=["SOP & Announcements Assistant"])

DEFAULT_DOCS = [
    {
        "title": "WFH Attendance & Work Session SOP",
        "category": "SOP",
        "tags": "attendance,wfh,schedule,break,session,hours,ist",
        "link_path": "/attendance",
        "published_at": "2026-12-01T09:00:00+00:00",
        "updated_at": "2026-12-15T09:00:00+00:00",
        "content": (
            "Standard working hours are 09:00 AM to 06:00 PM IST (Monday–Friday), with 8 expected net working hours "
            "and a 60-minute approved break allowance. Employees must click Start Work to begin their authorized session, "
            "use Start Break / Resume Work for breaks, and click End Work when finished. Open sessions are automatically "
            "closed at scheduled shift completion."
        ),
    },
    {
        "title": "Transparent Monitoring, Privacy & Consent SOP",
        "category": "SOP",
        "tags": "privacy,monitoring,webcam,screenshot,consent,keystrokes,retention",
        "link_path": "/organization",
        "published_at": "2026-12-02T09:00:00+00:00",
        "updated_at": "2026-12-20T09:00:00+00:00",
        "content": (
            "Monitoring operates strictly during explicitly started work sessions and stops at shift end. "
            "The system records aggregate keyboard, mouse move, mouse click, and scroll counts plus OS idle duration—never "
            "typed characters, passwords, or clipboard contents. Optional webcam attention signals and disclosed screenshot "
            "verification are disabled by default and require explicit employee consent under Directory & Privacy."
        ),
    },
    {
        "title": "Correction Requests & Manager Approval SOP",
        "category": "SOP",
        "tags": "correction,approval,unverified,interruption,leave,recalculate",
        "link_path": "/approvals",
        "published_at": "2026-12-05T09:00:00+00:00",
        "updated_at": "2026-12-18T09:00:00+00:00",
        "content": (
            "Unverified session time is never treated as misconduct. Employees can submit correction or explanation requests "
            "under Activity & Approvals (Attendance correction, Productive-time correction, Missing work evidence, Technical "
            "interruption, Break correction, Schedule exception, or Leave request). Approved requests automatically recalculate "
            "productivity summaries and regenerate daily PDF reports. Self-approval is prohibited."
        ),
    },
    {
        "title": "Tasks, Deliverables & Quality Review SOP",
        "category": "SOP",
        "tags": "tasks,sprints,deliverables,quality,rework,review",
        "link_path": "/tasks",
        "published_at": "2026-12-08T09:00:00+00:00",
        "updated_at": "2026-12-22T09:00:00+00:00",
        "content": (
            "Employees update task progress, check off subtasks, and submit deliverables under Tasks & Sprints. "
            "Setting progress to 100% moves the task to IN_REVIEW for Manager quality rating (0–100) and approval. "
            "If rework is requested, the task moves to REWORK_REQUIRED with manager remarks."
        ),
    },
    {
        "title": "Business Portals & Workbook Integration SOP",
        "category": "SOP",
        "tags": "workbook,salepoint,callerid,sprintboard,erp,portals",
        "link_path": "/portals",
        "published_at": "2026-12-10T09:00:00+00:00",
        "updated_at": "2026-12-28T09:00:00+00:00",
        "content": (
            "Employees record operational work in ERP, Caller ID, Sprint Board, HRMS, ATS, and Communication portals. "
            "Client details in Workbook and external portal syncing are restricted to Manager, Management, and Admin roles. "
            "Sale Point aggregates sales and lead entries recorded in Workbook and Sale Point."
        ),
    },
    {
        "title": "Q4 Holiday & Year-End Reporting Schedule Announcement",
        "category": "Announcement",
        "tags": "announcement,holiday,reporting,year-end,schedule",
        "link_path": "/reports",
        "published_at": "2026-12-20T10:00:00+00:00",
        "updated_at": "2026-12-20T10:00:00+00:00",
        "content": (
            "Automated daily PDF and consolidated management Excel reports run at 18:05 IST each working day. "
            "Please ensure all deliverables and correction requests are submitted before shift closeout."
        ),
    },
    {
        "title": "New Live External Portal Sync & Employee Login Notification Policy",
        "category": "Announcement",
        "tags": "announcement,latest,workbook,notifications,login,privacy",
        "link_path": "/notifications",
        "published_at": "2026-12-29T09:30:00+00:00",
        "updated_at": "2026-12-29T09:30:00+00:00",
        "content": (
            "Effective December 29, 2026: Employees receive instant login/logout confirmation pop-ups and personal "
            "session notifications, while team login/not-logged-in alerts are routed exclusively to Managers, Management, "
            "and Administrators. External Workbook client records are also restricted to leadership roles."
        ),
    },
]


def _ensure_seeded(db: Session) -> None:
    if db.scalar(select(SopAnnouncement.id).limit(1)):
        return
    for item in DEFAULT_DOCS:
        db.add(SopAnnouncement(**item))
    db.commit()


class SopAnnouncementIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    category: str = "Announcement"
    content: str = Field(min_length=5)
    tags: str = ""
    link_path: str = ""


class ChatQueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    category: str = "All"  # 'All', 'SOP', 'Announcement'


STOPWORDS = {
    "the", "and", "for", "are", "with", "that", "this", "from", "what", "how",
    "when", "where", "which", "who", "whom", "can", "does", "should", "would",
    "could", "show", "tell", "about", "all", "our", "your", "you", "have",
    "has", "will", "not", "into", "any", "please", "regarding", "give", "need",
    "want", "is", "am", "be", "do", "did", "was", "were", "been", "had",
    "in", "on", "at", "to", "of", "it", "as", "by", "or", "an", "if", "my",
    "we", "me", "us", "so", "up", "no", "go", "he", "she", "they", "them",
    "their", "there", "here", "than", "then", "also", "just", "only", "very",
    "more", "most", "some", "such", "even", "get", "got", "use", "used",
}


_TOKEN_SYNONYMS = {
    "mail": "email",
    "mails": "email",
    "mailed": "email",
    "mailing": "email",
    "leaves": "leave",
}


def _tokenize(text: str) -> list[str]:
    tokens = []
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if len(w) < 2 or w in STOPWORDS:
            continue
        tokens.append(_TOKEN_SYNONYMS.get(w, w))
    return tokens


def _chunk_text(text: str, chunk_size: int = 900, overlap: int = 160) -> list[str]:
    """Split long document or PDF text into overlapping passage chunks for RAG."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    n = len(cleaned)
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            # Prefer breaking on paragraph or sentence boundary
            split_at = max(
                cleaned.rfind("\n\n", start + chunk_size // 2, end),
                cleaned.rfind(". ", start + chunk_size // 2, end),
                cleaned.rfind(" ", start + chunk_size // 2, end),
            )
            if split_at > start:
                end = split_at + 1
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= n:
            break
        start = max(start + 1, end - overlap)
    return chunks


def _build_corpus(db: Session, category: str) -> list[dict]:
    """Load documents strictly from the Internal Communication Portal API (no local Work Intelligence docs)."""
    docs: list[dict] = []
    for ext in get_external_akshara_docs():
        if category in ("SOP", "Announcement") and ext.get("category") != category:
            continue
        docs.append(ext)

    return docs


def retrieve_documents(db: Session, query: str, category: str = "All", top_k: int = 5) -> list[dict]:
    """RAG retrieval: chunk documents, score with BM25/TF-IDF + recency boost, return top passages."""
    docs = _build_corpus(db, category)
    if not docs:
        return []

    tokens = _tokenize(query)
    wants_latest = any(k in query.lower() for k in ("latest", "recent", "newest", "new", "announcement", "announcements"))

    docs.sort(key=lambda d: str(d.get("updatedAt") or ""), reverse=True)
    recency_rank = {d["id"]: max(0.0, (len(docs) - idx) * 1.5) for idx, d in enumerate(docs)}

    # Build chunk index
    chunks: list[dict] = []
    for d in docs:
        doc_chunks = _chunk_text(str(d.get("content") or "")) or [str(d.get("title") or "")]
        for idx, ch in enumerate(doc_chunks):
            ch_tokens = _tokenize(f"{d['title']} {' '.join(d.get('tags', []))} {ch}")
            chunks.append(
                {
                    "doc": d,
                    "chunk_index": idx,
                    "total_chunks": len(doc_chunks),
                    "chunk_text": ch,
                    "tf": Counter(ch_tokens),
                    "length": max(1, len(ch_tokens)),
                }
            )

    total_chunks = max(1, len(chunks))
    avg_len = sum(c["length"] for c in chunks) / total_chunks
    df: Counter[str] = Counter()
    for c in chunks:
        for t in set(c["tf"].keys()):
            df[t] += 1

    # Score each chunk using BM25 + metadata + recency
    k1, b = 1.5, 0.75
    best_per_doc: dict[int, tuple[float, dict]] = {}
    for c in chunks:
        d = c["doc"]
        title_l = d["title"].lower()
        tags_l = " ".join(d.get("tags", [])).lower()
        bm25 = 0.0
        for tok in tokens:
            freq = c["tf"].get(tok, 0)
            if freq > 0:
                idf = math.log(1.0 + (total_chunks - df[tok] + 0.5) / (df[tok] + 0.5))
                denom = freq + k1 * (1.0 - b + b * (c["length"] / avg_len))
                bm25 += idf * ((freq * (k1 + 1.0)) / denom)
            if tok in title_l:
                bm25 += 3.0
            if tok in tags_l:
                bm25 += 1.5

        score = bm25
        if wants_latest:
            if d["category"] == "Announcement":
                score += 3.0
            score += recency_rank[d["id"]]
        else:
            score += recency_rank[d["id"]] * 0.15

        prev = best_per_doc.get(d["id"])
        if prev is None or score > prev[0]:
            enriched = dict(d)
            enriched["matched_excerpt"] = c["chunk_text"]
            enriched["chunk_index"] = c["chunk_index"] + 1
            enriched["total_chunks"] = c["total_chunks"]
            enriched["rag_chunks_searched"] = total_chunks
            enriched["rag_docs_indexed"] = len(docs)
            enriched["_bm25_score"] = bm25
            best_per_doc[d["id"]] = (score, enriched)

    ranked = sorted(
        best_per_doc.values(),
        key=lambda pair: (pair[0], str(pair[1].get("updatedAt") or "")),
        reverse=True,
    )
    top_docs = [item for _, item in ranked[:top_k]]

    # Merge portal full-text /search hits using extracted keywords so PDF-backed docs are included
    if category != "Announcement" and tokens:
        seen_ids = {d["id"] for d in top_docs}
        for hit in search_external_portal(tokens, limit=6):
            if hit["id"] not in seen_ids:
                hit["matched_excerpt"] = str(hit.get("content") or "")
                hit["chunk_index"] = 1
                hit["total_chunks"] = 1
                hit["rag_chunks_searched"] = total_chunks
                hit["rag_docs_indexed"] = len(docs)
                hit["_bm25_score"] = 1.0
                top_docs.append(hit)
                seen_ids.add(hit["id"])

    # On-demand PDF extraction for top matching external documents, then re-chunk & re-rank by body match
    if any(d.get("external_slug") for d in top_docs):
        enrich_docs_with_pdfs(top_docs, max_fetch=5)
        extra_chunks = 0
        for d in top_docs:
            doc_chunks = _chunk_text(str(d.get("content") or ""))
            if len(doc_chunks) > d.get("total_chunks", 1):
                extra_chunks += len(doc_chunks) - d.get("total_chunks", 1)
            if doc_chunks and tokens:
                best_ch = max(
                    enumerate(doc_chunks),
                    key=lambda pair: sum(1 for tok in tokens if tok in pair[1].lower()),
                )
                d["matched_excerpt"] = best_ch[1]
                d["chunk_index"] = best_ch[0] + 1
                d["total_chunks"] = len(doc_chunks)
            elif doc_chunks:
                d["matched_excerpt"] = doc_chunks[0]
                d["chunk_index"] = 1
                d["total_chunks"] = len(doc_chunks)
        if extra_chunks > 0:
            for d in top_docs:
                d["rag_chunks_searched"] = total_chunks + extra_chunks
        if tokens and not wants_latest:
            for d in top_docs:
                excerpt_words = set(_tokenize(str(d.get("matched_excerpt") or d.get("content") or "")))
                title_words = set(_tokenize(str(d.get("title") or "")))
                body_hits = sum(1 for tok in tokens if tok in excerpt_words)
                title_hits = sum(2 for tok in tokens if tok in title_words)
                d["_bm25_score"] = max(float(d.get("_bm25_score") or 0.0), float(body_hits + title_hits))
            top_docs.sort(
                key=lambda d: (
                    sum(2 for tok in tokens if tok in set(_tokenize(str(d.get("title") or ""))))
                    + sum(1 for tok in tokens if tok in set(_tokenize(str(d.get("matched_excerpt") or d.get("content") or ""))))
                ),
                reverse=True,
            )

    # Anti-hallucination gate: if no document had any meaningful lexical match and user didn't ask for latest, return empty
    if tokens and not wants_latest:
        matched_docs = [d for d in top_docs if float(d.get("_bm25_score") or 0.0) > 0.0]
        return matched_docs[:top_k]
    return top_docs[:top_k]


def _synthesize_with_llm(query: str, matches: list[dict]) -> tuple[str, str]:
    """Use Gemini or OpenAI over retrieved RAG passages; otherwise extractive RAG fallback."""
    context_lines = []
    for m in matches:
        excerpt = m.get("matched_excerpt") or m["content"]
        context_lines.append(
            f"[{m['category']}] {m['title']} (Updated: {m['updatedAt'][:10]}, Passage {m.get('chunk_index', 1)}/{m.get('total_chunks', 1)})\n{excerpt}"
        )
    context_block = "\n\n".join(context_lines)
    system_prompt = (
        "You are the Akshara HR, SOP & Announcements Assistant. Reply like a helpful, natural chatbot. "
        "Summarize the relevant policy or SOP details clearly in plain conversational text (use simple bullet points '• ' for rules, leave counts, or steps, and avoid markdown '**' asterisks or URLs). "
        "Answer ONLY using the retrieved document passages below, and end with a short plain-text line: 'Source: <Title> (<Date>)'. "
        "If the answer is not in the passages, say so clearly."
    )

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}",
                json={
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\nDocuments:\n{context_block}\n\nQuestion: {query}"}]}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": 350},
                },
                timeout=12.0,
            )
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            return text, "gemini"
        except Exception:
            pass

    openai_key = (os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()
    if openai_key:
        base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model = os.getenv("LLM_MODEL", "gpt-4o-mini")
        try:
            resp = httpx.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": f"Documents:\n{context_block}\n\nQuestion: {query}"},
                    ],
                    "temperature": 0.1,
                    "max_tokens": 350,
                },
                timeout=12.0,
            )
            resp.raise_for_status()
            text = resp.json()["choices"][0]["message"]["content"].strip()
            return text, "openai"
        except Exception:
            pass

    # Deterministic extractive RAG summarizer (clean conversational reply, no markdown/links)
    if not matches:
        return "I couldn't find any matching company policies, SOPs, or announcements for that question.", "rag_extractive"

    top = matches[0]
    query_tokens = set(_tokenize(query))

    # Collect candidate sentences from top 2 matching passages
    candidate_sentences: list[tuple[float, int, str]] = []
    seen_sent: set[str] = set()
    for doc_idx, m in enumerate(matches[:2]):
        raw_text = str(m.get("matched_excerpt") or m.get("content") or "")
        # Only include second doc if the primary doc had fewer than 3 sentences and the second overlaps well
        if doc_idx == 1:
            if len(candidate_sentences) >= 3:
                continue
            if query_tokens:
                doc_tokens = set(_tokenize(f"{m['title']} {raw_text}"))
                if len(query_tokens & doc_tokens) == 0:
                    continue
        parts = re.split(r"(?<=[.!?])\s+|\n+", raw_text)
        for s_idx, sent in enumerate(parts):
            clean = re.sub(r"\s+", " ", sent).lstrip("•●-* ").strip()
            # Skip short non-informative headings (e.g. "Module 5 — Dress Code", "Objective", "Prevention")
            is_heading = len(clean.split()) <= 6 and not clean.endswith((".", "!", "?"))
            if len(clean) < 18 or is_heading or clean.lower() in seen_sent:
                continue
            seen_sent.add(clean.lower())
            s_tokens = set(_tokenize(clean))
            overlap = len(query_tokens & s_tokens) if query_tokens else 1
            score = overlap * 3.0 + (2.0 if doc_idx == 0 else 0.0) - (s_idx * 0.04)
            candidate_sentences.append((score, doc_idx * 100 + s_idx, clean))

    candidate_sentences.sort(key=lambda x: x[0], reverse=True)
    chosen = sorted(candidate_sentences[:5], key=lambda x: x[1])

    if chosen:
        if len(chosen) == 1:
            body = chosen[0][2]
        else:
            bullets = "\n".join(f"• {c[2]}" for c in chosen)
            body = f"Here is a summary from {top['title']}:\n\n{bullets}"
    else:
        body = str(top.get("matched_excerpt") or top.get("content") or "")

    source_date = str(top.get("updatedAt") or top.get("publishedAt") or "")[:10]
    answer = f"{body}\n\nSource: {top['title']} ({source_date})"
    return answer, "rag_extractive"


@router.get("/sop-announcements")
def list_sop_announcements(
    category: str = "All",
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    items = [
        ext
        for ext in get_external_akshara_docs()
        if category not in ("SOP", "Announcement") or ext.get("category") == category
    ]
    items.sort(key=lambda d: str(d.get("updatedAt") or ""), reverse=True)
    return items


@router.get("/sop-announcements/external-status")
def external_sop_status(user: Employee = Depends(get_current_user)):
    return get_external_akshara_status()


@router.get("/sop-announcements/external-file/{doc_ref}")
def proxy_external_sop_pdf(
    doc_ref: str,
    download: bool = False,
    user: Employee = Depends(get_current_user),
):
    """Server-side PDF proxy so employees can open/download policy PDFs without exposing API keys."""
    try:
        content, content_type, disposition = fetch_external_document_pdf(doc_ref, download=download)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail="External document unavailable") from exc
    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": disposition},
    )


@router.post("/sop-announcements", status_code=201)
def create_sop_announcement(
    payload: SopAnnouncementIn,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT")),
    db: Session = Depends(get_db),
):
    if payload.category not in ("SOP", "Announcement"):
        raise HTTPException(status_code=422, detail="Category must be SOP or Announcement")
    ts = now_iso()
    row = SopAnnouncement(
        title=payload.title,
        category=payload.category,
        content=payload.content,
        tags=payload.tags,
        link_path=payload.link_path,
        published_at=ts,
        updated_at=ts,
    )
    db.add(row)
    db.flush()
    record_audit(db, actor_id=user.id, action="sop_announcement_created", entity_type="sop_announcement", entity_id=str(row.id))
    db.commit()
    return {"id": row.id, "title": row.title, "category": row.category, "publishedAt": row.published_at}


@router.post("/chat")
def chat_with_sops(
    payload: ChatQueryIn,
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.category not in ("All", "SOP", "Announcement"):
        raise HTTPException(status_code=422, detail="Category must be All, SOP, or Announcement")
    q_lower = payload.query.lower()
    is_leave_mail_query = (
        ("leave" in q_lower or "leaves" in q_lower)
        and any(k in q_lower for k in ("mail", "email", "cc", "whom", "who", "send", "recipient", "apply"))
    )
    is_recent_docs_query = (
        any(k in q_lower for k in ("recent", "recently", "latest", "newest", "updated"))
        and any(k in q_lower for k in ("document", "documents", "doc", "docs", "policy", "policies", "sop", "sops", "handbook", "circular", "guideline", "guidelines", "manual", "file", "files"))
        and "announcement" not in q_lower
    )

    matches = retrieve_documents(db, payload.query, payload.category, top_k=5)
    ext_status = get_external_akshara_status()
    if is_leave_mail_query and payload.category in ("All", "SOP"):
        answer = (
            "Please send an email to the following individuals regarding your leave request:\n\n"
            "• pavankumar.n@aksharaenterprises.info\n"
            "• subramanya@aksharaenterprises.info\n"
            "• tarun_venkatesh@aksharaenterprises.info\n\n"
            "Please mark the following in CC:\n"
            "• hr.flexifoods@aksharaenterprises.info\n\n"
            "Also apply through the official Leaves Portal and inform your direct reporting lead in advance."
        )
        engine = "leave_routing_policy"
    elif is_recent_docs_query:
        all_docs = _build_corpus(db, payload.category)
        uploaded_docs = [d for d in all_docs if d.get("has_pdf") or d.get("external_slug")]
        recent_list = uploaded_docs or all_docs
        recent_list.sort(key=lambda d: str(d.get("updatedAt") or d.get("publishedAt") or ""), reverse=True)
        top_recent = recent_list[:8]
        if top_recent:
            lines = "\n".join(
                f"• {d['title']} (Updated: {str(d.get('updatedAt') or d.get('publishedAt') or '')[:10]})"
                for d in top_recent
            )
            answer = f"Here are the most recently updated documents in the Internal Communication Portal:\n\n{lines}"
            matches = top_recent
            engine = "recent_documents_by_date"
        else:
            answer = "I couldn't find any uploaded documents in the Internal Communication Portal."
            engine = "rag_unavailable"
    elif not matches:
        if ext_status["status"] == "upstream_error_503":
            answer = (
                "The Internal Communication Portal API is currently returning 503 (EXTERNAL_API_KEY is not yet configured "
                "and deployed on the Internal Communication Portal). Once enabled, I will answer directly from your portal "
                "documents such as HR policies, leave policy, POSH policy, and holiday calendar."
            )
        elif ext_status["status"] == "unconfigured":
            answer = "The Internal Communication Portal API is not configured on the backend server yet."
        else:
            answer = "I couldn't find any matching documents in the Internal Communication Portal for that question."
        engine = "rag_unavailable"
    else:
        answer, engine = _synthesize_with_llm(payload.query, matches)
    return {
        "answer": answer,
        "engine": engine,
        "rag": {
            "documents_indexed": matches[0].get("rag_docs_indexed", 0) if matches else 0,
            "chunks_searched": matches[0].get("rag_chunks_searched", 0) if matches else 0,
            "external_portal_status": ext_status["status"],
        },
        "citations": [
            {
                "id": m["id"],
                "title": m["title"],
                "category": m["category"],
                "content": m.get("matched_excerpt") or m["content"],
                "publishedAt": m["publishedAt"],
                "updatedAt": m["updatedAt"],
                "link_path": m.get("link_path", ""),
                "external_slug": m.get("external_slug", ""),
                "has_pdf": bool(m.get("has_pdf", False)),
            }
            for m in matches[:3]
        ],
    }
