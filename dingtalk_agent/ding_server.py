"""钉钉接入层（对应老师样例里的 DingWebServer.py）。

收到用户在钉钉发的消息后：
   ① 往 Redis 的 chat:tasks 广播一条任务（任务 JSON 里带上：谁发的、说了什么、回消息用的 session_webhook）
   ② 立刻回一句“收到，正在处理…”（不等 Agent，因为 Agent 可能要跑很久）
"""

import logging
import os
from pathlib import Path

import dingtalk_stream
from dingtalk_stream import AckMessage
from dotenv import load_dotenv

from queue_bus import publish_task

load_dotenv(Path(__file__).with_name(".env"))
DINGDING_ID = os.getenv("DINGDING_ID")
DINGDING_SECRET = os.getenv("DINGDING_SECRET")


class TaskHandler(dingtalk_stream.ChatbotHandler):
    async def process(self, callback: dingtalk_stream.CallbackMessage):
        incoming = dingtalk_stream.ChatbotMessage.from_dict(callback.data)

        # 取文字（不是文本消息就没有 text 字段）
        text = ""
        if getattr(incoming, "text", None) is not None and incoming.text.content:
            text = incoming.text.content.strip()

        # senderStaffId 就是发消息人的钉钉 userid
        user_id = callback.data.get("senderStaffId") or getattr(incoming, "sender_staff_id", "") or ""
        print(f"[接入层] 收到 {user_id} 的消息：{text}")

        # ① 入任务队列（生产者：publish 到 chat:tasks）
        publish_task({
            "user_id": user_id,
            "text": text,
            "session_webhook": getattr(incoming, "session_webhook", "") or "",
            "conversation_id": getattr(incoming, "conversation_id", "") or "",
            "conversation_title": getattr(incoming, "conversation_title", "") or "",
            "conversation_type": getattr(incoming, "conversation_type", "") or "",
        })

        # ② 立刻回执（钉钉的 session_webhook 回复）
        self.reply_text("收到，正在处理…", incoming)

        return AckMessage.STATUS_OK, "OK"


def start_stream():
    """连上钉钉 Stream 长连接，开始收消息（阻塞，放主线程跑）。"""
    credential = dingtalk_stream.Credential(DINGDING_ID, DINGDING_SECRET)
    client = dingtalk_stream.DingTalkStreamClient(credential)
    client.register_callback_handler(dingtalk_stream.chatbot.ChatbotMessage.TOPIC, TaskHandler())
    print("[接入层] 已连上钉钉 Stream，等待消息...")
    client.start_forever()


if __name__ == "__main__":
    start_stream()