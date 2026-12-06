# 作业1：主从架构（主agent + 子agent）+ 重写/复写 + 简单多轮记忆
# 流程：
#   主agent接单 → 子agent干活并把结果返回给主agent → 主agent确认是否通过
#   → 不通过：主agent根据失败原因改写问题，再交给子agent重跑
#
# 记忆：
#   用 messages 列表累积对话历史，挂 MemorySaver，固定 thread_id 串起多轮对话

import re
from typing import TypedDict, Optional, Annotated

from pydantic import BaseModel
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import InMemorySaver
from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage


# 百炼
API_KEY = "sk-ws-H.XHDMYMR.2RBQ.MEUCIQCaP2RxKxNhYAcYtLKuxoJgZpfMm3Oaj5_jfqU4rtCzngIgObnRN4T9VlvWuH67OtxtHHx2GBxATM0vyx0eJeeY7Jw"
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL_NAME = "qwen4-max"
model = ChatOpenAI(model=MODEL_NAME, api_key=API_KEY, base_url=BASE_URL, temperature=0.7)


# state
class State(TypedDict):
    messages: Annotated[list, add_messages]  # 多轮对话历史（自动追加，不去掉旧消息）
    question: str                  # 当前问题（重写后会被修改）
    task: Optional[str]            # 子agent判断出的任务：weather / add / chat
    result: Optional[str]         # 执行结果
    status: str                    # pending / success / fail
    error: Optional[str]           # 失败原因
    retry_count: int               # 已经重写了几次
    force_chat: bool               # 重写后强制走聊天，不再按关键词识别成工具
    pending_task: Optional[str]     # 重写后待补信息的原工具任务


# 工具
def get_weather(city: str) -> str:
    return f"{city}今天晴天，气温25度。"


def add_numbers(a: int, b: int) -> str:
    return f"{a} + {b} = {a + b}"


# 专门放城市名：让模型只返回抽到的城市名，抽不到就是空
class CityOut(BaseModel):
    city: Optional[str] # 只放一个城市名


city_llm = model.with_structured_output(CityOut, method="function_calling")


# 子agent

# 节点1：识别任务
def recognize(state: State) -> dict:
    q = state["question"]

    # 重写后带过来的是追问句，直接走聊天，不再识别成工具任务
    if state.get("force_chat"):
        return {"task": "chat"}

    # 重写后用户补的信息，仍走原来的工具任务
    if state.get("pending_task") in ("weather", "add"):
        return {"task": state["pending_task"]}

    if "天气" in q:
        return {"task": "weather"}
    if "加" in q or "+" in q or "相加" in q or "算" in q:
        return {"task": "add"}

    # 其他问题交给大模型聊天
    return {"task": "chat"}


# 节点2：执行任务，结果（成功/失败 + 原因）写回状态
def execute(state: State) -> dict:
    q, task = state["question"], state.get("task")

    # 天气查询
    if task == "weather":
        try:
            out = city_llm.invoke([
                SystemMessage(content="从用户问题和对话历史中提取要查询天气的城市名；提取不到就返回空。"),
                *state.get("messages", []),
            ])
            city = (out.city or "").strip() or None
        except Exception:
            city = None

        if not city:
            return {"status": "fail", "error": "缺少城市名，无法查询天气"}
        return {"result": get_weather(city), "status": "success", "error": None, "pending_task": None}

    # 加法
    if task == "add":
        nums = re.findall(r"-?\d+", q)
        if len(nums) < 2:
            return {"status": "fail", "error": "相加需要两个数字，现在给的不够"}
        a, b = int(nums[0]), int(nums[1])
        return {"result": add_numbers(a, b), "status": "success", "error": None, "pending_task": None}

    # 普通聊天
    # 重写后的追问轮：保留 pending_task，等用户下一句补信息
    if state.get("force_chat"):
        return {"result": q, "status": "success", "messages": [AIMessage(content=q)]}

    # 把系统提示 + 历史消息一起发给模型，模型就能看到上文
    response = model.invoke([
        SystemMessage(content="你是一个AI助手，请用中文精简回答。"),
        *state.get("messages", []),
    ])
    return {"result": response.content, "status": "success", "pending_task": None, "messages": [response]}


# 把子agent两个节点拼起来
sub_builder = StateGraph(State)
sub_builder.add_node("recognize", recognize)
sub_builder.add_node("execute", execute)
sub_builder.add_edge(START, "recognize")
sub_builder.add_edge("recognize", "execute")
sub_builder.add_edge("execute", END)
worker_subgraph = sub_builder.compile()


# 主agent

# 节点1：主agent接单，把这句话追加到历史消息里
def boss(state: State) -> dict:
    print(f"\n[主→子] 派发：{state['question']}")
    return {"status": "pending", "messages": [HumanMessage(content=state["question"])]}


# 节点2：主agent接收子agent返回的结果，确认是否通过
def review(state: State) -> dict:
    if state.get("force_chat"):  # 重写的追问句已打印，不重复回显
        return {}
    if state["status"] == "success":
        print(f"[子→主] 结果：{state['result']}")
    else:
        print(f"[子→主] 失败：{state['error']}")
    return {}


# 节点3：主agent根据失败结果改写问题
def rewrite(state: State) -> dict:
    retry = state["retry_count"] + 1
    task, error = state.get("task"), state["error"]

    # 天气任务缺少城市：固定追问城市
    if task == "weather" and "城市" in error:
        new_question = "请问你想查询哪个城市的天气？"
    # 加法任务缺少数字：固定追问两个数字
    elif task == "add" and "数字" in error:
        new_question = "相加需要两个数字，请告诉我这两个数字。"
    # 其他失败：固定追问补充信息
    else:
        new_question = "请补充一下相关信息，我再帮你处理。"

    print(f"[主→子] 重写({retry})：{new_question}")
    return {
        "question": new_question,
        "retry_count": retry,
        "status": "pending",
        "result": None,
        "error": None,
        "task": None,
        "pending_task": task,
        "force_chat": True,
    }


# 节点4：确认后的路由：成功结束；失败没到上限就重写，到上限结束
def route_after_review(state: State) -> str:
    if state["status"] == "success" or state["retry_count"] >= 3:
        return "end"
    return "rewrite"


# 编译主agent（挂记忆）
main_builder = StateGraph(State)
main_builder.add_node("boss", boss)
main_builder.add_node("worker", worker_subgraph)   # 子agent作为主agent里的一个节点
main_builder.add_node("review", review)
main_builder.add_node("rewrite", rewrite)

main_builder.add_edge(START, "boss")
main_builder.add_edge("boss", "worker")
main_builder.add_edge("worker", "review")
main_builder.add_conditional_edges(
    "review", route_after_review, {"rewrite": "rewrite", "end": END}
)
main_builder.add_edge("rewrite", "worker")

main_graph = main_builder.compile(checkpointer=InMemorySaver())

# 固定一个线程 ID，多轮对话都走这一条记忆
CONFIG = {"configurable": {"thread_id": "demo-1"}}


# 交互式运行
if __name__ == "__main__":
    print("LangGraph 主从架构，输入 exit 退出")
    while True:
        try:
            question = input("\n用户：").strip()
        except EOFError:
            break
        if question.lower() in {"exit", "quit", "q"}:
            break

        main_graph.invoke({
            "question": question,
            "task": None,
            "result": None,
            "status": "pending",
            "error": None,
            "retry_count": 0,
            "force_chat": False,
        }, config=CONFIG)
