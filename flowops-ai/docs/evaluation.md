# FlowOps AI - Đánh giá và benchmark

## Bộ test

`ai/tests/test_cases_30.json` gồm 30 tình huống giả lập (không có thông tin cá nhân), 5 nhóm: Complaint Extraction (8), Task Extraction (8), Context Matching (6), Missing & Conflicting Info (4), Resolution, Reply & Field Safety (4). Chạy: `python -m ai.evaluation`.

## Kết quả offline (ngày 26/11/2026)

| Nhóm | Số ca | Đạt | Hallucination | Độ trễ TB (ms) |
|---|---|---|---|---|
| Complaint Extraction | 8 | 8 | 0 | 0.18 |
| Task Extraction | 8 | 8 | 0 | 0.58 |
| Context Matching | 6 | 6 | 0 | 0.25 |
| Missing & Conflicting Info | 4 | 4 | 0 | 0.20 |
| Resolution, Reply & Field Safety | 4 | 4 | 0 | 0.04 |
| Tổng | 30 | 30 | 0 | 0.29 |

Lưu ý minh bạch: đây là kết quả của bộ luật offline trên bộ test do chính nhóm viết, dùng để phát hiện hồi quy khi sửa code. Nó không đo chất lượng của Gemini. Độ trễ đo trên bộ luật cục bộ nên rất nhỏ.

## Kết quả Gemini thật

Chưa có (cần API key). Việc cần làm trước demo: đặt GEMINI_API_KEY, chạy `AI_MODE=gemini python -m ai.evaluation`, dán bảng kết quả vào mục này. Các ca lỗi sẽ in ra kèm lý do, và cột `notes` trong CSV ghi chi tiết.

## Kiểm thử đơn vị

20 test trong `ai/tests/test_ai_suite.py` kiểm tra: cấu hình, 7 prompt JSON, đọc ngày, hậu kiểm chống bịa (assignee, mã lô, số lượng, trích dẫn), retry khi 429, chuyển model khi 404, key sai, tất cả model lỗi, rơi về offline, từ chối task_id bịa, định dạng adapter khớp schema Backend, email luôn là bản nháp, và toàn bộ 30 test case.
