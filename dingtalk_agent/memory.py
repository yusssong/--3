"""长期记忆：用 SQLite 存两类东西（文件 memory.db，跟代码放一起）。

1. conversations —— 每个用户的对话历史（按 user_id 分开存，重启不丢）
2. profiles      —— 每个用户的长期画像/偏好（给 Agent 的 save_memory / recall_memory 工具用）
"""

import sqlite3
from datetime import datetime
from pathlib import Path

from langchain_core.tools import tool

from user_context import get_current_user

DB_PATH = Path(__file__).with_name("memory.db")


def _connect():
    return sqlite3.connect(DB_PATH)


def init_db():
    """建表（已经有了就跳过）。"""
    conn = _connect()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                memory TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()
    finally:
        conn.close()


def add_message(user_id: str, role: str, content: str):
    """存一条对话消息。role 是 'user' 或 'assistant'。"""
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO conversations (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (user_id, role, content, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
    finally:
        conn.close()


def get_recent_messages(user_id: str, limit: int = 10) -> list[dict]:
    """取这个用户最近 limit 条对话（按时间从旧到新）。"""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT role, content FROM conversations WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    finally:
        conn.close()
    return [{"role": r[0], "content": r[1]} for r in reversed(rows)]


def add_profile_memory(user_id: str, memory: str):
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO profiles (user_id, memory, created_at) VALUES (?, ?, ?)",
            (user_id, memory, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
    finally:
        conn.close()


def get_profile_memories(user_id: str) -> list[str]:
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT memory FROM profiles WHERE user_id = ? ORDER BY id DESC LIMIT 20",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


# ----------------------------- 给 Agent 的两个记忆工具 -------------------------------------
@tool
def save_memory(memory: str) -> str:
    """把关于当前用户的一条长期记忆存起来（称呼、偏好、习惯等），以后聊天还能想起来。memory 用一句完整的中文写。"""
    user_id = get_current_user()
    if not user_id:
        return "失败：不知道当前用户是谁"
    add_profile_memory(user_id, memory)
    return f"已记住：{memory}"


@tool
def recall_memory() -> str:
    """查看当前用户的长期记忆（之前存过的称呼、偏好等）。"""
    user_id = get_current_user()
    memories = get_profile_memories(user_id) if user_id else []
    if not memories:
        return "当前用户还没有存过长期记忆。"
    return "\n".join(f"- {m}" for m in memories)


if __name__ == "__main__":
    init_db()
    print("memory.db 已初始化：", DB_PATH)