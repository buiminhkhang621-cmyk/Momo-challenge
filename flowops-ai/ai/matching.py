"""Match operational updates against existing tasks and identify conflicts or duplicates."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from ai.extraction import _VERB_RE, find_assignee
from ai.llm_client import try_llm
from ai.utils import dice, nfkc, parse_date_phrase, to_date, tokens
from ai.extraction import _ref

LABELS = ("NEW_TASK", "UPDATE_EXISTING_TASK", "POSSIBLE_DUPLICATE", "UNCLEAR")
MATCH_THRESHOLD = 0.36   # diem tu trung lap toi thieu de coi la "cung task"
UNCLEAR_FLOOR = 0.20
AMBIGUITY_GAP = 0.05

_DONE = re.compile(r"(xong|hoàn thành|hoàn tất|đã xử lý|đã làm xong)")
_PROGRESS = re.compile(r"(đang (?:làm|xử lý|kiểm tra|thực hiện)|bắt đầu)")
_NOT_DONE = re.compile(r"(chưa xong|chưa hoàn thành|chưa được|làm lại|vẫn lỗi|vẫn chưa|không đạt)")
_VAGUE = re.compile(r"(vụ|việc|chuyện|cái|chỗ)\s+(hôm qua|hôm trước|đó|kia|ấy|lần trước)|như (đã )?(nói|bàn)")


def classify_task_update(update_text: str, task: Dict[str, Any], ref=None) -> Dict[str, Any]:
    """Phan tich 1 cap (cap nhat, task): diem tuong dong + de xuat thay doi + mau thuan."""
    ref = _ref(ref)
    low = nfkc(update_text).lower()
    a = set(tokens(update_text))
    b = set(tokens(f"{task.get('title', '')} {task.get('description') or ''}"))
    score = round(dice(a, b), 3)

    changes: Dict[str, Any] = {}
    conflicts: List[str] = []

    status_signal = None
    if _NOT_DONE.search(low):
        status_signal = "NOT_DONE"
    elif _DONE.search(low):
        status_signal = "DONE"
    elif _PROGRESS.search(low):
        status_signal = "IN_PROGRESS"

    old_status = str(task.get("status") or "").upper()
    if status_signal == "DONE":
        changes["status"] = "DONE"
    elif status_signal == "IN_PROGRESS":
        changes["status"] = "IN_PROGRESS"
    elif status_signal == "NOT_DONE" and old_status == "DONE":
        conflicts.append("Task đang ở trạng thái DONE nhưng cập nhật cho thấy công việc chưa hoàn tất hoặc phải làm lại.")
    if status_signal in ("IN_PROGRESS", "NOT_DONE") and old_status == "DONE" and status_signal != "NOT_DONE":
        conflicts.append("Task đang ở trạng thái DONE nhưng cập nhật cho thấy vẫn đang thực hiện.")

    new_due, _ = parse_date_phrase(update_text, ref)
    old_due = to_date(task.get("due_date"))
    if new_due and re.search(r"(dời|hoãn|đổi|chuyển|lùi|sang|hạn|trước|deadline)", low):
        changes["due_date"] = new_due
        if old_due and old_due.isoformat() != new_due:
            conflicts.append(f"Đổi hạn chót từ {old_due.isoformat()} sang {new_due}.")

    new_assignee = find_assignee(update_text)
    old_assignee = task.get("assignee")
    if new_assignee and old_assignee and new_assignee.lower() != str(old_assignee).lower():
        changes["assignee"] = new_assignee
        conflicts.append(f"Đổi người phụ trách từ {old_assignee} sang {new_assignee}.")
    elif new_assignee and not old_assignee:
        changes["assignee"] = new_assignee

    has_signal = bool(changes) or status_signal is not None
    return {"task_id": task.get("task_id"), "score": score, "proposed_changes": changes,
            "conflicts": conflicts, "has_signal": has_signal}


def match_existing_task(update_text: str, existing_tasks: List[Dict[str, Any]], reference_date=None,
                        llm=None) -> Dict[str, Any]:
    ref = _ref(reference_date)
    text = nfkc(update_text).strip()
    warnings: List[str] = []
    engine = "offline"

    data, info = try_llm(llm, "task_matching", reference_date=ref.isoformat(), update_text=text,
                         existing_tasks=[{k: t.get(k) for k in ("task_id", "title", "assignee", "due_date", "status")}
                                         for t in existing_tasks])
    llm_label = None
    if data and data.get("classification") in LABELS:
        llm_label = data
        engine = f"gemini:{info}"
    elif llm is not None:
        warnings.append(f"Không dùng được Gemini ({info}); đã dùng bộ đối chiếu offline (heuristic).")

    ranked = sorted((classify_task_update(text, t, ref) for t in existing_tasks), key=lambda r: r["score"], reverse=True)
    best = ranked[0] if ranked else None
    candidates = [{"task_id": r["task_id"], "score": r["score"]} for r in ranked[:3]]
    valid_ids = {t.get("task_id") for t in existing_tasks}

    if llm_label:  # tin LLM ve nhan, nhung van kiem tra task_id co that va tinh lai mau thuan bang luat
        label = llm_label["classification"]
        tid = llm_label.get("suggested_task_id")
        if tid not in valid_ids:
            tid = None
            if label in ("UPDATE_EXISTING_TASK", "POSSIBLE_DUPLICATE"):
                label = "UNCLEAR"
                warnings.append("hallucination_guard: Gemini trả task_id không tồn tại, đã chuyển thành UNCLEAR.")
        chosen = next((r for r in ranked if r["task_id"] == tid), None)
        reason = str(llm_label.get("reason") or "")
    else:
        chosen, tid, label, reason = None, None, "UNCLEAR", ""
        has_verb = bool(_VERB_RE.search(text.lower()))
        vague = bool(_VAGUE.search(text.lower())) or len(tokens(text)) < 3
        if best and best["score"] >= MATCH_THRESHOLD:
            close = [r for r in ranked[1:] if r["score"] >= MATCH_THRESHOLD and best["score"] - r["score"] <= AMBIGUITY_GAP]
            if close:
                label, reason = "UNCLEAR", "Cập nhật khớp gần như ngang nhau với nhiều task, cần người dùng chọn."
            else:
                chosen, tid = best, best["task_id"]
                if best["has_signal"]:
                    label, reason = "UPDATE_EXISTING_TASK", "Nội dung trùng khớp task hiện có và có tín hiệu cập nhật (trạng thái/hạn chót/người phụ trách)."
                else:
                    label, reason = "POSSIBLE_DUPLICATE", "Nội dung gần như lặp lại task hiện có, không có thông tin mới."
        elif best and best["score"] >= UNCLEAR_FLOOR:
            label, reason = "UNCLEAR", "Mức trùng khớp thấp, chưa đủ chắc chắn đây là task nào."
        elif has_verb and not vague:
            label, reason = "NEW_TASK", "Không khớp task nào hiện có và có hành động cụ thể."
        else:
            label, reason = "UNCLEAR", "Nội dung quá chung chung hoặc thiếu đối tượng cụ thể."

    conflicts = chosen["conflicts"] if chosen else []
    changes = chosen["proposed_changes"] if chosen else {}
    if label in ("NEW_TASK", "UNCLEAR"):
        changes = {}
    return {
        "classification": label, "suggested_task_id": tid,
        "overlap_score": chosen["score"] if chosen else (best["score"] if best else 0.0),
        "candidates": candidates, "proposed_changes": changes,
        "has_conflict": bool(conflicts), "conflict_details": conflicts,
        "requires_user_confirmation": True, "reason": reason,
        "warnings": warnings, "engine": engine,
    }
