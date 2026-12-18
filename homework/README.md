# 两份作业

都是**直接运行的单个 py 文件**，不需要 `-m`，不需要包结构，按 F5 就能跑。

```
homework/
  context_compact/     作业二：上下文压缩
    test1.py           5 个基础工具 + compact 触发器 + 最小 agent（演示工具调用）
    test2.py           四步压缩核心 + 离线演示（不用模型，秒出结果；带断言）
    test3.py           压缩中间件接进真实 agent，可连续对话
  mineru_mcp/          作业一：MinerU 的 MCP 服务
    test1.py           MCP 服务端（SSE 8010）
    test2.py           MCP 客户端（走完整流程）
```

## 先跑这个（30 秒，不花 token）

```powershell
cd D:\Student\GitHub_how\--3\homework\context_compact
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test2.py
```

四步压缩各演示一遍，能直接看到"压前 4 万字、压后 800 字"的对比。

## 再跑这两个（需要本机 Ollama 和 MinerU 服务）

```powershell
# 作业二：模型自己调工具
cd D:\Student\GitHub_how\--3\homework\context_compact
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test1.py

# 作业二：带压缩中间件的连续对话
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test3.py
```

作业一走三步：

```powershell
# 第 1 步：先起 MinerU（另一个窗口，不要关）
D:\Student\GitHub_how\MinerU\.venv\Scripts\mineru-api.exe --host 127.0.0.1 --port 8000 --tier basic

# 第 2 步：起 MCP 服务（再开一个窗口）
cd D:\Student\GitHub_how\--3\homework\mineru_mcp
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test1.py

# 第 3 步：跑 MCP 客户端（再开一个窗口）
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test2.py
```

统一用 `D:\Student\GitHub_how\--3\.venv` 里的 python（里面有 langchain、langgraph、mcp）。

## 环境上的两个结论

1. **MinerU 模型早就下好了**，在 `C:\Users\Student\.mineru\models`（不是 modelscope 缓存目录）。
2. **standard 档起不来**：Xeon E5-2689 缺 AVX2，llama-cpp 的 CPU 后端拒绝加载，用 `basic` 绕开。