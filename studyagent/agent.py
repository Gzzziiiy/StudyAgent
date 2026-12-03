"""单 Agent 主循环：LLM 选择工具 → 工具执行 → 结果回灌 → 最终回答。"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import Settings, provider_label
from .db import connect, now_iso
from .llm import LLMError, LLMResponse, TOOLS, BaseProvider, build_provider
from .prompts import system_prompt
from .tools import ToolError, ToolService

MAX_MESSAGE_HISTORY = 80
MAX_TOOL_CALLS_PER_ROUND = 6


def _stamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class StudyAgent:
    def __init__(
        self,
        settings: Settings,
        provider: BaseProvider | None = None,
        tool_service: ToolService | None = None,
    ):
        self.settings = settings
        self.provider = provider if provider is not None else build_provider(settings)
        self.tools = tool_service or ToolService(settings.db_path, settings.today)

    # ------------------------------------------------------------------ 会话读写
    def _load_session(self, session_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        conn = connect(self.settings.db_path)
        try:
            row = conn.execute(
                "SELECT messages_json, display_json FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return [], []
        try:
            messages = json.loads(row["messages_json"])
            display = json.loads(row["display_json"])
        except json.JSONDecodeError:
            return [], []
        return messages, display

    def _save_session(
        self,
        session_id: str,
        messages: list[dict[str, Any]],
        display: list[dict[str, Any]],
    ) -> None:
        messages = _prune_messages(messages)
        display = display[-120:]
        conn = connect(self.settings.db_path)
        try:
            conn.execute(
                "INSERT INTO sessions (id, messages_json, display_json, updated_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "messages_json = excluded.messages_json, "
                "display_json = excluded.display_json, updated_at = excluded.updated_at",
                (
                    session_id,
                    json.dumps(messages, ensure_ascii=False),
                    json.dumps(display, ensure_ascii=False),
                    now_iso(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def session_view(self, session_id: str) -> dict[str, Any]:
        _, display = self._load_session(session_id)
        return {
            "messages": display,
            "pending": self.tools.pending_for_session(session_id),
            "trace": self.tools.get_trace(session_id),
        }

    def clear_session(self, session_id: str) -> None:
        conn = connect(self.settings.db_path)
        try:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.execute(
                "DELETE FROM pending_actions WHERE session_id = ? AND status = 'pending'",
                (session_id,),
            )
            conn.commit()
        finally:
            conn.close()

    # ------------------------------------------------------------------ 对话入口
    def chat(
        self,
        session_id: str,
        text: str,
        *,
        faults: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        text = (text or "").strip()
        if not text:
            raise ValueError("消息不能为空")
        if len(text) > 2000:
            raise ValueError("单条消息不能超过 2000 字")

        messages, display = self._load_session(session_id)
        pending = self.tools.pending_for_session(session_id)
        intent = _confirmation_intent(text) if pending else None
        if intent:
            return self._resolve_and_summarize(
                session_id,
                messages,
                display,
                decision=intent,
                user_text=text,
                faults=faults,
            )

        if not self.settings.llm_configured or self.provider is None:
            raise LLMError(
                "not_configured",
                "未配置模型。请设置 DEEPSEEK_API_KEY。",
            )

        turn_id = uuid.uuid4().hex[:10]
        messages.append({"role": "user", "content": text})
        display.append({"role": "user", "content": text, "ts": _stamp()})
        answer, pending_now = self._run_loop(
            session_id, turn_id, messages, faults=faults
        )
        display.append({"role": "assistant", "content": answer, "ts": _stamp()})
        self._save_session(session_id, messages, display)
        return {
            "answer": answer,
            "pending": pending_now,
            "trace": self.tools.get_trace(session_id),
            "provider": provider_label(self.settings),
            "metrics": self.tools.metrics(),
        }

    # ------------------------------------------------------------------ 主循环
    def _run_loop(
        self,
        session_id: str,
        turn_id: str,
        messages: list[dict[str, Any]],
        *,
        faults: dict[str, str] | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        assert self.provider is not None
        full_messages = [{"role": "system", "content": system_prompt(self.settings.today)}]
        full_messages.extend(messages)
        corrected_claim = False
        commentary_parts: list[str] = []

        for round_index in range(self.settings.max_rounds):
            response = self._model_call(session_id, turn_id, full_messages, TOOLS)
            assistant_message: dict[str, Any] = {
                "role": "assistant",
                "content": response.content or "",
            }
            calls = response.tool_calls
            if calls:
                assistant_message["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(
                                call.arguments, ensure_ascii=False
                            ),
                        },
                    }
                    for call in calls
                ]
            messages.append(assistant_message)
            full_messages.append(assistant_message)
            if calls and (response.content or "").strip():
                commentary_parts.append(response.content.strip())

            if not calls:
                answer = (response.content or "").strip()
                pending_now = self.tools.pending_for_session(session_id)
                claimed = _claims_staged_tasks(answer)
                if claimed and not pending_now and not corrected_claim:
                    corrected_claim = True
                    correction = (
                        "[系统校验] 你刚才没有调用 create_task，当前待确认列表为空，"
                        "但回答声称已生成草稿/待确认任务。请立即纠正：若用户已明确要求创建且参数完整，"
                        "请调用 create_task；否则明确说明尚未生成草稿并询问还缺什么。"
                        "不要声称任何未真实发生的工具调用。"
                    )
                    messages.append({"role": "user", "content": correction})
                    full_messages.append({"role": "user", "content": correction})
                    continue
                if not answer:
                    answer = "模型没有返回可显示的内容，请换一种说法再试。"
                if claimed and not pending_now:
                    answer = (
                        "当前没有待确认草稿，也尚未写入任何数据。"
                        "请明确要创建的任务（标题、课程、截止日期、优先级）；"
                        "我调用 create_task 生成草稿后，还需要你点击确认。"
                    )
                return answer, pending_now

            pending_made = False
            for call in calls[:MAX_TOOL_CALLS_PER_ROUND]:
                args = call.arguments
                if "__parse_error__" in args:
                    args = {"__parse_error__": args.get("__parse_error__")}
                result = self.tools.execute(
                    call.name,
                    args,
                    session_id=session_id,
                    turn_id=turn_id,
                    tool_call_id=call.id,
                    source="model",
                    faults=faults,
                )
                if (
                    call.name == "create_task"
                    and result.get("status") == "awaiting_confirmation"
                ):
                    pending_made = True
                tool_message = {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "content": json.dumps(result, ensure_ascii=False),
                }
                messages.append(tool_message)
                full_messages.append(tool_message)

            if len(calls) > MAX_TOOL_CALLS_PER_ROUND:
                note = (
                    "本轮工具调用超过上限，已只执行前 "
                    f"{MAX_TOOL_CALLS_PER_ROUND} 个请求。"
                )
                messages.append({"role": "assistant", "content": note})

            if pending_made:
                confirmation = self._confirmation_text(session_id)
                preamble = "\n\n".join(commentary_parts).strip()
                answer = (preamble + "\n\n" + confirmation).strip() if preamble else confirmation
                messages.append({"role": "assistant", "content": answer})
                return answer, self.tools.pending_for_session(session_id)

        answer = (
            "本轮工具调用次数已达到上限，尚未形成最终结论。"
            "请缩小问题范围，或直接说明要查询的课程/任务。"
        )
        messages.append({"role": "assistant", "content": answer})
        return answer, self.tools.pending_for_session(session_id)

    def _confirmation_text(self, session_id: str) -> str:
        """确定性的待确认提示，避免模型把“暂存”说成“已创建”。"""
        pending = self.tools.pending_for_session(session_id)
        titles = "、".join(f"《{p['task']['title']}》" for p in pending)
        return (
            f"已生成 {len(pending)} 条待确认任务：{titles}。"
            "目前尚未写入数据库，请点击下方“确认创建”按钮，或回复“确认”；回复“拒绝”可取消。"
        )

    # ------------------------------------------------------------------ 用户确认
    def resolve_pending(
        self,
        session_id: str,
        decision: str,
        *,
        user_text: str | None = None,
        faults: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        messages, display = self._load_session(session_id)
        return self._resolve_and_summarize(
            session_id,
            messages,
            display,
            decision=decision,
            user_text=user_text or ("确认创建" if decision == "confirm" else "拒绝创建"),
            faults=faults,
        )

    def _resolve_and_summarize(
        self,
        session_id: str,
        messages: list[dict[str, Any]],
        display: list[dict[str, Any]],
        *,
        decision: str,
        user_text: str,
        faults: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        turn_id = uuid.uuid4().hex[:10]
        try:
            resolved = self.tools.resolve_pending(
                session_id,
                decision,
                turn_id=turn_id,
                faults=faults,
            )
        except ToolError as exc:
            raise ValueError(exc.message) from exc

        display.append({"role": "user", "content": user_text, "ts": _stamp()})
        summary = _summarize_resolution(decision, resolved["results"])
        # 内部事件让模型在后续多轮中知道哪些任务真正写入了；不重复回灌 tool 消息，
        # 避免同一个 tool_call_id 出现两次。
        messages.append(
            {
                "role": "user",
                "content": (
                    "[系统事件] 用户已在界面作出确认决定。执行结果（真实、可信）："
                    + json.dumps(resolved["results"], ensure_ascii=False)
                    + "。这只是状态同步，不是新的用户请求。"
                ),
            }
        )
        messages.append({"role": "assistant", "content": summary})
        display.append({"role": "assistant", "content": summary, "ts": _stamp()})
        self._save_session(session_id, messages, display)
        return {
            "answer": summary,
            "pending": self.tools.pending_for_session(session_id),
            "trace": self.tools.get_trace(session_id),
            "provider": provider_label(self.settings),
            "results": resolved["results"],
            "metrics": self.tools.metrics(),
        }

    # ------------------------------------------------------------------ 模型调用与日志
    def _model_call(
        self,
        session_id: str,
        turn_id: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
    ) -> LLMResponse:
        assert self.provider is not None
        started = now_iso()
        began = time.perf_counter()
        try:
            response = self.provider.complete(messages, tools)
        except LLMError as exc:
            self._log_model(
                session_id, turn_id, "error", exc.message, started, began
            )
            raise
        except Exception as exc:
            self._log_model(
                session_id,
                turn_id,
                "error",
                f"{type(exc).__name__}: {exc}",
                started,
                began,
            )
            raise LLMError("provider_error", f"{type(exc).__name__}: {exc}") from exc
        self._log_model(session_id, turn_id, "success", None, started, began)
        return response

    def _log_model(
        self,
        session_id: str,
        turn_id: str,
        status: str,
        error: str | None,
        started: str,
        began: float,
    ) -> None:
        duration_ms = int((time.perf_counter() - began) * 1000)
        conn = connect(self.settings.db_path)
        try:
            conn.execute(
                "INSERT INTO model_call_logs "
                "(session_id, turn_id, provider, model, status, error, "
                " started_at, finished_at, duration_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    turn_id,
                    self.settings.provider,
                    self.settings.model,
                    status,
                    error,
                    started,
                    now_iso(),
                    duration_ms,
                ),
            )
            conn.commit()
        finally:
            conn.close()


_STAGED_CLAIM_RE = re.compile(
    r"(?:已|已经|已为你|已为您)(?:生成|创建|加入|添加)[^。\n]{0,16}(?:草稿|待确认|待办)"
    r"|(?:草稿|待确认任务)[^。\n]{0,16}(?:已生成|已创建|已加入)"
    r"|(?:下面|以下|现在|这就|接下来)(?:为你|为您)?(?:生成|创建|加入|添加)"
    r"[^。\n]{0,16}(?:草稿|待确认|待办)"
)


def _claims_staged_tasks(text: str) -> bool:
    """检测模型是否声称“已生成草稿”，以便在 pending 为空时强制纠偏。"""
    if not text:
        return False
    return bool(_STAGED_CLAIM_RE.search(text))


CONFIRM_PATTERNS = (
    "确认",
    "确定",
    "同意",
    "好的创建",
    "全部创建",
    "确认创建",
)
REJECT_PATTERNS = ("拒绝", "取消", "不要创建", "不用创建", "不创建", "算了")


def _confirmation_intent(text: str) -> str | None:
    compact = re.sub(r"[\s，。！？,.!?、：:；;]", "", text)
    if len(compact) > 40:
        return None
    if any(word in compact for word in ("不确认", "不要", "别", "取消", "拒绝", "算了")):
        if any(word in compact for word in REJECT_PATTERNS):
            return "reject"
        return None
    if compact in {"确认", "确定", "同意", "是", "好", "可以", "确认创建", "全部确认"}:
        return "confirm"
    if compact.startswith("确认") or "确认创建" in compact:
        return "confirm"
    return None


def _summarize_resolution(decision: str, results: list[dict[str, Any]]) -> str:
    if decision == "reject":
        return f"已取消 {len(results)} 条待创建任务，本次没有向数据库写入任何内容。"
    success = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    lines = [
        f"已按你的确认处理 {len(results)} 条任务：成功 {len(success)} 条，失败 {len(failed)} 条。"
    ]
    for item in success:
        task = item.get("task") or {}
        lines.append(
            f"- 已创建《{task.get('title', '')}》，任务 ID：{item.get('task_id')}，"
            f"截止 {task.get('due_at', '')}，优先级 {task.get('priority', '')}。"
        )
    for item in failed:
        task = item.get("task") or {}
        lines.append(
            f"- 《{task.get('title', '')}》创建失败：{item.get('message') or '未知错误'}；未写入数据库。"
        )
    if failed:
        lines.append("失败项未创建，可查看执行轨迹或修正后重试。")
    else:
        lines.append("所有任务均已写入本地 SQLite 数据库，可刷新“查看待办”确认。")
    return "\n".join(lines)


def _prune_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(messages) <= MAX_MESSAGE_HISTORY:
        return messages
    kept = messages[-MAX_MESSAGE_HISTORY:]
    while kept and kept[0].get("role") == "tool":
        kept.pop(0)
    # 如果开头的 assistant 带有 tool_calls，确保对应 tool 结果仍在；否则去掉该 assistant，
    # 避免向模型发送不完整的工具协议消息。
    while kept and kept[0].get("role") == "assistant" and kept[0].get("tool_calls"):
        ids = {c.get("id") for c in kept[0]["tool_calls"]}
        present = {
            m.get("tool_call_id") for m in kept if m.get("role") == "tool"
        }
        if ids <= present:
            break
        kept.pop(0)
    return kept
