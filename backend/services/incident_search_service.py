"""Deterministic, read-only incident retrieval with grounded source citations.

This is *lexical* retrieval, not embedding similarity. It deliberately does not
report a fabricated similarity percentage. Exact machine/batch identifiers are
hard filters to avoid returning machine B for machine A.
"""

from __future__ import annotations

from collections import Counter, defaultdict
import math
import re
import unicodedata
from typing import Any, Optional

from sqlalchemy.orm import Session

from backend.services.rag_corpus_service import build_rag_corpus

_STOPWORDS = frozenset(
    """va cua co la cac nhung cho voi trong duoc bi de thi ma o vao nao gi ai sao
    ve nhu can hay tim lai su co truoc day tuong tu lien quan den da dang thu
    the a an and or of to in on for from with that this any find search show
    similar incident incidents cases case previous related please about
    """.split()
)
_GENERIC_MACHINE_WORDS = frozenset(
    """dong goi ep mang dan nhan in date bao bi kiem tra may machine packaging
    printing model so type loi gap can thiet bi rung hu hoat dong""".split()
)
_GENERIC_CODES = frozenset({"case", "task", "src", "source"})


def _ascii(text: Optional[str]) -> str:
    """Accent-insensitive normalization: 'máy' and 'may' compare equally."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", str(text).casefold()).replace("đ", "d")
    return "".join(c for c in s if not unicodedata.combining(c))


def _normalize(text: Optional[str]) -> str:
    s = _ascii(text)
    s = re.sub(r"[^a-z0-9_\s-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _extract_keywords(text: str) -> set[str]:
    return {
        token for token in _normalize(text).replace("-", " ").split()
        if len(token) > 1 and token not in _STOPWORDS
    }


def _extract_identifiers(text: str) -> set[str]:
    """Only extract explicit equipment/line IDs and structured codes.

    Generic phrases such as 'máy đóng gói' must *not* become machine IDs.
    """
    norm = _normalize(text)
    identifiers: set[str] = set()
    for case_id in re.findall(r"\bcase-[a-z0-9-]+\b", norm):
        identifiers.add(f"case:{case_id}")
    machine = re.compile(
        r"\b(?:may|machine)\s+(?:so\s+)?"
        r"(?:(?:dong\s+goi|in\s+date|ep\s+mang|dan\s+nhan|packaging|printing)\s+)?"
        r"([a-z0-9][a-z0-9_-]*)\b"
    )
    for match in machine.finditer(norm):
        value = match.group(1)
        if value not in _GENERIC_MACHINE_WORDS and (
            len(value) <= 3 or any(c.isdigit() for c in value)
        ):
            identifiers.add(f"machine:{value}")

    line = re.compile(r"\b(?:day\s+chuyen|production\s+line|line)\s+([a-z0-9_-]+)\b")
    for match in line.finditer(norm):
        value = match.group(1)
        if len(value) == 1 or any(c.isdigit() for c in value):
            identifiers.add(f"line:{value}")

    # Preserve separators in batch/equipment code, e.g. PKG-104, M-01.
    for match in re.finditer(r"\b([a-z]{1,10}-\d{1,12})\b", norm):
        if match.group(1).split("-")[0] not in _GENERIC_CODES:
            identifiers.add(f"code:{match.group(1)}")
    return identifiers


def _matching_excerpt(content: str, query_keywords: set[str], max_length: int = 250) -> str:
    """Return a verbatim span, biased toward the earliest matching keyword."""
    content = content.strip()
    if len(content) <= max_length:
        return content
    ascii_content = _ascii(content)
    positions = []
    for word in query_keywords:
        match = re.search(r"\b" + re.escape(word) + r"\b", ascii_content)
        if match:
            positions.append(match.start())
    # Accent folding preserves codepoint positions for most VN text but not all;
    # this excerpt is display-only, never used for verified-excerpt status.
    start = max(0, min(positions) - 65) if positions else 0
    end = min(len(content), start + max_length)
    excerpt = content[start:end]
    return ("..." if start else "") + excerpt + ("..." if end < len(content) else "")


def search_incidents(
    db: Session,
    *,
    query_text: str,
    top_k: int = 3,
    status_filter: Optional[str] = None,
) -> dict[str, Any]:
    """Rank approved SQLite cases; cite only matching, persisted Source text."""
    query = (query_text or "").strip()
    empty = {
        "query_text": query_text,
        "retrieval_method": "lexical",
        "results": [],
        "total": 0,
        "warnings": [],
    }
    if not query:
        return empty
    if not (1 <= top_k <= 100):
        raise ValueError("top_k must be between 1 and 100")

    corpus = build_rag_corpus(db, status_filter=status_filter)
    if not corpus:
        return {**empty, "warnings": ["Chưa có dữ liệu sự cố nào trong hệ thống."]}

    query_keywords = _extract_keywords(query)
    query_identifiers = _extract_identifiers(query)
    if not query_keywords and not query_identifiers:
        return empty

    by_case = defaultdict(list)
    for doc in corpus:
        by_case[doc["case_id"]].append(doc)

    # Inverse case frequency diminishes generic words shared by all incidents.
    frequencies: Counter[str] = Counter()
    for documents in by_case.values():
        frequencies.update(set().union(*(_extract_keywords(d["text"]) for d in documents)))
    case_count = len(by_case)

    ranked: list[tuple[float, dict[str, Any]]] = []
    for case_id, documents in by_case.items():
        all_identifiers = set().union(*(_extract_identifiers(d["text"]) for d in documents))
        if query_identifiers and not query_identifiers.issubset(all_identifiers):
            continue

        case_words = set().union(*(_extract_keywords(d["text"]) for d in documents))
        matching_words = query_keywords & case_words
        if not matching_words and not query_identifiers:
            continue
        # Multiple content words for broad questions; 1 meaningful token is
        # enough for a one-word query, while exact IDs need no keyword overlap.
        if not query_identifiers and len(query_keywords) >= 3 and len(matching_words) < 2:
            continue

        score = len(query_identifiers) * 8.0 + sum(
            1 + math.log1p(case_count / (1 + frequencies[w])) for w in matching_words
        )

        # Citations are *never* derived from a CASE_OVERVIEW or inferred from a
        # title. A source must actually contain a matching term / identifier.
        citations = []
        for doc in documents:
            if doc["doc_type"] != "SOURCE" or not doc.get("source_id"):
                continue
            raw = doc.get("raw_source_content") or ""
            source_ids = _extract_identifiers(raw)
            source_words = _extract_keywords(raw)
            direct_id_lookup = bool(query_identifiers) and all(
                token == f"case:{case_id.casefold()}" for token in query_identifiers
            )
            if direct_id_lookup:
                # The Source is attached to this exact Case; the literal ID
                # need not appear in the meeting transcript itself.
                supports_query = True
            elif query_identifiers:
                supports_query = query_identifiers.issubset(source_ids)
            else:
                supports_query = bool(matching_words & source_words)
            if supports_query:
                citations.append({
                    "source_id": doc["source_id"],
                    "source_type": doc.get("source_type"),
                    "excerpt": _matching_excerpt(raw, query_keywords),
                    "document_id": doc["doc_id"],
                    "match_basis": "CASE_ID_REFERENCE" if direct_id_lookup else "SOURCE_TEXT_MATCH",
                })

        # Stable deduplication across source chunks, no phantom sources.
        citations = list({(c["document_id"]): c for c in citations}.values())
        citations.sort(key=lambda c: c["document_id"])
        first = citations[0] if citations else None
        overview = next(d for d in documents if d["doc_type"] == "CASE_OVERVIEW")
        title = overview["title"]
        ranked.append((score, {
            "case_id": case_id,
            "title": title,
            "status": overview["case_status"],
            "source_id": first["source_id"] if first else None,
            "source_type": first["source_type"] if first else None,
            "excerpt": first["excerpt"] if first else None,
            "citations": citations,
            "task_ids": sorted({tid for d in documents for tid in d.get("task_ids", [])}),
            "matched_identifiers": sorted(query_identifiers & all_identifiers),
            "relevance_score": None,  # No calibrated semantic similarity number.
        }))

    ranked.sort(key=lambda entry: (-entry[0], entry[1]["case_id"]))
    results = [item for _, item in ranked[:top_k]]
    return {**empty, "results": results, "total": len(ranked)}
