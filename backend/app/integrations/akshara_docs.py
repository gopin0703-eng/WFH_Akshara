"""Server-side client & TTL cache for the Akshara Policies, SOPs & Guidelines external API.

Keeps AKSHARA_DOCS_API_BASE_URL and AKSHARA_DOCS_API_KEY strictly on the backend,
caches responses to respect upstream rate limits (100 req / 15 min), and falls
back gracefully when unconfigured or when the upstream returns 5xx/503.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import time
import unicodedata
from typing import Any

import httpx
from pypdf import PdfReader

from ..core.config import settings

_CACHE: dict[str, Any] = {
    "expires_at": 0.0,
    "docs": [],
    "status": "unconfigured",
}


_PDF_TEXT_CACHE: dict[str, str] = {}


def clear_akshara_docs_cache() -> None:
    """Reset the in-memory external documents cache (used in tests or manual refresh)."""
    _CACHE["expires_at"] = 0.0
    _CACHE["docs"] = []
    _CACHE["status"] = "unconfigured"
    _PDF_TEXT_CACHE.clear()


def _get_credentials() -> tuple[str | None, str | None]:
    base_url = (
        os.getenv("AKSHARA_DOCS_API_BASE_URL")
        or os.getenv("AKSHARA_API_BASE_URL")
        or settings.AKSHARA_DOCS_API_BASE_URL
        or ""
    ).strip().rstrip("/")
    api_key = (
        os.getenv("AKSHARA_DOCS_API_KEY")
        or os.getenv("AKSHARA_API_KEY")
        or settings.AKSHARA_DOCS_API_KEY
        or ""
    ).strip()
    return (base_url or None), (api_key or None)


def _stable_external_id(prefix: str, raw_id: str) -> int:
    digest = hashlib.sha1(f"{prefix}:{raw_id}".encode("utf-8")).hexdigest()[:8]
    return 500000 + (int(digest, 16) % 400000)


def _extract_tags(item: dict[str, Any], extra: list[str] | None = None) -> list[str]:
    tags: list[str] = []
    raw_tags = item.get("tags")
    if isinstance(raw_tags, list):
        tags.extend(str(t).strip() for t in raw_tags if str(t).strip())
    elif isinstance(raw_tags, str):
        tags.extend(t.strip() for t in raw_tags.split(",") if t.strip())
    doc_type = item.get("documentType") or item.get("type")
    if isinstance(doc_type, str) and doc_type.strip():
        tags.append(doc_type.strip().lower())
    cat_obj = item.get("category")
    if isinstance(cat_obj, dict) and cat_obj.get("name"):
        tags.append(str(cat_obj["name"]).strip().lower())
    elif isinstance(cat_obj, str) and cat_obj.strip():
        tags.append(cat_obj.strip().lower())
    if extra:
        tags.extend(extra)
    seen: set[str] = set()
    unique: list[str] = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique


def _extract_content(item: dict[str, Any], fallback_title: str) -> str:
    for key in ("content", "body", "description", "summary", "text", "answer", "excerpt"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return fallback_title


def _extract_pdf_text(raw_bytes: bytes) -> str:
    """Extract and normalize plain text from PDF bytes using pypdf, returning empty string on failure."""
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        raw_text = "\n\n".join(p.strip() for p in pages if p.strip()).strip()
        if not raw_text:
            return ""
        # Normalize ligatures (ﬁ -> fi, ﬃ -> ffi, ﬂ -> fl) and non-breaking spaces
        normalized = unicodedata.normalize("NFKC", raw_text).replace("\xa0", " ")
        return re.sub(r"[ \t]+", " ", normalized).strip()
    except Exception:
        return ""


def _normalize_document(item: dict[str, Any], pdf_text: str = "") -> dict[str, Any] | None:
    title = str(item.get("title") or item.get("name") or "").strip()
    if not title:
        return None
    raw_id = str(item.get("id") or item.get("slug") or title)
    slug = str(item.get("slug") or item.get("id") or "").strip()
    published = str(item.get("publishedAt") or item.get("createdAt") or item.get("updatedAt") or "2026-12-01T00:00:00+00:00")
    updated = str(item.get("updatedAt") or published)
    meta_content = _extract_content(item, title)
    if pdf_text:
        full_content = f"{meta_content}\n\n{pdf_text}" if meta_content and meta_content != title else pdf_text
    else:
        full_content = meta_content
    return {
        "id": _stable_external_id("doc", raw_id),
        "title": title,
        "category": "SOP",
        "content": full_content,
        "tags": _extract_tags(item, ["external", "internal-portal"]),
        "link_path": "",
        "external_slug": slug,
        "has_pdf": bool(slug),
        "publishedAt": published,
        "updatedAt": updated,
        "source": "akshara_external",
    }


def _normalize_announcement(item: dict[str, Any]) -> dict[str, Any] | None:
    title = str(item.get("title") or item.get("subject") or "").strip()
    if not title:
        return None
    raw_id = str(item.get("id") or item.get("slug") or title)
    published = str(item.get("publishedAt") or item.get("createdAt") or item.get("updatedAt") or "2026-12-01T00:00:00+00:00")
    updated = str(item.get("updatedAt") or published)
    return {
        "id": _stable_external_id("ann", raw_id),
        "title": title,
        "category": "Announcement",
        "content": _extract_content(item, title),
        "tags": _extract_tags(item, ["announcement", "latest", "external"]),
        "link_path": "",
        "external_slug": "",
        "has_pdf": False,
        "publishedAt": published,
        "updatedAt": updated,
        "source": "akshara_external",
    }


def _normalize_faq(item: dict[str, Any]) -> dict[str, Any] | None:
    question = str(item.get("question") or item.get("title") or "").strip()
    answer = str(item.get("answer") or item.get("content") or "").strip()
    if not question or not answer:
        return None
    raw_id = str(item.get("id") or question)
    updated = str(item.get("updatedAt") or item.get("createdAt") or "2026-12-01T00:00:00+00:00")
    return {
        "id": _stable_external_id("faq", raw_id),
        "title": f"FAQ: {question}",
        "category": "SOP",
        "content": answer,
        "tags": _extract_tags(item, ["faq", "external"]),
        "link_path": "",
        "external_slug": "",
        "has_pdf": False,
        "publishedAt": updated,
        "updatedAt": updated,
        "source": "akshara_external",
    }


def _normalize_term(item: dict[str, Any]) -> dict[str, Any] | None:
    term = str(item.get("term") or item.get("title") or item.get("name") or "").strip()
    definition = str(item.get("definition") or item.get("description") or item.get("content") or "").strip()
    if not term or not definition:
        return None
    raw_id = str(item.get("id") or item.get("slug") or term)
    updated = str(item.get("updatedAt") or item.get("createdAt") or "2026-12-01T00:00:00+00:00")
    return {
        "id": _stable_external_id("term", raw_id),
        "title": f"Term: {term}",
        "category": "SOP",
        "content": definition,
        "tags": _extract_tags(item, ["term", "glossary", "external"]),
        "link_path": "",
        "external_slug": "",
        "has_pdf": False,
        "publishedAt": updated,
        "updatedAt": updated,
        "source": "akshara_external",
    }


def _fetch_json(client: httpx.Client, url: str, headers: dict[str, str]) -> list[dict[str, Any]]:
    resp = client.get(url, headers=headers)
    resp.raise_for_status()
    payload = resp.json()
    data = payload.get("data", payload) if isinstance(payload, dict) else payload
    return data if isinstance(data, list) else []


def get_external_akshara_docs() -> list[dict[str, Any]]:
    """Return cached SOPs, Policies, Guidelines, FAQs, and Announcements from the external API."""
    base_url, api_key = _get_credentials()
    if not base_url or not api_key:
        _CACHE["status"] = "unconfigured"
        return []

    now = time.monotonic()
    if now < float(_CACHE["expires_at"]):
        return list(_CACHE["docs"])

    headers = {"X-API-Key": api_key}
    collected: list[dict[str, Any]] = []
    try:
        with httpx.Client(timeout=10.0, follow_redirects=True) as client:
            # Fetch all document types (Policy, Guideline, Procedure, Form, Handbook, Circular, Notice, Manual, Other)
            page_items = _fetch_json(client, f"{base_url}/documents?limit=100", headers)
            for page_num in range(1, 6):
                if page_num > 1:
                    if len(page_items) < 100:
                        break
                    page_items = _fetch_json(client, f"{base_url}/documents?page={page_num}&limit=100", headers)
                for item in page_items:
                    slug = str(item.get("slug") or item.get("id") or "").strip()
                    cached_pdf = _PDF_TEXT_CACHE.get(slug, "")
                    norm = _normalize_document(item, pdf_text=cached_pdf)
                    if norm:
                        collected.append(norm)

            try:
                for item in _fetch_json(client, f"{base_url}/announcements?page=1&limit=20", headers):
                    norm = _normalize_announcement(item)
                    if norm:
                        collected.append(norm)
            except Exception:
                pass

            try:
                sections = _fetch_json(client, f"{base_url}/faqs/sections", headers)
                for sec in sections:
                    sec_title = str(sec.get("title") or "").strip()
                    for faq in sec.get("faqs") or []:
                        if isinstance(faq, dict):
                            if sec_title and not faq.get("tags"):
                                faq = {**faq, "tags": [sec_title]}
                            norm = _normalize_faq(faq)
                            if norm:
                                collected.append(norm)
            except Exception:
                try:
                    for item in _fetch_json(client, f"{base_url}/faqs?page=1&limit=50", headers):
                        norm = _normalize_faq(item)
                        if norm:
                            collected.append(norm)
                except Exception:
                    pass

            try:
                for item in _fetch_json(client, f"{base_url}/terms?page=1&limit=100", headers):
                    norm = _normalize_term(item)
                    if norm:
                        collected.append(norm)
            except Exception:
                pass

        ttl = int(os.getenv("AKSHARA_DOCS_CACHE_TTL_SEC") or settings.AKSHARA_DOCS_CACHE_TTL_SEC)
        _CACHE["docs"] = collected
        _CACHE["expires_at"] = now + max(60, ttl)
        _CACHE["status"] = "connected"
        return list(collected)
    except httpx.HTTPStatusError as exc:
        _CACHE["docs"] = []
        _CACHE["expires_at"] = now + 60.0
        _CACHE["status"] = f"upstream_error_{exc.response.status_code}"
        return []
    except Exception:
        _CACHE["docs"] = []
        _CACHE["expires_at"] = now + 60.0
        _CACHE["status"] = "unreachable"
        return []


def search_external_portal(query_tokens: list[str] | str, limit: int = 8) -> list[dict[str, Any]]:
    """Query the portal's /search endpoint using extracted keywords so PDF-backed docs are surfaced."""
    base_url, api_key = _get_credentials()
    if not base_url or not api_key:
        return []
    if isinstance(query_tokens, str):
        keywords = [query_tokens.strip()[:80]] if query_tokens.strip() else []
    else:
        # Query top 2 longest/most specific keywords individually so substring /search succeeds
        seen_kw: set[str] = set()
        keywords = []
        for tok in sorted(query_tokens, key=len, reverse=True):
            if tok not in seen_kw and len(tok) >= 3:
                seen_kw.add(tok)
                keywords.append(tok)
            if len(keywords) >= 2:
                break
    if not keywords:
        return []
    try:
        from urllib.parse import quote
        results: list[dict[str, Any]] = []
        seen_ids: set[int] = set()
        with httpx.Client(timeout=4.0, follow_redirects=True) as client:
            for kw in keywords:
                q_enc = quote(kw)
                try:
                    resp = client.get(f"{base_url}/search?q={q_enc}&limit={limit}", headers={"X-API-Key": api_key})
                    resp.raise_for_status()
                    payload = resp.json()
                except Exception:
                    continue
                data = payload.get("data", payload) if isinstance(payload, dict) else payload
                items: list[dict[str, Any]] = []
                if isinstance(data, list):
                    items = data
                elif isinstance(data, dict):
                    for key in ("documents", "results", "items"):
                        if isinstance(data.get(key), list):
                            items.extend(data[key])
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    slug = str(item.get("slug") or item.get("id") or "").strip()
                    norm = _normalize_document(item, pdf_text=_PDF_TEXT_CACHE.get(slug, ""))
                    if norm and norm["id"] not in seen_ids:
                        seen_ids.add(norm["id"])
                        results.append(norm)
        return results
    except Exception:
        return []


def enrich_docs_with_pdfs(docs: list[dict[str, Any]], max_fetch: int = 5) -> None:
    """On-demand PDF text extraction for top matching external documents (cached in memory)."""
    base_url, api_key = _get_credentials()
    if not base_url or not api_key:
        return
    if os.getenv("AKSHARA_DOCS_FETCH_PDFS", "true").lower() != "true":
        return

    headers = {"X-API-Key": api_key}
    fetched = 0
    with httpx.Client(timeout=10.0, follow_redirects=True) as client:
        for d in docs:
            if fetched >= max_fetch:
                break
            slug = str(d.get("external_slug") or "").strip()
            if not slug:
                continue
            if slug in _PDF_TEXT_CACHE:
                pdf_text = _PDF_TEXT_CACHE[slug]
            else:
                try:
                    resp = client.get(f"{base_url}/documents/{slug}/file", headers=headers)
                    if resp.status_code == 200 and resp.content:
                        pdf_text = _extract_pdf_text(resp.content)
                        _PDF_TEXT_CACHE[slug] = pdf_text
                    else:
                        pdf_text = ""
                    fetched += 1
                except Exception:
                    pdf_text = ""
            if pdf_text and pdf_text not in str(d.get("content") or ""):
                meta = str(d.get("content") or "").strip()
                d["content"] = f"{meta}\n\n{pdf_text}" if meta and meta != d.get("title") else pdf_text


def get_external_akshara_status() -> dict[str, Any]:
    """Return non-sensitive connection status without exposing URL or API key."""
    base_url, api_key = _get_credentials()
    return {
        "configured": bool(base_url and api_key),
        "status": _CACHE["status"],
        "cached_count": len(_CACHE["docs"]),
    }


def fetch_external_document_pdf(doc_ref: str, download: bool = False) -> tuple[bytes, str, str]:
    """Proxy a PDF file from the external API on the server side without exposing credentials."""
    base_url, api_key = _get_credentials()
    if not base_url or not api_key:
        raise RuntimeError("External documents API is not configured")
    safe_ref = doc_ref.strip().lstrip("/")
    if not safe_ref or "/" in safe_ref or ".." in safe_ref:
        raise ValueError("Invalid document reference")
    suffix = "?download=true" if download else ""
    url = f"{base_url}/documents/{safe_ref}/file{suffix}"
    with httpx.Client(timeout=15.0, follow_redirects=True) as client:
        resp = client.get(url, headers={"X-API-Key": api_key})
        resp.raise_for_status()
        content_type = resp.headers.get("Content-Type", "application/pdf")
        disposition = resp.headers.get("Content-Disposition", f"{'attachment' if download else 'inline'}; filename={safe_ref}.pdf")
        return resp.content, content_type, disposition
