"""Agent 工作线程：消费者之一。

   订阅 chat:tasks → 拿到一条任务 → 带上这个用户的对话历史跑 deepagent
   → 把回答 publish 到 chat:answers（给回复线程去发）
"""

import threading
import traceback

from agent_core import build_agent
from memory import init_db, add_message, get_recent_messages
from queue_bus import listen, publish_answer, TASK_CHANNEL
from user_context import set_current_user

_agent = None     # 全局只建一次 Agent（建一次要加载模型配置，别每条消息都重来）


def _get_agent():
    global _agent
    if _agent is None:
        _agent = build_agent()
    return _agent


def _message_text(msg) -> str:
    """从最后一条 AI 消息里把文字取出来（兼容不同的 content 结构）。"""
    text = getattr(msg, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts).strip()
    return str(content)


def handle_task(task: dict):
    """处理一条任务（由 queue_bus.listen 收到 chat:tasks 消息时调用）。"""
    user_id = task.get("user_id") or ""
    text = (task.get("text") or "").strip()
    if not text:
        return

    set_current_user(user_id)     # 让工具知道现在说话的是谁

    # ① 取这个用户最近的对话历史，拼成 messages（长期记忆的“对话上下文”部分）
    history = get_recent_messages(user_id, limit=10)
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    messages.append({"role": "user", "content": text})

    # ② 跑 deepagent
    try:
        state = _get_agent().invoke(
            {"messages": messages},
            config={"configurable": {"thread_id": user_id}},
        )
        answer = _message_text(state["messages"][-1])
        if not answer:
            answer = "（模型没有返回内容）"
    except Exception as e:
        traceback.print_exc()
        answer = f"抱歉，处理的时候出错了：{e}"

    # ③ 存历史（下次还能接着聊）
    add_message(user_id, "user", text)
    add_message(user_id, "assistant", answer)

    # ④ 把回答丢进回答队列，让回复线程去发给钉钉
    publish_answer({
        "user_id": user_id,
        "text": answer,
        "session_webhook": task.get("session_webhook", ""),
    })


def start_agent_worker():
    """在后台线程里监听 chat:tasks。"""
    init_db()
    t = threading.Thread(target=listen, args=(TASK_CHANNEL, handle_task), daemon=True, name="agent-worker")
    t.start()
    return t


if __name__ == "__main__":
    # 单独跑这个文件：只启动 Agent 工作线程，方便调试
    print("Agent 工作线程启动，等待 chat:tasks 里的任务...")
    init_db()
    listen(TASK_CHANNEL, handle_task)