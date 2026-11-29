# -*- coding: utf-8 -*-
"""FastAPI 封装：把聊天助手从“终端里 input()”变成能调用的 HTTP 服务。

启动（在 chat_service 目录下执行）：
    D:\\User\\model3\\model_48\\model3_v48\\Scripts\\python.exe -m uvicorn app:app --reload --port 8000

启动后：
    http://127.0.0.1:8000/docs   -> Swagger 测试页（填参数、点 Execute 就能测）
    http://127.0.0.1:8000/       -> 流式的小网页
"""

import json
import os
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

import chat_service as memory_service
from llm_factory import PROVIDERS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = FastAPI(
    title="Qwen 聊天助手 API",
    description=(
        "把 test1~test5 的聊天助手封装成可调用服务：支持百炼 / Ollama 两种后端，"
        "支持自定义人设、多轮记忆与流式输出。\n\n"
        "**关于流式**：`POST /chat/stream` 返回的是 SSE（text/event-stream），"
        "Swagger 页面不会逐字显示，只会等整段结束后一次性把原始文本铺出来，看起来像卡住。"
        "想看真正的打字机效果，请打开首页 / （自带流式前端），或用命令行 `curl -N`。"
    ),
    version="1.0",
)


# ---------------------------------------------------------------------------
# 请求 / 响应模型（Pydantic）：FastAPI 据此做校验，并自动生成 Swagger 文档
# ---------------------------------------------------------------------------
class ChatRequest(BaseModel):
    session_id: str = Field(..., min_length=1, description="会话 ID，同一个 ID 连续提问会记住上下文")
    message: str = Field(..., min_length=1, description="用户这一轮说的话")
    provider: Literal["bailian", "ollama"] = Field("bailian", description="模型后端")
    persona: Optional[str] = Field(
        None,
        max_length=2000,
        description="自定义人设；留空时使用默认人设",
    )


class ChatResponse(BaseModel):
    session_id: str
    provider: str
    reply: str


class StreamEvent(BaseModel):
    type: str
    content: str = ""
    message: str = ""


def _chunk_text(chunk) -> str:
    """把流式返回的 chunk 统一转成字符串（不同模型可能给 str 或内容块列表）。"""
    content = getattr(chunk, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "".join(parts)
    return "" if content is None else str(content)


def _explain(exc: Exception, provider: str) -> str:
    """把底层异常翻译成一句人话，避免直接把堆栈甩给调用方。"""
    return f"模型调用失败（{provider}）：{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
# 返回聊天界面
@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(os.path.join(BASE_DIR, "index.html"))

# 返回服务状态、支持的模型后端和 Ollama 地址
@app.get("/health", summary="健康检查")
async def health():
    return {
        "status": "ok",
        "providers": list(PROVIDERS),
        "default_provider": os.getenv("DEFAULT_PROVIDER", "bailian"),
        "ollama_base_url": os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        "default_persona": memory_service.SYSTEM_PROMPT,
    }

# 普通聊天。等待模型生成完整回答后，一次性返回 JSON
@app.post("/chat", response_model=ChatResponse, summary="一问一答（非流式）")
async def chat(req: ChatRequest):
    """等模型全部生成完，一次性返回整段回复。"""
    try:
        persona = memory_service.resolve_persona(req.session_id, req.persona)
        chain = memory_service.build_chain(req.provider, persona)
        result = await chain.ainvoke(
            {"input": req.message},
            config=memory_service.session_config(req.session_id),
        )
    except Exception as exc:  # 网络、鉴权、模型不存在都会走到这里
        raise HTTPException(status_code=502, detail=_explain(exc, req.provider))

    return ChatResponse(
        session_id=req.session_id,
        provider=req.provider,
        reply=_chunk_text(result),
    )

# 流式聊天。模型每生成一段文字，就通过 SSE 推送给网页
@app.post("/chat/stream", summary="一问一答（流式，SSE）")
async def chat_stream(req: ChatRequest):
    """边生成边推送：每生成一小段就发一条 data: {...}，最后发一条 done。"""

    async def event_generator():
        try:
            persona = memory_service.resolve_persona(req.session_id, req.persona)
            chain = memory_service.build_chain(req.provider, persona)
            async for chunk in chain.astream(
                {"input": req.message},
                config=memory_service.session_config(req.session_id),
            ):
                piece = _chunk_text(chunk)
                if piece:
                    payload = StreamEvent(type="delta", content=piece).model_dump()
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            payload = {"type": "done", "session_id": req.session_id, "provider": req.provider}
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
        except Exception as exc:
            payload = {"type": "error", "message": _explain(exc, req.provider)}
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

# 查看当前进程里的会话，以及每个会话的消息数量
@app.get("/sessions", summary="查看进程内所有会话")
async def sessions():
    return memory_service.list_sessions()

# 查看{session_id}会话的历史消息
@app.get("/sessions/{session_id}", summary="查看某个会话的历史消息")
async def session_detail(session_id: str):
    return {
        "session_id": session_id,
        "persona": memory_service.get_persona(session_id),
        "messages": memory_service.get_history(session_id),
    }

# 删除某个会话(清空聊天记录)
@app.delete("/sessions/{session_id}", summary="清空某个会话的记忆")
async def session_delete(session_id: str):
    existed = memory_service.clear_history(session_id)
    return {"session_id": session_id, "cleared": existed}


if __name__ == "__main__":
    # 直接在 VS Code 里点“运行”就会走到这里
    # 注意用 app 对象而不是 "app:app" 字符串：不依赖当前工作目录，双击运行也不会报找不到模块
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
