"""运行配置。

所有配置都可以通过环境变量覆盖，密钥只从环境变量（或本地 .env）读取，
不会写入数据库、日志或返回给浏览器。
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    base_dir: Path
    db_path: Path
    today: date
    model: str
    provider: str  # openai / anthropic / none
    api_key: str
    base_url: str
    max_rounds: int
    request_timeout: float
    demo_mode: bool

    @property
    def llm_configured(self) -> bool:
        return self.provider != "none" and bool(self.api_key)


def _parse_today(raw: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(
            f"STUDYAGENT_TODAY 必须是 YYYY-MM-DD 格式，当前值为 {raw!r}"
        ) from exc


def load_settings(base_dir: Path | str | None = None) -> Settings:
    base = Path(base_dir) if base_dir else BASE_DIR
    load_dotenv(base / ".env", override=False)

    today = _parse_today(os.getenv("STUDYAGENT_TODAY", "2026-11-06"))
    db_path = Path(os.getenv("STUDYAGENT_DB", str(base / "data" / "studyagent.db")))
    if not db_path.is_absolute():
        db_path = (base / db_path).resolve()

    deepseek_key = (os.getenv("DEEPSEEK_API_KEY") or "").strip()
    anthropic_key = (os.getenv("ANTHROPIC_AUTH_TOKEN") or "").strip()

    if deepseek_key:
        provider = "openai"
        api_key = deepseek_key
        base_url = (
            os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com"
        ).rstrip("/")
        model = os.getenv("DEEPSEEK_MODEL") or "deepseek-chat"
    elif anthropic_key and os.getenv("ANTHROPIC_BASE_URL"):
        # 可选兼容路径：支持 Anthropic Messages 协议的端点（包括 DeepSeek 的
        # Anthropic 兼容端点）。该分支只在环境变量存在时启用，不在仓库中保存密钥。
        provider = "anthropic"
        api_key = anthropic_key
        base_url = os.getenv("ANTHROPIC_BASE_URL", "").rstrip("/")
        model = os.getenv("ANTHROPIC_MODEL") or "deepseek-chat"
    else:
        provider = "none"
        api_key = ""
        base_url = ""
        model = os.getenv("STUDYAGENT_MODEL") or "deepseek-chat"

    return Settings(
        base_dir=base,
        db_path=db_path,
        today=today,
        model=model,
        provider=provider,
        api_key=api_key,
        base_url=base_url,
        max_rounds=int(os.getenv("STUDYAGENT_MAX_ROUNDS", "6")),
        request_timeout=float(os.getenv("STUDYAGENT_TIMEOUT", "60")),
        demo_mode=_get_bool("STUDYAGENT_DEMO_MODE", False),
    )


def provider_label(settings: Settings) -> str:
    if not settings.llm_configured:
        return "未配置模型"
    if settings.provider == "anthropic":
        return f"{settings.model}（Anthropic 兼容）"
    return settings.model
