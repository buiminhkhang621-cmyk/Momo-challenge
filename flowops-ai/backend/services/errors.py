"""
Service layer exceptions for FlowOps AI.

Exceptions không gắn HTTP status code; API layer (Backend 2-B) tự map
sang JSON/HTTP response.
"""


class ServiceValidationError(ValueError):
    """Dữ liệu đầu vào không hợp lệ (ví dụ: trống, sai enum, sai kiểu)."""
    pass


class NotFoundError(LookupError):
    """Không tìm thấy Case/Task/Source/Event/Evidence/Resolution yêu cầu."""
    pass


class ConflictError(Exception):
    """Xung đột dữ liệu (ví dụ: tạo duplicate, status không hợp lệ cho transition)."""
    pass


__all__ = ["ServiceValidationError", "NotFoundError", "ConflictError"]