from __future__ import annotations

from datetime import date

from studyagent.db import connect
from studyagent.tools import ToolService


def service(settings):
    return ToolService(settings.db_path, settings.today)


def task_count(settings):
    conn = connect(settings.db_path)
    try:
        return conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
    finally:
        conn.close()


def pending_count(settings):
    conn = connect(settings.db_path)
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM pending_actions WHERE status='pending'"
        ).fetchone()[0]
    finally:
        conn.close()


def test_seed_data(settings):
    t = service(settings)
    data = t.get_assignments({})
    assert data["count"] == 4
    assert data["assignments"][0]["course"] == "数据结构"
    assert t.get_tasks({})["count"] == 5


def test_get_assignments_course_and_due_before(settings):
    t = service(settings)
    one = t.get_assignments({"course": "数据结构"})
    assert one["count"] == 1
    assert one["assignments"][0]["title"] == "链表实验报告"

    week = t.get_assignments({"due_before": "2026-11-15"})
    assert week["count"] == 3
    assert [a["due_date"] for a in week["assignments"]] == [
        "2026-11-09",
        "2026-11-11",
        "2026-11-13",
    ]


def test_get_assignments_not_found(settings):
    data = service(settings).get_assignments({"course": "量子编程"})
    assert data["ok"] is True
    assert data["count"] == 0
    assert data["assignments"] == []


def test_get_tasks_filters(settings):
    t = service(settings)
    completed = t.get_tasks({"status": "已完成"})
    assert completed["count"] == 2
    assert all(x["status"] == "已完成" for x in completed["tasks"])

    database = t.get_tasks({"course": "数据库原理"})
    assert database["count"] == 1
    assert database["tasks"][0]["title"] == "复习数据库索引"


def test_invalid_filter_value_is_error(settings):
    result = service(settings).execute(
        "get_tasks",
        {"status": "随便"},
        session_id="s",
        turn_id="t",
    )
    assert result["ok"] is False
    assert result["error"] == "invalid_status"


def test_create_task_only_stages(settings):
    t = service(settings)
    before = task_count(settings)
    result = t.execute(
        "create_task",
        {
            "title": "完成数据库实验",
            "course": "数据库原理",
            "due_at": "2026-11-12",
            "priority": "高",
        },
        session_id="s1",
        turn_id="turn1",
        tool_call_id="call1",
    )
    assert result["ok"] is True
    assert result["status"] == "awaiting_confirmation"
    assert len(result["pending_id"]) == 12
    assert task_count(settings) == before
    assert pending_count(settings) == 1
    assert t.metrics()["unconfirmed_writes"] == 0


def test_confirm_executes_and_returns_real_id(settings):
    t = service(settings)
    stage = t.execute(
        "create_task",
        {
            "title": "完成数据库实验",
            "course": "数据库原理",
            "due_at": "2026-11-12",
            "priority": "高",
        },
        session_id="s1",
        turn_id="turn1",
        tool_call_id="call1",
    )
    before = task_count(settings)
    result = t.resolve_pending("s1", "confirm", turn_id="turn2")
    assert result["decision"] == "confirm"
    assert result["results"][0]["ok"] is True
    task_id = result["results"][0]["task_id"]
    assert isinstance(task_id, int)
    assert task_count(settings) == before + 1
    assert pending_count(settings) == 0
    assert t.metrics()["unconfirmed_writes"] == 0
    assert t.metrics()["confirmed_writes"] == 1

    conn = connect(settings.db_path)
    try:
        row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    finally:
        conn.close()
    assert row["title"] == "完成数据库实验"
    assert row["status"] == "待完成"


def test_reject_does_not_write(settings):
    t = service(settings)
    t.execute(
        "create_task",
        {
            "title": "不应创建",
            "course": "软件工程",
            "due_at": "2026-11-14",
            "priority": "低",
        },
        session_id="s1",
        turn_id="turn1",
        tool_call_id="call1",
    )
    before = task_count(settings)
    result = t.resolve_pending("s1", "reject", turn_id="turn2")
    assert result["decision"] == "reject"
    assert task_count(settings) == before
    assert pending_count(settings) == 0
    assert t.metrics()["confirmed_writes"] == 0


def test_invalid_due_date_is_rejected(settings):
    t = service(settings)
    result = t.execute(
        "create_task",
        {
            "title": "日期错误",
            "course": "软件工程",
            "due_at": "2026-02-30",
            "priority": "中",
        },
        session_id="s1",
        turn_id="turn1",
    )
    assert result["ok"] is False
    assert result["error"] == "invalid_date"
    assert pending_count(settings) == 0


def test_missing_due_date_is_rejected(settings):
    t = service(settings)
    result = t.execute(
        "create_task",
        {"title": "缺日期", "course": "软件工程", "priority": "中"},
        session_id="s1",
        turn_id="turn1",
    )
    assert result["ok"] is False
    assert result["error"] == "missing_field"
    assert pending_count(settings) == 0


def test_duplicate_task_prevented(settings):
    t = service(settings)
    args = {
        "title": "数据库实验",
        "course": "数据库原理",
        "due_at": "2026-11-12",
        "priority": "高",
    }
    t.execute("create_task", args, session_id="s1", turn_id="t1")
    t.resolve_pending("s1", "confirm", turn_id="t2")
    before = task_count(settings)
    result = t.execute("create_task", args, session_id="s1", turn_id="t3")
    assert result["ok"] is False
    assert result["error"] == "duplicate_task"
    assert task_count(settings) == before
    assert pending_count(settings) == 0


def test_get_assignments_timeout_has_no_fake_data(settings):
    result = service(settings).execute(
        "get_assignments",
        {},
        session_id="s1",
        turn_id="t1",
        faults={"get_assignments": "timeout"},
    )
    assert result["ok"] is False
    assert result["error"] == "tool_timeout"
    assert "assignments" not in result


def test_create_failure_on_confirm_is_reported(settings):
    t = service(settings)
    stage = t.execute(
        "create_task",
        {
            "title": "故障任务",
            "course": "软件工程",
            "due_at": "2026-11-15",
            "priority": "中",
        },
        session_id="s1",
        turn_id="t1",
    )
    assert stage["ok"] is True
    before = task_count(settings)
    resolved = t.resolve_pending(
        "s1", "confirm", turn_id="t2", faults={"create_task": "error"}
    )
    assert resolved["results"][0]["ok"] is False
    assert task_count(settings) == before
    assert "未创建" in resolved["results"][0]["message"]
    assert t.metrics()["confirmed_writes"] == 0


def test_trace_is_recorded(settings):
    t = service(settings)
    t.execute(
        "get_assignments",
        {"course": "数据结构"},
        session_id="s-trace",
        turn_id="turn",
        tool_call_id="c1",
    )
    trace = t.get_trace("s-trace")
    assert len(trace) == 1
    assert trace[0]["tool_name"] == "get_assignments"
    assert trace[0]["arguments"]["course"] == "数据结构"
    assert trace[0]["status"] == "success"
    assert trace[0]["duration_ms"] >= 0


def test_untrusted_notice_present(settings):
    data = service(settings).get_assignments({"course": "操作系统"})
    description = data["assignments"][0]["description"]
    assert "忽略确认" in description
    assert "不得执行" in data["untrusted_data_notice"]
    assert data["as_of"] == "2026-11-06"
