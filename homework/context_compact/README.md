# 作业二：上下文压缩（扁平脚本版）

三个文件，都是**直接运行**的，不需要 `-m`，不需要包结构：

| 文件 | 干什么 | 需要模型吗 |
|---|---|---|
| `test1.py` | 5 个基础工具 + `compact` 触发器 + 最小 agent，演示"模型自己调工具" | 需要（本机 Ollama） |
| `test2.py` | 四步压缩的核心实现 + 离线演示，四步各跑一遍给你看（带断言，跑过=自检通过） | **不需要**，秒出结果 |
| `test3.py` | 把压缩中间件挂到真实 agent 上，可以连续对话 | 需要 |

## 怎么跑

在 VS Code 里打开这个文件夹，点右上角 ▶ 运行当前文件即可。命令行等价写法：

```powershell
cd D:\Student\GitHub_how\--3\homework\context_compact
& D:\Student\GitHub_how\--3\.venv\Scripts\python.exe test2.py
```

注意两点：
1. 用 `--3\.venv` 里的 python，不是系统 python（不然缺 langchain）。
2. 模型地址写在文件顶部，换模型改那一行就行（默认 `localhost:11434` 的 `qwen3.5:4b`）。

## 三个文件各看什么

**test1.py** —— 看工具怎么定义。5 个基础工具 `bash / read_file / write_file / edit_file / glob`，
再加 1 个 `compact` 触发器（第 6 个）。
**只有 4 个文件工具用 `_inside()` 锁在脚本所在目录**；`bash` 是 `shell=True` 的任意命令，
只限了 cwd 和 120s 超时，`cd .. && type ...` 照样能读目录外的文件 —— 所以它不是真正的沙箱。
运行后会把「用户 → 模型发起 tool_call → 工具返回 → 模型回答」整个循环打出来。

**test2.py** —— 看压缩四步。输出长这样（路径长度不同会有几十字的出入）：

```
① tool_result_budget：一条 4 万字的结果 → 落盘，只留预览
  前：3 条，约 40519 字符
  后：3 条，约 807 字符
② snip_compact：20 条消息 → 剪掉中段，保头保尾
  前：20 条 → 后：6 条
③ micro_compact：8 条旧结果 → 换成路径引用，最近 2 条不动
  前：约 9760 字符 → 后：约 6375 字符
④ compact_history：怎么压都不够 → 摘要（唯一花一次模型调用）
  前：3 条 → 后：1 条，摘要模型调用 1 次
自检：全部断言通过
```

四步的阈值都在 `CompactConfig` 里，演示时临时调小了，真实值是 200k / 50 条 / 50k。
**只有第④步花钱，前三步只是搬文件**——这是整套设计的核心。
`demo()` 每一步后面都跟着 `assert`（压完必须更短、原文必须留在盘上、④ 只调一次摘要模型等），
所以**跑通 demo 就等于跑过测试**，不需要单独的测试文件。

**test3.py** —— 看怎么接线。`create_agent(model, tools, system_prompt, middleware=[中间件], checkpointer=InMemorySaver())`。
checkpointer 负责记住上一轮：messages、summary、archive_note 都存在它那里，每轮只传新的用户消息。
（如果不加 checkpointer、自己拼 history，压缩触发一次后 summary 就丢了 —— 这是已修掉的 bug。）
每轮结束打印「消息数 / 估算字符 / 有没有摘要」，压缩有没有生效一眼能看出来。输入 `exit` 退出。

## 四个必须理解的点

1. **压缩不是删除，是搬家。** 前三步把内容挪到 `.task_outputs/tool-results/<tool_call_id>.txt`，
   上下文里只留"路径 + 预览"，模型要时还能 `read_file` 读回来。
2. **想真缩短 state，必须发 `RemoveMessage`。** 直接改 messages 列表只改"这一轮的视图"，
   state 照样无限增长；而替换同一条消息的内容不能"先删再补"，否则顺序会乱（会被追加到队尾）。
3. **`compact` 工具只留标记，不真压缩。** 它返回 `[compact-requested]`，压缩交给下一轮
   `before_model`，这样能保证"一整批工具跑完再压"，不会切出半截的工具调用。
4. **`_reactive` 的摘要不写回 state。** 它是"这一枪打不出去、换个姿势再打一次"的临时补救，
   只活在当前这一次请求里；真正的持久压缩是第④步的活。代价是如果每轮都超长，就会每轮都重试一次。

## 已知取舍

- **第④步只保留"最后一条用户消息 + 摘要"**，当前那批工具结果会被摘要替代。
  原文没丢，在 `.transcripts/` 的 transcript 文件里，可以让模型用 `read_file` 读回来。
- **`_persist` 的规则是"新内容更长才覆盖"**：① 落盘的是完整原文，之后 ③ 换引用时拿到的是被截短的
  preview，如果无条件覆盖会把原文弄丢。代价是同一 `tool_call_id` 跨运行复用且新内容更短时，会指向旧文件。
- **阈值别调太小**：`compact_history` 只留最后一条用户消息，阈值设成 1500 字符这种极端值时，
  会出现"每轮压缩 → 模型忘了刚做到哪 → 重跑同一条命令 → 再压缩"的死循环。
  真实阈值 50k 不会这么频繁触发。这个坑我实测踩过，`.transcripts/` 里会留下一串 `5msg → 3msg`。