"""Flask Web 界面与 JSON API。"""
from __future__ import annotations

import os
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request, session

from .agent import StudyAgent
from .config import Settings, load_settings, provider_label
from .db import connect, db_stats, init_db
from .llm import LLMError


def _load_secret(base_dir: Path) -> str:
    env = os.getenv("STUDYAGENT_SECRET_KEY")
    if env:
        return env
    path = base_dir / "data" / ".secret_key"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    value = secrets.token_hex(32)
    path.write_text(value, encoding="utf-8")
    return value


def create_app(
    settings: Settings | None = None,
    provider: Any | None = None,
    agent: StudyAgent | None = None,
) -> Flask:
    settings = settings or load_settings()
    init_db(settings.db_path)
    app = Flask(
        __name__,
        template_folder=str(settings.base_dir / "templates"),
        static_folder=str(settings.base_dir / "static"),
    )
    app.secret_key = _load_secret(settings.base_dir)
    app.config.update(
        MAX_CONTENT_LENGTH=64 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        JSON_AS_ASCII=False,
    )
    study_agent = agent or StudyAgent(settings, provider=provider)
    app.extensions["studyagent"] = study_agent

    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self'; script-src 'self'; connect-src 'self'; "
            "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        )
        return resp

    def sid() -> str:
        if "sid" not in session:
            session["sid"] = uuid.uuid4().hex
            session.permanent = True
        return session["sid"]

    @app.get("/")
    def index():
        return render_template(
            "index.html",
            today=settings.today.isoformat(),
            weekday="一二三四五六日"[settings.today.weekday()],
            configured=settings.llm_configured,
            provider=provider_label(settings),
        )

    @app.get("/api/bootstrap")
    def bootstrap():
        return jsonify(
            {
                "ok": True,
                "configured": settings.llm_configured,
                "provider": provider_label(settings),
                "model": settings.model,
                "today": settings.today.isoformat(),
                "weekday": "一二三四五六日"[settings.today.weekday()],
                "stats": db_stats(settings.db_path),
                "metrics": study_agent.tools.metrics(),
                "session": study_agent.session_view(sid()),
                "demo_mode": settings.demo_mode,
            }
        )

    @app.post("/api/chat")
    def chat():
        data = request.get_json(silent=True) or {}
        text = data.get("message")
        if not isinstance(text, str) or not text.strip():
            return jsonify({"ok": False, "error": "消息不能为空", "code": "bad_request"}), 400
        if len(text) > 2000:
            return jsonify({"ok": False, "error": "单条消息不能超过 2000 字", "code": "bad_request"}), 400
        try:
            result = study_agent.chat(sid(), text)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc), "code": "bad_request"}), 400
        except LLMError as exc:
            status = 503 if exc.code == "not_configured" else 502
            return (
                jsonify(
                    {
                        "ok": False,
                        "error": exc.user_message(),
                        "code": exc.code,
                    }
                ),
                status,
            )
        return jsonify({"ok": True, **result, "stats": db_stats(settings.db_path)})

    @app.post("/api/confirm")
    def confirm():
        data = request.get_json(silent=True) or {}
        decision = data.get("decision")
        if decision not in {"confirm", "reject"}:
            return jsonify({"ok": False, "error": "decision 必须是 confirm 或 reject"}), 400
        try:
            result = study_agent.resolve_pending(sid(), decision)
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc), "code": "no_pending"}), 409
        return jsonify({"ok": True, **result, "stats": db_stats(settings.db_path)})

    @app.post("/api/reset")
    def reset():
        session_id = sid()
        study_agent.clear_session(session_id)
        return jsonify({"ok": True, "session": study_agent.session_view(session_id)})

    @app.get("/api/trace")
    def trace():
        return jsonify(
            {
                "ok": True,
                "trace": study_agent.tools.get_trace(sid()),
                "metrics": study_agent.tools.metrics(),
            }
        )

    @app.get("/api/health")
    def health():
        return jsonify(
            {
                "ok": True,
                "service": "StudyAgent",
                "time": datetime.now().astimezone().isoformat(timespec="seconds"),
                "configured": settings.llm_configured,
            }
        )

    @app.errorhandler(413)
    def too_large(_):
        return jsonify({"ok": False, "error": "请求体过大"}), 413

    @app.errorhandler(404)
    def not_found(_):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "接口不存在"}), 404
        return render_template("404.html"), 404

    return app
