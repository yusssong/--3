"""回复线程：消费者之二。

   订阅 chat:answers → 拿到 Agent 的回答 → 用钉钉给的 session_webhook 把结果发回用户
   如果 webhook 过期/失败 → 兜底用机器人单聊接口 send_robot_oto 主动发
"""

import threading

import requests

from queue_bus import listen, ANSWER_CHANNEL
import unid_acctoken as dj


def send_reply(answer: dict):
    text = answer.get("text") or ""
    webhook = answer.get("session_webhook") or ""
    user_id = answer.get("user_id") or ""

    # ① 首选：用收到消息时钉钉给的 session_webhook 回复
    if webhook:
        try:
            res = requests.post(webhook, json={"msgtype": "text", "text": {"content": text}}, timeout=10)
            j = res.json()
            if j.get("errcode") == 0:
                print(f"[reply_worker] 已用 session_webhook 回复 {user_id}")
                return
            print(f"[reply_worker] session_webhook 回复失败：{j}")
        except Exception as e:
            print(f"[reply_worker] session_webhook 请求出错：{e}")

    # ② 兜底：session_webhook 过期（超过 1 小时左右）或失败，就用机器人单聊接口主动发
    if user_id:
        try:
            token = dj.get_acctoken().get("accessToken")
            res = dj.send_robot_oto(token, dj.ROBOT_CODE, user_id, text)
            print(f"[reply_worker] 兜底用单聊接口发送：{res.status_code}")
        except Exception as e:
            print(f"[reply_worker] 兜底发送也失败了：{e}")


def start_reply_worker():
    """在后台线程里监听 chat:answers。"""
    t = threading.Thread(target=listen, args=(ANSWER_CHANNEL, send_reply), daemon=True, name="reply-worker")
    t.start()
    return t


if __name__ == "__main__":
    print("回复线程启动，等待 chat:answers 里的回答...")
    listen(ANSWER_CHANNEL, send_reply)