# FlowOps AI — Handoff Document (BE2-A ↔ BE2-B / BE3)

**Ngày cập nhật:** 25/11/2026  
**Trạng thái:** Hoàn thành P0 Integration  
**Kết quả kiểm thử:** 149/149 tests PASS (132 service tests gốc + 17 HTTP integration tests)

---

## 1. Danh sách Endpoints đã hoạt động

| Method | Endpoint | Mô tả | Trạng thái |
|---|---|---|---|
| GET | `/health` | Kiểm tra trạng thái hoạt động của dịch vụ | PASS |
| POST | `/api/cases` | Tạo Case thủ công (giữ nguyên tương thích cũ) | PASS |
| GET | `/api/cases` | Liệt kê danh sách Cases (hỗ trợ filter `status`, `priority`) | PASS |
| GET | `/api/cases/{case_id}` | Xem chi tiết Case, Tasks, Sources, Evidences, Resolution, Events | PASS |
| PATCH | `/api/cases/{case_id}` | Cập nhật thông tin Case (`title`, `description`, `category`, `priority`) | PASS |
| PATCH | `/api/cases/{case_id}/status` | Chuyển trạng thái Case qua `workflow_service` (`OPEN` -> `IN_PROGRESS` -> `PENDING_VERIFICATION` -> `RESOLVED` -> `CLOSED`) | PASS |
| POST | `/api/cases/{case_id}/resolve` | Xác minh và resolve Case; mặc định `close_case: false` | PASS |
| **POST** | **`/api/cases/approve`** | **Duyệt đề xuất AI: tạo Case + Tasks + Source + Events trong 1 transaction duy nhất** | **PASS** |
| **POST** | **`/api/cases/{case_id}/tasks/approve`** | **Duyệt thêm Tasks từ biên bản họp/chat vào Case hiện hữu** | **PASS** |
| POST | `/api/tasks` | Tạo Task thủ công gắn với Case (ghi event `TASK_CREATED`) | PASS |
| GET | `/api/tasks` | Liệt kê Tasks theo `case_id`, `status`, `assignee` | PASS |
| PATCH | `/api/tasks/{task_id}` | Cập nhật trường Task (`title`, `description`, `assignee`, `due_date`) | PASS |
| PATCH | `/api/tasks/{task_id}/status` | Chuyển trạng thái Task qua `workflow_service` (`TODO` -> `IN_PROGRESS` -> `DONE`) | PASS |
| POST | `/api/cases/{case_id}/evidence` | Upload ảnh minh chứng (JPG/PNG/WEBP, tối đa 5MB) và/hoặc ghi chú hiện trường | PASS |
| POST | `/api/evidence` | Route legacy tương thích cho upload evidence qua form data | PASS |
| GET | `/api/cases/{case_id}/evidence` | Lấy danh sách bằng chứng kèm URL truy xuất an toàn | PASS |
| GET | `/api/evidence/file/{evidence_id}` | Truy xuất file ảnh an toàn, ngăn path traversal | PASS |
| POST | `/api/ai/extract-case` | Mock AI Adapter: trích xuất đề xuất Case & Task (không ghi DB) | PASS |
| POST | `/api/ai/extract-tasks` | Mock AI Adapter: trích xuất đề xuất Tasks bổ sung (không ghi DB) | PASS |
| POST | `/api/ai/draft-reply` | Mock AI Adapter: dự thảo tóm tắt và phản hồi khách hàng | PASS |

---

## 2. Sample Payloads

### 2.1 Atomic Case Approval (`POST /api/cases/approve`)
```json
{
  "actor": "Quản lý xưởng",
  "reviewed_case": {
    "title": "Lỗi đóng gói lô PKG-104",
    "description": "Khách phản ánh 10 sản phẩm lỗi",
    "category": "PACKAGING_DEFECT",
    "priority": "HIGH"
  },
  "reviewed_tasks": [
    {
      "title": "Kiểm tra máy đóng gói A",
      "description": "Kiểm tra thanh nhiệt",
      "assignee": "Lan",
      "due_date": "2026-11-27"
    }
  ],
  "source_type": "COMPLAINT",
  "source_content": "Lô PKG-104 có 10 sản phẩm bị lỗi đóng gói."
}
```

### 2.2 Task Approval to Existing Case (`POST /api/cases/{case_id}/tasks/approve`)
```json
{
  "actor": "Quản lý xưởng",
  "source_type": "MEETING",
  "source_content": "Lan kiểm tra máy A, Huy kiểm định 10 sản phẩm.",
  "reviewed_tasks": [
    {
      "title": "Kiểm định 10 sản phẩm",
      "description": null,
      "assignee": "Huy",
      "due_date": null
    }
  ]
}
```

### 2.3 Evidence Upload (`POST /api/cases/{case_id}/evidence`)
- `multipart/form-data`:
  - `uploaded_by`: "Lan"
  - `task_id`: "TASK-..." (optional)
  - `note`: "Đã căn chỉnh xong đầu hàn nhiệt máy A."
  - `file`: (binary file JPEG/PNG/WEBP <= 5MB)

---

## 3. Lệnh Setup & Chạy Kiểm Thử

```powershell
# Chạy toàn bộ test suite (149 tests)
python -m unittest discover -s flowops-ai/backend/tests -p "test_*.py" -v

# Chạy riêng integration test suite
python -m unittest flowops-ai/backend/tests/test_api_integration.py -v

# Khởi chạy server local
python -m uvicorn backend.main:app --reload --app-dir flowops-ai
```

---

## 4. Limitations & Kế hoạch P1

- **P0 Scope:** Tập trung bảo toàn toàn vẹn dữ liệu, kiểm soát transaction atomic, audit events và state machine.
- **P1 Roadmap:**
  - Kết nối mô hình AI thật từ `ai/` khi BE1 sẵn sàng (hiện tại `backend/integrations/mock_ai.py` phục vụ mock schema-compliant).
  - Hoàn thiện semantic search bằng vector store trong `operational_memory_service`.
  - Phân trang query COUNT và filter SQL cho Case Dashboard với lượng dữ liệu lớn.

**Ngày cập nhật:** 26/11/2026  
**Trạng thái:** Hoàn thành P0 Integration & Nối AI Engine thật (P1 — AI Integration)  
**Kết quả kiểm thử:**
- HTTP API Integration Tests (`test_api_integration.py`, chế độ `AI_MODE=mock`): **17/17 PASS**
- AI Engine Unit Tests (`ai/tests`): **20/20 PASS**
- AI Benchmark với Gemini thật (`gemini-3.5-flash-lite`, `python -m ai.evaluation`): **24/30 PASS**, **0 hallucination**, tốc độ TB **~3.92s/câu**
- *Lưu ý:* Bộ test tổng Backend (162 tests) hiện có 1 case lỗi ở `backend/tests/test_rag_corpus.py` (`AssertionError: 2 != 1`), đang chờ BE2-A rà soát.

---

## 1. Danh sách Endpoints đã hoạt động

| Method | Endpoint | Mô tả | Trạng thái |
|---|---|---|---|
| GET | `/health` | Kiểm tra trạng thái hoạt động của dịch vụ | PASS |
| POST | `/api/cases` | Tạo Case thủ công (giữ nguyên tương thích cũ) | PASS |
| GET | `/api/cases` | Liệt kê danh sách Cases (hỗ trợ filter `status`, `priority`) | PASS |
| GET | `/api/cases/{case_id}` | Xem chi tiết Case, Tasks, Sources, Evidences, Resolution, Events | PASS |
| PATCH | `/api/cases/{case_id}` | Cập nhật thông tin Case (`title`, `description`, `category`, `priority`) | PASS |
| PATCH | `/api/cases/{case_id}/status` | Chuyển trạng thái Case qua `workflow_service` (`OPEN` -> `IN_PROGRESS` -> `PENDING_VERIFICATION` -> `RESOLVED` -> `CLOSED`) | PASS |
| POST | `/api/cases/{case_id}/resolve` | Xác minh và resolve Case; mặc định `close_case: false` | PASS |
| **POST** | **`/api/cases/approve`** | **Duyệt đề xuất AI: tạo Case + Tasks + Source + Events trong 1 transaction duy nhất** | **PASS** |
| **POST** | **`/api/cases/{case_id}/tasks/approve`** | **Duyệt thêm Tasks từ biên bản họp/chat vào Case hiện hữu** | **PASS** |
| POST | `/api/tasks` | Tạo Task thủ công gắn với Case (ghi event `TASK_CREATED`) | PASS |
| GET | `/api/tasks` | Liệt kê Tasks theo `case_id`, `status`, `assignee` | PASS |
| PATCH | `/api/tasks/{task_id}` | Cập nhật trường Task (`title`, `description`, `assignee`, `due_date`) | PASS |
| PATCH | `/api/tasks/{task_id}/status` | Chuyển trạng thái Task qua `workflow_service` (`TODO` -> `IN_PROGRESS` -> `DONE`) | PASS |
| POST | `/api/cases/{case_id}/evidence` | Upload ảnh minh chứng (JPG/PNG/WEBP, tối đa 5MB) và/hoặc ghi chú hiện trường | PASS |
| POST | `/api/evidence` | Route legacy tương thích cho upload evidence qua form data | PASS |
| GET | `/api/cases/{case_id}/evidence` | Lấy danh sách bằng chứng kèm URL truy xuất an toàn | PASS |
| GET | `/api/evidence/file/{evidence_id}` | Truy xuất file ảnh an toàn, ngăn path traversal | PASS |
| **POST** | **`/api/ai/extract-case`** | **AI Engine (`mock`/`gemini`): trích xuất đề xuất Case & Task (không ghi DB)** | **PASS** |
| **POST** | **`/api/ai/extract-tasks`** | **AI Engine (`mock`/`gemini`): trích xuất đề xuất Tasks bổ sung (không ghi DB)** | **PASS** |
| **POST** | **`/api/ai/draft-reply`** | **AI Engine (`mock`/`gemini`): đọc lịch sử Case từ DB (chỉ đọc) và dự thảo phản hồi khách hàng** | **PASS** |
| **POST** | **`/api/ai/similar-cases`** | **AI Engine (`mock`/`gemini`): tìm Case tương tự từ các Case `RESOLVED`/`CLOSED` trong DB** | **PASS** |
| **POST** | **`/api/ai/match-task`** | **AI Engine (P1): đối chiếu tin nhắn cập nhật với danh sách Task hiện có của Case để chống trùng việc** | **PASS** |
| **POST** | **`/api/ai/analyze-field`** | **AI Engine (P1): phân tích ghi chú kỹ thuật viên hiện trường kèm trạng thái ảnh minh chứng** | **PASS** |

---

## 2. Sample Payloads

### 2.1 Atomic Case Approval (`POST /api/cases/approve`)
```json
{
  "actor": "Quản lý xưởng",
  "reviewed_case": {
    "title": "Lỗi đóng gói lô PKG-104",
    "description": "Khách phản ánh 10 sản phẩm lỗi",
    "category": "PACKAGING_DEFECT",
    "priority": "HIGH"
  },
  "reviewed_tasks": [
    {
      "title": "Kiểm tra máy đóng gói A",
      "description": "Kiểm tra thanh nhiệt",
      "assignee": "Lan",
      "due_date": "2026-11-27"
    }
  ],
  "source_type": "COMPLAINT",
  "source_content": "Lô PKG-104 có 10 sản phẩm bị lỗi đóng gói."
}### 2.2 Task Approval to Existing Case (`POST /api/cases/{case_id}/tasks/approve`)
```json
{
  "actor": "Quản lý xưởng",
  "source_type": "MEETING",
  "source_content": "Lan kiểm tra máy A, Huy kiểm định 10 sản phẩm.",
  "reviewed_tasks": [
    {
      "title": "Kiểm định 10 sản phẩm",
      "description": null,
      "assignee": "Huy",
      "due_date": null
    }
  ]
}
```

### 2.3 Evidence Upload (`POST /api/cases/{case_id}/evidence`)
- `multipart/form-data`:
  - `uploaded_by`: "Lan"
  - `task_id`: "TASK-..." (optional)
  - `note`: "Đã căn chỉnh xong đầu hàn nhiệt máy A."
  - `file`: (binary file JPEG/PNG/WEBP <= 5MB)

### 2.4 Similar Cases Lookup (`POST /api/ai/similar-cases`)
```json
{
  "query_text": "Lô hàng bị rách thùng carton ở máy đóng gói dây chuyền A"
}
```

### 2.5 Match Field Update to Existing Task (`POST /api/ai/match-task`)
```json
{
  "case_id": "CASE-104",
  "update_text": "Đã kiểm tra xong máy dán mép và thay cuộn nhiệt mới"
}
```
*(Trả về `404 NOT_FOUND` chuẩn JSON nếu `case_id` không tồn tại trong DB.)*

### 2.6 Analyze Field Note (`POST /api/ai/analyze-field`)
```json
{
  "case_id": "CASE-104",
  "task_id": "TASK-101",
  "note": "Đã thay cảm biến nhiệt, chạy thử 30 phút ổn định",
  "has_image_evidence": true
}
```

---

## 3. Lệnh Setup & Chạy Kiểm Thử

### 3.1 Cấu hình chế độ AI (`flowops-ai/.env`)
- Copy `flowops-ai/.env.example` thành `flowops-ai/.env` (tuyệt đối không commit file `.env`).
- **Chạy test tự động / dev không cần key:** đặt `AI_MODE=mock` (mặc định; các endpoint trả `meta.mode = "mock"`).
- **Chạy demo với Gemini thật:** đặt `AI_MODE=gemini`, điền `GEMINI_API_KEY` và chọn `GEMINI_MODEL=gemini-3.5-flash-lite` (fallback `gemini-2.5-flash`), sau đó khởi động lại `uvicorn`.

### 3.2 Lệnh chạy server và kiểm thử
```powershell
# Cài thư viện (trong thư mục flowops-ai)
pip install -r requirements.txt

# Chạy integration test suite (đảm bảo AI_MODE=mock trong .env)
python -m unittest flowops-ai/backend/tests/test_api_integration.py -v

# Chạy unit test module AI (20 tests, không gọi mạng)
python -m unittest discover -s flowops-ai/ai/tests -p "test_*.py" -v

# Chạy toàn bộ test suite Backend
python -m unittest discover -s flowops-ai/backend/tests -p "test_*.py" -v

# Khởi chạy server local
python -m uvicorn backend.main:app --reload --app-dir flowops-ai
```

---

## 4. Limitations & Kế hoạch P1

- **P0 Scope (Hoàn thành):** Bảo toàn toàn vẹn dữ liệu, kiểm soát transaction atomic, audit events và state machine.
- **P1 Roadmap:**
  - **[Đã hoàn thành]** Kết nối `FlowOpsAIEngine` thật từ `ai/` vào `backend/api/ai.py` (hỗ trợ chuyển đổi `mock`/`gemini`, chỉ đọc DB cho `/draft-reply`, `/similar-cases`, `/match-task`, không tự ghi DB).
  - Tinh chỉnh prompt `ai/prompts/*.json` (BE1) dựa trên 6/30 case lệch phân loại/từ khóa trong `ai/tests/evaluation_results.csv`.
  - Xử lý lỗi `test_rag_corpus.py` (`AssertionError: 2 != 1`) và hoàn thiện semantic search bằng vector store trong `operational_memory_service`.
  - Phân trang query COUNT và filter SQL cho Case Dashboard với lượng dữ liệu lớn.