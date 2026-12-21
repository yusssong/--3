"""当前用户上下文。

Agent 工作线程每次处理消息前调用 set_current_user(user_id)，
工具函数里通过 get_current_user() 就知道“现在说话的人是谁”。
"""

import contextvars

_current_user_id = contextvars.ContextVar("current_user_id", default="")


def set_current_user(user_id: str):
    _current_user_id.set(user_id)


def get_current_user() -> str:
    return _current_user_id.get()