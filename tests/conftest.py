from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from studyagent.config import Settings  # noqa: E402
from studyagent.db import init_db  # noqa: E402
from studyagent.llm import LLMResponse, ToolCall  # noqa: E402


def make_settings(tmp_path: Path, *, provider: str = "none") -> Settings:
    db_path = tmp_path / "test.db"
    init_db(db_path, reset=True)
    return Settings(
        base_dir=ROOT,
        db_path=db_path,
        today=date(2026, 11, 6),
        model="fake-model",
        provider=provider,
        api_key="test-key" if provider != "none" else "",
        base_url="http://127.0.0.1:9",
        max_rounds=6,
        request_timeout=5,
        demo_mode=True,
    )


class FakeProvider:
    def __init__(self, responses: list[LLMResponse]):
        self.responses = list(responses)
        self.calls: list[tuple[list[dict], bool]] = []

    def complete(self, messages, tools=None):
        import copy

        self.calls.append((copy.deepcopy(messages), tools is not None))
        if not self.responses:
            return LLMResponse(content="FakeProvider: 没有更多预设响应")
        return self.responses.pop(0)


def tool_response(*calls: tuple[str, str, dict], content: str = "") -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=[ToolCall(id=i, name=n, arguments=a) for i, n, a in calls],
        finish_reason="tool_calls",
    )


def text_response(text: str) -> LLMResponse:
    return LLMResponse(content=text, finish_reason="stop")


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)
