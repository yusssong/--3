#检索向量数据库的内容

import os
from dotenv import load_dotenv
load_dotenv(r"D:\User\78257\Desktop\model3\20261211_t\.env")
from langchain_milvus import Milvus

from langchain_ollama import OllamaEmbeddings

from langchain.tools import tool

from langchain_core.tools.retriever import create_retriever_tool

from langchain_openai import ChatOpenAI

from langchain.agents import create_agent


embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://127.0.0.1:11434")

llm = ChatOpenAI(model="deepseek-flash",api_key=os.getenv("API_KEY"),base_url="https://api.deepseek.com")


vector = Milvus(
    embedding_function=embeddings,
    connection_args={
        "uri": "http://127.0.0.1:19530"
    },
    collection_name="travel_knowledge_base"

)

# 每次返回最相似的4条
retriever = vector.as_retriever(search_kwargs={"k": 4})

# 检索调试
res = retriever.invoke("峨眉山有哪些景点？")

# 包装成工具
retriever_tool = create_retriever_tool(
    retriever,
    name="travel_knowledge_base",# 工具名
    description="当你搜索旅游相关的知识的时候你就可以调用该工具查询旅游知识库"
)


# 接上agent
agent = create_agent(
    tools=[retriever_tool],
    model=llm,
)
res = agent.invoke({"messages": [("user", "峨眉山有哪些景点？")]})

# print(res) # 查看完整响应
'''
{"messages": [
    HumanMessage("峨眉山有哪些景点？"),
    AIMessage(tool_calls=[{"name": "travel_knowledge_base", ...}]),   # 决定查库
    ToolMessage("第一章 峨眉山概况…"),                                # 查回来的内容
    AIMessage("峨眉山的主要景点有…")                                  # 最终答案
]}
'''
print(res["messages"][-1].content) # 只打印AIMessage








