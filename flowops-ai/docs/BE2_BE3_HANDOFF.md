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
