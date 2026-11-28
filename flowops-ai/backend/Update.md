FlowOps AI 
Phần database và business logic cho FlowOps AI, trợ lý quản lý sự cố vận hành trong doanh nghiệp sản xuất nhỏ. 

- D1 — Database: SQLite + SQLAlchemy 2.x; 6 bảng cases, tasks, sources, events, evidence, resolutions; khóa ngoại, ràng buộc và seed Case CASE-104.
- D2 — CRUD: case_service.py, task_service.py; tạo/đọc/liệt kê/cập nhật Case và Task.
- D3 — Traceability: source_service.py, event_service.py, case_detail_service.py; lưu nguồn, audit log và lấy chi tiết Case.
- D4 — Workflow & Approval: workflow_service.py, approval_service.py; kiểm tra chuyển trạng thái, áp dụng dữ liệu sau khi người dùng duyệt.
- D5 — Field Evidence: evidence_service.py; lưu metadata ảnh/ghi chú hiện trường và gắn với Case/Task.
- D6 — Resolution & Memory: resolution_service.py, operational_memory_service.py; xác nhận kết quả, chuyển Case sang RESOLVED, tìm Case tương tự bằng từ khóa (không phải semantic/vector search).

Các service chỉ flush(), không tự commit(); lớp gọi (API) cần commit() khi thành công và rollback() khi có lỗi.

# Environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Tạo Database
python -m backend.db.init_db

# Chạy toàn bộ unit tests
python -m unittest discover -s backend/tests -p "test_*.py" -v
Nếu dùng macOS/Linux, kích hoạt môi trường ảo bằng source .venv/bin/activate.
- File SQLite local: backend/data/flowops.db.
- Dữ liệu mẫu: CASE-104, TASK-001, TASK-002.
- Chạy script khởi tạo trên DB thử nghiệm: phần kiểm tra demo hiện giả định tổng cộng chỉ có một Case, không phù hợp để kiểm chứng DB đã chứa thêm dữ liệu thật.


# Kết quả 24/11/2026
- 117/117 unit tests pass trên bản ZIP được kiểm tra (Python 3.13.5, SQLAlchemy 2.0.50).
- Một lượt smoke test qua các service chạy được: duyệt Case → tạo Task → cập nhật trạng thái → thêm Evidence → xác nhận Resolution → đóng Case → tìm Case tương tự.
backend/main.py, backend/config.py, backend/api/*.py, ai/*.py, frontend/ và .env.example đang trống. Vì vậy chưa thể chạy FastAPI server hoặc demo ứng dụng end-to-end từ frontend. Các phần đó thuộc Backend 2-B / AI / Frontend, cần tích hợp sau.
Trước khi push
1. Dọn đoạn code không thể chạy sau return trong backend/services/approval_service.py (phần kiểm tra priority dư thừa; case_service.py đã validate priority).
2. Xem lại git status và chắc chắn không commit .env, .venv, __pycache__, *.pyc, backend/data/*.db (file DB và cache có trong ZIP nhưng đã được .gitignore liệt kê; nếu từng được Git track, cần untrack riêng).
3. Chạy lại toàn bộ tests; đồng bộ data schema / service signatures với người phụ trách API.
4. Khi bổ sung API và frontend, bổ sung lệnh khởi chạy server vào README; hiện tại chưa có lệnh uvicorn nào chạy được.

# Workflow Case: OPEN → IN_PROGRESS → PENDING_VERIFICATION → RESOLVED → CLOSED.
# Cập nhật tiến độ Backend & Integration (28/11/2026)

**Phạm vi:** Hoàn thiện lộ trình Backend **D4 & D5** và triển khai trọn bộ phần **API / Integration** 
---

## 1. Hoàn thiện & Tối ưu Core Backend (D4 & D5)

- **Bắt lỗi LLM an toàn (`backend/api/ai.py`):** Bọc toàn bộ 6 endpoint `/api/ai/*` để xử lý timeout, sai định dạng JSON/schema và lỗi kết nối; tự động chuyển về chế độ dự phòng (`meta.mode = "fallback"`) kèm thông báo tiếng Việt thân thiện trong `warnings`, không trả lỗi `500` làm gián đoạn thao tác.
- **Sửa phân trang & lọc SQL:**
  - `backend/api/tasks.py`: Tính đúng `total` bằng `query.count()` trước khi `offset`/`limit`.
  - `backend/api/cases.py`: Chuyển bộ lọc `status` và `priority` xuống tầng SQL và đếm đúng `total` bằng `query.count()`.
- **Tăng cường bảo mật Evidence (`backend/api/evidence.py`):** Giới hạn đọc RAM tối đa `5MB + 1 byte` và khóa chặt đường dẫn tải file trong thư mục `uploads/` (`resolve().is_relative_to(upload_root)`) để chặn path traversal.
- **Tài liệu hợp đồng API (`docs/api_contract.md`):** Nâng cấp lên **v2.1**, bổ sung 3 cổng AI mở rộng (`similar-cases`, `match-task`, `analyze-field`) và quy ước `meta` / `fallback`.

---

## 2. Triển khai luồng API / Integration mới (+9 Endpoints)

Nâng tổng số endpoint hệ thống lên **32 endpoints** (23 cũ + 9 mới), giữ nguyên 100% nguyên tắc **Human Approval** (AI không tự ghi vào database).

### A. Safe AI Router & Chống phát sinh phí (`backend/integrations/ai_router.py`)
- Tách cấu hình theo **6 skill chuyên dụng**: `asr_meeting`, `task_routing`, `rag_search`, `web_search`, `readiness_check`, `ai_chat`.
- **Paid API Guard:** Chặn mặc định các model trả phí (như `gpt-4o`, `claude-*`, `o1`/`o3`) ngoài whitelist miễn phí; cắt gọn input vượt ngưỡng ký tự và tự fallback khi gặp lỗi `429`/hết token/timeout.
- Endpoint theo dõi: `GET /api/ai/router/status`.

### B. Audio Upload, ASR & Task Routing (`backend/integrations/asr_adapter.py`, `backend/api/meetings.py`)
- `POST /api/meetings/analyze`: Nhận file âm thanh (`.wav`, `.mp3`, `.m4a`, `.mp4`, tối đa 25MB, kiểm tra magic bytes) hoặc `transcript` + `meeting_date`. Trả về transcript có timestamps, danh sách Case tương tự đã có trong DB, đề xuất Case/Tasks và gắn 3 nhãn routing:
  - `AI_READ_ONLY`
  - `HUMAN_REQUIRED`
  - `NEEDS_CLARIFICATION`
- `POST /api/meetings/classify-tasks`: Skill chuyên dụng phân loại danh sách task theo 3 nhãn trên.

### C. Search/RAG, Web Search, Readiness, Follow-up & AI Chat (`backend/api/operations.py`)
- `POST /api/search/cases`: Tìm kiếm ngân hàng Case lịch sử kèm **Source Traceability** (trả về nguồn trích dẫn).
- `POST /api/tools/web-search`: Skill tìm kiếm ngoài tách biệt (hỗ trợ `mock` / `google_cse` / `amazon_catalog`), mặc định không gọi API trả phí khi chưa có key.
- `GET /api/cases/{case_id}/readiness` & `POST /api/readiness/check`: Chấm điểm sẵn sàng và báo cờ các trường còn thiếu (`sources`, `tasks`, `task.assignee`, `task.due_date`, `evidences`).
- `GET /api/follow-up/tasks`: Lọc task quá hạn (`overdue`), sắp đến hạn (`due_soon`), thiếu deadline và chưa có người phụ trách.
- `POST /api/ai/chat`: Điều phối câu hỏi của người dùng sang đúng skill chuyên dụng (`rag_search`, `readiness_check`, `follow_up`, `web_search`) kèm trích dẫn.

---

## 3. Kết quả kiểm thử (100% PASS)

| Bộ kiểm thử | File test | Kết quả | Ghi chú |
| :--- | :--- | :---: | :--- |
| API Integration (Core + D3/D4/D5) | `backend/tests/test_api_integration.py` | **23/23 PASS** | Phủ fallback LLM, phân trang SQL, chặn path traversal, Field Update E2E |
| New Pipeline Integration (E2E) | `backend/tests/test_new_integration_pipeline.py` | **5/5 PASS** | Phủ upload `.wav`, chặn file giả, 3 nhãn routing, chặn `gpt-4o`, RAG/Readiness/Follow-up/Chat |
| AI Module Unit Tests | `ai/tests/test_ai_suite.py` | **20/20 PASS** | Giữ nguyên ổn định toàn bộ tầng AI |

**Tổng cộng:** **28/28** API Integration tests PASS, **20/20** AI Unit tests PASS.

---

## 4. Điểm cắm nóng (Integration Hooks) cho đồng đội

Các adapter đã được thiết kế tự động nhận diện module thật khi merge code:

1. **(AI / Whisper ASR):** Expose hàm `transcribe_audio(audio_path, meeting_date=...)` trong `ai/asr.py` trả về `{"transcript": "...", "segments": [...]}` -> `asr_adapter.py` tự động chuyển sang Whisper thật.
2. **(Backend / SQL / RAG):**
   - `backend/services/rag_service.py` -> hàm `search_similar_cases(db, query, top_k=...)`
   - `backend/services/readiness_service.py` -> hàm `check_case_readiness(db, case_id=...)`
   - `backend/services/followup_service.py` -> hàm `get_followup_tasks(db, due_within_days=..., reference_date=...)`
   -> `operations.py` tự động gọi thẳng service thật.
3. **Frontend:** Gửi port đang chạy (vd `:5173`, `:3000`, `:8501`) để mở sẵn trong `CORS_ORIGINS` trước khi ghép.

---

## 5. Danh sách file thay đổi (11 files)

**Modified (6):**
- `flowops-ai/backend/api/ai.py`
- `flowops-ai/backend/api/cases.py`
- `flowops-ai/backend/api/tasks.py`
- `flowops-ai/backend/main.py`
- `flowops-ai/backend/tests/test_api_integration.py`
- `flowops-ai/docs/api_contract.md`

**Added (5):**
- `flowops-ai/backend/api/meetings.py`
- `flowops-ai/backend/api/operations.py`
- `flowops-ai/backend/integrations/ai_router.py`
- `flowops-ai/backend/integrations/asr_adapter.py`
- `flowops-ai/backend/tests/test_new_integration_pipeline.py`