# -*- coding: utf-8 -*-
"""

定义人设、prompt模板、会话记忆

整体结构：  PROMPT | 模型   ——再用 RunnableWithMessageHistory 包一层“记忆”
调用时通过 config 传入 session_id，框架就会自动：
    进来先读该 session 的历史 -> 拼进 prompt -> 调模型 -> 把这一问一答写回历史
"""

from typing import Dict

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables.history import RunnableWithMessageHistory

from llm_factory import get_llm


SYSTEM_PROMPT = (
    "你是一个聊天助手，你的语言风格很幽默，可以参考郭德纲的语言风格，可以适当使用网络流行语。"
    "回答尽量简短，能一句话说清就一句话。"
)

# 注意这里写的是 {persona} 而不是固定文本：
# 每次调用前再把“默认人设”或“用户传入的人设”填进去，这样同一个人设模板可以服务所有人
PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", "{persona}"),
        MessagesPlaceholder(variable_name="history"),
        ("human", "{input}"),
    ]
)

# 进程内的会话存储：session_id -> 该会话的消息列表
# 注意：存在内存里，重启服务就没了；换成 Redis / MySQL 只改这一个函数
_HISTORY_STORE: Dict[str, InMemoryChatMessageHistory] = {}

# 进程内的人设存储：session_id -> 那个人设
# 这样前端只在第一句带上 persona，后面继续聊也会一直沿用
_PERSONA_STORE: Dict[str, str] = {}


def get_session_history(session_id: str) -> InMemoryChatMessageHistory:
    """按 session_id 取历史，第一次来就新建一个空的历史对象。"""
    if session_id not in _HISTORY_STORE:
        _HISTORY_STORE[session_id] = InMemoryChatMessageHistory()
    return _HISTORY_STORE[session_id]


def resolve_persona(session_id: str, persona: str | None = None) -> str:
    """决定这一轮用哪个人设。

    传了新的 -> 覆盖并记到该会话；
    没传 -> 用这个会话上次记下的；再没有 -> 用默认人设。
    """
    text = (persona or "").strip()
    if text:
        _PERSONA_STORE[session_id] = text
        return text
    return _PERSONA_STORE.get(session_id, SYSTEM_PROMPT)


def build_chain(provider: str = "", persona: str | None = None):
    """PROMPT | 模型，再包一层带记忆的壳。

    persona 会通过 prompt.partial() 绑定到 system 消息上，
    所以传了人设就是一个全新的 SystemPrompt，不再是默认那句。
    """
    prompt = PROMPT.partial(persona=(persona or "").strip() or SYSTEM_PROMPT)
    return RunnableWithMessageHistory(
        prompt | get_llm(provider),
        get_session_history,
        input_messages_key="input",      # 本轮问题在这个字段里
        history_messages_key="history",  # 历史消息塞到这个占位符里
    )


def session_config(session_id: str) -> dict:
    """RunnableWithMessageHistory 认的就是这个 config 结构。"""
    return {"configurable": {"session_id": session_id}}


def list_sessions() -> list[dict]:
    return [
        {"session_id": sid, "messages": len(history.messages)}
        for sid, history in _HISTORY_STORE.items()
    ]


def _role_name(message) -> str:
    """把消息类型统一成 human / ai / system 这种好读的名字。

    流式写回的历史里，助手消息是 AIMessageChunk，直接取 type 会得到 "AIMessageChunk"，
    所以在展示时统一翻译成 "ai"。
    """
    kind = message.type
    if kind in ("ai", "AIMessageChunk"):
        return "ai"
    return kind


def get_history(session_id: str) -> list[dict]:
    """只读查询，不会顺手创建空会话。"""
    history = _HISTORY_STORE.get(session_id)
    if history is None:
        return []
    return [
        {"role": _role_name(message), "content": message.content}
        for message in history.messages
    ]


def clear_history(session_id: str) -> bool:
    """清空某个会话的记忆，连带人设一起清掉。"""
    _PERSONA_STORE.pop(session_id, None)
    return _HISTORY_STORE.pop(session_id, None) is not None


def get_persona(session_id: str) -> str:
    """查看某会话当前用的人设，调试用。"""
    return _PERSONA_STORE.get(session_id, SYSTEM_PROMPT)
