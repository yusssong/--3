## 目录

| 文件 | 作用 |
| --- | --- |
| `app.py` | FastAPI 应用：请求模型、`/chat`、`/chat/stream` 等路由 
| `chat_service.py` | Prompt 模板、会话历史存储、`RunnableWithMessageHistory` 组装 
| `llm_factory.py` | 模型工厂：`get_llm("bailian")` / `get_llm("ollama")` 
| `index.html` | 一个极简的流式测试网页 
| `.env` | API Key、地址、模型名

## 安装依赖（uv）

```powershell
   启动uv环境
   安装 fastapi uvicorn langchain langchain-openai langchain-ollama openai ollama python-dotenv `
```

## 启动

在 `chat_service` 目录下运行`app.py` 

```
- Swagger 测试页：<http://127.0.0.1:8000/docs>
- 流式演示页：<http://127.0.0.1:8000/>

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/chat` | 非流式一问一答，返回整段 JSON |
| POST | `/chat/stream` | 流式，SSE；每段一条 `data: {"type":"delta","content":"..."}`，结束一条 `done` |
| GET | `/health` | 健康检查、当前默认后端与默认人设 |
| GET | `/sessions` | 进程内所有会话 |
| GET | `/sessions/{session_id}` | 某个会话的历史消息 |
| DELETE | `/sessions/{session_id}` | 清空某个会话的记忆 |

请求体：

```json
{ "session_id": "user-001", "message": "我叫张三", "provider": "bailian", "persona": "你是一名严谨的编程老师" }
```

`provider` 可取 `bailian` 或 `ollama`，不填时使用接口模型里的默认值 `bailian`。
`persona` 是可选的自定义人设，最长 2000 个字符。留空或设为 `null` 时使用默认人设

### 在 Swagger 中测试流式接口

1. 打开 <http://127.0.0.1:8000/docs>。
2. 展开 `POST /chat/stream`，点击 `Try it out`。
3. 填写 `session_id`、`message`、`provider`，有需要时填写 `persona`。
4. 点击 `Execute`。

