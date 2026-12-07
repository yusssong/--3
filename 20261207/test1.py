from langchain_ollama import ChatOllama # 连接ollama模型
from langgraph.graph.message import MessagesState # langgraph内置消息状态
from langgraph.checkpoint.memory import InMemorySaver # 在内存中保存图的检查点
from langchain_core.tools import tool # python函数转换工具
from pydantic import BaseModel,Field # 定义工具参数的数据结构、描述工具参数
from langgraph.prebuilt import ToolNode # 自动执行模型请求的工具
from langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder # 创建提示词模板、在提示词中插入历史消息
from langgraph.graph import StateGraph,START,END # 创建状态图、	图的开始和结束
from langchain.messages import ToolMessage # 表示工具执行结果的消息
'''
工具调用（Tool Calling）：让大模型决定是否调用工具，以及调用哪个工具。
ToolNode：LangGraph 如何自动执行工具。
条件边（Conditional Edges）：根据模型输出决定图的下一步走向。
Checkpoint（检查点）：如何保存和恢复图的执行状态。
interrupt_before（人工中断）：在工具执行之前暂停程序。
get_state（获取状态）：获取当前图的执行快照。
update_state（修改状态）：人为修改图中的状态，甚至可以伪造工具执行结果。
thread_id（会话标识）：如何区分不同会话。
'''
# 在LangGraph中实现工具调用前的人工审核，以及通过修改状态控制后续执行



# 1.初始化模型
model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")


# 使用 Pydantic 定义参数结构 - 字符串str参数
class Weather(BaseModel):
    city: str = Field(description="The city to get the weather of")

# 使用刚定义的Weather作为参数规范
@tool(args_schema=Weather)
def get_weather(city: str) -> Weather:
    """获取指定城市的天气信息"""
    return f"{city}的天气是晴天"

class AddTwoNumbers(BaseModel):
    a: int = Field(description="The first number to add")
    b: int = Field(description="The second number to add")

@tool(args_schema=AddTwoNumbers)
def add_two_numbers(a: int, b: int) -> int:
    """将两个数字相加"""
    return a + b


# 2.注册工具

tool_list = [get_weather,add_two_numbers]
#工具定义绑定给模型：模型知道有哪些工具，并生成工具调用请求
model_with_tools = model.bind_tools(tool_list)
# 接收工具调用请求，并执行
tool_node = ToolNode(tools=tool_list)

# 3.AI节点

def chatbot(state: MessagesState):
    # 创建提示词模板
    prompt = ChatPromptTemplate.from_messages([
            ("system", "你是一个助手，回答用户的问题"),
            # 消息占位符，用于接收历史消息 插入提示词中
            MessagesPlaceholder(variable_name="messages"),
    ])

    # 创建 Runnable 链
    chain = prompt | model_with_tools
    # 调用模型，把当前消息列表传入链中
    res = chain.invoke(state["messages"])
    # 返回状态更新
    return {"messages": [res]}


# 4.条件边：负责下一步执行哪个节点

def continue_to_tool(state: MessagesState):
    # 检查最后一条消息 是否有工具调用请求
    if state["messages"][-1].tool_calls:
        return "tool_node"
    else:
        return END


builder = StateGraph(MessagesState)

builder.add_node("chatbot", chatbot)
builder.add_node("tool_node", tool_node)

builder.add_edge(START, "chatbot")
builder.add_conditional_edges("chatbot", continue_to_tool,["tool_node", END])
builder.add_edge("tool_node", "chatbot") # 拿到工具返回给回模型

# 5.checkpoiter和人工中断
# InMemorySaver检查点保存器
checkpointer = InMemorySaver()

# 设置检查点，装存档thread_id 找回、get_state 查看、update_state 修改、中断后回复之前的执行过程继续跑
# 【interrupt_before】会在执行工具tool_node之前强制暂停，人工检查/确认后，才继续跑
graph = builder.compile(checkpointer=checkpointer,interrupt_before=["tool_node"])

# 6.启动图并获取执行结果
res = graph.stream({"messages": [{"role": "user", "content": "63527514+5242728722等于多少"}]},
                   config={"configurable": {"thread_id": "user_1"}},
                   stream_mode="updates") # update输出每个节点产生的状态更新/values输出完整状态

# 把每个节点执行产生的更新都打印出来 - values
for chunk in res:
    for node,values in chunk.items():
        print(f"node:{node}")
        print(values)
        print("--------------------------------")

# 获取当前图的state快照  
state_snapshot = graph.get_state(config={"configurable": {"thread_id": "user_1"}})

print(state_snapshot.values) # 就是这一刻图里的完整状态


#7.人工审核工具调用 


print("工具校验")

# 看最后一条消息是什么、模型要调哪个工具
tool_name = state_snapshot.values["messages"][-1].tool_calls[0]["name"]

if tool_name == "get_weather":
    # 同意使用工具，继续执行
    for chunk in graph.stream(None,config={"configurable": {"thread_id": "user_1"}},stream_mode="values"):
        print(chunk)
        print("--------------------------------")

else: # 不同意使用工具（包括add），直接回答
    print("不需要使用工具，直接回答")

    # tool call & tool mesaage 需要有对应关系
    # 伪造了一条toolmesaage必须带着id

    # 先获取模型最后生成的 AIMessage
    last_message = state_snapshot.values["messages"][-1]
    # 再获取工具调用的 ID
    tool_call_id = last_message.tool_calls[0]["id"]


    # 伪造一条“没权限”的 ToolMessage，用假结果满足协议，会话能合法继续
    tool_mes = ToolMessage(content="你没有使用该工具的权限，无法获取结果,请直接回复用户", tool_call_id=tool_call_id)
    # 指定会话，塞入伪造的toolmessage，声称是
    graph.update_state({"configurable": {"thread_id": "user_1"}},
                        {"messages": [tool_mes]},
                        as_node="tool_node")

    for chunk in graph.stream(None,config={"configurable": {"thread_id": "user_1"}},stream_mode="values"):
        print(chunk)
        print("--------------------------------")














    