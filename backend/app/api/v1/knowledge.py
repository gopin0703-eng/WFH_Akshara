"""SOPs & Announcements Knowledge Base and Chatbot API endpoints."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.database import get_db, now_iso
from ...knowledge.chatbot import answer_question
from ...knowledge.parser import make_summary, normalize_category, parse_uploaded_file
from ...models.entities import AuditLog, Employee, KnowledgeDocument
from ...security.rbac import get_current_user, require_roles

router = APIRouter(prefix="/knowledge", tags=["SOPs & Announcements Chatbot"])


class KnowledgeDocumentIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    category: str = Field(default="SOP", max_length=40)
    content: str = Field(min_length=5)
    tags: str = Field(default="", max_length=250)
    published_at: str = Field(default="", max_length=64)


class ChatMessageIn(BaseModel):
    role: str
    content: str


class ChatRequestIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    category: str = Field(default="ALL", max_length=40)
    history: list[ChatMessageIn] = Field(default_factory=list)


def _serialize_doc(doc: KnowledgeDocument, include_content: bool = False) -> dict:
    payload = {
        "id": doc.id,
        "title": doc.title,
        "category": doc.category,
        "source_type": doc.source_type,
        "source_name": doc.source_name,
        "summary": doc.summary,
        "tags": doc.tags,
        "published_at": doc.published_at,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }
    if include_content:
        payload["content"] = doc.content
    return payload


@router.get("/documents")
def list_documents(
    category: str | None = None,
    q: str | None = None,
    _: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(KnowledgeDocument).where(KnowledgeDocument.is_active.is_(True))
    if category and category.upper() != "ALL":
        stmt = stmt.where(KnowledgeDocument.category == normalize_category(category))
    docs = list(db.scalars(stmt.order_by(KnowledgeDocument.published_at.desc(), KnowledgeDocument.id.desc())))
    if q and q.strip():
        needle = q.strip().lower()
        docs = [
            d for d in docs
            if needle in d.title.lower() or needle in d.tags.lower() or needle in d.content.lower()
        ]
    return [_serialize_doc(d, include_content=False) for d in docs]


@router.get("/documents/{doc_id}")
def get_document(
    doc_id: int,
    _: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc or not doc.is_active:
        raise HTTPException(status_code=404, detail="Document not found")
    return _serialize_doc(doc, include_content=True)


@router.post("/documents", status_code=201)
def create_document(
    payload: KnowledgeDocumentIn,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER")),
    db: Session = Depends(get_db),
):
    ts = now_iso()
    cat = normalize_category(payload.category)
    pub = payload.published_at.strip() or ts[:10]
    doc = KnowledgeDocument(
        title=payload.title.strip(),
        category=cat,
        source_type="manual",
        source_name="Manual Entry",
        content=payload.content.strip(),
        summary=make_summary(payload.content),
        tags=payload.tags.strip(),
        is_active=True,
        published_at=pub,
        uploaded_by=user.id,
        created_at=ts,
        updated_at=ts,
    )
    db.add(doc)
    db.flush()
    db.add(
        AuditLog(
            actor_id=user.id,
            action="KNOWLEDGE_DOC_CREATED",
            entity_type="knowledge_document",
            entity_id=str(doc.id),
            details_json=json.dumps({"category": cat, "title": doc.title}),
            created_at=ts,
        )
    )
    db.commit()
    db.refresh(doc)
    return _serialize_doc(doc, include_content=True)


@router.post("/documents/import", status_code=201)
async def import_document_file(
    file: UploadFile = File(...),
    category: str = Form("SOP"),
    title: str = Form(""),
    tags: str = Form(""),
    published_at: str = Form(""),
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER")),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 5 MB limit.")

    ts = now_iso()
    parsed_items = parse_uploaded_file(
        filename=file.filename or "upload.md",
        raw_bytes=raw_bytes,
        category=category,
        title_override=title,
        tags=tags,
        published_at=published_at or ts[:10],
    )

    created: list[dict] = []
    for item in parsed_items:
        doc = KnowledgeDocument(
            title=item["title"],
            category=item["category"],
            source_type=item["source_type"],
            source_name=item["source_name"],
            content=item["content"],
            summary=item["summary"],
            tags=item["tags"],
            is_active=True,
            published_at=item["published_at"] or ts[:10],
            uploaded_by=user.id,
            created_at=ts,
            updated_at=ts,
        )
        db.add(doc)
        db.flush()
        created.append(_serialize_doc(doc, include_content=False))

    db.add(
        AuditLog(
            actor_id=user.id,
            action="KNOWLEDGE_DOC_IMPORTED",
            entity_type="knowledge_document",
            entity_id=",".join(str(c["id"]) for c in created),
            details_json=json.dumps({"imported": len(created), "filename": file.filename}),
            created_at=ts,
        )
    )
    db.commit()
    return {"imported": len(created), "documents": created}


@router.delete("/documents/{doc_id}")
def delete_document(
    doc_id: int,
    user: Employee = Depends(require_roles("ADMIN", "MANAGEMENT", "MANAGER")),
    db: Session = Depends(get_db),
):
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc or not doc.is_active:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.is_active = False
    doc.updated_at = now_iso()
    db.add(
        AuditLog(
            actor_id=user.id,
            action="KNOWLEDGE_DOC_DELETED",
            entity_type="knowledge_document",
            entity_id=str(doc.id),
            details_json=json.dumps({"category": doc.category, "title": doc.title}),
            created_at=doc.updated_at,
        )
    )
    db.commit()
    return {"deleted": True, "id": doc_id}


@router.post("/chat")
def chat_with_knowledge_base(
    payload: ChatRequestIn,
    _: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    docs = list(
        db.scalars(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.is_active.is_(True))
            .order_by(KnowledgeDocument.published_at.desc(), KnowledgeDocument.id.desc())
        )
    )
    history = [{"role": m.role, "content": m.content} for m in payload.history]
    return answer_question(
        question=payload.question.strip(),
        documents=docs,
        category_filter=payload.category,
        history=history,
    )
