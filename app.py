"""StudyAgent 启动入口。

本地运行：
    python app.py
"""
from __future__ import annotations

import os

from studyagent.web import create_app

app = create_app()


if __name__ == "__main__":
    app.run(
        host=os.getenv("STUDYAGENT_HOST", "127.0.0.1"),
        port=int(os.getenv("STUDYAGENT_PORT", "5002")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1",
    )
