# FlowOps AI — API Contract (v1.0)

Tài liệu thống nhất giao tiếp giữa **Frontend**, **Backend 2-B (API)**, **Backend 2-A (Database & Workflow)** và **Backend 1 (AI Engine)**.

---

## 1. Quy ước chung

- **Base URL (local):** `http://127.0.0.1:8000`
- **Swagger UI (tài liệu test tự động):** `http://127.0.0.1:8000/docs`
- **Định dạng dữ liệu:** `application/json` (riêng upload ảnh minh chứng dùng `multipart/form-data`).
- **Quy ước đặt tên trường:** `snake_case` xuyên suốt (`case_id`, `task_id`, `due_date`, `uploaded_by`, ...).
- **Định dạng thời gian:** ISO-8601 (`YYYY-MM-DDTHH:MM:SS`, ví dụ `2026-11-26T17:00:00`).
- **Nguyên tắc cốt lõi:**
  1. Một vấn đề được theo dõi xuyên suốt qua một `case_id` duy nhất.
  2. AI Engine **không** tự ghi vào database — chỉ trả về JSON proposal.
  3. Hệ thống chỉ lưu vào database và sinh `case_id` / `task_id` sau khi người dùng review, chỉnh sửa và gửi request xác nhận.
  4. Nếu thiếu căn cứ về deadline, người phụ trách hoặc nguyên nhân, AI trả `null` và ghi tên trường vào `missing_fields` + `warnings` để người dùng xác nhận.

### Vòng đời trạng thái & Enum chuẩn
- **CaseStatus (thứ tự chuyển trạng thái hợp lệ):**
  `OPEN` -> `IN_PROGRESS` -> `PENDING_VERIFICATION` -> `RESOLVED` -> `CLOSED`
- **CasePriority:** `LOW` | `MEDIUM` | `HIGH` | `CRITICAL`
- **TaskStatus:** `TODO` | `IN_PROGRESS` | `DONE` | `BLOCKED`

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
| `422` | `VALIDATION_ERROR` | Thiếu trường bắt buộc, sai kiểu dữ liệu hoặc sai enum |
| `404` | `NOT_FOUND` | Không tìm thấy `case_id`, `task_id` hoặc `evidence_id` |
| `400` | `INVALID_STATE_TRANSITION` | Chuyển trạng thái Case sai thứ tự luồng quy định |
| `400` / `413` | `INVALID_FILE_UPLOAD` | File không thuộc định dạng JPG/PNG/WEBP hoặc vượt dung lượng cho phép |
| `409` | `APPROVAL_REQUIRED` | Yêu cầu đóng Case khi chưa có bằng chứng hoặc chưa xác nhận kết quả |
| `502` / `504` | `AI_PROCESSING_ERROR` | AI Engine trả JSON sai cấu trúc, lỗi kết nối hoặc timeout |

---

## 3. Health Check (`backend/main.py`)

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
*Luồng: Frontend gửi raw text -> Backend 2-B gọi AI Engine (Người 1) -> kiểm tra JSON bằng `schemas/ai.py` -> trả proposal cho người dùng duyệt (chưa ghi DB).*

### `POST /api/ai/extract-case`
Phân tích complaint để đề xuất tạo Case và các Task ban đầu.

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
      "title": "Lỗi đóng gói lô PKG-104",
      "description": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm lỗi đóng gói.",
      "category": "packaging_defect",
      "priority": "HIGH"
    },
    "proposed_tasks": [
      {
        "title": "Kiểm tra máy đóng gói A cho lô PKG-104",
        "assignee": "Lan",
        "due_date": null,
        "action": "CREATE",
        "target_task_id": null
      }
    ],
    "missing_fields": ["due_date"]
  },
  "warnings": [
    "Không có căn cứ về thời hạn (due_date) trong nội dung gốc, vui lòng nhập trước khi duyệt."
  ]
}
```

### `POST /api/ai/extract-tasks`
Trích xuất đề xuất task mới hoặc cập nhật task cũ (P1) từ chat nội bộ, biên bản họp hoặc ghi chú hiện trường.

- **Request:**
```json
{
  "case_id": "CASE-104",
  "source_type": "meeting_transcript",
  "raw_text": "Lan kiểm tra máy A xong trước 17h ngày 26/11 và chụp ảnh đầu hàn nhiệt nhé."
}
```
- **Response (`200`):** Trả về `proposed_tasks` (mỗi phần tử gồm `title`, `assignee`, `due_date`, `action`: `"CREATE"` | `"UPDATE"`, `target_task_id`), `missing_fields` và `warnings`.

### `POST /api/ai/draft-reply`
Tạo tóm tắt kết quả xử lý và bản nháp phản hồi khách hàng dựa trên thông tin đã xác nhận.

- **Request:**
```json
{
  "case_id": "CASE-104"
}
```
- **Response (`200`):**
```json
{
  "success": true,
  "data": {
    "case_id": "CASE-104",
    "resolution_summary": "Đã kiểm tra máy A, căn chỉnh đầu hàn nhiệt và thay thế 10 sản phẩm lỗi thuộc lô PKG-104.",
    "draft_customer_reply": "Kính gửi Quý khách, chúng tôi đã kiểm tra và khắc phục sự cố đóng gói lô PKG-104..."
  },
  "warnings": []
}
```

### `POST /api/ai/similar-cases` *(P1 — triển khai khi P0 ổn định)*
Tìm các Case đã xử lý tương tự trong Operational Memory.

- **Request:**
```json
{
  "query_text": "Khách báo thùng hàng bị hở keo đóng gói ở dây chuyền A"
}
```
- **Response (`200`):** Danh sách các Case tương tự (`case_id`, `title`, `resolution_summary`, `similarity_reason`).

---

## 5. Nhóm Case (`backend/api/cases.py`)
*Luồng: Nhận dữ liệu đã được người dùng duyệt -> gọi Workflow/DB Service (Người 2) -> trả JSON kèm `case_id`.*

### `POST /api/cases`
Tạo và lưu Case chính thức sau khi người dùng duyệt đề xuất AI.

- **Request:**
```json
{
  "title": "Lỗi đóng gói lô PKG-104",
  "description": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm lỗi đóng gói.",
  "category": "packaging_defect",
  "priority": "HIGH",
  "source": {
    "source_type": "complaint",
    "raw_text": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm lỗi đóng gói."
  }
}
```
- **Response (`201`):**
```json
{
  "success": true,
  "data": {
    "case_id": "CASE-104",
    "title": "Lỗi đóng gói lô PKG-104",
    "description": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm lỗi đóng gói.",
    "category": "packaging_defect",
    "priority": "HIGH",
    "status": "OPEN",
    "created_at": "2026-11-25T09:00:00"
  },
  "warnings": []
}
```

### `GET /api/cases`
Lấy danh sách Case cho Case Dashboard.
- **Query params (tùy chọn):** `?status=OPEN&priority=HIGH`
- **Response (`200`):** `{ "success": true, "data": { "items": [ ... ], "total": 1 }, "warnings": [] }`

### `GET /api/cases/{case_id}`
Xem toàn bộ chi tiết 1 Case: thông tin Case, danh sách `tasks`, danh sách `evidences`, `resolution` và lịch sử hoạt động `events`.

### `PATCH /api/cases/{case_id}/status`
Chuyển trạng thái Case (kiểm tra hợp lệ theo luồng `OPEN -> IN_PROGRESS -> PENDING_VERIFICATION -> RESOLVED -> CLOSED`).

- **Request:**
```json
{
  "status": "IN_PROGRESS",
  "actor": "Quản lý xưởng",
  "note": "Đã giao Lan kiểm tra máy A"
}
```
- **Response (`200`):** Trả về `case_id`, `status` mới và `event` lịch sử vừa ghi.

### `POST /api/cases/{case_id}/resolve`
Xác minh bằng chứng, chốt kết quả xử lý, lưu bản phản hồi khách hàng đã duyệt và chuyển trạng thái `RESOLVED` / `CLOSED`.

- **Request:**
```json
{
  "verified_by": "Quản lý xưởng",
  "resolution_summary": "Đã căn chỉnh đầu hàn nhiệt máy A và đổi mới 10 sản phẩm lỗi.",
  "approved_customer_reply": "Kính gửi Quý khách, chúng tôi đã hoàn tất khắc phục...",
  "close_case": true
}
```
- **Response (`200`):** Trả về `case_id`, trạng thái sau khi xác nhận (`RESOLVED` hoặc `CLOSED`) và thông tin resolution đã lưu.

---

## 6. Nhóm Task (`backend/api/tasks.py`)

### `POST /api/tasks`
Tạo Task đã được duyệt (bắt buộc gắn với một `case_id` hợp lệ).

- **Request:**
```json
{
  "case_id": "CASE-104",
  "title": "Kiểm tra máy đóng gói A cho lô PKG-104",
  "description": "Kiểm tra cảm biến và đầu hàn nhiệt",
  "assignee": "Lan",
  "due_date": "2026-11-26T17:00:00"
}
```
- **Response (`201`):**
```json
{
  "success": true,
  "data": {
    "task_id": "TASK-001",
    "case_id": "CASE-104",
    "title": "Kiểm tra máy đóng gói A cho lô PKG-104",
    "description": "Kiểm tra cảm biến và đầu hàn nhiệt",
    "assignee": "Lan",
    "due_date": "2026-11-26T17:00:00",
    "status": "TODO"
  },
  "warnings": []
}
```

### `GET /api/tasks`
Lấy danh sách Task cho Task Board.
- **Query params (tùy chọn):** `?case_id=CASE-104&status=TODO&assignee=Lan`

### `PATCH /api/tasks/{task_id}`
Cập nhật một hoặc nhiều trường (`title`, `description`, `assignee`, `due_date`, `status`).

- **Request:**
```json
{
  "status": "DONE"
}
```
- **Response (`200`):** Trả về `task_id`, `case_id` và thông tin Task sau khi cập nhật.

---

## 7. Nhóm Evidence & Field Update (`backend/api/evidence.py`)

### `POST /api/evidence`
Nhân viên hiện trường gửi ghi chú và upload ảnh minh chứng (thân thiện với điện thoại).

- **Content-Type:** `multipart/form-data`
- **Form fields:**
  - `case_id` (`string`, bắt buộc)
  - `task_id` (`string`, tùy chọn)
  - `uploaded_by` (`string`, bắt buộc)
  - `note` (`string`, tùy chọn)
  - `file` (`file`, bắt buộc — JPG/PNG/WEBP, tối đa 5MB)
- **Response (`201`):**
```json
{
  "success": true,
  "data": {
    "evidence_id": "EVI-001",
    "case_id": "CASE-104",
    "task_id": "TASK-001",
    "uploaded_by": "Lan",
    "note": "Đã căn chỉnh xong đầu hàn nhiệt máy A, chạy thử đạt chuẩn.",
    "file_url": "/uploads/CASE-104_EVI-001.jpg",
    "created_at": "2026-11-26T15:30:00"
  },
  "warnings": []
}
```

### `GET /api/cases/{case_id}/evidence`
Lấy toàn bộ danh sách ảnh và ghi chú bằng chứng thuộc một `case_id`.

---

## 8. Ánh xạ luồng Demo chính (Case #104 — Packaging Defect)

| Bước demo | Endpoint gọi | Kết quả mong đợi |
| :--- | :--- | :--- |
| 1. Nhập complaint lô PKG-104 | `POST /api/ai/extract-case` | Trả proposal Case + đề xuất task cho Lan |
| 2. Duyệt tạo Case & Task | `POST /api/cases` -> `POST /api/tasks` | Sinh `CASE-104` (`OPEN`) và `TASK-001` (`TODO`) |
| 3. Bắt đầu xử lý | `PATCH /api/cases/CASE-104/status` | Chuyển `OPEN` -> `IN_PROGRESS` |
| 4. Hiện trường up ghi chú & ảnh | `POST /api/evidence` -> `PATCH /api/tasks/TASK-001` | Lưu ảnh + note, task -> `DONE`, Case -> `PENDING_VERIFICATION` |
| 5. Tạo bản nháp phản hồi khách | `POST /api/ai/draft-reply` | Trả `resolution_summary` và `draft_customer_reply` |
| 6. Duyệt phản hồi & đóng Case | `POST /api/cases/CASE-104/resolve` | Lưu resolution + reply đã duyệt, Case -> `CLOSED` |
| 7. Tra cứu Operational Memory *(P1)* | `POST /api/ai/similar-cases` | Gợi ý lại `CASE-104` khi nhập complaint tương tự |

---

## 9. Checklist chốt nhanh giữa 3 thành viên (D1)

- [ ] **Người 1 (AI Engine):** Xác nhận tên hàm và output JSON từ `ai/engine.py` khớp với Mục 4 (`proposed_case`, `proposed_tasks`, `missing_fields`, `warnings`, `resolution_summary`, `draft_customer_reply`).
- [ ] **Người 2 (DB & Workflow):** Xác nhận định dạng ID (`"CASE-104"` / `"TASK-001"` hay số nguyên) và danh sách hàm trong `backend/services/` (`case_service.py`, `task_service.py`, `workflow_service.py`, `approval_service.py`).
- [ ] **Người 3 (API & Infra):** Duy trì chuẩn response & error messages theo Mục 2, cập nhật tài liệu ngay nếu có thay đổi schema.