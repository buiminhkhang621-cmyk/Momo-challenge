"""D5 (ghi chu hien truong) va D6 (tong ket + email nhap). Chi dung du kien DA XAC MINH de ket luan."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ai.extraction import _VERB_RE
from ai.llm_client import try_llm
from ai.utils import nfkc, split_sentences

IMAGE_DISCLAIMER = "Ảnh hiện trường chỉ là minh chứng lưu trữ; AI không kiểm định chất lượng/an toàn từ ảnh."
_VERIFIER = re.compile(r"\b(qa|qc|quản lý|giám sát|trưởng ca|kiểm định viên)\b[^.]*?\b(xác nhận|xác minh|đã kiểm|kiểm tra lại|duyệt)\b"
                       r"|(đã được|được)\s+(qa|qc|quản lý|giám sát)\s+(xác nhận|xác minh|kiểm định)")
_EQUIP = re.compile(r"\b(máy|thiết bị|băng chuyền|cảm biến|đầu hàn nhiệt|thanh nhiệt)(?:\s+(?:số\s+)?([A-Z0-9]{1,3}))?(?=\s|$|[,.;])")
_TESTED = re.compile(r"(?:chạy thử|test|kiểm tra|thử)\s+(?:lại\s+)?(\d{1,6})\s*(?:sản phẩm|sp|cái|chiếc|thùng|hộp|mẫu)?", re.I)
_PASS = re.compile(r"(đạt|ổn định|hoạt động tốt|hoạt động bình thường|pass)")
_FAIL = re.compile(r"(không đạt|chưa đạt|vẫn lỗi|thất bại|fail|còn lỗi)")


def analyze_field_update(note: str, case_id: Optional[str] = None, task_id: Optional[str] = None,
                         has_image_evidence: bool = False, llm=None) -> Dict[str, Any]:
    text = nfkc(note).strip()
    low = text.lower()
    warnings: List[str] = []
    engine = "offline"
    if llm is not None:
        data, info = try_llm(llm, "field_update", note=text, has_image_evidence=str(has_image_evidence))
        if data:
            engine = f"gemini:{info}"
        else:
            warnings.append(f"Không dùng được Gemini ({info}); đã dùng bộ phân tích offline (heuristic).")

    actions = [s for s in split_sentences(text) if re.search(r"\b(đã|vừa|xong)\b", s.lower()) and _VERB_RE.search(s.lower())]
    equipment = list(dict.fromkeys(
        (m.group(1) + (" " + m.group(2) if m.group(2) else "")).strip() for m in _EQUIP.finditer(text)))
    tested = _TESTED.search(text)
    quantity_tested = int(tested.group(1)) if tested else None

    if _FAIL.search(low):
        outcome = "FAIL_REPORTED"
    elif _PASS.search(low):
        outcome = "PASS_REPORTED"
    else:
        outcome = "UNKNOWN"

    verified = bool(_VERIFIER.search(low))
    status = "VERIFIED" if verified else "REPORTED_ONLY"
    if not verified:
        warnings.append("Đây là báo cáo của người thực hiện, chưa có QA/quản lý xác minh - cần xác minh trước khi kết luận.")
    if has_image_evidence:
        warnings.append(IMAGE_DISCLAIMER)
    if outcome == "FAIL_REPORTED":
        warnings.append("Ghi chú cho thấy kết quả chưa đạt, không nên chuyển Task/Case sang hoàn tất.")
    return {
        "case_id": case_id, "task_id": task_id, "actions_done": actions, "equipment": equipment,
        "quantity_tested": quantity_tested, "outcome": outcome, "verification_status": status,
        "verification_required": not verified,
        "image_disclaimer": IMAGE_DISCLAIMER if has_image_evidence else None,
        "warnings": warnings, "engine": engine,
    }


def summarize_evidence(evidences: List[Dict[str, Any]]) -> Dict[str, Any]:
    notes = [str(e.get("note")) for e in evidences if e.get("note")]
    images = sum(1 for e in evidences if e.get("file_url") or e.get("has_file"))
    verified = [e for e in evidences if e.get("verified")]
    warnings = []
    if images:
        warnings.append(IMAGE_DISCLAIMER)
    if evidences and not verified:
        warnings.append("Chưa có minh chứng nào được đánh dấu đã xác minh.")
    return {"total": len(evidences), "note_count": len(notes), "image_count": images,
            "verified_count": len(verified), "notes": notes, "warnings": warnings}


# ------------------------------------------------------------------ D6
def _split_history(history: Dict[str, Any]):
    case = history.get("case") or {}
    tasks = history.get("tasks") or []
    evidences = history.get("evidences") or []
    resolution = history.get("resolution") or {}
    done = [t for t in tasks if str(t.get("status", "")).upper() == "DONE"]
    open_tasks = [t for t in tasks if str(t.get("status", "")).upper() != "DONE"]
    ver_ev = [e for e in evidences if e.get("verified")]
    unver_ev = [e for e in evidences if not e.get("verified")]
    return case, tasks, done, open_tasks, ver_ev, unver_ev, resolution


def generate_resolution_summary(history: Dict[str, Any], llm=None) -> Dict[str, Any]:
    """Quy uoc 'da xac minh': Task DONE, minh chung co verified=True, hoac Resolution da co verified_by."""
    case, tasks, done, open_tasks, ver_ev, unver_ev, resolution = _split_history(history)
    verified_facts = [f"Đã hoàn thành: {t.get('title')}" + (f" (phụ trách: {t['assignee']})" if t.get("assignee") else "")
                      for t in done]
    verified_facts += [f"Minh chứng đã xác minh: {e.get('note')}" for e in ver_ev if e.get("note")]
    if resolution.get("verified_by"):
        verified_facts.append(f"Kết quả đã được xác minh bởi {resolution['verified_by']}.")
    unverified = [f"Ghi nhận chưa xác minh: {e.get('note')}" for e in unver_ev if e.get("note")]
    unverified += [f"Công việc chưa hoàn thành: {t.get('title')}" for t in open_tasks]

    status = str(case.get("status", "")).upper()
    ready = bool(done) and not open_tasks and (bool(ver_ev) or bool(resolution.get("verified_by"))
                                               or status in ("RESOLVED", "CLOSED"))
    warnings: List[str] = []
    if not ready:
        warnings.append("Chưa đủ dữ kiện đã xác minh để kết luận với khách hàng.")
    if unver_ev:
        warnings.append("Có ghi nhận hiện trường chưa xác minh; đã loại khỏi phần tổng kết.")

    title = case.get("title") or case.get("case_id") or "sự cố"
    if ready:
        summary = f"Sự cố: {title}. " + " ".join(f"{f.rstrip('.')}." for f in verified_facts)
    else:
        summary = (f"Sự cố: {title}. Hiện chưa đủ dữ kiện đã xác minh để kết luận. "
                   + (" ".join(f"{f.rstrip('.')}." for f in verified_facts) if verified_facts else "Chưa có hạng mục nào được xác minh."))
    engine = "offline"
    if llm is not None:
        data, info = try_llm(llm, "resolution_summary", case=case, verified_facts=verified_facts)
        if data and isinstance(data.get("resolution_summary"), str) and data["resolution_summary"].strip():
            # chi nhan ban LLM neu khong de lo noi dung chua xac minh
            leaked = any(str(e.get("note")) and str(e.get("note")).lower() in data["resolution_summary"].lower() for e in unver_ev)
            if leaked:
                warnings.append("hallucination_guard: Gemini để lộ nội dung chưa xác minh, đã dùng bản tổng kết offline.")
            else:
                summary, engine = data["resolution_summary"].strip(), f"gemini:{info}"
        else:
            warnings.append(f"Không dùng được Gemini ({info}); đã dùng bản tổng kết offline.")
    return {"case_id": case.get("case_id"), "resolution_summary": summary, "verified_facts": verified_facts,
            "unverified_items": unverified, "ready_for_customer_reply": ready,
            "warnings": warnings, "engine": engine}


def draft_customer_reply(summary: Dict[str, Any], case_title: str = "", llm=None) -> Dict[str, Any]:
    ready = bool(summary.get("ready_for_customer_reply"))
    title = case_title or "vấn đề Quý khách đã phản ánh"
    warnings = list(summary.get("warnings") or [])
    if ready:
        body = (f"Kính gửi Quý khách,\n\nChúng tôi xin cảm ơn Quý khách đã phản ánh về: {title}.\n"
                f"Sau khi kiểm tra và xử lý, kết quả đã được xác minh như sau: {summary.get('resolution_summary', '')}\n\n"
                "Nếu cần hỗ trợ thêm, Quý khách vui lòng liên hệ lại với chúng tôi.\n\nTrân trọng.")
    else:
        body = (f"Kính gửi Quý khách,\n\nChúng tôi xin cảm ơn Quý khách đã phản ánh về: {title}.\n"
                "Chúng tôi đang tiếp tục kiểm tra và xử lý. Chúng tôi sẽ thông báo kết quả ngay khi có xác nhận cuối cùng.\n\n"
                "Trân trọng.")
        warnings.append("Bản nháp chỉ thông báo đang xử lý, không nêu kết luận vì chưa đủ dữ kiện xác minh.")
    engine = "offline"
    if llm is not None and ready:
        data, info = try_llm(llm, "customer_reply", case_title=title, resolution_summary=summary.get("resolution_summary", ""),
                             verified_facts=summary.get("verified_facts", []))
        if data and isinstance(data.get("draft_customer_reply"), str) and data["draft_customer_reply"].strip():
            body, engine = data["draft_customer_reply"].strip(), f"gemini:{info}"
        else:
            warnings.append(f"Không dùng được Gemini ({info}); đã dùng mẫu email offline.")
    return {"draft_customer_reply": body, "is_draft": True, "auto_send": False,
            "warnings": list(dict.fromkeys(warnings)), "engine": engine}
