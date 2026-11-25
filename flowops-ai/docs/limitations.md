# FlowOps AI - Giới hạn hệ thống

- AI chỉ đề xuất. Mọi đầu ra cần người dùng duyệt; không tự tạo Case/Task, không tự đổi trạng thái, không tự gửi email.
- Không phân tích ảnh. Ảnh hiện trường chỉ là minh chứng lưu trữ; AI không kết luận chất lượng hay an toàn từ ảnh.
- Tìm Case tương tự dùng từ khóa (token overlap), chưa phải vector/semantic search. Cách diễn đạt đồng nghĩa khác từ vựng có thể bị bỏ sót.
- Bộ luật offline là heuristic cho tiếng Việt phổ biến trong xưởng sản xuất. Câu phức tạp, nhiều tầng ý hoặc viết tắt lạ có thể bị tách sai; dùng Gemini để có chất lượng tốt hơn.
- Đường gọi Gemini thật cần được chạy thử với API key thật trước demo. Tên model và hạn mức free của Google thay đổi theo thời gian; cấu hình qua GEMINI_MODEL và GEMINI_FALLBACK_MODELS.
- Gói free có giới hạn request mỗi phút/ngày; dữ liệu gửi lên gói free có thể được Google dùng để cải thiện sản phẩm. Không gửi dữ liệu khách hàng thật hoặc thông tin cá nhân khi dùng gói free.
- `confidence_hint` chỉ là gợi ý để sắp xếp hiển thị, không phải xác suất đã hiệu chuẩn, không dùng làm ngưỡng tự duyệt.
- "Đã xác minh" khi tổng kết được định nghĩa: Task DONE và Resolution có `verified_by` (hoặc minh chứng có cờ verified). Backend nên giữ đúng quy ước này.
