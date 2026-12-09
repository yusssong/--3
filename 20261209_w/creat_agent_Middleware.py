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

















