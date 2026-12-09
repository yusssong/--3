"""主从架构（create_agent + 中间件版）

对照 20261208/主从结构.py：
- 不再手写 StateGraph / ToolNode / route / _stamp_rounds
- 主 agent 与从 agent 都由 create_agent 创建
- todos 通过 state_schema 扩展进 state
- 动态提示词、轮次提醒、重试、摘要全部由中间件完成
"""

import os
from pathlib import Path
from typing import Callable, Literal

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
    SummarizationMiddleware,
    wrap_model_call,
    wrap_tool_call,
)
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langchain.tools.tool_node import ToolCallRequest
from langgraph.prebuilt import ToolRuntime
from langgraph.types import Command
from pydantic import BaseModel, Field


load_dotenv(Path(__file__).parent / ".env")

API_KEY = os.getenv("API_KEY")

# 主模型：负责思考和派活
ds_model = ChatOpenAI(
    model="deepseek-flash",
    base_url="https://api.deepseek.com",
    api_key=API_KEY,
)

# 备用模型：本地 Ollama，用来兜底和做摘要
qwen_model = ChatOpenAI(
    model="qwen3.5:4b",
    base_url="http://localhost:11434/v1",
    api_key="111",
)


# ============ 1. 子智能体能用的两个小工具 ============
@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。"""
    data = {
        "北京": "晴，18°C，北风 2 级",
        "上海": "多云，22°C，东风 3 级",
        "广州": "小雨，26°C，南风 2 级",
    }
    return data.get(city, f"{city}：晴，20°C")


@tool
def calculate(expression: str) -> str:
    """计算只含数字和 + - * / 括号的算术表达式。"""
    allowed = set("0123456789+-*/(). ")
    if not expression or any(ch not in allowed for ch in expression):
        return "无法计算：表达式只允许数字和 + - * / 括号"
    return str(eval(expression, {"__builtins__": {}}, {}))


# ============ 2. 子智能体：create_agent 三行搞定 ============
# 只有两个工具，没有 task / todo_write，所以它物理上无法再派活、也无法改任务表
SUB_SYSTEM = (
    "你是从智能体。完成交给你的这一项任务，然后用简短中文给出最终答案。"
    "你不能再派发任务。"
)

worker_agent = create_agent(
    model=ds_model,
    tools=[get_weather, calculate],
    system_prompt=SUB_SYSTEM,
)


# ============ 3. 主 agent 的状态与任务清单 ============
PENDING = "pending"
RUNNING = "in_progress"
DONE = "completed"
STATUS_ALIAS = {
    "pending": PENDING,
    "in_progress": RUNNING,
    "completed": DONE,
    "未进行": PENDING,
    "正在进行": RUNNING,
    "完成": DONE,
}


class MasterState(AgentState):
    """在 agent 默认状态上，多开一格 todos。"""

    todos: list[dict]


class Todo(BaseModel):
    """一条任务。模型每次提交整份列表，并自己填写状态。"""

    content: str = Field(description="任务内容")
    status: Literal[
        "pending", "in_progress", "completed", "未进行", "正在进行", "完成"
    ] = Field(description="pending 未进行，in_progress 正在进行，completed 完成")


def validate_todos(todos: list) -> list[dict]:
    """整表替换，最多 20 条，只能有一个 in_progress。"""
    if not isinstance(todos, list):
        raise ValueError("todos must be a list")
    if len(todos) > 20:
        raise ValueError("Max 20 todos allowed")

    validated: list[dict] = []
    running = 0
    for index, todo in enumerate(todos):
        if isinstance(todo, Todo):
            todo = todo.model_dump()
        if not isinstance(todo, dict):
            raise ValueError(f"todos[{index}] must be an object")
        content = str(todo.get("content", "")).strip()
        status = STATUS_ALIAS.get(str(todo.get("status", PENDING)).strip(), "")
        if not content:
            raise ValueError(f"todos[{index}] requires content")
        if not status:
            raise ValueError(f"todos[{index}] has invalid status '{todo.get('status')}'")
        if status == RUNNING:
            running += 1
        validated.append({"content": content, "status": status})

    if running > 1:
        raise ValueError("Only one todo can be in_progress at a time")
    return validated


def render_todos(todos: list[dict]) -> str:
    if not todos:
        return "No todos."
    mark = {PENDING: "[ ]", RUNNING: "[>]", DONE: "[x]"}
    lines = [f"{mark[todo['status']]} {todo['content']}" for todo in todos]
    done = sum(todo["status"] == DONE for todo in todos)
    lines.append(f"\n({done}/{len(todos)} completed)")
    return "\n".join(lines)


def _reply(text: str, tool_call_id: str, **state_update) -> Command:
    """回一条 ToolMessage，同时可以把状态一起写回。"""
    update = {
        "messages": [ToolMessage(content=text, tool_call_id=tool_call_id)],
        **state_update,
    }
    return Command(update=update)


@tool
def todo_write(todos: list[Todo], runtime: ToolRuntime) -> Command:
    """提交完整任务列表并更新每项状态。根据最新执行结果改写整表，不要只改一条。"""
    tool_call_id = runtime.tool_call_id or ""
    try:
        validated = validate_todos(todos)
    except ValueError as exc:
        return _reply(f"Error: {exc}", tool_call_id)
    return _reply(render_todos(validated), tool_call_id, todos=validated)


# ============ 4. 动态提示词中间件 ============
# 一手干两件事：
#   1) 每次调模型前，把当前 todo 看板拼进系统提示（替代老师手写的 f"...{render_todos()}"）
#   2) 连续 3 轮没调用 todo_write，就追加一条 <reminder>（替代 _stamp_rounds 那套计数）
MASTER_PROMPT = """你是主智能体，自己不查天气、不算数。
用 todo_write 维护任务列表。每次调用都提交完整列表，每一项包含 content 和 status。
status 只能是 pending（未进行）、in_progress（正在进行）、completed（完成）。
同时只能有一个 in_progress。列表最多 20 项。
用 task 把当前 in_progress 的任务派给从智能体。从智能体有一份全新对话，只能查天气和做算术，不能再调用 task，也不能改任务列表。你只能看到它的最终文字，看不到它的工具过程。

规则：
- 多步任务开始前，先 todo_write。一项设为 in_progress，其余设为 pending。
- 然后调用 task。prompt 必须自包含：从智能体看不到主对话，前面已经得到的数字要写进 prompt。
- 看到最终文字后，再 todo_write 提交整表。结果足够就改为 completed，并把下一项改为 in_progress；结果不够就改回 pending。
- 一次回复里只调用一个工具。
- 如果收到 <reminder>Update your todos.</reminder>，下一动作必须是 todo_write。
- 全部 completed 后，用中文汇总最终答案，不要再调用工具。
"""

REMINDER_TEXT = "<reminder>Update your todos.</reminder>"


def _rounds_without_todo(messages: list) -> int:
    """从后往前数：连续几条不是 todo_write 的工具结果。"""
    count = 0
    for message in reversed(messages):
        if getattr(message, "type", "") != "tool":
            continue
        if getattr(message, "name", "") == "todo_write":
            break
        count += 1
    return count


class DynamicPromptMiddleware(AgentMiddleware):
    """把 todos 渲染进系统提示，并在长时间不更新清单时提醒。"""

    def before_model(self, state, runtime):
        messages = list(state.get("messages") or [])
        last = messages[-1] if messages else None
        # 上一条已经是提醒，就不要再叠一条
        if last is not None and getattr(last, "type", "") == "human":
            if REMINDER_TEXT in str(getattr(last, "content", "")):
                return None
        rounds = _rounds_without_todo(messages)
        if rounds > 0 and rounds % 3 == 0:
            return {"messages": [HumanMessage(content=REMINDER_TEXT)]}
        return None

    def wrap_model_call(self, request: ModelRequest, handler):
        todos = list(request.state.get("todos") or [])
        prompt = f"{MASTER_PROMPT}\n\n当前任务列表：\n{render_todos(todos)}"
        return handler(request.override(system_message=SystemMessage(content=prompt)))


dynamic_prompt_middleware = DynamicPromptMiddleware()


# ============ 5. 重试 / 降级 中间件 ============
@wrap_model_call
def retry_model(
    request: ModelRequest,
    handler: Callable[[ModelRequest], ModelResponse],
) -> ModelResponse:
    """主模型连续失败 3 次，就换本地 qwen 再试一次。"""
    last_error: Exception | None = None
    for _ in range(3):
        try:
            return handler(request)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    try:
        return handler(request.override(model=qwen_model))
    except Exception:
        raise last_error  # type: ignore[misc]


# 禁止调用的工具名（按需增减）
BLOCKED_TOOLS = {"delete_file", "shell"}


@wrap_tool_call
def retry_tool(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage],
) -> ToolMessage:
    """黑名单直接拦下；工具执行失败就重试 3 次。"""
    name = request.tool_call.get("name", "")
    tool_call_id = request.tool_call.get("id", "")
    if name in BLOCKED_TOOLS:
        return ToolMessage(content=f"工具 {name} 被禁止调用", tool_call_id=tool_call_id)

    last_error: Exception | None = None
    for _ in range(3):
        try:
            return handler(request)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    return ToolMessage(content=f"工具执行失败：{last_error}", tool_call_id=tool_call_id)


summarization_middleware = SummarizationMiddleware(
    model=qwen_model,
    trigger=("messages", 20),
    keep=("messages", 8),
)


# ============ 6. task 工具：主调从 ============
def _final_text(messages: list) -> str:
    """子智能体内部的工具过程不返回，只取最后一条没有工具调用的回复。"""
    for message in reversed(messages):
        if getattr(message, "tool_calls", None):
            continue
        if getattr(message, "type", "") == "ai":
            content = message.content
            return content if isinstance(content, str) else str(content)
    return "(no summary)"


@tool
def task(prompt: str, runtime: ToolRuntime) -> Command:
    """用全新对话启动从智能体，只把最终文字交回主对话。从智能体不能再调用 task。"""
    tool_call_id = runtime.tool_call_id or ""
    if not prompt.strip():
        return _reply("Error: prompt is required", tool_call_id)

    todos = list(runtime.state.get("todos") or [])
    running = [item for item in todos if item["status"] == RUNNING]
    if len(running) != 1:
        if not running:
            return _reply(
                "没有 in_progress 的任务。请先用 todo_write 把一项标为 in_progress。",
                tool_call_id,
            )
        return _reply("in_progress 的任务超过一个，无法执行。", tool_call_id)

    print("\n[Subagent started]")
    result = worker_agent.invoke(
        {"messages": [HumanMessage(content=prompt)]},
        config={"recursion_limit": 60},
    )
    for message in result["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            print(f"  [sub] {call['name']}: {call['args']}")
    print("[Subagent done]")
    return _reply(_final_text(result["messages"]), tool_call_id)


# ============ 7. 组装主 agent ============
master_agent = create_agent(
    model=ds_model,
    tools=[todo_write, task],
    system_prompt=MASTER_PROMPT,
    middleware=[
        retry_model,
        retry_tool,
        dynamic_prompt_middleware,
        summarization_middleware,
    ],
    state_schema=MasterState,
)


def _show(message) -> None:
    tool_calls = getattr(message, "tool_calls", None)
    if tool_calls:
        for call in tool_calls:
            print(f"  -> {call['name']}({call['args']})")
        return
    if getattr(message, "type", "") == "tool":
        print(f"  <- {message.name}: {message.content}")
        return
    print(f"  {message.content}")


if __name__ == "__main__":
    question = "先查北京天气，再查上海天气，最后比较两地的温差？"
    for event in master_agent.stream(
        {
            "messages": [HumanMessage(content=question)],
            "todos": [],
        },
        stream_mode="updates",
    ):
        for node, update in event.items():
            print(f"\n[{node}]")
            if not isinstance(update, dict):
                continue
            if update.get("todos"):
                print(render_todos(update["todos"]))
            if update.get("messages"):
                _show(update["messages"][-1])
