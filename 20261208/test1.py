# 四个中间件
# retry_model：模型调用失败后，切换备用模型 + 装饰器 @wrap_model_call
# retry_tool：工具调用前检测黑名单，工具执行失败后重试 + 装饰器 @wrap_tool_call
# dynamic_prompt：动态修改系统提示词
# summarization_tool：对话到达一定长度进行摘要，控制消息数量




from langchain.agents.middleware import (
                                         wrap_model_call,
                                         ModelRequest,
                                         ModelResponse,
                                         wrap_tool_call,
                                         SummarizationMiddleware,
                                         dynamic_prompt,
)

from langchain.tools.tool_node import ToolCallRequest
from langchain.messages import ToolMessage
from langchain_openai import ChatOpenAI

from langchain_ollama import ChatOllama
import os

from dotenv import load_dotenv

from typing import Callable

from langchain.agents import create_agent

from langchain.tools import tool


load_dotenv()

API_KEY = os.getenv("API_KEY")


model_qwen = ChatOpenAI(model="qwen3.5:4b", base_url="http://localhost:11434/v1",api_key="111")

model_ds = ChatOpenAI(model="deepseek-flash", base_url="https://api.deepseek.com",api_key=API_KEY)



@tool
def get_weather(city: str) -> str:
    """获取天气"""
    return f"The weather in {city} is sunny."

#1.retry_model：重试+降级

@wrap_model_call
# request: 请求对象, handler: 负责执行模型调用的函数 res:执行后的结果
def retry_model(request: ModelRequest,handler: Callable[[ModelRequest], ModelResponse]) -> ModelResponse:
    error_count = 0

    for _ in range(3):

        try:
            res = handler(request) # 重试
            return res
        except Exception as e:
            error_count += 1
            if error_count >= 3:
                request = request.override(model=model_qwen) # 修改请求，替换模型
                res = handler(request)
                return res
            continue

# 定义黑名单，user1不能用xx工具
BLOCKED_TOOLS = {"user1":{"delete_file", "get_weather"}}  # 禁止调用的工具:

# 2.retry_tool：工具黑名单和重试

@wrap_tool_call
def retry_tool(request: ToolCallRequest,handler: Callable[[ToolCallRequest], ToolMessage]) -> ToolMessage:
    # context上下文（携带用户身份信息）
    context = request.runtime.context
    user_id = context.get("user_id")
    # if 用户&工具 in 黑名单 
    if user_id in BLOCKED_TOOLS and request.tool_name in BLOCKED_TOOLS[user_id]:
        #  ToolMessage的tool_call_id与AIMessage.toolcall的id对应
        return ToolMessage(content="工具被禁止调用",tool_call_id=request.tool_call_id)
    error_count = 0
    for _ in range(3):
        try:
            res = handler(request)
            return res
        except Exception as e:
            error_count += 1
            if error_count >= 3:
                return ToolMessage(content=str(e),tool_call_id=request.tool_call_id)

                
            continue
# 3.dynamic_prompt：动态提示词
# 默认用这个提示词
@dynamic_prompt
def system_prompt(request: ModelRequest) -> str:
    print(request)
    return "你是一个数学老师，请根据用户的问题给出答案"

# 4.summarization_middleware：对话摘要
# trigger：触发条件达到10条消息，keep：保留最近4条，剩下6条摘要
summarization_middleware = SummarizationMiddleware(model=model_qwen,trigger=("messages", 10),keep=("messages", 4))

agent = create_agent(
    model=model_ds,
    tools=[get_weather],
    middleware=[retry_model,retry_tool,system_prompt,
    summarization_middleware],
    system_prompt="你是一个天气预报员，请根据用户的问题给出天气预报",
)

  


res = agent.invoke({"messages":[{"role":"user","content":"今天北京天气怎么样？"}]})

print("--------------------------------")
print(res)


