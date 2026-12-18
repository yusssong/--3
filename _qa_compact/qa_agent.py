from __future__ import annotations
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "homework" / "context_compact"))
from langchain_openai import ChatOpenAI
from compact_demo.agent import build_agent
from compact_demo.config import CompactConfig

WORKDIR = ROOT / "_qa_compact" / "workdir"
WORKDIR.mkdir(parents=True, exist_ok=True)

def make_model(name):
    return ChatOpenAI(model=name, base_url="http://localhost:11434/v1", api_key="ollama", temperature=0, timeout=300)

def summarize(messages):
    return [(type(m).__name__, [c["name"] for c in (getattr(m, "tool_calls", None) or [])], len(str(m.content))) for m in messages]

cfg = CompactConfig(batch_char_limit=20_000, large_result_char_limit=10_000, preview_chars=600, context_char_limit=8_000, target_ratio=0.8, keep_recent_results=3, snip_trigger=999)
agent, middleware, store = build_agent(make_model("qwen3.5:4b"), make_model("qwen2.5:3b"), WORKDIR, config=cfg, verbose=True)
thread = {"configurable": {"thread_id": "qa-agent"}}

user1 = "请用 bash 工具执行这条命令：python -c \"print('X'*40000)\" ，然后只回答输出里 X 的大致数量，不要执行别的命令。"
r1 = agent.invoke({"messages": [{"role": "user", "content": user1}]}, thread)
m1 = r1["messages"]
print("QA1 messages:", summarize(m1))
print("QA1 events:", middleware.events)
print("QA1 saved:", [(p.name, p.stat().st_size) for p in sorted((WORKDIR / cfg.tool_results_dir).glob("*.txt"))])
print("QA1 last:", str(m1[-1].content)[:300])
print("QA1 tool msg chars:", [len(str(m.content)) for m in m1 if type(m).__name__ == "ToolMessage"])

middleware.events.clear()
r2 = agent.invoke({"messages": [{"role": "user", "content": "请调用 compact 工具（不传参数），然后只回复 OK。"}]}, thread)
m2 = r2["messages"]
print("QA2 messages:", summarize(m2))
print("QA2 events:", middleware.events)
print("QA2 summary:", repr((r2.get("summary") or "")[:300]))
print("QA2 archive_note:", r2.get("archive_note"))
print("QA2 last:", str(m2[-1].content)[:300])
print("QA2 msg count:", len(m1), "->", len(m2))
print("QA2 transcripts:", [(p.name, p.stat().st_size) for p in sorted((WORKDIR / cfg.transcript_dir).glob("*.jsonl"))])

from compact_demo.tools import make_tools
tools = {t.name: t for t in make_tools(WORKDIR)}
print("QA3 tools:", sorted(tools))
print("QA3 write:", tools["write_file"].invoke({"path": "note.txt", "content": "hello\nworld\n"}))
print("QA3 read:", repr(tools["read_file"].invoke({"path": "note.txt"})))
print("QA3 edit:", tools["edit_file"].invoke({"path": "note.txt", "old_text": "world", "new_text": "there"}))
print("QA3 read2:", repr(tools["read_file"].invoke({"path": "note.txt"})))
print("QA3 glob:", repr(tools["glob"].invoke({"pattern": "**/*.txt"})))
print("QA3 bash:", repr(tools["bash"].invoke({"command": "echo hi"})))
try:
    tools["read_file"].invoke({"path": "../escape.txt"})
    print("QA3 sandbox: NOT REJECTED")
except Exception as e:
    print("QA3 sandbox rejected:", type(e).__name__, str(e)[:120])
print("QA DONE")
