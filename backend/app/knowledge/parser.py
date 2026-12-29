"""Parsers for Markdown, plain text, JSON, and PDF SOP/announcement files."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any

from fastapi import HTTPException


VALID_CATEGORIES = {"SOP", "ANNOUNCEMENT"}


def normalize_category(raw: str | None, default: str = "SOP") -> str:
    val = (raw or default).strip().upper()
    if val in ("ANNOUNCEMENTS", "NEWS", "UPDATE", "UPDATES"):
        return "ANNOUNCEMENT"
    if val in ("SOPS", "POLICY", "GUIDE", "DOC", "DOCS"):
        return "SOP"
    return val if val in VALID_CATEGORIES else default


def make_summary(content: str, max_len: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", re.sub(r"[#*`>\-]+", " ", content)).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _extract_markdown_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip()
            if title:
                return title[:200]
    return fallback[:200]


def _parse_pdf_bytes(raw_bytes: bytes, filename: str) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise HTTPException(
            status_code=500,
            detail="PDF parsing requires pypdf to be installed on the server.",
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        text = "\n\n".join(p.strip() for p in pages if p.strip()).strip()
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not parse PDF '{filename}': {exc}") from exc

    if not text:
        raise HTTPException(status_code=422, detail=f"PDF '{filename}' contains no extractable text.")
    return text


def _parse_json_items(
    raw_text: str,
    filename: str,
    default_category: str,
    default_published_at: str,
    default_tags: str,
) -> list[dict[str, Any]]:
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid JSON in '{filename}': {exc}") from exc

    items: list[dict[str, Any]] = []
    if isinstance(data, list):
        candidates = [(item, default_category) for item in data]
    elif isinstance(data, dict):
        if any(k in data for k in ("sops", "announcements", "documents", "items", "records")):
            candidates = []
            for key, cat in (("sops", "SOP"), ("announcements", "ANNOUNCEMENT")):
                if isinstance(data.get(key), list):
                    for item in data[key]:
                        candidates.append((item, cat))
            for key in ("documents", "items", "records"):
                if isinstance(data.get(key), list):
                    for item in data[key]:
                        candidates.append((item, default_category))
        else:
            candidates = [(data, default_category)]
    else:
        raise HTTPException(status_code=422, detail=f"Unsupported JSON structure in '{filename}'.")

    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Imported Document"
    for idx, (entry, fallback_cat) in enumerate(candidates, start=1):
        if not isinstance(entry, dict):
            continue
        content = str(entry.get("content") or entry.get("body") or entry.get("text") or entry.get("description") or "").strip()
        if not content:
            continue
        title = str(entry.get("title") or entry.get("name") or entry.get("subject") or f"{stem} #{idx}").strip()[:200]
        cat = normalize_category(str(entry.get("category") or entry.get("type") or fallback_cat), fallback_cat)
        pub = str(entry.get("published_at") or entry.get("date") or entry.get("created_at") or default_published_at).strip()[:64]
        raw_tags = entry.get("tags")
        if isinstance(raw_tags, list):
            tags = ",".join(str(t).strip() for t in raw_tags if str(t).strip())[:250]
        else:
            tags = str(raw_tags or default_tags).strip()[:250]
        items.append(
            {
                "title": title,
                "category": cat,
                "source_type": "json",
                "source_name": filename[:200],
                "content": content,
                "summary": make_summary(content),
                "tags": tags,
                "published_at": pub,
            }
        )

    if not items:
        raise HTTPException(status_code=422, detail=f"No valid SOP/announcement records found in '{filename}'.")
    return items


def parse_uploaded_file(
    filename: str,
    raw_bytes: bytes,
    category: str = "SOP",
    title_override: str = "",
    tags: str = "",
    published_at: str = "",
) -> list[dict[str, Any]]:
    """Parse an uploaded .md, .txt, .json, or .pdf file into normalized document dicts."""
    ext = Path(filename).suffix.lower()
    norm_cat = normalize_category(category)
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Imported Document"

    if ext == ".json":
        text = raw_bytes.decode("utf-8", errors="replace")
        return _parse_json_items(text, filename, norm_cat, published_at, tags)

    if ext == ".pdf":
        content = _parse_pdf_bytes(raw_bytes, filename)
        source_type = "pdf"
        title = (title_override or stem)[:200]
    elif ext in (".md", ".markdown", ".txt", ""):
        content = raw_bytes.decode("utf-8", errors="replace").strip()
        if not content:
            raise HTTPException(status_code=422, detail=f"File '{filename}' is empty.")
        source_type = "markdown" if ext in (".md", ".markdown") else "text"
        title = (title_override or _extract_markdown_title(content, stem))[:200]
    else:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported file type '{ext}'. Upload Markdown (.md), PDF (.pdf), JSON (.json), or text (.txt).",
        )

    return [
        {
            "title": title,
            "category": norm_cat,
            "source_type": source_type,
            "source_name": filename[:200],
            "content": content,
            "summary": make_summary(content),
            "tags": tags.strip()[:250],
            "published_at": published_at.strip()[:64],
        }
    ]
