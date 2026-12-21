# 钉钉办公助手（钉钉聊天机器人 + deepagent）

在钉钉里单聊机器人 / 群里 @机器人，聊天指挥它：**看待办、建待办、改待办、删待办、查签到、发群消息、发公告、查同事**。

## 一、整体架构（Redis 广播在其中怎么用）

```text
你在钉钉发消息
   │
   ▼
ding_server.py（钉钉 Stream 长连接）收到消息
   ├─ ① queue_bus.publish_task(task) ──► Redis 频道 chat:tasks（广播）
   └─ ② 立刻回 “收到，正在处理…”
                                              │
                                              ▼
agent_worker.py（后台线程，订阅 chat:tasks）
   └─ deepagent + 长期记忆 + 分级工具 处理
        └─ queue_bus.publish_answer(answer) ──► Redis 频道 chat:answers（广播）
                                                        │
                                                        ▼
reply_worker.py（后台线程，订阅 chat:answers）
   └─ 用 session_webhook 把最终回答发回钉钉（过期就兜底用机器人单聊接口发）
```

**Redis 广播（pub/sub）三句话**

1. **生产者**：`r.publish(频道, 字符串)` —— 往频道喊一嗓子，不关心谁在听。
2. **消费者**：`pubsub.subscribe(频道)` 后 `for item in pubsub.listen()` —— 有人喊就收到；**收消息的线程要一直挂着**。
3. 广播**不存历史**（发的时候没人订阅就没了），所以 `reply_worker` 和 `agent_worker` 两个线程要在连钉钉之前先启动（`main.py` 就是这么做的）。

两个频道、两种消息（JSON 字符串）：

| 频道 | 谁发 | 谁收 | 消息内容 |
|---|---|---|---|
| `chat:tasks` | ding_server | agent_worker | `{"user_id","text","session_webhook","conversation_id","conversation_title","conversation_type"}` |
| `chat:answers` | agent_worker | reply_worker | `{"user_id","text","session_webhook"}` |

## 二、文件说明

| 文件 | 作用 |
|---|---|
| `unid_acctoken.py` | 你写的 12 个钉钉接口（凭证、待办 4 个、签到、通讯录、机器人消息 3 个、公告） |
| `queue_bus.py` | Redis 广播封装：`publish_task / publish_answer / listen` |
| `ding_server.py` | 钉钉接入层：收消息 → 入 `chat:tasks` → 立刻回执 |
| `agent_worker.py` | Agent 工作线程：订阅 `chat:tasks`，跑 deepagent，结果入 `chat:answers` |
| `reply_worker.py` | 回复线程：订阅 `chat:answers`，把结果发回钉钉 |
| `agent_core.py` | deepagent 组装：模型、系统提示词、工具、`TodoListMiddleware`、子代理 |
| `tools.py` | 分级工具：3 个分类入口 + 10 个具体工具（调用 `unid_acctoken.py`） |
| `memory.py` | 长期记忆（SQLite `memory.db`）：对话历史 + 用户画像，`save_memory / recall_memory` 工具 |
| `user_context.py` | 当前用户上下文（工具里知道“现在说话的是谁”） |
| `main.py` | 总入口：启动 回复线程 + Agent 线程 + 钉钉接入 |
| `stream_bot.py` | 之前测试“@机器人拿 conversationId”的小脚本（现在用不到了） |

## 三、怎么跑

1. 启动 Docker Desktop，确认 Redis 容器在跑：
   ```
   docker start redis
   ```
2. 进入目录并启动：
   ```
   cd D:\Student\GitHub_how\--3\dingtalk_agent
   .\ding_py313\.venv\Scripts\python.exe main.py
   ```
   看到 `[接入层] 已连上钉钉 Stream，等待消息...` 就是好了。
3. 钉钉里给机器人发消息（或群里 @机器人）：先收到“收到，正在处理…”，几秒后收到正式回答。
4. 先跑一遍 `python memory.py` 可确认 SQLite 能建库（会生成 `memory.db`）。

**注意**：`main.py` 跑起来用的是同一个钉钉应用凭证，之前的 `stream_bot.py` 不要同时开。

## 四、分级工具（老师要求）

主 Agent 的 `tools` 列表里只有 3 个分类入口：`todo_tools`、`checkin_tools`、`notice_tools`（+2 个记忆工具）。

- 先**不带参数**调用分类入口 → 返回该类的工具目录（名称 / 参数 / 描述）
- 再传 `tool_name` + `arguments`(JSON 字符串) → 执行具体工具

| 分类 | 具体工具 | 对应你的接口 |
|---|---|---|
| 待办类 | `create_todo` / `update_todo` / `delete_todo` / `list_todos` | `creat_task` / `update_task` / `delete_task` / `get_task` |
| 签到类 | `get_checkin_record` | `check_in` |
| 消息通知类 | `send_group_message` / `send_oto_message` / `send_webhook_message` / `create_announcement` / `get_department_users` | `send_robot_group` / `send_robot_oto` / `send_robot_webhook` / `create_notice` / `get_user_info` |

共三大类 10 个工具。

## 五、长期记忆

- `memory.db` 里的 `conversations` 表：按 `user_id`（钉钉 senderStaffId）存最近 10 条对话，每次处理前读出来拼进 messages → 多轮对话、重启不丢
- `profiles` 表：Agent 调 `save_memory` 存偏好（称呼、习惯等），回答前可 `recall_memory` 取回

## 六、常见问题

- **连不上 Redis**：`docker start redis`；`queue_bus.py` 里默认 `127.0.0.1:6379`
- **没回复**：看三个进程的打印顺序：`[接入层] 收到` → `[queue_bus] 开始监听 chat:tasks` → `[reply_worker]`；缺哪一步查哪一步
- **webhook 过期回复失败**：`reply_worker.py` 会兜底改用 `send_robot_oto` 单聊接口发