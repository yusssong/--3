'''
群名: 行新林老农场
conversationId: cidreim+MQzZKGAUInkiXSgDQ==
发消息的人: 212002274223281480
'''
import os
from pathlib import Path

from dotenv import load_dotenv
import dingtalk_stream

load_dotenv(Path(__file__).with_name(".env"))
APP_ID = os.getenv("DINGDING_ID")
APP_SECRET = os.getenv("DINGDING_SECRET")


class GetCidHandler(dingtalk_stream.ChatbotHandler):
    async def process(self, callback: dingtalk_stream.CallbackMessage):
        msg = dingtalk_stream.ChatbotMessage.from_dict(callback.data)
        print("群名:", msg.conversation_title)
        print("conversationId:", msg.conversation_id)   # 就是 openConversationId
        print("发消息的人:", msg.sender_staff_id)
        return dingtalk_stream.AckMessage.STATUS_OK, "OK"


def main():
    credential = dingtalk_stream.Credential(APP_ID, APP_SECRET)
    client = dingtalk_stream.DingTalkStreamClient(credential)
    client.register_callback_handler(dingtalk_stream.ChatbotMessage.TOPIC, GetCidHandler())
    print("监听中，去群里@机器人说话...")
    client.start_forever()


if __name__ == "__main__":
    main()
