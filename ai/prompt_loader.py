"""Nap system prompt dang JSON tu ai/prompts/*.json."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict

PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
REQUIRED_KEYS = (
    "name", "version", "task_type", "description", "system_instruction",
    "safety_rules", "output_schema", "few_shot_examples", "user_prompt_template",
)


@lru_cache(maxsize=None)
def load_prompt(name: str) -> Dict[str, Any]:
    path = PROMPT_DIR / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        raise ValueError(f"Prompt {name}.json thieu khoa: {missing}")
    return data


def list_prompts() -> list:
    return sorted(p.stem for p in PROMPT_DIR.glob("*.json"))


def build_system_prompt(prompt: Dict[str, Any]) -> str:
    rules = "\n".join(f"- {r}" for r in prompt["safety_rules"])
    schema = json.dumps(prompt["output_schema"], ensure_ascii=False, indent=2)
    shots = ""
    if prompt["few_shot_examples"]:
        shots = "\n\nVI DU:\n" + json.dumps(prompt["few_shot_examples"], ensure_ascii=False, indent=2)
    return (
        f"{prompt['system_instruction']}\n\nQUY TAC AN TOAN (bat buoc):\n{rules}\n\n"
        f"CHI TRA VE MOT DOI TUONG JSON DUNG SCHEMA SAU, KHONG KEM VAN BAN KHAC:\n{schema}{shots}"
    )


def render_user_prompt(prompt: Dict[str, Any], **variables: Any) -> str:
    out = prompt["user_prompt_template"]
    for k, v in variables.items():  # replace thay vi str.format de khong vuong dau { } trong JSON
        out = out.replace("{" + k + "}", v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
    return out
