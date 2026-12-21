"""Redis 广播消息队列（生产者 / 消费者）。

两个频道：
    chat:tasks   执行任务队列：钉钉接入层 发 → Agent 工作线程 收
    chat:answers 接收模型回答队列：Agent 工作线程 发 → 回复线程 收

Redis 的广播（publish / subscribe）只负责“喊话 + 立刻转发”，不保存历史消息：
    r.publish(频道, 内容)        —— 生产者：往频道喊一句
    pubsub.subscribe(频道)       —— 消费者：订阅频道，有人喊就收到
所以消费者线程要一直开着，不能在收到消息前退出。
"""

import json
import os
import time

import redis

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))

TASK_CHANNEL = "chat:tasks"       # 任务队列
ANSWER_CHANNEL = "chat:answers"   # 回答队列


def get_redis():
    """连上本机 Docker 里的 Redis（127.0.0.1:6379）。"""
    return redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=0, decode_responses=True)


def publish_task(task: dict):
    """生产者：往任务队列发一条消息（返回收到这条消息的订阅者个数）。"""
    return get_redis().publish(TASK_CHANNEL, json.dumps(task, ensure_ascii=False))


def publish_answer(answer: dict):
    """生产者：往回答队列发一条消息。"""
    return get_redis().publish(ANSWER_CHANNEL, json.dumps(answer, ensure_ascii=False))


def listen(channel: str, handler):
    """消费者：订阅频道，收到一条就交给 handler 处理（阻塞循环，要放到线程里跑）。

    连不上 Redis 时等 3 秒重试，不会让线程直接死掉。
    """
    while True:
        try:
            r = get_redis()
            pubsub = r.pubsub()
            pubsub.subscribe(channel)
            print(f"[queue_bus] 开始监听 {channel}")
            for item in pubsub.listen():
                if item["type"] != "message":     # 订阅成功的提示，跳过
                    continue
                try:
                    handler(json.loads(item["data"]))
                except Exception as e:
                    print(f"[queue_bus] 处理 {channel} 的消息出错: {e}")
        except Exception as e:
            print(f"[queue_bus] 监听 {channel} 出错（{e}），3 秒后重连...")
            time.sleep(3)


if __name__ == "__main__":
    # 自测：先开一个监听线程，再往任务队列发一条，看能不能收到
    import threading

    def _show(data):
        print("[收到广播]", data)

    threading.Thread(target=listen, args=(TASK_CHANNEL, _show), daemon=True).start()
    time.sleep(0.5)
    publish_task({"user_id": "test", "text": "你好", "session_webhook": "", "conversation_id": ""})
    time.sleep(1)