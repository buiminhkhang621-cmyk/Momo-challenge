"""
Safe AI Router & Cost/Token Guardrails cho FlowOps AI.

Chức năng:
- Tách cấu hình theo từng skill chuyên dụng (asr_meeting, task_routing, rag_search,
  web_search, readiness_check, ai_chat).
- Chống vô tình gọi API trả phí (Paid API Guard) bằng whitelist model.
- Bảo vệ giới hạn đầu vào (chống đốt token) và tự xoay sang fallback khi gặp
  lỗi hết token / 429 / timeout / mất mạng.
"""

import logging
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Whitelist mặc định các model miễn phí / nội bộ được phép chạy
DEFAULT_FREE_MODELS = {
    "mock",
    "offline-rule",
    "whisper-local",
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
}

# Danh sách tiền tố model trả phí bị chặn mặc định trừ khi bật AI_ALLOW_PAID_MODELS=true
BLOCKED_PAID_PREFIXES = (
    "gpt-4",
    "gpt-5",
    "o1",
    "o3",
    "claude-",
    "gemini-pro-paid",
    "text-embedding-3-large",
)


class PaidAPIBlockedError(RuntimeError):
    """Ném ra khi hệ thống phát hiện cố gọi model/API trả phí khi chưa cho phép."""


@dataclass(frozen=True)
class SkillRouteConfig:
    skill: str
    description: str
    primary_model: str
    fallback_models: Tuple[str, ...]
    max_input_chars: int = 12000


SKILL_ROUTES: Dict[str, SkillRouteConfig] = {
    "asr_meeting": SkillRouteConfig(
        skill="asr_meeting",
        description="Chuyển giọng nói cuộc họp sang transcript có timestamps",
        primary_model="whisper-local",
        fallback_models=("offline-rule", "mock"),
        max_input_chars=30000,
    ),
    "task_routing": SkillRouteConfig(
        skill="task_routing",
        description="Phân loại và định tuyến task (AI_READ_ONLY / HUMAN_REQUIRED / NEEDS_CLARIFICATION)",
        primary_model="gemini-3.5-flash-lite",
        fallback_models=("gemini-2.5-flash", "offline-rule", "mock"),
        max_input_chars=15000,
    ),
    "rag_search": SkillRouteConfig(
        skill="rag_search",
        description="Tìm kiếm ngân hàng Case lịch sử kèm nguồn trích dẫn (RAG / SQLite)",
        primary_model="offline-rule",
        fallback_models=("mock",),
        max_input_chars=4000,
    ),
    "web_search": SkillRouteConfig(
        skill="web_search",
        description="Skill duyệt tìm kiếm thông tin ngoài (tách biệt, có khóa chống phí)",
        primary_model="mock",
        fallback_models=("offline-rule",),
        max_input_chars=1000,
    ),
    "readiness_check": SkillRouteConfig(
        skill="readiness_check",
        description="Đánh giá mức độ sẵn sàng và phát hiện trường thiếu của Case/Proposal",
        primary_model="offline-rule",
        fallback_models=("mock",),
        max_input_chars=8000,
    ),
    "ai_chat": SkillRouteConfig(
        skill="ai_chat",
        description="Điều phối hội thoại AI Chat sang đúng skill chuyên dụng",
        primary_model="gemini-3.5-flash-lite",
        fallback_models=("gemini-2.5-flash", "offline-rule", "mock"),
        max_input_chars=6000,
    ),
}


@dataclass
class RouterStats:
    total_calls: int = 0
    fallback_calls: int = 0
    blocked_paid_calls: int = 0
    calls_by_skill: Dict[str, int] = field(default_factory=dict)


class SafeAIRouter:
    """Router an toàn (tương thích kiến trúc LiteLLM) cho toàn bộ AI tools."""

    def __init__(self) -> None:
        self.stats = RouterStats()

    @property
    def allow_paid_models(self) -> bool:
        return os.getenv("AI_ALLOW_PAID_MODELS", "false").strip().lower() in {"1", "true", "yes"}

    @property
    def allowed_models(self) -> set[str]:
        raw = os.getenv("AI_ALLOWED_MODELS", "").strip()
        extra = {m.strip().lower() for m in raw.split(",") if m.strip()}
        return {m.lower() for m in DEFAULT_FREE_MODELS} | extra

    def get_route(self, skill: str) -> SkillRouteConfig:
        if skill not in SKILL_ROUTES:
            raise ValueError(f"Skill không được đăng ký trong router: {skill}")
        return SKILL_ROUTES[skill]

    def validate_model_cost_safety(self, model_name: str) -> None:
        normalized = (model_name or "").strip().lower()
        if not normalized:
            return
        if self.allow_paid_models:
            return
        if normalized in self.allowed_models:
            return
        if any(normalized.startswith(prefix) for prefix in BLOCKED_PAID_PREFIXES) or normalized not in self.allowed_models:
            self.stats.blocked_paid_calls += 1
            raise PaidAPIBlockedError(
                f"Đã chặn model '{model_name}' để tránh phát sinh chi phí API trả phí. "
                "Chỉ cho phép các model trong whitelist miễn phí."
            )

    def sanitize_input(self, skill: str, text: str) -> Tuple[str, List[str]]:
        route = self.get_route(skill)
        warnings: List[str] = []
        cleaned = (text or "").strip()
        if len(cleaned) > route.max_input_chars:
            cleaned = cleaned[: route.max_input_chars]
            warnings.append(
                f"Nội dung vượt ngưỡng {route.max_input_chars} ký tự của skill '{skill}', "
                "đã tự cắt gọn để tránh hết token."
            )
        return cleaned, warnings

    def classify_error_warning(self, exc: Exception, skill: str) -> str:
        msg = str(exc).lower()
        name = type(exc).__name__.lower()
        if isinstance(exc, PaidAPIBlockedError):
            return f"[{skill}] {exc} Đã tự chuyển sang chế độ dự phòng an toàn."
        if "429" in msg or "quota" in msg or "token" in msg or "rate" in msg:
            return (
                f"[{skill}] Model chính hết hạn mức token/rate-limit. "
                "Router đã tự động chuyển sang nhánh dự phòng an toàn."
            )
        if isinstance(exc, TimeoutError) or "timeout" in msg or "timeout" in name:
            return f"[{skill}] AI phản hồi quá thời gian chờ. Router đã chuyển sang nhánh dự phòng."
        return f"[{skill}] Nhánh AI chính tạm gián đoạn. Router đã tự chuyển sang nhánh dự phòng an toàn."

    def execute(
        self,
        *,
        skill: str,
        primary_fn: Callable[[], Dict[str, Any]],
        fallback_fn: Callable[[], Dict[str, Any]],
        model_override: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], List[str], Dict[str, Any]]:
        route = self.get_route(skill)
        target_model = model_override or route.primary_model
        self.stats.total_calls += 1
        self.stats.calls_by_skill[skill] = self.stats.calls_by_skill.get(skill, 0) + 1

        try:
            self.validate_model_cost_safety(target_model)
            result = primary_fn()
            meta = {
                "skill": skill,
                "model_used": target_model,
                "routed_mode": "primary",
                "paid_guard_active": not self.allow_paid_models,
            }
            return result, [], meta
        except Exception as exc:
            logger.warning("SafeAIRouter fallback on skill=%s model=%s: %s", skill, target_model, exc)
            self.stats.fallback_calls += 1
            warning_msg = self.classify_error_warning(exc, skill)
            fallback_result = fallback_fn()
            meta = {
                "skill": skill,
                "model_used": route.fallback_models[-1],
                "attempted_model": target_model,
                "routed_mode": "fallback",
                "fallback_reason": type(exc).__name__,
                "paid_guard_active": not self.allow_paid_models,
            }
            return fallback_result, [warning_msg], meta

    def status_snapshot(self) -> Dict[str, Any]:
        return {
            "paid_guard_active": not self.allow_paid_models,
            "allowed_models": sorted(self.allowed_models),
            "skills": {
                name: {
                    "description": cfg.description,
                    "primary_model": cfg.primary_model,
                    "fallback_models": list(cfg.fallback_models),
                    "max_input_chars": cfg.max_input_chars,
                }
                for name, cfg in SKILL_ROUTES.items()
            },
            "stats": {
                "total_calls": self.stats.total_calls,
                "fallback_calls": self.stats.fallback_calls,
                "blocked_paid_calls": self.stats.blocked_paid_calls,
                "calls_by_skill": dict(self.stats.calls_by_skill),
            },
        }


ai_router = SafeAIRouter()