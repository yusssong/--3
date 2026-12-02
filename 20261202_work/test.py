
from typing import TypedDict, Annotated
import uuid

from langchain_core.messages import SystemMessage
from langchain_ollama import ChatOllama
from langchain_core.messages import AnyMessage, HumanMessage, ToolMessage
from langchain.tools import tool

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import InMemorySaver


# 1. ollama模型
model = ChatOllama(
    model="qwen3.5:4b",
    base_url="http://127.0.0.1:11434",
    num_ctx=2048,      # 上下文砍半，省显存
    num_predict=512,   # 限制单次生成上限
    reasoning=False,   # 关闭长思考
)


# 2. 定义三个简单工具weather/add/ask_user
@tool
def get_weather(city: str) -> str:
    """
    查询指定城市的天气。
    city参数必须是具体城市名称，不能是省份/国家。
    如果用户只说海南、广东等省份时，必须先询问用户具体城市，不能自行猜测。
    """
    return f"{city}今天天气晴朗，气温25度。"


@tool
def add(a: int, b: int) -> int:
    """计算两个整数相加的结果"""
    return a + b

# 简单人机交互
@tool 
def ask_user(question: str) -> str:
    """但当用户提供的信息不足、存在歧义，或者工具缺少必要参数时，向用户询问补充信息"""
    answer = input(f"\n[Agent 向你提问] {question}\n请输入回答：")
    return f"用户回答：{answer}"


tools = [get_weather, add, ask_user]
model_with_tools = model.bind_tools(tools)
tools_by_name = {t.name: t for t in tools}


# 3. 定义 State
class State(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


# 4. Agent 节点
def agent(state: State) -> dict:
    system_prompt = SystemMessage(content="""
    你是一个智能助手，可以使用工具帮助用户完成任务，也可以直接回答用户的问题。

    一、任务处理规则：
    1. 用户的一句话可能包含多个任务，需要分别理解和处理，不能遗漏任何一个任务。
    2. 将需要使用工具的任务和可以直接回答的任务区分开。
    3. 对于不需要工具的任务，直接利用自身知识回答，不要因为其他任务缺少参数而拒绝回答。
    4. 如果多个任务中只有部分信息不足，只询问缺少信息的部分，不要影响其他任务的正常处理。

    二、工具调用规则：
    1. 调用工具前，必须判断用户提供的信息是否满足工具的参数要求。
    2. 如果缺少必要参数，或者用户表达存在歧义，必须调用 ask_user 询问用户。
    3. 不允许擅自猜测用户没有提供的信息。
    4. get_weather 只能查询具体城市的天气，不能把省份、地区或国家直接当成城市。
    5. 如果用户只提供省份，例如海南、广东，必须询问用户具体想查询哪个城市，不能自行选择省会或其他城市。
    6. 用户补充信息后，结合之前的对话继续完成原来的任务。
    7. 如果工具参数完整，直接调用对应工具，不需要多余询问。

    三、工具能力范围：
    1. get_weather：查询指定城市的天气。
    2. add：计算两个数字的和。
    3. ask_user：向用户询问问题，并获取用户补充的信息。
    4. 工具只代表你可以执行的操作，不代表你的全部能力。
    5. 对于旅游推荐、知识问答、日常交流等不需要工具的任务，可以直接回答。

    四、回答要求：
    1. 优先满足用户的所有需求。
    2. 不要因为一个任务无法立即执行，就放弃其他可以完成的任务。
    3. 表达清晰、自然，避免不必要的反复询问。
    """)
    messages = [system_prompt] + state["messages"]
    response = model_with_tools.invoke(messages)
    return {"messages": [response]}


# 5. Tools 节点
def tools_node(state: State) -> dict:
    last_message = state["messages"][-1]
    tool_messages = []

    for tool_call in last_message.tool_calls:
        tool_name = tool_call["name"]
        tool_args = tool_call["args"]
        tool_id = tool_call["id"]

        print(f"\n正在调用工具：{tool_name}")
        print(f"工具参数：{tool_args}")

        try:
            result = tools_by_name[tool_name].invoke(tool_args)
        except Exception as e:
            result = f"工具执行失败：{str(e)}"

        print(f"工具结果：{result}")
        tool_messages.append(ToolMessage(content=str(result), tool_call_id=tool_id))

    return {"messages": tool_messages}


# 6. 条件边
def cond_edge(state: State) -> str:
    last_message = state["messages"][-1]
    return "tools" if last_message.tool_calls else END


# 7. 构建 Graph
graph = StateGraph(State)
graph.add_node("agent", agent)
graph.add_node("tools", tools_node)
graph.add_edge(START, "agent")
graph.add_edge("tools", "agent")
graph.add_conditional_edges("agent", cond_edge, {"tools": "tools", END: END})


# 8. 配置 MemorySaver
checkpoint = InMemorySaver()
compiled_graph = graph.compile(checkpointer=checkpoint)


# 9. 主程序
def main():
    print("LangGraph Agent 启动成功")
    print("可用工具：get_weather、add、ask_user")
    print("输入 new 开启新会话，输入 exit 退出程序")

    thread_id = str(uuid.uuid4())

    while True:
        user_input = input("\n用户：").strip()

        if not user_input:
            continue
        if user_input.lower() == "exit":
            print("Agent 已退出")
            break
        if user_input == "new":
            thread_id = str(uuid.uuid4())
            print("已创建新的会话！")
            continue

        config = {"configurable": {"thread_id": thread_id}}

        try:
            result = compiled_graph.invoke({"messages": [HumanMessage(content=user_input)]}, config=config)
            print("\nAgent：")
            print(result["messages"][-1].content)
        except Exception as e:
            print(f"运行出错：{e}")


if __name__ == "__main__":
    main()
