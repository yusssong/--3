# 作业一：MinerU 的 MCP 服务（扁平脚本版）

两个文件，都是直接运行的：

| 文件 | 干什么 |
|---|---|
| `test1.py` | MCP **服务端**：把 MinerU 的解析能力暴露成 5 个工具，启动后常驻 |
| `test2.py` | MCP **客户端**：连上 test1 起的服务，走一遍「探活 → 提交 → 轮询 → 取结果」 |

## 跑之前先起 MinerU

另开一个窗口（不要关）：

```powershell
D:\Student\GitHub_how\MinerU\.venv\Scripts\mineru-api.exe --host 127.0.0.1 --port 8000 --tier basic
```

确认它在跑：浏览器打开 `http://127.0.0.1:8000/docs` 能看到接口文档。

## 再跑这两个脚本

```powershell
cd D:\Student\GitHub_how\--3\homework\mineru_mcp

# 窗口 A：起 MCP 服务（SSE，0.0.0.0:8010）
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test1.py

# 窗口 B：跑客户端
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test2.py
```

客户端会打印：

```
服务端工具：
  - mineru_health / parse_pdf / parse_status / parse_result / list_tasks
[1] 探活 → MinerU 在线: http://127.0.0.1:8000 {...'version': '4.4.6'...}
[2] 提交解析 → 已提交。task_id=job_xxx
[3] 轮询 → status: running ... status: completed
[4] 取结果 → ## RAG总结 ...
```

## 为什么是"提交 + 查状态 + 取结果"三段式

MinerU 解析一页要几秒，20 页一两分钟，而 MCP 工具调用有超时，同步等一定被掐断。
所以 `parse_pdf` 里开一个守护线程去跑「上传 → 轮询 → 下载」，工具本身立刻返回 `task_id`。

## tier 的选择（本机实测）

| 档位 | 依赖 | 这台机器 |
|---|---|---|
| `basic` | 818MB onnx 小模型（Layout/OCR/MFR/Table） | ✅ 能用，2 页约 2 秒 |
| `standard` | 额外要 1.18GB VLM（llama-cpp） | ❌ 报 `Packaged CPU backend is unavailable` |

原因：CPU 是 Xeon E5-2689，只有 AVX，没有 AVX2/FMA，llama-cpp 打包的 CPU 后端要求 AVX2。
作业用 `basic` 就够，输出质量没影响。

## 接别的客户端

SSE 地址：`http://127.0.0.1:8010/sse`。支持 MCP 的客户端填这个地址就能看到上面 5 个工具。

## 已知限制

- 任务表在内存里，`test1.py` 重启后 `task_id` 全部失效。
- 结果文件落在 `mineru_output/<task_id>/`，里面有 `markdown.md` 和图片。
- 每提交一个任务开一个线程，MinerU 默认并发 1，同时提交多个会排队。
- 客户端 `test2.py` 最长等 1800 秒，和 worker 的 `max_wait` 对齐。