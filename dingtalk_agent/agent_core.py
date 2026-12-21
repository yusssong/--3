"""deepagent 组装：模型 + 系统提示词 + 分级工具 + 记忆工具 + TodoListMiddleware + 子代理。"""

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain.agents.middleware import TodoListMiddleware
from langchain_openai import ChatOpenAI
from deepagents import create_deep_agent

from memory import save_memory, recall_memory
from tools import todo_tools, checkin_tools, notice_tools

load_dotenv(Path(__file__).with_name(".env"))

SYSTEM_PROMPT = """你是钉钉里的办公助手，通过钉钉和用户聊天、帮用户办事。

【工具分级使用规则 —— 必须遵守】
你只有三个分类入口工具：todo_tools（待办类）、checkin_tools（签到类）、notice_tools（消息通知类）。
- 第一步：需要某类能力时，先“不带参数”调用那个分类入口，它会返回这一类里所有具体工具的名称、参数说明和描述。
- 第二步：看完目录后，再调用同一个分类入口，传 tool_name（工具名）和 arguments（JSON 字符串）去执行。
  例如：todo_tools(tool_name="create_todo", arguments='{"subject": "交周报", "description": "周五前交"}')
- 不要凭空猜工具名和参数，目录里没写的工具不要用。

【长期记忆】
- 用户告诉你值得长期记住的信息（称呼、偏好、习惯、身份等）时，调用 save_memory 存下来。
- 回答涉及用户个人情况时，可以先调用 recall_memory 看看之前记过什么。

【长任务】
- 遇到需要多步完成的任务（比如“先查我的待办 → 整理 → 发到群里”），先调用 write_todos 列出步骤清单，
  每完成一步就更新清单状态，不要一次把全部标完。
- 独立的子任务可以用 task() 委派给子代理去执行，最后由你汇总结果告诉用户。

【回答】
- 用简洁的中文，像同事一样说话。
- 工具报错就如实告诉用户失败原因，不要编造成功。"""


def build_model() -> ChatOpenAI:
    return ChatOpenAI(
        model=os.getenv("MODEL_NAME"),
        api_key=os.getenv("OPENAI_API_KEY"),
        base_url=os.getenv("BASE_URL") or "https://api.openai.com/v1",
        use_responses_api=False,
        timeout=60,
        max_retries=1,
    )


def build_agent():
    model = build_model()
    return create_deep_agent(
        model=model,
        # 主 Agent 只看到：三个分类入口 + 两个记忆工具
        tools=[todo_tools, checkin_tools, notice_tools, save_memory, recall_memory],
        # 让主 Agent 能维护 todo 清单（deepagents 0.7 默认不带，要自己传）
        middleware=[TodoListMiddleware()],
        # 子代理：把多步任务里的某一步交给它做
        subagents=[
            {
                "name": "office-executor",
                "description": (
                    "办公执行子代理：可以调用待办类、签到类、消息通知类工具，"
                    "适合被委派去执行多步任务里的某一步，执行完简洁汇报结果。"
                ),
                "system_prompt": (
                    "你是钉钉办公执行员。用 todo_tools / checkin_tools / notice_tools 三个分类入口："
                    "先不带参数调用看目录，再传 tool_name 和 arguments 执行。做完简洁汇报。"
                ),
                "tools": [todo_tools, checkin_tools, notice_tools],
            },
        ],
        system_prompt=SYSTEM_PROMPT,
    )


if __name__ == "__main__":
    # 自测：能组装出来就说明配置没写错
    agent = build_agent()
    print("deepagent 组装成功：", type(agent))