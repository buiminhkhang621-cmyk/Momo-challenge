"""Client goi Gemini Flash qua SDK google-genai (import tre, co retry + fallback model)."""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Dict, Optional, Tuple

from ai.config import AIConfig, get_ai_config
from ai.prompt_loader import build_system_prompt, load_prompt, render_user_prompt


class LLMUnavailableError(RuntimeError):
    """Không gọi được LLM (thieu key, het quota, loi mang...). Ham goi se roi ve heuristic offline."""


def _status_code(exc: Exception) -> Optional[int]:
    for attr in ("code", "status_code"):
        v = getattr(exc, attr, None)
        if isinstance(v, int):
            return v
    m = re.search(r"\b(4\d\d|5\d\d)\b", str(exc))
    return int(m.group(1)) if m else None


def parse_json_text(text: str) -> Dict[str, Any]:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.IGNORECASE).strip()
    try:
        data = json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, flags=re.DOTALL)
        if not m:
            raise
        data = json.loads(m.group(0))
    if not isinstance(data, dict):
        raise ValueError("LLM khong tra ve JSON object")
    return data


class GeminiFlashClient:
    def __init__(self, config: Optional[AIConfig] = None, client: Any = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.config = config or get_ai_config()
        self._client = client
        self._sleep = sleep

    def _get_client(self):
        if self._client is None:
            if not self.config.api_key:
                raise LLMUnavailableError("Thiếu GEMINI_API_KEY")
            try:
                from google import genai
                from google.genai import types
            except ImportError as exc:
                raise LLMUnavailableError("Chưa cài google-genai (pip install google-genai)") from exc
            self._client = genai.Client(
                api_key=self.config.api_key,
                http_options=types.HttpOptions(timeout=int(self.config.timeout_seconds * 1000)),
            )
        return self._client

    def generate_json(self, system_instruction: str, user_prompt: str) -> Tuple[Dict[str, Any], str]:
        """Tra ve (du lieu JSON, ten model da dung)."""
        client = self._get_client()
        cfg = self.config
        last_error: Optional[Exception] = None
        for model in cfg.model_chain:
            for attempt in range(cfg.max_retries + 1):
                try:
                    resp = client.models.generate_content(
                        model=model,
                        contents=user_prompt,
                        config={
                            "system_instruction": system_instruction,
                            "response_mime_type": "application/json",
                            "temperature": cfg.temperature,
                        },
                    )
                    return parse_json_text(getattr(resp, "text", "") or ""), model
                except (json.JSONDecodeError, ValueError) as exc:  # JSON hong: thu lai / doi model
                    last_error = exc
                    continue
                except Exception as exc:  # noqa: BLE001 - loi tu SDK
                    last_error = exc
                    code = _status_code(exc)
                    if code in (401, 403):
                        raise LLMUnavailableError(f"API key không hợp lệ hoặc không có quyền ({code})") from exc
                    if code in (429, 500, 503, 504) or code is None:
                        if attempt < cfg.max_retries:
                            self._sleep(cfg.retry_base_delay * (2 ** attempt))
                            continue
                        break  # het retry -> model ke tiep
                    break  # 404 / 400... -> model ke tiep
        raise LLMUnavailableError(f"Tất cả model đều lỗi: {last_error}")

    def run_prompt(self, prompt_name: str, **variables: Any) -> Tuple[Dict[str, Any], str]:
        prompt = load_prompt(prompt_name)
        return self.generate_json(build_system_prompt(prompt), render_user_prompt(prompt, **variables))


def try_llm(llm: Optional[GeminiFlashClient], prompt_name: str, **variables: Any):
    """(du lieu, model) neu thanh cong; (None, thong bao loi) neu khong dung duoc LLM."""
    if llm is None:
        return None, ""
    try:
        return llm.run_prompt(prompt_name, **variables)
    except LLMUnavailableError as exc:
        return None, str(exc)
    except Exception as exc:  # noqa: BLE001
        return None, f"Lỗi không mong đợi khi gọi LLM: {exc}"
