"""AI configuration from the environment and repository-root .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

VALID_MODES = ("offline", "gemini", "mock")
ROOT_DIR = Path(__file__).resolve().parents[1]


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(ROOT_DIR / ".env", override=False)  # bien moi truong that luon duoc uu tien


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass
class AIConfig:
    mode: str = "offline"            # offline | gemini | mock
    api_key: str = ""
    model: str = "gemini-3.5-flash"
    fallback_models: List[str] = field(default_factory=list)
    temperature: float = 0.1
    timeout_seconds: float = 30.0
    max_retries: int = 2
    retry_base_delay: float = 2.0

    @property
    def is_gemini_ready(self) -> bool:
        """True khi duoc phep goi Gemini that (AI_MODE=gemini va co API key)."""
        return self.mode == "gemini" and bool(self.api_key.strip())

    @property
    def model_chain(self) -> List[str]:
        chain: List[str] = []
        for m in [self.model, *self.fallback_models]:
            if m and m not in chain:
                chain.append(m)
        return chain


def get_ai_config() -> AIConfig:
    _load_dotenv()
    mode = os.getenv("AI_MODE", "offline").strip().lower()
    if os.getenv("DEMO_MODE", "false").strip().lower() in {"true", "1", "yes", "on"}:
        mode = "offline"
    if mode not in VALID_MODES:
        mode = "offline"
    fallbacks = [m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key.lower().startswith("your_") or api_key.lower() in ("changeme", "xxx"):
        api_key = ""  # gia tri mau trong .env.example -> coi nhu chua co key
    return AIConfig(
        mode=mode,
        api_key=api_key,
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip() or "gemini-3.5-flash",
        fallback_models=fallbacks,
        temperature=_float("GEMINI_TEMPERATURE", 0.1),
        timeout_seconds=_float("GEMINI_TIMEOUT_SECONDS", 30.0),
        max_retries=_int("GEMINI_MAX_RETRIES", 2),
        retry_base_delay=_float("GEMINI_RETRY_BASE_DELAY", 2.0),
    )
