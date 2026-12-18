"""作业一 · 客户端：连上 test1.py 起的 MCP 服务，走一遍完整流程。

运行顺序（两个终端）：
    终端 A：python test1.py        ← 先起服务
    终端 B：python test2.py        ← 再跑这个

它会做四件事：
    1. 列出服务端有哪些工具
    2. 探活（mineru_health）
    3. 提交一个 PDF 解析任务，轮询到完成
    4. 把 markdown 前 300 字打出来
"""

import asyncio
import sys
import time

from mcp import ClientSession
from mcp.client.sse import sse_client

URL = "http://127.0.0.1:8010/sse"

# 换成你自己的 PDF；默认用课堂笔记里那份，找不到就只看前两步
PDF = r"D:\Student\GitHub_how\--3\record\RAG总结.pdf"


async def call(session: ClientSession, name: str, args: dict) -> str:
    """调一个工具，把返回的文本块拼起来。"""
    result = await session.call_tool(name, args)
    return "\n".join(getattr(block, "text", str(block)) for block in result.content)


async def main() -> None:
    async with sse_client(URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # 1. 看工具
            tools = await session.list_tools()
            print("服务端工具：")
            for tool in tools.tools:
                print(f"  - {tool.name}: {(tool.description or '').splitlines()[0]}")

            # 2. 探活
            print("\n[1] 探活")
            print(await call(session, "mineru_health", {}))

            # 3. 提交任务
            print(f"\n[2] 提交解析: {PDF}")
            out = await call(session, "parse_pdf", {"path": PDF, "page_range": "1-2", "tier": "basic"})
            print(out)
            if "task_id=" not in out:
                print("提交没成功，后面的步骤跳过")
                return
            task_id = out.split("task_id=")[1].split("\n")[0].strip()

            # 4. 轮询
            print(f"\n[3] 轮询 {task_id}")
            # 最多等 1800 秒，和 test1.py 里 worker 的 max_wait 对齐（之前 180 秒会先放弃）
            deadline = time.monotonic() + 1800
            while True:
                status = await call(session, "parse_status", {"task_id": task_id})
                print("   ", status.replace("\n", " | ")[:110])
                if "completed" in status or "failed" in status:
                    break
                if time.monotonic() > deadline:
                    print("   等待超时")
                    break
                await asyncio.sleep(2)

            # 5. 取结果
            print("\n[4] 取结果（前 300 字）")
            print(await call(session, "parse_result", {"task_id": task_id, "max_chars": 300}))


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        # Windows 上 asyncio 默认事件循环对 SSE 长连接偶尔会报错，换 Proactor
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())