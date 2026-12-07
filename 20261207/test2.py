from langchain.agents import create_agent
from langchain_ollama import ChatOllama


from pydantic import BaseModel,Field

from langchain_core.tools import tool
from langchain.messages import SystemMessage

from typing import TypedDict
from dataclasses import dataclass
from  langgraph.store.memory import InMemoryStore

from langgraph.checkpoint.memory import InMemorySaver

from langchain.agents.structured_output import ToolStrategy,ProviderStrategy

from langchain.agents.middleware.types import AgentState

model = ChatOllama(model="qwen3.5:9b", base_url="http://192.168.1.105:11434")


class Weather(BaseModel):
    city: str = Field(description="The city to get the weather of")


@tool(args_schema=Weather)
def get_weather(city: str) -> Weather:
    """获取指定城市的天气信息"""
    return f"{city}的天气是晴天"

tool_list = [get_weather]




class State(AgentState):
    city: str = Field(description="The city to get the weather of",default="北京")


@dataclass
class Context:
    user_id: str = Field(description="The user id")



#输出的参数
class Arguments(BaseModel):
    money: str = Field(description="从用户的问题中提取支付的金额")
    state: str = Field(description="从用户的问题中提取支付的状态")
    pay: str = Field(description="从用户的问题中提取支付的方式")


agent = create_agent(

    model = model,
    tools = tool_list,
    system_prompt = SystemMessage(content="You are a helpful assistant that can use the following tools to help the user."),
    state_schema = State,
    context_schema = Context,
    store = InMemoryStore(),
    checkpointer = InMemorySaver(),
    # middleware = [
    #     None
    # ],
    # response_format = ToolStrategy(Arguments),  #tool_calls
     response_format = ProviderStrategy(Arguments)  #json_schema
)


res  = agent.invoke({"messages":[{"role":"user","content":"我买蛋白粉花了100元，显示是支付成功了，我的支付宝有截图"}],},
                      context=Context(user_id="123")
                        ,config = {"configurable": {"thread_id": "123"}},
                        )

print(res["structured_response"].model_dump_json())