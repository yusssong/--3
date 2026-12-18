"""作业二 · 第一块：五个基础工具 + 一个能跑的最小 agent。

直接运行这个文件就行（VS Code 里按 F5，或者右键 Run Python File）。
不需要 -m，不需要包结构，所有东西都在这一个文件里。

跑完你会看到：模型自己决定调用 bash，拿到结果，再回答。
"""

import glob as _glob
import subprocess
from pathlib import Path

from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI

from test2 import COMPACT_MARKER  # 标记和中间件的判断共用同一个常量

# ============================================================ 0. 配置

# 模型：本机 Ollama 的 OpenAI 兼容接口，换模型只改这一行
llm = ChatOpenAI(
    model="qwen3.5:4b",
    base_url="http://localhost:11434/v1",
    api_key="ollama",
    temperature=0,
)

# 工具只能在这个目录里活动（就是本文件所在目录）
workdir = Path(__file__).parent.resolve()


# ============================================================ 1. 五个基础工具

def _inside(path: str) -> Path:
    """把相对路径解析成绝对路径，并确认没有跑出 workdir。

    这一步不能省：模型很可能会写 "../../某文件"，
    不挡住就等于把整个磁盘交给它了。
    """
    target = (workdir / path).resolve()
    if not target.is_relative_to(workdir):
        raise ValueError(f"path escapes workspace: {path}")
    return target


@tool
def bash(command: str) -> str:
    """Run a shell command inside the workspace and return stdout+stderr."""
    try:
        done = subprocess.run(
            command, shell=True, cwd=workdir,
            capture_output=True, text=True, errors="replace", timeout=120,
        )
    except subprocess.TimeoutExpired:
        return "Error: timeout (120s)"
    output = (done.stdout + done.stderr).strip()
    return output[:50_000] if output else "(no output)"


@tool
def read_file(path: str, limit: int | None = None) -> str:
    """Read a UTF-8 text file; `limit` keeps only the first N lines."""
    try:
        lines = _inside(path).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as error:
        return f"Error: {error}"
    if limit is not None and limit < len(lines):
        lines = [*lines[:limit], f"... ({len(lines) - limit} more lines)"]
    return "\n".join(lines)


@tool
def write_file(path: str, content: str) -> str:
    """Write `content` to `path`, creating parent directories when needed."""
    try:
        target = _inside(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    except (OSError, ValueError) as error:
        return f"Error: {error}"
    return f"Wrote {len(content)} chars to {path}"


@tool
def edit_file(path: str, old_text: str, new_text: str) -> str:
    """Replace the FIRST exact occurrence of `old_text` in `path`."""
    try:
        target = _inside(path)
        text = target.read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        return f"Error: {error}"
    if old_text not in text:
        return f"Error: text not found in {path}"
    # 只换第一处：全量替换在改代码时很容易误伤同名片段
    target.write_text(text.replace(old_text, new_text, 1), encoding="utf-8")
    return f"Edited {path}"


@tool("glob")
def glob_files(pattern: str) -> str:
    """Find files matching a glob pattern; `**` matches recursively."""
    try:
        matches = sorted({
            m for m in _glob.glob(pattern, root_dir=workdir, recursive=True)
            if (workdir / m).resolve().is_relative_to(workdir)
        })
    except (OSError, ValueError) as error:
        return f"Error: {error}"
    if not matches:
        return "(no matches)"
    shown = matches[:200]
    if len(matches) > 200:
        shown.append("... (more matches omitted)")
    return "\n".join(shown)


TOOLS = [bash, read_file, write_file, edit_file, glob_files]

# 第 6 个工具 compact：不是"基础工具"，是一个手动触发器。
# 模型觉得"这个阶段干完了"就调它；它什么都不干，只回一个固定标记，
# 真正的压缩在下一轮 before_model 里发生（标记的含义看 test2._compact_requested）。
@tool("compact")
def compact() -> str:
    """Request context compaction once the current phase is finished."""
    return COMPACT_MARKER


ALL_TOOLS = [*TOOLS, compact]   # 5 个基础工具 + compact 触发器


# ============================================================ 2. 组装 agent

SYSTEM_PROMPT = (
    f"You are a coding agent working in {workdir}. "
    "Use the tools to solve the task; act, don't explain. "
    # 这句很关键：模型默认以为自己在 Linux，会敲 ls / cat / grep。
    # 我们的 bash 工具在 Windows 上走的是 cmd.exe，得告诉它换命令。
    "The shell is Windows cmd.exe: use `dir`, `type`, `findstr` "
    "instead of `ls`, `cat`, `grep`."
)

agent = create_agent(model=llm, tools=TOOLS, system_prompt=SYSTEM_PROMPT)


# ============================================================ 3. 演示

if __name__ == "__main__":
    question = "用 bash 看看当前目录有哪些 .py 文件（Windows 用 dir），然后一句话总结"
    print(f"问题：{question}\n")

    result = agent.invoke({"messages": [{"role": "user", "content": question}]})

    # 把整个消息流打印出来，能直观看到"模型 → 工具 → 模型"的循环
    for message in result["messages"]:
        kind = type(message).__name__
        calls = getattr(message, "tool_calls", None)
        tag = f" [调用 {[c['name'] for c in calls]}]" if calls else ""
        print(f"  {kind}{tag}: {str(message.content)[:120]!r}")

    print("\n最终回答：", getattr(result["messages"][-1], "text", ""))
