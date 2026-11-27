# -*- coding: utf-8 -*-
"""冒烟测试：服务必须先启动，然后运行本脚本。

    python smoke_test.py [base_url] [provider]

依次验证：
1. 非流式一问一答
2. 同一个 session_id 追问，看它能不能记住上一轮的姓名
3. 流式输出是否真的分多段返回
"""

import json
import sys

import requests

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
PROVIDER = sys.argv[2] if len(sys.argv) > 2 else "bailian"


def show(title):
    print("\n" + "=" * 72)
    print(title)
    print("=" * 72)


show(f"[1] 非流式  {BASE_URL}/chat  provider={PROVIDER}")
r1 = requests.post(
    f"{BASE_URL}/chat",
    json={"session_id": "smoke-u1", "message": "我叫张三，你记住我的名字", "provider": PROVIDER},
    timeout=120,
)
print("HTTP", r1.status_code)
body = r1.json()
print("reply:", body.get("reply", body))

show("[2] 同一会话追问（验证记忆）")
r2 = requests.post(
    f"{BASE_URL}/chat",
    json={"session_id": "smoke-u1", "message": "我叫什么名字？只回答名字。", "provider": PROVIDER},
    timeout=120,
)
print("HTTP", r2.status_code)
body = r2.json()
print("reply:", body.get("reply", body))

show("[3] 流式  /chat/stream")
chunks = 0
text = ""
with requests.post(
    f"{BASE_URL}/chat/stream",
    json={"session_id": "smoke-u2", "message": "用一句话讲个笑话", "provider": PROVIDER},
    stream=True,
    timeout=120,
) as resp:
    print("HTTP", resp.status_code)
    for line in resp.iter_lines(decode_unicode=True):
        if not line or not line.startswith("data:"):
            continue
        event = json.loads(line[5:].strip())
        if event["type"] == "delta":
            chunks += 1
            text += event["content"]
            print(f"\r[{chunks:02d} 段] {text[-40:]}", end="")
        elif event["type"] == "done":
            print(f"\n\n完成：共 {chunks} 段，session={event['session_id']}")
        elif event["type"] == "error":
            print("\n出错：", event["message"])

show("会话列表")
print(json.dumps(requests.get(f"{BASE_URL}/sessions", timeout=30).json(), ensure_ascii=False, indent=2))
