# FlowOps AI - Kiến trúc module AI

## Vai trò

Module `ai/` là tầng đề xuất có cấu trúc (Proposal Engine):

- Frontend: nhập liệu, hiển thị đề xuất, cảnh báo, thu thập xác nhận.
- Backend: API, state machine, chỉ ghi SQLite sau khi người dùng duyệt.
- AI: nhận văn bản, trả JSON đề xuất. Không truy cập DB, không đổi trạng thái, không gửi email.

## Thành phần

| File | Vai trò |
|------|---------|
| config.py | Đọc AI_MODE, GEMINI_* từ môi trường / .env |
| prompts/*.json, prompt_loader.py | System prompt, safety_rules, output_schema, ví dụ mẫu tách khỏi code |
| llm_client.py | Gọi Gemini (google-genai), JSON mode, retry với backoff, chuỗi model dự phòng |
| extraction.py | D2 trích xuất Case, D3 tách Task, chuẩn hóa ngày, hậu kiểm chống bịa |
| matching.py | D4 xếp hạng task theo độ trùng token tiếng Việt, phân loại 4 nhãn, phát hiện mâu thuẫn |
| resolution.py | D5 ghi chú hiện trường; D6 tổng kết chỉ từ dữ kiện đã xác minh, email nháp |
| memory.py | D6 tìm Case tương tự theo từ khóa chuẩn hóa NFKC và bỏ dấu |
| engine.py | FlowOpsAIEngine: adapter trả đúng định dạng backend/schemas/ai.py |

## Luồng xử lý một yêu cầu

1. Backend gọi một hàm của engine.
2. Nếu AI_MODE=gemini và có key: hàm gọi Gemini bằng prompt JSON tương ứng.
3. Kết quả (từ Gemini hoặc bộ luật offline) đi qua hậu kiểm: chuẩn hóa enum, loại giá trị không có trong văn bản gốc, kiểm tra task_id có thật.
4. Gemini lỗi hoặc hết quota: tự thử model dự phòng, cuối cùng rơi về offline và thêm cảnh báo.
5. Engine trả proposal + meta (mode, engine đã dùng). Con người duyệt, Backend mới ghi DB.
