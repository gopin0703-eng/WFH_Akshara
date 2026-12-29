"""SOP & Announcements retrieval, optional LLM synthesis, and keyword fallback."""
from __future__ import annotations

import os
import re

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...integrations.akshara_docs import (
    fetch_external_document_pdf,
    get_external_akshara_docs,
    get_external_akshara_status,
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


def retrieve_documents(db: Session, query: str, category: str = "All", top_k: int = 5) -> list[dict]:
    """Retrieve and rank SOPs & Announcements by keyword overlap + recency boost."""
    _ensure_seeded(db)
    q = select(SopAnnouncement)
    if category in ("SOP", "Announcement"):
        q = q.where(SopAnnouncement.category == category)
    rows = list(db.scalars(q))

    # Also include active PrivacyNotice if category is All or SOP
    docs: list[dict] = [
        {
            "id": r.id,
            "title": r.title,
            "category": r.category,
            "content": r.content,
            "tags": [t.strip() for t in r.tags.split(",") if t.strip()],
            "link_path": r.link_path,
            "publishedAt": r.published_at,
            "updatedAt": r.updated_at,
        }
        for r in rows
    ]
    if category in ("All", "SOP"):
        notice = db.scalar(select(PrivacyNotice).where(PrivacyNotice.is_active == True).order_by(PrivacyNotice.id.desc()))  # noqa: E712
        if notice:
            docs.append(
                {
                    "id": 10000 + notice.id,
                    "title": f"{notice.title} (v{notice.version})",
                    "category": "SOP",
                    "content": notice.content,
                    "tags": ["privacy", "notice", "monitoring", "consent"],
                    "link_path": "/organization",
                    "publishedAt": notice.created_at or notice.effective_date,
                    "updatedAt": notice.created_at or notice.effective_date,
                }
            )

    # Merge cached live SOPs, Policies, Guidelines, FAQs, and Announcements from external API (server-side)
    for ext in get_external_akshara_docs():
        if category in ("SOP", "Announcement") and ext.get("category") != category:
            continue
        docs.append(ext)

    tokens = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 2]
    wants_latest = any(k in query.lower() for k in ("latest", "recent", "newest", "new", "announcement", "announcements"))

    # Sort by updatedAt descending first so recency order is deterministic
    docs.sort(key=lambda d: d["updatedAt"], reverse=True)
    recency_rank = {d["id"]: max(0.0, (len(docs) - idx) * 1.5) for idx, d in enumerate(docs)}

    scored: list[tuple[float, dict]] = []
    for d in docs:
        title_l = d["title"].lower()
        tags_l = " ".join(d["tags"]).lower()
        content_l = d["content"].lower()
        score = 0.0
        for tok in tokens:
            if tok in title_l:
                score += 4.0
            if tok in tags_l:
                score += 2.5
            if tok in content_l:
                score += 1.0
        if wants_latest:
            if d["category"] == "Announcement":
                score += 3.0
            score += recency_rank[d["id"]]
        else:
            score += recency_rank[d["id"]] * 0.15
        scored.append((score, d))

    scored.sort(key=lambda pair: (pair[0], pair[1]["updatedAt"]), reverse=True)
    return [d for _, d in scored[:top_k]]


def _synthesize_with_llm(query: str, matches: list[dict]) -> tuple[str, str]:
    """Use Gemini or OpenAI if configured; otherwise deterministic snippet synthesis."""
    context_lines = []
    for m in matches:
        context_lines.append(
            f"[{m['category']}] {m['title']} (Updated: {m['updatedAt'][:10]})\n{m['content']}"
        )
    context_block = "\n\n".join(context_lines)
    system_prompt = (
        "You are the Akshara SOP & Announcements Assistant. Answer ONLY using the provided documents below. "
        "Cite the exact document title and date in your answer. If the answer is not in the documents, say so."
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

    # Deterministic keyword/snippet fallback
    if not matches:
        return "No matching SOPs or announcements were found for your question.", "keyword_fallback"

    top = matches[0]
    other = matches[1] if len(matches) > 1 else None
    answer = f"Based on **{top['title']}** ({top['category']}, {top['updatedAt'][:10]}): {top['content']}"
    if other:
        answer += f"\n\nRelated: **{other['title']}** ({other['category']}, {other['updatedAt'][:10]})."
    return answer, "keyword_fallback"


@router.get("/sop-announcements")
def list_sop_announcements(
    category: str = "All",
    user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_seeded(db)
    q = select(SopAnnouncement).order_by(SopAnnouncement.updated_at.desc())
    if category in ("SOP", "Announcement"):
        q = q.where(SopAnnouncement.category == category)
    items = [
        {
            "id": r.id,
            "title": r.title,
            "category": r.category,
            "content": r.content,
            "tags": [t.strip() for t in r.tags.split(",") if t.strip()],
            "link_path": r.link_path,
            "external_slug": "",
            "has_pdf": False,
            "publishedAt": r.published_at,
            "updatedAt": r.updated_at,
        }
        for r in db.scalars(q)
    ]
    for ext in get_external_akshara_docs():
        if category in ("SOP", "Announcement") and ext.get("category") != category:
            continue
        items.append(ext)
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
    matches = retrieve_documents(db, payload.query, payload.category, top_k=5)
    answer, engine = _synthesize_with_llm(payload.query, matches)
    return {
        "answer": answer,
        "engine": engine,
        "citations": [
            {
                "id": m["id"],
                "title": m["title"],
                "category": m["category"],
                "content": m["content"],
                "publishedAt": m["publishedAt"],
                "updatedAt": m["updatedAt"],
                "link_path": m.get("link_path", ""),
                "external_slug": m.get("external_slug", ""),
                "has_pdf": bool(m.get("has_pdf", False)),
            }
            for m in matches[:3]
        ],
    }
