"""D6 (P1) - Tim Case tuong tu bang tu khoa tieng Viet chuan hoa (KHONG phai vector/semantic search)."""
from __future__ import annotations

from typing import Any, Dict, List

from ai.utils import dice, tokens

MIN_SCORE = 0.12
REMINDER = "Đây là gợi ý theo từ khóa, chưa phải đối chiếu ngữ nghĩa. Hãy kiểm tra thực tế trước khi áp dụng lại cách xử lý cũ."


def find_similar_cases(description: str, history: List[Dict[str, Any]], top_k: int = 3,
                       category: str = None) -> List[Dict[str, Any]]:
    q = set(tokens(description))
    results = []
    for case in history:
        doc = " ".join(str(case.get(k) or "") for k in ("title", "description", "category", "resolution_summary"))
        d = set(tokens(doc))
        score = dice(q, d)
        if category and case.get("category") == category:
            score += 0.1
        if score < MIN_SCORE:
            continue
        results.append({
            "case_id": case.get("case_id"), "title": case.get("title"), "category": case.get("category"),
            "similarity_score": round(min(score, 1.0), 3), "matched_keywords": sorted(q & d)[:10],
            "resolution_summary": case.get("resolution_summary"), "reminder": REMINDER,
        })
    results.sort(key=lambda r: r["similarity_score"], reverse=True)
    return results[:top_k]
