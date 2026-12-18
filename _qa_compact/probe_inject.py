import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "ctxdemo"))
import test1
import test2
from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

seen = []

class CapturingModel(BaseChatModel):
    @property
    def _llm_type(self):
        return "capture"
    def bind_tools(self, tools, **kwargs):
        return self
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        seen.append(messages)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

class FakeSummary:
    def invoke(self, messages, **kwargs):
        return AIMessage(content="SUMMARY-OF-EARLIER")

store = test2.ArchiveStore(Path(__file__).parent / "work_inject")
mw = test2.ContextCompactMiddleware(
    FakeSummary(), store,
    test2.CompactConfig(context_char_limit=10, summary_input_char_limit=10**6, snip_trigger=999),
    verbose=False,
)
agent = create_agent(model=CapturingModel(), tools=test1.TOOLS, system_prompt="SYS", middleware=[mw])
res = agent.invoke({"messages": [HumanMessage(content="first " + "a"*40), HumanMessage(content="second " + "b"*40)]})
print("state len:", len(res["messages"]), "summary:", res.get("summary"), "note:", res.get("archive_note"))
print("model calls:", len(seen))
for m in seen[0]:
    print(" -", type(m).__name__, repr(str(m.content)[:160]))
