"""FlowOpsAIEngine - lop duy nhat Backend can goi. Tra ve dung dinh dang backend/schemas/ai.py.

Quy tac: chi de xuat (proposal). Khong ghi DB, khong doi trang thai, khong gui email.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ai.config import AIConfig, get_ai_config
from ai.extraction import extract_case, extract_tasks
from ai.llm_client import GeminiFlashClient
from ai.matching import match_existing_task
from ai.memory import find_similar_cases
from ai.resolution import analyze_field_update, draft_customer_reply, generate_resolution_summary

_FIELD_MAP = {"deadline": "due_date"}  # ten truong cua AI -> ten truong cua backend


def _map_missing(fields: List[str]) -> List[str]:
    return list(dict.fromkeys(_FIELD_MAP.get(f, f) for f in fields))


def _backend_task(t: Dict[str, Any]) -> Dict[str, Any]:
    return {"title": t["title"], "assignee": t.get("assignee"), "due_date": t.get("due_date"),
            "action": "CREATE", "target_task_id": None, "source_excerpt": t.get("source_excerpt")}


class FlowOpsAIEngine:
    def __init__(self, config: Optional[AIConfig] = None, llm: Optional[GeminiFlashClient] = None):
        self.config = config or get_ai_config()
        if llm is not None:
            self.llm = llm
        else:
            self.llm = GeminiFlashClient(self.config) if self.config.is_gemini_ready else None

    # ---- ham goc (tra ve dict day du cua AI) ----
    def extract_case(self, text, reference_date=None, source_type="complaint"):
        return extract_case(text, reference_date, source_type, llm=self.llm)

    def extract_tasks(self, text, case_id=None, reference_date=None):
        return extract_tasks(text, case_id, reference_date, llm=self.llm)

    def match_existing_task(self, update_text, existing_tasks, reference_date=None):
        return match_existing_task(update_text, existing_tasks, reference_date, llm=self.llm)

    def analyze_field_update(self, note, case_id=None, task_id=None, has_image_evidence=False):
        return analyze_field_update(note, case_id, task_id, has_image_evidence, llm=self.llm)

    # ---- adapter cho backend/api/ai.py ----
    def propose_case_for_backend(self, source_type: str, raw_text: str, reference_date=None) -> Dict[str, Any]:
        r = self.extract_case(raw_text, reference_date, source_type)
        proposal = {
            "proposed_case": {"title": r["title"], "description": r["description"],
                              "category": r["category"], "priority": r["priority"]},
            "proposed_tasks": [_backend_task(t) for t in r["proposed_tasks"]],
            "missing_fields": _map_missing(r["missing_information"]),
            "warnings": ["AI chỉ đề xuất, chưa ghi vào cơ sở dữ liệu. Vui lòng kiểm tra và duyệt trước khi tạo Case."] + r["warnings"],
        }
        return {"proposal": proposal, "meta": {"mode": self._mode(r["engine"]), "engine": r["engine"],
                                                "confidence_hint": r["confidence_hint"],
                                                "extra": {"batch_or_product": r["batch_or_product"], "quantity": r["quantity"],
                                                          "deadline": r["deadline"], "evidence_quotes": r["evidence_quotes"]}}}

    def propose_tasks_for_backend(self, case_id: str, source_type: str, raw_text: str, reference_date=None) -> Dict[str, Any]:
        r = self.extract_tasks(raw_text, case_id, reference_date)
        proposal = {"case_id": case_id, "proposed_tasks": [_backend_task(t) for t in r["proposed_tasks"]],
                    "missing_fields": _map_missing(r["missing_information"]),
                    "warnings": ["AI chỉ đề xuất, chưa ghi vào cơ sở dữ liệu. Vui lòng duyệt trước khi thêm Task."] + r["warnings"]}
        return {"proposal": proposal, "meta": {"mode": self._mode(r["engine"]), "engine": r["engine"],
                                                "non_actionable_notes": r["non_actionable_notes"]}}

    def propose_draft_reply_for_backend(self, history: Dict[str, Any]) -> Dict[str, Any]:
        summary = generate_resolution_summary(history, llm=self.llm)
        reply = draft_customer_reply(summary, (history.get("case") or {}).get("title", ""), llm=self.llm)
        proposal = {"case_id": summary["case_id"] or (history.get("case") or {}).get("case_id") or "",
                    "resolution_summary": summary["resolution_summary"],
                    "draft_customer_reply": reply["draft_customer_reply"]}
        warnings = list(dict.fromkeys(summary["warnings"] + reply["warnings"]))
        return {"proposal": proposal, "warnings": warnings,
                "meta": {"mode": self._mode(reply["engine"] if reply["engine"] != "offline" else summary["engine"]),
                         "ready_for_customer_reply": summary["ready_for_customer_reply"],
                         "is_draft": True, "auto_send": False,
                         "unverified_items": summary["unverified_items"]}}

    def propose_similar_cases_for_backend(self, query_text: str, closed_cases: List[Dict[str, Any]]) -> Dict[str, Any]:
        similar = find_similar_cases(query_text, closed_cases)
        warnings = ["Gợi ý theo từ khóa (chưa dùng vector/semantic search); cần kiểm tra thực tế."]
        return {"data": {"query_text": query_text, "similar_cases": similar}, "warnings": warnings,
                "meta": {"mode": "keyword"}}

    @staticmethod
    def _mode(engine: str) -> str:
        return "gemini" if str(engine).startswith("gemini") else "offline"
