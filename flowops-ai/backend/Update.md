FlowOps AI 
Phần database và business logic cho FlowOps AI, trợ lý quản lý sự cố vận hành trong doanh nghiệp sản xuất nhỏ. 

- D1 — Database: SQLite + SQLAlchemy 2.x; 6 bảng cases, tasks, sources, events, evidence, resolutions; khóa ngoại, ràng buộc và seed Case CASE-104.
- D2 — CRUD: case_service.py, task_service.py; tạo/đọc/liệt kê/cập nhật Case và Task.
- D3 — Traceability: source_service.py, event_service.py, case_detail_service.py; lưu nguồn, audit log và lấy chi tiết Case.
- D4 — Workflow & Approval: workflow_service.py, approval_service.py; kiểm tra chuyển trạng thái, áp dụng dữ liệu sau khi người dùng duyệt.
- D5 — Field Evidence: evidence_service.py; lưu metadata ảnh/ghi chú hiện trường và gắn với Case/Task.
- D6 — Resolution & Memory: resolution_service.py, operational_memory_service.py; xác nhận kết quả, chuyển Case sang RESOLVED, tìm Case tương tự bằng từ khóa (không phải semantic/vector search).
Các service chỉ flush(), không tự commit(); lớp gọi (API) cần commit() khi thành công và rollback() khi có lỗi.


python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Tạo 6 bảng + seed dữ liệu mẫu (dùng cho database local mới)
python -m backend.db.init_db

# Chạy toàn bộ unit tests
python -m unittest discover -s backend/tests -p "test_*.py" -v
Nếu dùng macOS/Linux, kích hoạt môi trường ảo bằng source .venv/bin/activate.
- File SQLite local: backend/data/flowops.db.
- Dữ liệu mẫu: CASE-104, TASK-001, TASK-002.
- Chạy script khởi tạo trên DB thử nghiệm: phần kiểm tra demo hiện giả định tổng cộng chỉ có một Case, không phù hợp để kiểm chứng DB đã chứa thêm dữ liệu thật.
Kết quả review (24/11/2026)
- 117/117 unit tests pass trên bản ZIP được kiểm tra (Python 3.13.5, SQLAlchemy 2.0.50).
- Một lượt smoke test qua các service chạy được: duyệt Case → tạo Task → cập nhật trạng thái → thêm Evidence → xác nhận Resolution → đóng Case → tìm Case tương tự.
- Chưa có test tích hợp D7 được lưu thành file trong repo (test_integration_services.py). Cần bổ sung trước khi đánh dấu D7 hoàn tất.
Phần chưa có trong bản repo này
backend/main.py, backend/config.py, backend/api/*.py, ai/*.py, frontend/ và .env.example đang trống. Vì vậy chưa thể chạy FastAPI server hoặc demo ứng dụng end-to-end từ frontend. Các phần đó thuộc Backend 2-B / AI / Frontend, cần tích hợp sau.
Trước khi push
1. Dọn đoạn code không thể chạy sau return trong backend/services/approval_service.py (phần kiểm tra priority dư thừa; case_service.py đã validate priority).
2. Xem lại git status và chắc chắn không commit .env, .venv, __pycache__, *.pyc, backend/data/*.db (file DB và cache có trong ZIP nhưng đã được .gitignore liệt kê; nếu từng được Git track, cần untrack riêng).
3. Chạy lại toàn bộ tests; đồng bộ data schema / service signatures với người phụ trách API.
4. Khi bổ sung API và frontend, bổ sung lệnh khởi chạy server vào README; hiện tại chưa có lệnh uvicorn nào chạy được.
Workflow Case: OPEN → IN_PROGRESS → PENDING_VERIFICATION → RESOLVED → CLOSED.