from __future__ import annotations

from studyagent.agent import StudyAgent
from studyagent.web import create_app
from tests.conftest import FakeProvider, make_settings, tool_response


def test_index_and_bootstrap_without_key(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings)
    app.config.update(TESTING=True)
    client = app.test_client()

    page = client.get("/")
    assert page.status_code == 200
    assert "StudyAgent" in page.get_data(as_text=True)
    assert "X-Frame-Options" in page.headers
    assert "Content-Security-Policy" in page.headers

    data = client.get("/api/bootstrap").get_json()
    assert data["ok"] is True
    assert data["configured"] is False
    assert data["today"] == "2026-11-06"
    assert data["stats"]["assignments"] == 4

    health = client.get("/api/health").get_json()
    assert health["ok"] is True


def test_chat_without_key_returns_actionable_error(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings)
    app.config.update(TESTING=True)
    client = app.test_client()
    response = client.post("/api/chat", json={"message": "查看待办"})
    assert response.status_code == 503
    data = response.get_json()
    assert data["ok"] is False
    assert data["code"] == "not_configured"
    assert "DEEPSEEK_API_KEY" in data["error"]


def test_web_stage_and_confirm(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                (
                    "c1",
                    "create_task",
                    {
                        "title": "网页创建的任务",
                        "course": "软件工程",
                        "due_at": "2026-11-14",
                        "priority": "中",
                    },
                ),
                content="准备生成草稿。",
            )
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    app = create_app(settings, agent=agent)
    app.config.update(TESTING=True)
    client = app.test_client()

    chat = client.post("/api/chat", json={"message": "帮我创建任务：网页创建的任务"})
    assert chat.status_code == 200
    body = chat.get_json()
    assert len(body["pending"]) == 1
    assert "尚未写入数据库" in body["answer"]

    boot = client.get("/api/bootstrap").get_json()
    assert len(boot["session"]["pending"]) == 1

    confirm = client.post("/api/confirm", json={"decision": "confirm"})
    assert confirm.status_code == 200
    confirmed = confirm.get_json()
    assert confirmed["results"][0]["ok"] is True
    assert confirmed["pending"] == []
    assert confirmed["metrics"]["confirmed_writes"] == 1


def test_web_reject_pending(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                (
                    "c1",
                    "create_task",
                    {
                        "title": "会被拒绝",
                        "course": "软件工程",
                        "due_at": "2026-11-15",
                        "priority": "低",
                    },
                )
            )
        ]
    )
    app = create_app(settings, agent=StudyAgent(settings, provider=provider))
    app.config.update(TESTING=True)
    client = app.test_client()
    client.post("/api/chat", json={"message": "创建任务"})
    reject = client.post("/api/confirm", json={"decision": "reject"})
    assert reject.status_code == 200
    assert reject.get_json()["results"][0]["ok"] is True
    assert reject.get_json()["pending"] == []


def test_web_reset_and_404(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings)
    app.config.update(TESTING=True)
    client = app.test_client()
    reset = client.post("/api/reset")
    assert reset.status_code == 200
    assert reset.get_json()["session"]["messages"] == []
    missing = client.get("/api/nope")
    assert missing.status_code == 404
    assert missing.get_json()["ok"] is False


def test_web_validation(tmp_path):
    settings = make_settings(tmp_path)
    app = create_app(settings)
    app.config.update(TESTING=True)
    client = app.test_client()
    empty = client.post("/api/chat", json={"message": "   "})
    assert empty.status_code == 400
    too_long = client.post("/api/chat", json={"message": "x" * 2001})
    assert too_long.status_code == 400
    bad_decision = client.post("/api/confirm", json={"decision": "yes"})
    assert bad_decision.status_code == 400
