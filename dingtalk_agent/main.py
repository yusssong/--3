"""项目总入口：一条命令把整套系统跑起来。

启动顺序：
    1. 回复线程      —— 订阅 chat:answers
    2. Agent 工作线程 —— 订阅 chat:tasks
    3. 钉钉接入层    —— 连上钉钉 Stream 收消息（阻塞在主线程）

运行前确认：
    - Docker Desktop 已启动，且容器 redis 在跑（docker start redis）
    - .env 里有 DINGDING_ID / DINGDING_SECRET / MODEL_NAME / OPENAI_API_KEY / BASE_URL 等
"""

import threading  # noqa: F401  (两个消费线程是 daemon，主线程结束进程就结束)

from agent_worker import start_agent_worker
from ding_server import start_stream
from reply_worker import start_reply_worker


def main():
    # 两个消费者线程先开好，再连钉钉收消息
    start_reply_worker()
    start_agent_worker()
    print("[main] 回复线程 + Agent 工作线程已启动")
    # 主线程跑钉钉接入（start_forever 会一直阻塞）
    start_stream()


if __name__ == "__main__":
    main()