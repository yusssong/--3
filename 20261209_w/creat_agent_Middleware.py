<<<<<<< HEAD
'''
主从agent + 四个Middleware
0.模型配置
1.创建主agent
2.创建从agent-封装成工具
3.调用子agent—tool
4.中间件
'''
from pathlib import Path

from dotenv import load_dotenv
from langchain.tools import tool
from langchain_openai import ChatOpenAI

import os

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from typing import Callable, Literal

from langchain.agents.middleware import AgentState
from langgraph.prebuilt import ToolRuntime
from langgraph.types import Command
from pydantic import BaseModel, Field

from langchain.agents.middleware import (
    AgentMiddleware,
    ModelRequest,
    ModelResponse,
    SummarizationMiddleware,
    wrap_model_call,
    wrap_tool_call,
)
from langchain.tools.tool_node import ToolCallRequest


# 取父目录（可能相对）再取一下绝对路径
load_dotenv(Path(__file__).parent.resolve() / ".env") 

ds_model = ChatOpenAI(
    model="deepseek-flash",
    api_key=os.getenv("API_KEY"),
    base_url="https://api.deepseek.com",
)

qwen_model = ChatOpenAI(
    model="qwen3.5:4b",
    api_key="111",
    base_url="http://localhost:11434/v1",
)


# 状态、常量、校验等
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

# agent 默认只有 messages 一格，todos 得自己开，不开后面写不进去
class MasterState(AgentState):
    todos: list[dict]


@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气"""
    data = {
        "北京": "晴天,18°C",
        "上海": "多云,22°C",
        "广州": "阴天,26°C",
        "成都": "小雨,10°C",
    }
    return data.get(city, f"{city}太阳大大滴有,30°C")

@tool
def calculate(expression: str) -> str:
    """计算只含数字和 + - * / 括号的算术表达式。"""
    allowed = set("0123456789+-*/(). ") # 允许出现的字符
    # 如果表达式为空 or 包含不在allowed中的字符 -> 返回错误信息
    if not expression or any(ch not in allowed for ch in expression):
        return "无法计算：表达式只允许数字和 + - * / 括号"
    return str(eval(expression, {"__builtins__": {}}, {})) # 安全计算表达式，清空内置函数

# 软约束，真正不能派发的原因是列表内没有调用函数task
sub_system = "你是从智能体。完成交给你的这一项任务，然后用简短中文给出最终答案。你不能再派发任务。"

worker_agent = create_agent(
    model=ds_model,
    tools=[get_weather, calculate],
    system_prompt=sub_system,
)

# 定义一个数据结构Todo，任务应该长啥样
class Todo(BaseModel):
    """一条任务。模型每次提交整份列表，并自己填写状态。"""
    content: str = Field(description="任务内容")
    status: Literal["pending", "in_progress", "completed", "未进行", "正在进行", "完成"] = Field(
        description="pending 未进行，in_progress 正在进行，completed 完成"
    )
# 返回规范化字典列表
def validate_todos(todos: list) -> list[dict]:
    """整表替换，最多 20 条，只能有一个 in_progress。"""
    if not isinstance(todos, list):
        raise ValueError("todos must be a list")
    if len(todos) > 20:
        raise ValueError("Max 20 todos allowed")

    validated = [] # 放行名单
    running = 0 # 计数器
    for i, todo in enumerate(todos):
        if isinstance(todo, Todo):
            todo = todo.model_dump() # 转换为字典
        if not isinstance(todo, dict):
            raise ValueError(f"todos[{i}] must be an object（dict）")
        content = str(todo.get("content", "")).strip()
        status = STATUS_ALIAS.get(str(todo.get("status", PENDING)).strip(), "")
        if not content:
            raise ValueError(f"todos[{i}] requires content")
        if not status:
            raise ValueError(f"todos[{i}] has invalid status")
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
    lines = [f"{mark[t['status']]} {t['content']}" for t in todos]
    done = sum(t["status"] == DONE for t in todos)
    lines.append(f"\n({done}/{len(todos)} completed)")
    return "\n".join(lines)


def _reply(text: str, tool_call_id: str, **state_update) -> Command:
    update = {"messages": [ToolMessage(content=text, tool_call_id=tool_call_id)], **state_update}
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


# 主agent的系统提示词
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


# 从后往前数：连续几条不是 todo_write 的工具结果
def _rounds_without_todo(messages: list) -> int:
    count = 0
    for message in reversed(messages):
        if getattr(message, "type", "") != "tool":
            continue
        if getattr(message, "name", "") == "todo_write":
            break
        count += 1
    return count


# 动态提示词：调模型前把看板拼进 system prompt，查看有没有太久没更新清单
class DynamicPromptMiddleware(AgentMiddleware):
    def before_model(self, state, runtime):
        messages = list(state.get("messages") or [])
        last = messages[-1] if messages else None
        # 上一条已经是提醒就不再叠
        if last is not None and getattr(last, "type", "") == "human":
            if REMINDER_TEXT in str(getattr(last, "content", "")):
                return None
        rounds = _rounds_without_todo(messages)
        # 连续 3 轮没写清单，提醒一次
        if rounds > 0 and rounds % 3 == 0:
            return {"messages": [HumanMessage(content=REMINDER_TEXT)]}
        return None

    def wrap_model_call(self, request: ModelRequest, handler):
        todos = list(request.state.get("todos") or [])
        prompt = f"{MASTER_PROMPT}\n\n当前任务列表：\n{render_todos(todos)}"
        return handler(request.override(system_message=SystemMessage(content=prompt)))


# 主模型连挂 3 次，换本地 ollama 重试
@wrap_model_call
def retry_model(
    request: ModelRequest,
    handler: Callable[[ModelRequest], ModelResponse],
) -> ModelResponse:
    last_error: Exception | None = None
    for _ in range(3):
        try:
            return handler(request)
        except Exception as exc:
            last_error = exc
    try:
        return handler(request.override(model=qwen_model))
    except Exception:
        raise last_error


# 黑名单，命中直接拦截不执行
BLOCKED_TOOLS = {"delete_file", "shell"}


@wrap_tool_call
def retry_tool(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage],
) -> ToolMessage:
    name = request.tool_call.get("name", "")
    tool_call_id = request.tool_call.get("id", "")
    if name in BLOCKED_TOOLS:
        return ToolMessage(content=f"工具 {name} 被禁止调用", tool_call_id=tool_call_id)

    # 工具执行失败重试 3 次，不行就把错误当结果回给模型
    last_error: Exception | None = None
    for _ in range(3):
        try:
            return handler(request)
        except Exception as exc:
            last_error = exc
    return ToolMessage(content=f"工具执行失败：{last_error}", tool_call_id=tool_call_id)


summarization_middleware = SummarizationMiddleware(
    model=qwen_model,
    trigger=("messages", 20), # 消息超过 20 条就摘要
    keep=("messages", 8),     # 压缩完留最近 8 条
)


# 子agent内部工具过程不往外拿，只取最后一条没有tool_calls的ai回复
def _final_text(messages: list) -> str:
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

    # 派活前先确认只有一个进行中的任务
    todos = list(runtime.state.get("todos") or [])
    running = [item for item in todos if item["status"] == RUNNING]
    if len(running) != 1:
        if not running:
            return _reply("没有 in_progress 的任务。请先用 todo_write 把一项标为 in_progress。", tool_call_id)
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


# 组装主agent，工具：写清单 + 派活
master_agent = create_agent(
    model=ds_model,
    tools=[todo_write, task],
    system_prompt=MASTER_PROMPT,
    middleware=[
        retry_model,
        retry_tool,
        DynamicPromptMiddleware(),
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
    question = "先查北京天气，再查上海天气，最后比较两地的温差"
    for event in master_agent.stream(
        {
            "messages": [HumanMessage(content=question)],
            "todos": [],
        },
        stream_mode="updates",
    ):
        for node, update in event.items():
            print(f"\n[{node}]")
            # 有些节点没返回值，跳过
            if not isinstance(update, dict):
                continue
            if update.get("todos"):
                print(render_todos(update["todos"]))
            if update.get("messages"):
                _show(update["messages"][-1])
=======
'''
主从agent + 四个Middleware
0.模型配置
1.创建主agent
2.创建从agent-封装成工具
3.调用子agent—tool
4.中间件
'''
from pathlib import Path

from dotenv import load_dotenv
from langchain.tools import tool
from langchain_openai import ChatOpenAI

import os

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage



# 取父目录（可能相对）再取一下绝对路径
load_dotenv(Path(__file__).parent.resolve() / ".env") 

ds_model = ChatOpenAI(
    model="deepseek-flash",
    api_key=os.getenv("API_KEY"),
    base_url="https://api.deepseek.com",
)

qwen_model = ChatOpenAI(
    model="qwen3.5:4b",
    api_key="111",
    base_url="http://localhost:11434/v1",
)

@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气"""
    data = {
        "北京": "晴天,18°C",
        "上海": "多云,22°C",
        "广州": "阴天,26°C",
        "成都": "小雨,10°C",
    }
    return data.get(city, f"{city}太阳大大滴有,30°C")

@tool
def calculate(expression: str) -> str:
    """计算只含数字和 + - * / 括号的算术表达式。"""
    allowed = set("0123456789+-*/(). ") # 允许出现的字符
    # 如果表达式为空 or 包含不在allowed中的字符 -> 返回错误信息
    if not expression or any(ch not in allowed for ch in expression):
        return "无法计算：表达式只允许数字和 + - * / 括号"
    return str(eval(expression, {"__builtins__": {}}, {})) # 安全计算表达式，清空内置函数

sub_system = "你是从智能体。完成交给你的这一项任务，然后用简短中文给出最终答案。你不能再派发任务。"

worker_agent = create_agent(
    model=ds_model,
    tools=[get_weather, calculate],
    system_prompt=sub_system,
)




if __name__ == "__main__":
    res = worker_agent.invoke(
        {"messages": [HumanMessage(content="琼海今天天气怎么样？")]},
        config={"recursion_limit": 60},
    )
    for msg in res["messages"]:
        msg.pretty_print()

















>>>>>>> 9b406b45b6a816c134a2500d91d5f15a0fb003aa
