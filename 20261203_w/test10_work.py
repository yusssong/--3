# 作业：多 Agent 主从模式（课堂知识版）
# 主图 = 主 Agent，只做分派；子图 = 从 Agent，负责用工具干活
# 用到的全部是 test1~test9 里的东西：ToolNode(9) + 子图当节点(5) + 条件边(1) + checkpointer(7)


from typing import TypedDict, Annotated

from langchain_ollama import ChatOllama
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import tool
from langchain_core.messages import HumanMessage, ToolMessage, AnyMessage

from pydantic import BaseModel, Field

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages, MessagesState
from langgraph.prebuilt import ToolNode
from langgraph.checkpoint.memory import InMemorySaver


# ---------- 模型 ----------
model = ChatOllama(
    model="qwen3.5:9b",
    base_url="http://192.168.1.105:11434",
    temperature=0.2,
)


# ---------- 工具 ----------
class GetWeatherInput(BaseModel):
    city: str = Field(description="城市名称")


class AddInput(BaseModel):
    a: int = Field(description="第一个数")
    b: int = Field(description="第二个数")


@tool(args_schema=GetWeatherInput)
def get_weather(city: str) -> str:
    """获取城市天气"""
    return f"{city}的天气是晴天，气温 22 度。"


@tool(args_schema=AddInput)
def add(a: int, b: int) -> int:
    """两个整数相加"""
    return a + b


# ---------- 子 Agent：一张最小 agent 子图 ----------
MAX_TOOL_ROUNDS = 2   # 本轮最多调几次工具，防止小模型反复调同一组参数


def tool_rounds(messages):
    """统计本轮（最后一条 HumanMessage 之后）已经执行了几次工具"""
    start = 0
    for i, m in enumerate(messages):
        if isinstance(m, HumanMessage):
            start = i
    return sum(1 for m in messages[start:] if isinstance(m, ToolMessage))


def build_agent(name: str, prompt_text: str, tools: list | None = None):
    """START → agent →(有 tool_calls)→ tool_node → agent ／ 没有 → END"""
    tools = tools or []
    model_with_tools = model.bind_tools(tools) if tools else model

    prompt = ChatPromptTemplate.from_messages([
        ("system", prompt_text),
        MessagesPlaceholder(variable_name="messages"),
    ])
    chain = prompt | model_with_tools

    # 收尾用不绑工具的模型
    final_chain = ChatPromptTemplate.from_messages([
        ("system", prompt_text + "\n不要再调用工具，直接用一句中文给出最终答案。"),
        MessagesPlaceholder(variable_name="messages"),
    ]) | model

    def agent(state: MessagesState):
        response = chain.invoke({"messages": state["messages"]})

        # 小模型偶尔返回空正文，补一句提醒再要一次
        if not getattr(response, "tool_calls", None) and not (response.content or "").strip():
            msgs = [*state["messages"], HumanMessage(content="请用一句中文给出最终答案")]
            response = chain.invoke({"messages": msgs})

        if getattr(response, "tool_calls", None):
            for tc in response.tool_calls:
                print(f"  [{name} 调用工具] {tc['name']}({tc['args']})")
        return {"messages": [response]}

    def final(state: MessagesState):
        msgs = list(state["messages"])
        # 最后一条带着 tool_calls，补上配对 ToolMessage，否则模板会报错
        for tc in msgs[-1].tool_calls:
            msgs.append(ToolMessage(content="工具已执行", tool_call_id=tc["id"]))
        return {"messages": [final_chain.invoke({"messages": msgs})]}

    def route(state: MessagesState):
        last = state["messages"][-1]
        if not getattr(last, "tool_calls", None):
            return END
        if tool_rounds(state["messages"]) >= MAX_TOOL_ROUNDS:
            return "final"
        return "tool_node"

    sub = StateGraph(MessagesState)
    sub.add_node("agent", agent)
    sub.add_edge(START, "agent")

    if tools:
        sub.add_node("tool_node", ToolNode(tools=tools))
        sub.add_node("final", final)
        sub.add_conditional_edges("agent", route, ["tool_node", "final", END])
        sub.add_edge("tool_node", "agent")
        sub.add_edge("final", END)
    else:
        sub.add_edge("agent", END)

    return sub.compile()


weather_agent = build_agent(
    "weather_agent",
    "你是天气子 Agent，只负责查天气。必须调用 get_weather 拿真实结果，"
    "不要编造，也不要重复调用同一个城市。拿到结果用一句话回答。"
    "问题里还有其他内容时只答天气部分，不要道歉、不要解释分工。",
    tools=[get_weather],
)

math_agent = build_agent(
    "math_agent",
    "你是计算子 Agent，只负责整数加减。必须调用 add 计算，不要心算。"
    "多步运算就连续调用 add，严禁重复调用相同参数。"
    "算完用一句完整的话回答，例如「12 加 30 等于 42」。",
    tools=[add],
)

general_agent = build_agent(
    "general_agent",
    "你是通用子 Agent，没有工具。负责闲聊、常识和其他问题。不知道就说不知道，不要编造。",
)


# ---------- 主图状态 ----------
class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    next: str


SUB_AGENTS = ("weather_agent", "math_agent", "general_agent")


# ---------- 主 Agent：只做分派 ----------
SUPERVISOR_PROMPT = """你是主 Agent，不自己回答问题，只把任务分给子 Agent。

可用子 Agent：
- weather_agent：查询城市天气
- math_agent：整数加减计算
- general_agent：闲聊、常识，以及其他不属于上面两类的问题

只输出一个词，不要解释、不要标点：weather_agent / math_agent / general_agent / FINISH"""


def supervisor(state: State):
    # 最后一条不是用户消息，说明子 Agent 已经答完 → 结束
    if not isinstance(state["messages"][-1], HumanMessage):
        return {"next": "FINISH"}

    result = model.invoke([("system", SUPERVISOR_PROMPT), *state["messages"]])
    text = (result.content or "").strip()

    # 模型偶尔吐空，再要一次
    if not text:
        result = model.invoke([
            ("system", SUPERVISOR_PROMPT),
            *state["messages"],
            HumanMessage(content="只输出一个子 Agent 名字"),
        ])
        text = (result.content or "").strip()

    label = next((x for x in (*SUB_AGENTS, "FINISH") if x in text), "general_agent")
    if label == "FINISH":          # 用户刚提问，不允许直接结束
        label = "general_agent"

    print(f"  [主Agent 分派] {text[:20]!r} → {label}")
    return {"next": label}


def route_supervisor(state: State):
    nxt = state.get("next") or "FINISH"
    return END if nxt == "FINISH" else nxt


# ---------- 建主图：子图直接当节点（test5 的写法） ----------
main_graph = StateGraph(State)

main_graph.add_node("supervisor", supervisor)
main_graph.add_node("weather_agent", weather_agent)
main_graph.add_node("math_agent", math_agent)
main_graph.add_node("general_agent", general_agent)

main_graph.add_edge(START, "supervisor")
main_graph.add_conditional_edges("supervisor", route_supervisor, [*SUB_AGENTS, END])
for name in SUB_AGENTS:
    main_graph.add_edge(name, "supervisor")

compiled_graph = main_graph.compile(checkpointer=InMemorySaver())

# 出图（要联网，失败就打印源码）
try:
    compiled_graph.get_graph().draw_mermaid_png(output_file_path="test10_work_main.png")
except Exception as e:
    print(f"[画图失败] {e}")


# ---------- 入口 ----------
def main():
    config = {"configurable": {"thread_id": "user-1"}}

    while True:
        user_input = input("\n[你] ")
        if user_input.strip().lower() in {"exit", "quit", "q"}:
            print("再见！")
            break

        result = compiled_graph.invoke(
            {"messages": [HumanMessage(content=user_input)]},
            config=config,
        )
        print(f"[AI] {result['messages'][-1].content}")


if __name__ == "__main__":
    main()
