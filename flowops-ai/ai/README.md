# FlowOps AI - Hướng dẫn sử dụng và kết nối module AI (thư mục ai/)

Tài liệu cho mọi thành viên, kể cả người chưa từng dùng AI/Gemini.

## 1. Module AI làm được gì

AI là "bộ não đề xuất". Mọi hàm chỉ trả về JSON đề xuất. AI KHÔNG ghi database, KHÔNG tự đổi trạng thái Case/Task, KHÔNG tự gửi email. Con người duyệt rồi Backend mới ghi.

| Mã | Tính năng | Hàm chính | Đầu vào | Đầu ra chính |
|----|-----------|-----------|---------|--------------|
| D2 | Hiểu phản ánh sự cố | extract_case, validate_case | Văn bản complaint | Case JSON: category, priority, mã lô, số lượng, deadline, missing_information |
| D3 | Tách công việc | extract_tasks, normalize_deadlines | Chat / biên bản họp | Danh sách task: assignee, due_date, source_excerpt, unresolved_fields |
| D4 | Đối chiếu cập nhật, chống trùng | match_existing_task | Tin nhắn cập nhật + task của Case | NEW_TASK / UPDATE_EXISTING_TASK / POSSIBLE_DUPLICATE / UNCLEAR, has_conflict |
| D5 | Hiểu ghi chú hiện trường | analyze_field_update, summarize_evidence | Ghi chú kỹ thuật viên | Việc đã làm, thiết bị, số lượng test, verification_required |
| D6 | Tổng kết + email nháp | generate_resolution_summary, draft_customer_reply | Lịch sử Case | Tổng kết chỉ từ dữ kiện đã xác minh, email nháp (is_draft=true, auto_send=false) |
| D6 | Case tương tự | find_similar_cases | Mô tả sự cố + Case đã đóng | Top Case theo từ khóa (không phải vector search) |
| D7 | Kiểm thử | ai/evaluation.py, ai/tests/ | 30 test case | Điểm từng nhóm, số ca hallucination, CSV |

Chống bịa thông tin (hallucination guard): assignee, mã lô, số lượng, trích dẫn phải xuất hiện đúng trong văn bản gốc, nếu không sẽ bị xóa và có cảnh báo `hallucination_guard`. Thiếu deadline/người phụ trách thì để null và ghi vào missing_fields.

## 2. Hai chế độ chạy (AI_MODE)

| AI_MODE | Ý nghĩa |
|---------|---------|
| mock | Backend dùng mock_ai.py như cũ (khuyên dùng khi chạy test Backend) |
| offline | Chạy bộ luật nội bộ (không gọi mạng). Dùng cho unit test và benchmark nền |
| gemini | Gọi Gemini Flash. Nếu lỗi/hết quota, tự rơi về offline và có cảnh báo |

Route Backend chỉ dùng AI thật khi AI_MODE=gemini và có GEMINI_API_KEY thật (`get_ai_config().is_gemini_ready`).

## 3. Cài đặt và lấy Gemini API key (miễn phí)

1. Vào https://aistudio.google.com, đăng nhập Google, chọn Get API key, Create API key. Gói free không cần thẻ.
2. Cài thư viện (trong thư mục flowops-ai/):
   - Windows PowerShell: `.\.venv\Scripts\Activate.ps1` rồi `pip install -r requirements.txt`
   - macOS/Linux: `source .venv/bin/activate` rồi `pip install -r requirements.txt`
3. Copy `.env.example` thành `.env` và sửa:

```
AI_MODE=gemini
GEMINI_API_KEY=dán_key_của_bạn
GEMINI_MODEL=gemini-3.5-flash
GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-2.5-flash
```

Lưu ý về tên model: Google đổi tên và hạn mức free khá thường xuyên. Nếu một model báo 404 hoặc hết quota, client tự thử model kế tiếp trong GEMINI_FALLBACK_MODELS. Hãy xem danh sách model và hạn mức free hiện tại trong Google AI Studio rồi chỉnh GEMINI_MODEL cho phù hợp, không cần sửa code.

Bảo mật: không commit file `.env`, không dán API key vào code, không gửi key lên chat nhóm.

## 4. Chạy thử và kiểm thử (từ thư mục flowops-ai/)

Unit test (không tốn quota, không cần mạng):

```
python -m unittest discover -s ai/tests -p "test_*.py" -v
```

Benchmark 30 test case, kết quả ở `ai/tests/evaluation_results.csv`:

```
# PowerShell
$env:AI_MODE="offline"; python -m ai.evaluation
$env:AI_MODE="gemini";  python -m ai.evaluation
# macOS/Linux
AI_MODE=offline python -m ai.evaluation
AI_MODE=gemini python -m ai.evaluation
```

Kết quả offline chỉ chứng minh bộ luật nội bộ không bị hỏng (hồi quy). Chất lượng thật của Gemini phải chạy với AI_MODE=gemini. Gói free giới hạn số request mỗi phút/ngày, client đã có retry với backoff.

## 5. Kết nối ai/ với Backend (dành cho Member B)

Không cần tự gọi Gemini hay parse JSON. Dùng lớp `FlowOpsAIEngine` trong `ai/engine.py`:

| Endpoint | Hàm engine | Ghi chú |
|----------|-----------|---------|
| POST /api/ai/extract-case | propose_case_for_backend(source_type, raw_text, reference_date=date.today()) | Lấy `result["proposal"]`, validate bằng AIExtractCaseProposal |
| POST /api/ai/extract-tasks | propose_tasks_for_backend(case_id, source_type, raw_text, reference_date) | validate bằng AIExtractTasksProposal |
| POST /api/ai/draft-reply | propose_draft_reply_for_backend(history) | history = {case, tasks, evidences, resolution}; validate bằng AIDraftReplyProposal |
| POST /api/ai/similar-cases | propose_similar_cases_for_backend(query_text, closed_cases) | Cần danh sách Case đã đóng |
| POST /api/ai/match-task (mới, tùy chọn) | match_existing_task(update_text, tasks) | Task cần có task_id, title, assignee, due_date, status |
| POST /api/ai/analyze-field (mới, tùy chọn) | analyze_field_update(note, case_id, task_id, has_image_evidence) | |

File mẫu ghép sẵn: `ai/backend_integration_example.py`. Có 2 chỗ đánh dấu `TODO(Member B)`: tên hàm lấy DB session và chữ ký `get_case_detail` (file mẫu viết khi chưa thấy các file đó, cần đối chiếu với repo thật). Phần mock giữ nguyên nên 149 test Backend vẫn chạy khi không có key (`meta.mode == "mock"`).

Quy ước ánh xạ: trường AI `deadline` được đổi thành `due_date` trong `missing_fields`; mọi task đề xuất có `action: "CREATE"` đúng schema hiện tại.

Quy ước "đã xác minh" khi tổng kết: Task có status DONE, và minh chứng được coi là đã xác minh khi Resolution có `verified_by` (tức quản lý đã gọi /resolve). `ready_for_customer_reply=true` khi mọi Task DONE và có xác minh hoặc Case đã RESOLVED/CLOSED.

## 6. Frontend (Member C) dùng dữ liệu AI thế nào

- Đổ `proposed_case` và `proposed_tasks` vào form cho người dùng sửa, rồi mới gọi POST /api/cases/approve hoặc POST /api/cases/{case_id}/tasks/approve.
- Luôn hiển thị nổi bật `missing_fields` và `warnings` (ô null như assignee, due_date).
- match-task: nếu `has_conflict` là true hoặc `classification` là UNCLEAR, hiện cảnh báo (`conflict_details`) và bắt người dùng chọn thủ công.
- analyze-field: hiện nhãn "Chờ xác minh" khi `verification_required` là true; hiện `image_disclaimer` nếu có.
- draft-reply: luôn gắn nhãn "Bản nháp chờ duyệt"; nếu `meta.ready_for_customer_reply` là false thì cảnh báo/khóa nút duyệt gửi khách.

## 7. Chỉnh System Prompt (không cần sửa code)

Mở file trong `ai/prompts/*.json`, sửa `system_instruction`, `safety_rules` hoặc `few_shot_examples`, giữ nguyên các khóa còn lại, rồi chạy lại unit test để chắc JSON hợp lệ. Mỗi file gồm: name, version, task_type, description, system_instruction, safety_rules, output_schema, few_shot_examples, user_prompt_template. Trong user_prompt_template, các biến dạng `{text}` được thay tự động (không dùng `str.format`, nên có thể chứa dấu `{ }` khác).

## 8. Giới hạn đã biết

Xem `docs/limitations.md`. Tóm tắt: AI chỉ đề xuất; không phân tích ảnh; tìm Case tương tự bằng từ khóa; bộ luật offline là heuristic; đường gọi Gemini thật cần được chạy thử với key thật trước demo.
