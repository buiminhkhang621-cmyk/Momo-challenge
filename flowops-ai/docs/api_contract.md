# FlowOps AI — API Contract (v2.1)

Tài liệu thống nhất giao tiếp giữa **Frontend**, **Backend 2-B (API)**, **Backend 2-A (Database & Workflow)** và **Backend 1 (AI Engine)**.

---

## 1. Quy ước chung

- **Base URL (local):** `http://127.0.0.1:8000`
- **Swagger UI (tài liệu test tự động):** `http://127.0.0.1:8000/docs`
- **Định dạng dữ liệu:** `application/json` (riêng upload ảnh minh chứng dùng `multipart/form-data`).
- **Quy ước đặt tên trường:** `snake_case` xuyên suốt (`case_id`, `task_id`, `due_date`, `uploaded_by`, ...).
- **Định dạng ngày & thời gian:**
  - `due_date`: `YYYY-MM-DD` (Python `datetime.date`).
  - `created_at`, `updated_at`, `timestamp`: ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`).
- **Nguyên tắc cốt lõi:**
  1. Một vấn đề được theo dõi xuyên suốt qua một `case_id` duy nhất do hệ thống sinh (`CASE-...`).
  2. AI Engine **không** tự ghi vào database — chỉ trả về JSON proposal.
  3. Hệ thống chỉ ghi vào database sau khi người dùng review và gửi request duyệt (`/api/cases/approve` hoặc `/api/cases/{case_id}/tasks/approve`).
  4. Nếu thiếu căn cứ về deadline, người phụ trách, AI trả `null` và ghi tên trường vào `missing_fields` + `warnings`.
  5. Đổi trạng thái Case/Task bắt buộc qua `workflow_service` với state machine nghiêm ngặt; không sửa trạng thái tùy tiện.

### Vòng đời trạng thái & Enum chuẩn
- **CaseStatus (thứ tự chuyển trạng thái hợp lệ):**
  `OPEN` -> `IN_PROGRESS` -> `PENDING_VERIFICATION` -> `RESOLVED` -> `CLOSED`
- **CasePriority:** `LOW` | `MEDIUM` | `HIGH` | `CRITICAL`
- **TaskStatus:** `TODO` | `IN_PROGRESS` | `DONE` (không dùng `BLOCKED` trong DB)
- **SourceType:** `COMPLAINT` | `CHAT` | `MEETING` | `FIELD_NOTE` | `OTHER`

---

## 2. Khuôn JSON Response & Mã lỗi thống nhất

### Response thành công
```json
{
  "success": true,
  "data": {},
  "warnings": []
}
```

### Response lỗi / Validation
```json
{
  "success": false,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Mô tả lỗi dễ hiểu để Frontend hiển thị",
    "details": [
      {
        "field": "tên_trường",
        "issue": "lý do lỗi cụ thể"
      }
    ]
  }
}
```

### Bảng mã lỗi chuẩn
| HTTP Status | `error.code` | Khi nào trả về |
| :--- | :--- | :--- |
| `422` | `VALIDATION_ERROR` | Pydantic validation: thiếu trường bắt buộc, sai kiểu dữ liệu |
| `400` | `VALIDATION_ERROR` | Business logic validation từ Service (thiếu title, actor rỗng,...) |
| `404` | `NOT_FOUND` | Không tìm thấy `case_id`, `task_id` hoặc `evidence_id` |
| `400` | `INVALID_STATE_TRANSITION` | Chuyển trạng thái sai quy tắc state machine |
| `409` | `CONFLICT` | Trùng trạng thái hoặc vi phạm ràng buộc nghiệp vụ |
| `500` | `INTERNAL_SERVER_ERROR` | Lỗi máy chủ không dự kiến (thông báo an toàn, không lộ SQL/path) |

---

## 3. Health Check

### `GET /health`
- **Response (`200`):**
```json
{
  "success": true,
  "data": {
    "status": "ok",
    "service": "FlowOps AI API"
  },
  "warnings": []
}
```

---

## 4. Nhóm AI Proposal (`backend/api/ai.py`)
*Luồng: Frontend gửi raw text -> AI Adapter/Engine trích xuất proposal JSON -> Trả frontend review (KHÔNG ghi DB).*

### `POST /api/ai/extract-case`
- **Request:**
```json
{
  "source_type": "complaint",
  "raw_text": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm bị lỗi đóng gói."
}
```
- **Response (`200`):**
```json
{
  "success": true,
  "data": {
    "proposed_case": {
      "title": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm bị lỗi đóng gói.",
      "description": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm bị lỗi đóng gói.",
      "category": "PACKAGING_DEFECT",
      "priority": "HIGH"
    },
    "proposed_tasks": [
      {
        "title": "Kiểm tra và xác minh hiện trường: Khách hàng phản ánh lô PKG-104...",
        "assignee": "Lan",
        "due_date": null,
        "action": "CREATE"
      }
    ],
    "missing_fields": ["due_date"],
    "warnings": [
      "Chế độ Mock AI: Đề xuất chưa ghi vào cơ sở dữ liệu. Vui lòng kiểm tra và duyệt thông tin trước khi tạo Case.",
      "Không có căn cứ về thời hạn (due_date) trong nội dung gốc, vui lòng nhập trước khi duyệt."
    ]
  },
  "warnings": [...]
}
```

### `POST /api/ai/extract-tasks`
- **Request:**
```json
{
  "case_id": "CASE-104",
  "source_type": "meeting_transcript",
  "raw_text": "Lan kiểm tra máy A xong trước ngày 2026-11-26 và chụp ảnh đầu hàn nhiệt nhé."
}
```
- **Response (`200`):** Trả về `AIExtractTasksProposal` chứa `proposed_tasks`, `missing_fields`, `warnings`.

### `POST /api/ai/draft-reply`
- **Request:** `{"case_id": "CASE-104"}`
- **Response (`200`):** Trả về `resolution_summary` và `draft_customer_reply`.
### `POST /api/ai/similar-cases` *(P1 — Tìm Case tương tự)*
- **Request:**
```json
{
  "query_text": "Lô hàng bị rách thùng carton ở máy đóng gói dây chuyền A"
}
```
- **Response (`200`):** Trả về `data.query_text`, `data.similar_cases` (đọc từ các Case `RESOLVED`/`CLOSED` trong DB, không tự ghi DB), kèm `warnings` và `meta`.

### `POST /api/ai/match-task` *(P1 — Đối chiếu cập nhật với Task hiện có)*
- **Request:**
```json
{
  "case_id": "CASE-104",
  "update_text": "Đã kiểm tra xong máy dán mép và thay cuộn nhiệt mới"
}
```
- **Response (`200`):** Trả về kết quả đối chiếu (`action`, `target_task_id`, `confidence`, `reason`) để tránh tạo trùng Task. Trả `404 NOT_FOUND` nếu `case_id` không tồn tại.

### `POST /api/ai/analyze-field` *(D5 — Phân tích ghi chú hiện trường trước khi gửi minh chứng)*
- **Request:**
```json
{
  "case_id": "CASE-104",
  "task_id": "TASK-101",
  "note": "Đã thay cảm biến nhiệt, chạy thử 30 phút ổn định",
  "has_image_evidence": true
}
```
- **Response (`200`):** Trả về phân tích ghi chú hiện trường và cảnh báo nếu thiếu ảnh minh chứng (`has_image_evidence: false`).

> **Quy ước `meta` & Xử lý lỗi LLM (áp dụng cho toàn bộ `/api/ai/*`):**
> - Mỗi response AI trả kèm trường `meta.mode`: `"mock"` (mặc định khi test), `"gemini"` (AI thật), hoặc `"fallback"` (khi LLM timeout, sai JSON hoặc lỗi kết nối).
> - Khi chuyển sang `"fallback"`, API vẫn trả `HTTP 200` với đề xuất dự phòng an toàn và ghi rõ cảnh báo tiếng Việt thân thiện trong `warnings`, không trả lỗi `500` làm gián đoạn thao tác người dùng.

---

## 5. Nhóm Case & Approval (`backend/api/cases.py`)

### `POST /api/cases/approve` *(P0 — Atomic create sau khi duyệt AI)*
Tạo Case, Tasks, Source và ghi các Events tương ứng trong **một database transaction duy nhất**.

- **Request:**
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
- **Response (`201`):**
```json
{
  "success": true,
  "data": {
    "case": {
      "case_id": "CASE-f2730623...",
      "title": "Lỗi đóng gói lô PKG-104",
      "description": "Khách phản ánh 10 sản phẩm lỗi",
      "category": "PACKAGING_DEFECT",
      "priority": "HIGH",
      "status": "OPEN",
      "created_at": "2026-11-25T11:45:00Z"
    },
    "tasks": [
      {
        "task_id": "TASK-c1b75932...",
        "case_id": "CASE-f2730623...",
        "title": "Kiểm tra máy đóng gói A",
        "description": "Kiểm tra thanh nhiệt",
        "assignee": "Lan",
        "due_date": "2026-11-27",
        "status": "TODO"
      }
    ],
    "source": {
      "source_id": "SRC-...",
      "case_id": "CASE-...",
      "source_type": "COMPLAINT",
      "content": "Lô PKG-104 có 10 sản phẩm bị lỗi đóng gói."
    },
    "source_id": "SRC-...",
    "events": [...]
  },
  "warnings": []
}
```

### `POST /api/cases/{case_id}/tasks/approve` *(P0 — Thêm task đã duyệt vào Case)*
- **Request:**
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
- **Response (`201`):** Trả về `case`, `tasks` mới thêm, `source`, `events`.

### `POST /api/cases` *(Manual Case create)*
Tạo Case thủ công không qua luồng AI proposal.
- **Response (`201`):** Trả về Case vừa tạo.

### `GET /api/cases`
Danh sách Case. Query params: `?status=OPEN&priority=HIGH&limit=50&offset=0`.

### `GET /api/cases/{case_id}`
Chi tiết Case: `case`, `tasks`, `sources`, `evidences` (có `file_url` an toàn), `events`, `resolution`.

### `PATCH /api/cases/{case_id}`
Cập nhật thông tin Case (`title`, `description`, `category`, `priority`).

### `PATCH /api/cases/{case_id}/status`
Chuyển trạng thái Case theo luồng: `OPEN -> IN_PROGRESS -> PENDING_VERIFICATION -> RESOLVED -> CLOSED`.
- Để chuyển sang `CLOSED`, bắt buộc `closure_confirmed: true`.
- **Request:**
```json
{
  "status": "IN_PROGRESS",
  "actor": "Quản lý xưởng",
  "closure_confirmed": false
}
```

### `POST /api/cases/{case_id}/resolve`
Xác minh bằng chứng, chốt kết quả và chuyển sang `RESOLVED`.
- Mặc định `close_case: false` (bước đóng Case cần xác nhận riêng của người dùng qua status CLOSED).
- **Request:**
```json
{
  "verified_by": "Quản lý xưởng",
  "resolution_summary": "Đã sửa máy và thay thế 10 sản phẩm.",
  "approved_customer_reply": "Kính gửi Quý khách...",
  "close_case": false
}
```

---

## 6. Nhóm Task (`backend/api/tasks.py`)

### `POST /api/tasks`
Tạo Task thủ công thuộc Case (`case_id` hợp lệ).
- **Request:**
```json
{
  "case_id": "CASE-104",
  "title": "Kiểm tra máy đóng gói A",
  "description": "Kiểm tra cảm biến và đầu hàn nhiệt",
  "assignee": "Lan",
  "due_date": "2026-11-26"
}
```
- **Response (`201`):** Trả về thông tin Task với `status: "TODO"`.

### `GET /api/tasks`
Lấy danh sách Task. Query params: `?case_id=...&status=TODO&assignee=Lan&limit=50&offset=0`.

### `PATCH /api/tasks/{task_id}`
Cập nhật thông tin Task (`title`, `description`, `assignee`, `due_date`). Không cho sửa `status` ở đây.

### `PATCH /api/tasks/{task_id}/status`
Chuyển trạng thái Task (`TODO -> IN_PROGRESS -> DONE`).
- **Request:**
```json
{
  "status": "IN_PROGRESS",
  "actor": "Lan"
}
```

---

## 7. Nhóm Evidence (`backend/api/evidence.py`)

### `POST /api/cases/{case_id}/evidence` & `POST /api/evidence`
Gửi ghi chú và/hoặc tải ảnh minh chứng từ hiện trường.
- **Content-Type:** `multipart/form-data`
- **Form fields:**
  - `uploaded_by`: bắt buộc (chuỗi không rỗng, tối đa 120 ký tự)
  - `task_id`: tùy chọn (phải thuộc `case_id`)
  - `note`: tùy chọn (chuỗi ghi chú)
  - `file`: tùy chọn (file ảnh JPG, PNG, WEBP, tối đa 5MB)
  - *(Phải có ít nhất một trong `note` hoặc `file`)*
- **Response (`201`):**
```json
{
  "success": true,
  "data": {
    "evidence_id": "EVD-...",
    "case_id": "CASE-104",
    "task_id": "TASK-001",
    "uploaded_by": "Lan",
    "note": "Đã thay thế cảm biến và chạy thử đạt chuẩn.",
    "file_url": "/api/evidence/file/EVD-...",
    "created_at": "2026-11-25T11:45:00Z"
  },
  "warnings": []
}
```

### `GET /api/cases/{case_id}/evidence`
Lấy danh sách bằng chứng gắn với Case.

### `GET /api/evidence/file/{evidence_id}`
Truy cập file ảnh minh chứng an toàn (ngăn path traversal, không trả đường dẫn filesystem nội bộ).
