# FlowOps AI - AI Engine Update Log (Member A)

Ngày cập nhật: 26/11/2026. Phụ trách: Member A (AI).

## Đã thêm

- Module `ai/` hoàn chỉnh: config, utils, prompt_loader, llm_client, extraction (D2, D3), matching (D4), resolution (D5, D6), memory (D6), engine.
- Gọi Gemini Flash qua SDK `google-genai`, có retry (429/5xx), tự chuyển model dự phòng (404), tự rơi về chế độ offline khi lỗi.
- 7 system prompt JSON trong `ai/prompts/`.
- Bộ 30 test case `ai/tests/test_cases_30.json`, 20 unit test `ai/tests/test_ai_suite.py`, script benchmark `ai/evaluation.py`, kết quả `ai/tests/evaluation_results.csv`.
- Dữ liệu mẫu giả lập (không có thông tin cá nhân) trong `sample_data/`.
- Tài liệu: `ai/README.md`, `docs/ai_architecture.md`, `docs/evaluation.md`, `docs/limitations.md`.
- Mẫu ghép vào Backend: `ai/backend_integration_example.py`.

## File thay đổi trong repo

- Ghi đè file rỗng có sẵn: `ai/engine.py`, `ai/extraction.py`, `ai/matching.py`, `ai/resolution.py`, `ai/memory.py`.
- Thêm mới trong `ai/`: `__init__.py`, `config.py`, `utils.py`, `prompt_loader.py`, `llm_client.py`, `evaluation.py`, `backend_integration_example.py`, `README.md`, `Update.md`, `prompts/*.json`, `tests/*`.
- Thêm mới: `sample_data/*.json`, `docs/ai_architecture.md`, `docs/evaluation.md`, `docs/limitations.md`.
- Chỉ nối thêm dòng (không sửa dòng cũ): `requirements.txt` (google-genai, python-dotenv), `.env.example` (các biến AI_MODE, GEMINI_*).
- Xóa các file giữ chỗ: `ai/prompts/.gitkeep`, `ai/tests/.gitkeep`, `sample_data/.gitkeep`.
- KHÔNG sửa thư mục `backend/`.

## Kết quả kiểm thử (26/11/2026)

- Unit test ai/: 20/20 pass (không gọi mạng, dùng client giả để kiểm tra retry/fallback).
- Benchmark offline: 30/30 pass, 0 ca hallucination. Đây là kiểm tra hồi quy của bộ luật nội bộ do chính nhóm viết test, KHÔNG phải điểm của Gemini.
- Chưa chạy được với Gemini thật trong lúc đóng gói (không có API key/mạng). Việc cần làm: đặt key vào `.env`, chạy `AI_MODE=gemini python -m ai.evaluation`, ghi số liệu vào `docs/evaluation.md`.
- Chưa chạy 149 test Backend cùng module AI vì file Backend không nằm trong bản đóng gói này; Member B chạy lại sau khi ghép.

## Việc Member B cần làm

1. Ghép logic trong `ai/backend_integration_example.py` vào `backend/api/ai.py`, sửa 2 chỗ `TODO(Member B)` (DB session, `get_case_detail`) và hàm `_load_closed_cases`.
2. Chạy lại toàn bộ test Backend. Khi không có `GEMINI_API_KEY` hoặc `AI_MODE` khác `gemini`, route trả `meta.mode == "mock"` nên test_17 giữ nguyên.
3. `.env.example` đặt mặc định `AI_MODE=mock` để CI không gọi AI thật; đổi thành `gemini` trong `.env` cá nhân khi demo.

## Lưu ý tương thích

- `ProposedTask.action` hiện chỉ là `"CREATE"`: engine đã chuẩn hóa đúng.
- `missing_fields`: trường `deadline` của AI được đổi thành `due_date`.
- AI luôn gắn `requires_user_confirmation=true` (match-task), `is_draft=true` và `auto_send=false` (draft-reply).
