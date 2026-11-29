"""
Incident Search Service (Phase D - P0 Lexical Retrieval + P1 Semantic Adapter Hook).

Performs lexical retrieval across the SQLite RAG corpus.
Ranks by keyword overlap, exact machine/batch ID matches, and aggregates top-k cases.
Includes source excerpts with real case IDs and source IDs.
"""

import re
import unicodedata
from typing import Any, Optional
from sqlalchemy.orm import Session

from backend.services.rag_corpus_service import build_rag_corpus


def _normalize(text: Optional[str]) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def _extract_keywords(text: str) -> set[str]:
    tokens = _normalize(text).split()
    # Filter very short / common Vietnamese stop words
    stopwords = {"và", "của", "có", "là", "các", "những", "cho", "với", "trong", "được", "bị", "để", "thì", "mà", "ở", "vào", "nào", "gì", "ai", "sao"}
    return {t for t in tokens if len(t) > 1 and t not in stopwords}


def _extract_identifiers(text: str) -> set[str]:
    norm = (text or "").casefold()

    patterns = (
        ("machine", r"\b(?:máy|machine)\s+(?:(?:đóng\s+gói|in\s+date|ép\s+màng|dán\s+nhãn)\s+)?([a-z0-9][a-z0-9_-]*)\b"),
        ("batch", r"\b(?:lô|batch)\s+([a-z0-9][a-z0-9_-]*)\b"),
        ("code", r"\b([a-z]{2,}-\d+)\b"),
    )

    def is_code(value: str) -> bool:
        return bool(re.fullmatch(
            r"(?:[a-z]|[0-9]+|[a-z]+[0-9]+|[a-z]+-[0-9]+)",
            value,
        ))

    return {
        f"{kind}:{value}"
        for kind, pattern in patterns
        for value in re.findall(pattern, norm)
        if is_code(value)
    }


def search_incidents(
    db: Session,
    *,
    query_text: str,
    top_k: int = 3,
    status_filter: Optional[str] = None,
) -> dict[str, Any]:
    """
    Search incidents across all stored cases and sources using lexical matching.
    Aggregates results by case_id and returns top_k results with citations.
    """
    query_text_clean = (query_text or "").strip()
    if not query_text_clean:
        return {
            "query_text": query_text,
            "retrieval_method": "lexical",
            "results": [],
            "total": 0,
            "warnings": [],
        }

    corpus = build_rag_corpus(db, status_filter=status_filter)
    if not corpus:
        return {
            "query_text": query_text,
            "retrieval_method": "lexical",
            "results": [],
            "total": 0,
            "warnings": ["Chưa có dữ liệu sự cố nào trong hệ thống."],
        }

    query_keywords = _extract_keywords(query_text_clean)
    query_identifiers = _extract_identifiers(query_text_clean)
    identifiers_by_case = {}

    for doc in corpus:
        identifiers_by_case.setdefault(
            doc["case_id"], set()
         ).update(_extract_identifiers(doc["text"]))

    scored_docs = []
    for doc in corpus:
        doc_text = doc["text"]
        doc_norm = _normalize(doc_text)
        doc_words = set(doc_norm.split())

        case_ids = identifiers_by_case[doc["case_id"]]

        if query_identifiers:
            if not query_identifiers.issubset(case_ids):
                continue

        identifier_matches = len(query_identifiers & case_ids)
        keyword_overlap = sum(1 for kw in query_keywords if kw in doc_words)

        if keyword_overlap == 0 and identifier_matches == 0:
            continue

        score = (keyword_overlap * 1.0) + (identifier_matches * 5.0)

        # Prefer SOURCE documents for citation excerpt
        if doc["doc_type"] == "SOURCE":
            score += 0.5

        scored_docs.append((score, doc))

    if not scored_docs:
        return {
            "query_text": query_text,
            "retrieval_method": "lexical",
            "results": [],
            "total": 0,
            "warnings": [],
        }

    # Sort descending by score
    scored_docs.sort(key=lambda x: x[0], reverse=True)

    # Aggregate by case_id to return top_k distinct cases
    case_results: dict[str, dict[str, Any]] = {}
    for score, doc in scored_docs:
        cid = doc["case_id"]
        if cid not in case_results:
            # Initialize aggregation for this case
            excerpt = doc.get("raw_source_content") or doc["text"]
            if len(excerpt) > 250:
                excerpt = excerpt[:247] + "..."
            case_results[cid] = {
                "case_id": cid,
                "title": doc["title"],
                "status": doc["case_status"],
                "source_id": doc.get("source_id"),
                "source_type": doc.get("source_type"),
                "excerpt": excerpt,
                "task_ids": set(doc.get("task_ids", [])),
                "relevance_score": None,
                "_score": score,
            }
        else:
            existing = case_results[cid]
            # Merge task IDs (deduplicate)
            existing["task_ids"].update(doc.get("task_ids", []))
            # Prefer SOURCE doc for excerpt and source metadata
            if doc.get("doc_type") == "SOURCE":
                if existing["source_id"] is None:
                    existing["source_id"] = doc.get("source_id")
                    existing["source_type"] = doc.get("source_type")
                raw = doc.get("raw_source_content") or doc["text"]
                if len(raw) > 250:
                    raw = raw[:247] + "..."
                existing["excerpt"] = raw
            # Keep the highest score for ranking
            if score > existing["_score"]:
                existing["_score"] = score

    # Order distinct cases by best score and slice top_k
    sorted_cases = sorted(case_results.values(), key=lambda x: x["_score"], reverse=True)
    sliced = []
    for c in sorted_cases[:top_k]:
        clean_c = {k: v for k, v in c.items() if not k.startswith("_")}
        clean_c["task_ids"] = sorted(clean_c["task_ids"])
        sliced.append(clean_c)

    return {
        "query_text": query_text,
        "retrieval_method": "lexical",
        "results": sliced,
        "total": len(sorted_cases),
        "warnings": [],
    }
