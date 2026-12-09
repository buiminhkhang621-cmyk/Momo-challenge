"""
RAG Corpus Service for FlowOps AI (Phase D).

Reads Cases, Tasks, Sources, and Resolutions from SQLite (read-only).
Constructs searchable documents with metadata and real SHA-256 content hashes.
Does NOT index unstored / unapproved AI proposals.
"""

import hashlib
from typing import Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select

from backend.models.case import Case
from backend.models.source import Source
from backend.models.task import Task
from backend.models.resolution import Resolution


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_rag_corpus(
    db: Session,
    *,
    status_filter: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    Builds a list of searchable documents across all stored cases in SQLite.
    Read-only operation.
    """
    query = select(Case)
    if status_filter:
        query = query.where(Case.status == status_filter.upper())

    cases = db.execute(query).scalars().all()
    documents = []

    for c in cases:
        case_id = c.id
        status = c.status
        title = c.title
        category = c.category or "GENERAL"
        description = c.description or ""

        # Fetch sources for this case
        sources = db.query(Source).filter(Source.case_id == case_id).all()
        # Fetch tasks for this case
        tasks = db.query(Task).filter(Task.case_id == case_id).all()
        task_ids = [t.id for t in tasks]
        # Fetch resolution if exists
        resolution = db.get(Resolution, case_id)

        # 1. Document for Case Overview
        case_text = f"Sự cố {case_id}: {title}. Danh mục: {category}. Mô tả: {description}."
        if tasks:
            task_summaries = "; ".join(
                [f"Việc: {t.title} (Giao cho: {t.assignee or 'Chưa rõ'}, Hạn: {t.due_date or 'Chưa rõ'}, TT: {t.status})" for t in tasks]
            )
            case_text += f" Các công việc: {task_summaries}."
        if resolution and resolution.summary:
            case_text += f" Kết quả giải quyết: {resolution.summary}."

        documents.append({
            "doc_id": f"CASE:{case_id}:OVERVIEW",
            "case_id": case_id,
            "source_id": None,
            "task_id": None,
            "task_ids": task_ids,
            "doc_type": "CASE_OVERVIEW",
            "source_type": None,
            "case_status": status,
            "title": title,
            "text": case_text,
            "content_hash": _sha256(case_text),
        })

        # 2. Documents for each Source (meeting notes, complaint, etc.)
        for s in sources:
            source_content = (s.content or "").strip()
            if not source_content:
                continue

            # If transcript is long, could chunk; otherwise keep single document
            # Chunking strategy: split into chunks if > 1000 characters
            if len(source_content) <= 1000:
                doc_text = f"Nguồn {s.source_type} của sự cố {case_id} ({title}): {source_content}"
                documents.append({
                    "doc_id": f"SOURCE:{s.id}:0",
                    "case_id": case_id,
                    "source_id": s.id,
                    "task_id": None,
                    "task_ids": task_ids,
                    "doc_type": "SOURCE",
                    "source_type": s.source_type,
                    "case_status": status,
                    "title": title,
                    "text": doc_text,
                    "raw_source_content": source_content,
                    "content_hash": _sha256(doc_text),
                })
            else:
                # Chunk with overlap
                chunk_size = 500
                overlap = 80
                step = chunk_size - overlap
                chunk_idx = 0
                for start in range(0, len(source_content), step):
                    chunk = source_content[start : start + chunk_size].strip()
                    if not chunk:
                        continue
                    doc_text = f"Nguồn {s.source_type} của sự cố {case_id} ({title}) [đoạn {chunk_idx}]: {chunk}"
                    documents.append({
                        "doc_id": f"SOURCE:{s.id}:{chunk_idx}",
                        "case_id": case_id,
                        "source_id": s.id,
                        "task_id": None,
                        "task_ids": task_ids,
                        "doc_type": "SOURCE",
                        "source_type": s.source_type,
                        "case_status": status,
                        "title": title,
                        "text": doc_text,
                        "raw_source_content": chunk,
                        "content_hash": _sha256(doc_text),
                    })
                    chunk_idx += 1

    return documents
