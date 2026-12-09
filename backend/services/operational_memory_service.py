"""Operational memory service for FlowOps AI (P1).

Keyword-based similar case search, offline only. Finds RESOLVED/CLOSED Cases with
a Resolution similar to a keyword query; returns ID and summary with reference
Case source. Never fabricates similar cases.

Ownership: Backend Team (keyword-based similar case search, offline only).
"""


import re
import unicodedata
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from backend.models.case import Case
from backend.models.resolution import Resolution
from backend.services.errors import ServiceValidationError

MAX_QUERY_LEN = 500
MIN_LIMIT = 1
MAX_LIMIT = 10


def _normalize_text(text: Optional[str]) -> str:
    """Chuẩn hóa tiếng Việt: NFKC + casefold, giữ ký tự chữ cái Unicode và số/khoảng trắng."""
    if text is None:
        return ""
    text = unicodedata.normalize("NFKC", str(text))
    text = text.casefold()
    # Giữ các ký tự chữ cái Unicode (\w bao gồm chữ cái có dấu)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _tokenize(text: str) -> set[str]:
    return {tok for tok in text.split() if tok}


def find_similar_cases(
    db: Session,
    *,
    query: str,
    exclude_case_id: Optional[str] = None,
    limit: int = 5,
) -> list[dict]:
    """
    Tìm Case RESOLVED/CLOSED có Resolution tương hợp nhất với truy vấn từ khóa.

    - query không rỗng, tối đa MAX_QUERY_LEN ký tự.
    - Chỉ lấy Case status RESOLVED/CLOSED và có Resolution.
    - exclude_case_id tránh trả lại Case đang xem.
    - limit trong [1, 10].
    - Điểm xếp hạng: số từ chung (token overlap) giữa query và
      (title, description, category, resolution_summary). Deterministic.
    - Trả [] nếu không match. Không gọi là semantic search / xác suất AI.
    """
    query = (query or "").strip()
    if not query:
        raise ServiceValidationError("query là bắt buộc và không được để trống")
    if len(query) > MAX_QUERY_LEN:
        raise ServiceValidationError(
            f"query không được quá {MAX_QUERY_LEN} ký tự"
        )

    if limit < MIN_LIMIT:
        limit = MIN_LIMIT
    if limit > MAX_LIMIT:
        limit = MAX_LIMIT

    query_tokens = _tokenize(_normalize_text(query))
    if not query_tokens:
        raise ServiceValidationError("query không chứa từ khóa hợp lệ")

    # Lấy các Case đã resolve/close kèm Resolution (giới hạn số lượng để demo)
    stmt = (
        select(Case, Resolution)
        .join(Resolution, Resolution.case_id == Case.id)
        .where(Case.status.in_(("RESOLVED", "CLOSED")))
    )
    if exclude_case_id is not None:
        stmt = stmt.where(Case.id != exclude_case_id)

    rows = db.execute(stmt).all()

    results = []
    for case, resolution in rows:
        haystack = " ".join(
            [
                case.title or "",
                case.description or "",
                case.category or "",
                resolution.summary or "",
            ]
        )
        case_tokens = _tokenize(_normalize_text(haystack))
        matched = query_tokens & case_tokens
        if not matched:
            continue
        results.append(
            {
                "case_id": case.id,
                "title": case.title,
                "category": case.category,
                "resolution_summary": resolution.summary,
                "match_score": len(matched),
                "matched_terms": sorted(matched),
            }
        )

    # Sắp xếp theo điểm giảm dần, rồi case_id để deterministic
    results.sort(key=lambda r: (-r["match_score"], r["case_id"]))
    return results[:limit]


__all__ = ["find_similar_cases"]