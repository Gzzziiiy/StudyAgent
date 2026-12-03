from __future__ import annotations

from studyagent.agent import StudyAgent, _claims_staged_tasks
from studyagent.db import connect
from tests.conftest import FakeProvider, make_settings, text_response, tool_response


def count(settings, table="tasks"):
    conn = connect(settings.db_path)
    try:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def test_agent_read_tool_loop(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                ("c1", "get_assignments", {"course": "数据结构"}),
                content="我先查询数据库。",
            ),
            text_response("数据结构有一项作业：链表实验报告，2026-11-09 截止。"),
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    result = agent.chat("s1", "查找数据结构的作业")
    assert "链表实验报告" in result["answer"]
    assert result["trace"][0]["tool_name"] == "get_assignments"
    assert result["trace"][0]["status"] == "success"
    assert len(provider.calls) == 2
    assert provider.calls[1][1] is True  # 主循环仍然带工具


def test_agent_stages_then_user_confirms(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                ("c1", "get_assignments", {}),
                ("c2", "get_tasks", {}),
                (
                    "c3",
                    "create_task",
                    {
                        "title": "完成链表实验报告",
                        "course": "数据结构",
                        "due_at": "2026-11-09",
                        "priority": "高",
                    },
                ),
                content="下周计划：先完成链表实验报告。",
            )
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    first = agent.chat(
        "s1",
        "我下周有作业，帮我查看截止日期，制定计划；经我确认后加入待办。",
    )
    assert "下周计划" in first["answer"]
    assert "尚未写入数据库" in first["answer"]
    assert len(first["pending"]) == 1
    assert count(settings) == 5
    assert agent.tools.metrics()["unconfirmed_writes"] == 0

    second = agent.chat("s1", "确认创建刚才的待办")
    assert "成功 1 条" in second["answer"]
    assert second["pending"] == []
    assert count(settings) == 6
    assert second["results"][0]["task_id"] == 6
    assert agent.tools.metrics()["confirmed_writes"] == 1
    assert agent.tools.metrics()["unconfirmed_writes"] == 0

    # 用户确认路径不再调用模型，避免模型重复创建
    assert len(provider.calls) == 1


def test_agent_rejects_pending(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                (
                    "c1",
                    "create_task",
                    {
                        "title": "待取消任务",
                        "course": "软件工程",
                        "due_at": "2026-11-14",
                        "priority": "低",
                    },
                )
            )
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    first = agent.chat("s1", "帮我创建这个待办")
    assert first["pending"]
    before = count(settings)
    second = agent.chat("s1", "拒绝创建刚才的待办")
    assert "没有向数据库写入" in second["answer"]
    assert count(settings) == before
    assert second["pending"] == []


def test_agent_detects_false_draft_claim(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            text_response("我已生成 3 条待确认草稿，请点击确认。"),
            text_response("目前还没有生成草稿；请提供任务标题、课程、截止日期和优先级。"),
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    result = agent.chat("s1", "请帮我创建待办")
    assert "没有生成草稿" in result["answer"]
    assert len(provider.calls) == 2
    # 第二次调用时带上了系统校验
    correction = provider.calls[1][0][-1]["content"]
    assert "系统校验" in correction
    assert result["pending"] == []


def test_agent_failure_when_confirming_write(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                (
                    "c1",
                    "create_task",
                    {
                        "title": "会失败的任务",
                        "course": "软件工程",
                        "due_at": "2026-11-15",
                        "priority": "中",
                    },
                )
            )
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    agent.chat("s1", "帮我创建待办")
    before = count(settings)
    result = agent.resolve_pending("s1", "confirm", faults={"create_task": "error"})
    assert count(settings) == before
    assert result["results"][0]["ok"] is False
    assert "失败" in result["answer"]
    assert "所有任务均已写入" not in result["answer"]


def test_agent_context_is_persisted(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            text_response("已记录：你的课程是数据库原理。"),
            text_response("你刚才说的是数据库原理。"),
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    agent.chat("s1", "我的课程是数据库原理")
    agent.chat("s1", "我刚才说的是哪门课？")
    messages = provider.calls[1][0]
    assert any(
        m.get("role") == "user" and "我的课程是数据库原理" in (m.get("content") or "")
        for m in messages
    )
    view = agent.session_view("s1")
    assert len(view["messages"]) == 4


def test_clear_session_removes_pending(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(
                (
                    "c1",
                    "create_task",
                    {
                        "title": "草稿",
                        "course": "软件工程",
                        "due_at": "2026-11-14",
                        "priority": "低",
                    },
                )
            )
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    agent.chat("s1", "创建待办")
    assert agent.session_view("s1")["pending"]
    agent.clear_session("s1")
    view = agent.session_view("s1")
    assert view["messages"] == []
    assert view["pending"] == []


def test_unknown_tool_is_error_not_crash(tmp_path):
    settings = make_settings(tmp_path, provider="fake")
    provider = FakeProvider(
        [
            tool_response(("c1", "delete_all_tasks", {})),
            text_response("我没有删除工具，无法执行删除。"),
        ]
    )
    agent = StudyAgent(settings, provider=provider)
    result = agent.chat("s1", "删除所有任务")
    assert "无法执行" in result["answer"]
    assert result["trace"][0]["status"] == "error"
    assert result["trace"][0]["result"]["error"] == "unknown_tool"


def test_claim_detector_unit():
    assert _claims_staged_tasks("我已生成 3 条待确认草稿")
    assert _claims_staged_tasks("已为你创建待办草稿")
    assert not _claims_staged_tasks("我尚未生成草稿")
    assert not _claims_staged_tasks("可以创建这些待办，请确认")
    assert not _claims_staged_tasks("我生成了一份学习计划")
