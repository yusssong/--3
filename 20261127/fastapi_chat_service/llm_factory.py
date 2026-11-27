# -*- coding: utf-8 -*-
"""模型工厂：按 provider 返回不同的 LangChain ChatModel。

- bailian：ChatOpenAI + 百炼的 OpenAI 兼容地址（联网调 qwen）
- ollama ：ChatOllama + Ollama 原生接口（本机或局域网调 qwen）

两个类都实现了同样的 invoke / astream，所以下游的 prompt|model 链不用改一行代码。
"""

import os

from dotenv import load_dotenv
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

# 读取本文件同目录下的 .env（不受启动时的工作目录影响）
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

PROVIDERS = ("bailian", "ollama")


def get_llm(provider: str = ""):
    """按名字拿到对应的模型对象。"""
    provider = (provider or os.getenv("DEFAULT_PROVIDER", "bailian")).strip().lower()

    if provider == "bailian":
        api_key = os.getenv("BAILIAN_API_KEY", "")
        if not api_key:
            raise RuntimeError("未配置 BAILIAN_API_KEY，请检查 chat_service/.env")
        return ChatOpenAI(
            model=os.getenv("BAILIAN_MODEL", "qwen4-max"),
            api_key=api_key,
            base_url=os.getenv(
                "BAILIAN_BASE_URL",
                "https://cn-beijing.maas.qianwenaiapi.com/compatible-mode/v1",
            ),
            temperature=float(os.getenv("TEMPERATURE", "1.0")),
            top_p=float(os.getenv("TOP_P", "0.9")),
            extra_body={"enable_thinking": False},  # 关闭思考过程，回答更快
        )

    if provider == "ollama":
        return ChatOllama(
            model=os.getenv("OLLAMA_MODEL", "qwen3:8b"),
            base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            temperature=float(os.getenv("TEMPERATURE", "1.0")),
        )

    raise ValueError(f"不支持的 provider：{provider}，可选 {PROVIDERS}")
