"""
Mock AI Adapter for FlowOps AI.

Triển khai adapter đề xuất AI phục vụ demo và kiểm thử tích hợp khi BE1 chưa hoàn thành.
CHÚ Ý: Adapter này chỉ sinh dữ liệu JSON proposal, TUYỆT ĐỐI không ghi vào database.
"""

from typing import Optional

from backend.schemas.ai import (
    AIDraftReplyProposal,
    AIExtractCaseProposal,
    AIExtractTasksProposal,
    ProposedCase,
    ProposedTask,
)
from backend.schemas.case import CasePriority


def mock_extract_case(source_type: str, raw_text: str) -> AIExtractCaseProposal:
    """Đề xuất Case và Task ban đầu từ nội dung phản ánh."""
    clean_text = raw_text.strip()
    first_line = clean_text.split("\n")[0] if "\n" in clean_text else clean_text
    title = first_line[:200] if len(first_line) <= 200 else first_line[:197] + "..."

    priority = CasePriority.MEDIUM
    lower_text = clean_text.lower()
    if any(k in lower_text for k in ["gấp", "khẩn", "critical", "nguy hiểm", "cháy", "dừng chuyền"]):
        priority = CasePriority.CRITICAL
    elif any(k in lower_text for k in ["lỗi", "hỏng", "thiệt hại", "high", "khiếu nại"]):
        priority = CasePriority.HIGH
    elif any(k in lower_text for k in ["nhẹ", "low", "góp ý"]):
        priority = CasePriority.LOW

    category = "QUALITY_ISSUE"
    if "đóng gói" in lower_text or "pkg" in lower_text or "packaging" in lower_text:
        category = "PACKAGING_DEFECT"
    elif "máy" in lower_text or "thiết bị" in lower_text:
        category = "EQUIPMENT_FAULT"

    proposed_case = ProposedCase(
        title=title,
        description=clean_text,
        category=category,
        priority=priority,
    )

    # Đề xuất task mẫu từ nội dung
    proposed_tasks = [
        ProposedTask(
            title=f"Kiểm tra và xác minh hiện trường: {title[:80]}",
            assignee="Lan",
            due_date=None,
            action="CREATE",
        )
    ]

    return AIExtractCaseProposal(
        proposed_case=proposed_case,
        proposed_tasks=proposed_tasks,
        missing_fields=["due_date"],
        warnings=[
            "Chế độ Mock AI: Đề xuất chưa ghi vào cơ sở dữ liệu. Vui lòng kiểm tra và duyệt thông tin trước khi tạo Case.",
            "Không có căn cứ về thời hạn (due_date) trong nội dung gốc, vui lòng nhập trước khi duyệt.",
        ],
    )


def mock_extract_tasks(case_id: str, source_type: str, raw_text: str) -> AIExtractTasksProposal:
    """Đề xuất thêm các task từ biên bản họp, chat hoặc ghi chú."""
    clean_text = raw_text.strip()
    first_line = clean_text.split("\n")[0] if "\n" in clean_text else clean_text
    title = f"Thực hiện theo ghi chú: {first_line[:80]}"

    proposed_tasks = [
        ProposedTask(
            title=title,
            assignee="Huy",
            due_date=None,
            action="CREATE",
        )
    ]

    return AIExtractTasksProposal(
        case_id=case_id,
        proposed_tasks=proposed_tasks,
        missing_fields=["due_date"],
        warnings=[
            "Chế độ Mock AI: Đề xuất chưa ghi vào cơ sở dữ liệu. Vui lòng duyệt trước khi thêm Task.",
        ],
    )


def mock_draft_reply(case_id: str) -> AIDraftReplyProposal:
    """Tạo tóm tắt xử lý và dự thảo phản hồi khách hàng."""
    return AIDraftReplyProposal(
        case_id=case_id,
        resolution_summary="Đã kiểm tra hiện trường, hoàn tất khắc phục sự cố và kiểm định chất lượng đạt chuẩn.",
        draft_customer_reply="Kính gửi Quý khách, chúng tôi đã hoàn tất kiểm tra và xử lý triệt để sự cố được phản ánh. Xin chân thành cảm ơn ý kiến đóng góp của Quý khách.",
    )
