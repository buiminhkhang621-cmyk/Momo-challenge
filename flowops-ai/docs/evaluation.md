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

## Kết quả held-out trên AMI

Benchmark riêng với 20 cửa sổ từ 12 cuộc họp, đánh giá phát hiện action item ở cấp cửa sổ (không phải cấp task).

| Chế độ | Precision | Recall | F1 | TP / FP / FN / TN |
|---|---:|---:|---:|---|
| Offline | 83.33% | 50.00% | 62.50% | 5 / 1 / 5 / 9 |
| Gemini | 72.73% | 80.00% | 76.19% | 8 / 3 / 2 / 7 |

Gemini (`gemini-3.5-flash-lite`) thực hiện 20/20 lời gọi, không fallback offline. F1 tăng 13.69 điểm phần trăm, Recall tăng nhưng Precision giảm. Đây là kết quả lưu sẵn tại `sample_data/real_corpus/evaluation/heldout_test/`, không phải lần chạy mới. Quy mô nhỏ và giới hạn nhãn AMI cần được lưu ý. Không suy diễn thành chất lượng toàn bộ hệ thống. Benchmark 30 ca tổng hợp ở trên là bộ kiểm thử hồi quy riêng.

## Kiểm thử đơn vị

20 test trong `ai/tests/test_ai_suite.py` kiểm tra: cấu hình, 7 prompt JSON, đọc ngày, hậu kiểm chống bịa (assignee, mã lô, số lượng, trích dẫn), retry khi 429, chuyển model khi 404, key sai, tất cả model lỗi, rơi về offline, từ chối task_id bịa, định dạng adapter khớp schema Backend, email luôn là bản nháp, và toàn bộ 30 test case.

## Reproduction and redistribution

The restored release includes the held-out summary JSON files only. Raw AMI transcripts and per-window predictions are intentionally omitted pending a redistribution-rights review. The sample audio and retrieval fixtures also require provenance and license confirmation before public distribution.
