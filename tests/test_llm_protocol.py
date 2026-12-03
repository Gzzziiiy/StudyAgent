from __future__ import annotations

import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from studyagent.agent import StudyAgent
from tests.conftest import make_settings


class MockHandler(BaseHTTPRequestHandler):
    responses: list[dict] = []
    requests: list[dict] = []
    path_seen: list[str] = []

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        MockHandler.requests.append(body)
        MockHandler.path_seen.append(self.path)
        data = MockHandler.responses.pop(0)
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


def start_server(responses):
    MockHandler.responses = list(responses)
    MockHandler.requests = []
    MockHandler.path_seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def test_openai_protocol_tool_call(tmp_path):
    responses = [
        {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "查询中",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "get_tasks",
                                    "arguments": "{}",
                                },
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
        {
            "choices": [
                {
                    "message": {"role": "assistant", "content": "共有 5 条待办。"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 8},
        },
    ]
    server, thread = start_server(responses)
    try:
        settings = make_settings(tmp_path, provider="openai")
        settings = replace(
            settings,
            base_url=f"http://127.0.0.1:{server.server_address[1]}",
            api_key="unit-test-key",
        )
        agent = StudyAgent(settings)
        result = agent.chat("s1", "查看待办")
        assert "5" in result["answer"]
        assert MockHandler.path_seen[0].endswith("/chat/completions")
        first = MockHandler.requests[0]
        assert first["tools"][0]["function"]["name"] == "get_assignments"
        assert first["messages"][0]["role"] == "system"
        assert MockHandler.requests[1]["messages"][-1]["role"] == "tool"
        assert result["trace"][0]["tool_name"] == "get_tasks"
    finally:
        server.shutdown()
        thread.join(timeout=3)


def test_anthropic_protocol_tool_call(tmp_path):
    responses = [
        {
            "id": "msg_1",
            "content": [
                {"type": "thinking", "thinking": "需要查询作业"},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "get_assignments",
                    "input": {"course": "数据结构"},
                },
            ],
            "stop_reason": "tool_use",
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
        {
            "id": "msg_2",
            "content": [{"type": "text", "text": "链表实验报告，2026-11-09 截止。"}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 20, "output_tokens": 8},
        },
    ]
    server, thread = start_server(responses)
    try:
        settings = make_settings(tmp_path, provider="anthropic")
        settings = replace(
            settings,
            base_url=f"http://127.0.0.1:{server.server_address[1]}",
            api_key="unit-test-key",
        )
        agent = StudyAgent(settings)
        result = agent.chat("s1", "查数据结构作业")
        assert "2026-11-09" in result["answer"]
        assert MockHandler.path_seen[0] == "/v1/messages"
        first = MockHandler.requests[0]
        assert "system" in first
        assert first["tools"][0]["input_schema"]["type"] == "object"
        second = MockHandler.requests[1]
        # Anthropic 协议中工具结果应作为 user/tool_result 回灌
        assert any(
            block.get("type") == "tool_result"
            for msg in second["messages"]
            if isinstance(msg.get("content"), list)
            for block in msg["content"]
        )
    finally:
        server.shutdown()
        thread.join(timeout=3)
