"""初始化 / 重置本地演示数据库。

    python -m studyagent.seed --reset
"""
from __future__ import annotations

import argparse

from .config import load_settings
from .db import db_stats, init_db


def main() -> int:
    parser = argparse.ArgumentParser(description="StudyAgent 数据库初始化")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="删除现有数据库并重新写入 4 条作业、5 条待办",
    )
    args = parser.parse_args()
    settings = load_settings()
    init_db(settings.db_path, reset=args.reset)
    stats = db_stats(settings.db_path)
    print(f"数据库：{settings.db_path}")
    print(f"作业 {stats['assignments']} 条，待办 {stats['tasks']} 条")
    print(f"业务基准日：{settings.today.isoformat()}")
    if args.reset:
        print("已重置为初始演示数据。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
