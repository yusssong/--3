# 用 LangGraph 开发 SQL 查询工具
# 流程：
#   用户问题 → 意图/权限校验 → Schema 检索 → SQL 生成 → 多层 SQL 校验
#           → EXPLAIN + 执行 → 结果校验 → 自然语言回答
#   校验失败 / 结果为空或异常 → 带回失败原因，回到 SQL 生成重新写（最多 3 次）

# 可查询问题： (用户id：5/6/7)
#   1.  统计人数
#   2.  查工资
#   3.  按姓名查询
#   4.  按入职时间查询
#   5.  列出/排名

import re
from typing import Optional, TypedDict

from langchain_community.tools import QuerySQLDatabaseTool
from langchain_community.utilities import SQLDatabase
from langchain_core.prompts import PromptTemplate
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
import sqlglot


# Docker-MySQL8 容器：本机 13306 端口 → 容器 3306，库 homework_db
DB_URI = "mysql+pymysql://root:da123456@127.0.0.1:13306/homework_db"

ALLOWED_USERS = {"5", "6", "7"}   # 权限白名单：5/6/7 才能查（123 不在名单里，会拒绝）
MAX_RETRY = 3                     # 最多重试次数

# 百炼
API_KEY = "sk-ws-H.XHDMYMR.2RBQ.MEUCIQCaP2RxKxNhYAcYtLKuxoJgZpfMm3Oaj5_jfqU4rtCzngIgObnRN4T9VlvWuH67OtxtHHx2GBxATM0vyx0eJeeY7Jw"
BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
MODEL_NAME = "qwen4-max"

llm = ChatOpenAI(model=MODEL_NAME, api_key=API_KEY, base_url=BASE_URL, temperature=0.7)

# 数据库连接：连不上不会整个程序崩溃，只在节点给出错误提示
try:
    db = SQLDatabase.from_uri(DB_URI, sample_rows_in_table_info=0)
    query_tool = QuerySQLDatabaseTool(db=db)
except Exception as e:
    db = None
    query_tool = None
    print(f"【提示】：数据库暂时连不上：{e}（把 DB_URI 改成自己的 MySQL 信息后再运行查询）")


# 状态定义 
class SqlState(TypedDict):
    question: str                 # 用户问题
    user_id: str                  # 当前用户 ID（用来做权限校验）
    allowed: Optional[bool]       # 权限是否通过
    intent_ok: Optional[bool]     # 是不是查库类问题
    schema_info: Optional[str]   # 表结构信息（给模型看字段）
    query: Optional[str]          # 生成的 SQL 语句
    result: Optional[str]         # 数据库查询结果
    answer: Optional[str]         # 最终自然语言回答
    error: Optional[str]          # 失败原因（带回给模型重写）
    retry_count: int              # 已重试次数


#  工具函数：从模型回复里抠出 SQL 
def extract_sql(text: str) -> str:
    """兼容两种写法：```sql ... ``` 代码块，或直接一段 SELECT"""
    m = re.search(r"```sql\s*(.*?)```", text, re.S | re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"(SELECT\b.*?)(?:;|$)", text, re.S | re.I)
    if m:
        return m.group(1).strip()
    return text.strip()


# 节点1：意图 / 权限校验 
def check_access(state: SqlState) -> dict:
    user = state["user_id"]
    allowed = user in ALLOWED_USERS

    q = state["question"]
    keywords = ["查", "统计", "多少", "列出", "查询", "工资", "员工", "部门", "数量", "排名"]
    intent_ok = any(k in q for k in keywords)

    if not allowed:
        return {"allowed": False, "intent_ok": intent_ok, "error": f"用户 {user} 没有查询权限"}
    if not intent_ok:
        return {"allowed": True, "intent_ok": False, "error": "这不是数据库查询类问题，我不处理"}
    return {"allowed": True, "intent_ok": True, "error": None}


def route_access(state: SqlState) -> str:
    """权限和意图都通过才继续，否则直接结束"""
    if state["allowed"] and state["intent_ok"]:
        return "schema"
    return END


# 节点2：Schema 检索（简化版：直接读表结构） 
def retrieve_schema(state: SqlState) -> dict:
    if db is None:
        return {"error": "数据库未连接，无法读取表结构"}
    tables = db.get_usable_table_names()
    schema_info = db.get_table_info(tables)
    return {"schema_info": schema_info}


# 节点3：SQL 生成 
def generate_sql(state: SqlState) -> dict:
    retry = state["retry_count"]
    previous_error = state.get("error")

    retry_info = ""
    if retry > 0 and previous_error:
        retry_info = f"这是第 {retry + 1} 次修改。上次失败：{previous_error}，请改正后只返回 SELECT 语句。"

    prompt = PromptTemplate.from_template("""
        你是 SQL 专家，只生成 MySQL 的 SELECT 查询语句，禁止 INSERT/UPDATE/DELETE/DROP 等写操作。
        {retry_info}

        可用表结构：
        {schema_info}

        用户问题：{question}

        要求：只返回一条 SELECT 语句，不要解释，不要多余内容。
        """)

    chain = prompt | llm
    response = chain.invoke({
        "retry_info": retry_info,
        "schema_info": state["schema_info"],
        "question": state["question"],
    })

    sql = extract_sql(response.content)
    print(f"【SQL 生成】：第 {retry + 1} 次：{sql}")
    return {"query": sql, "error": None}


# 节点4：多层 SQL 校验 
DANGEROUS_KEYWORDS = [
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER",
    "CREATE", "TRUNCATE", "REPLACE", "GRANT", "REVOKE",
]


def validate_sql(state: SqlState) -> dict:
    """三层校验：①语法解析 ②只允许 SELECT、拦危险词 ③EXPLAIN 预演"""
    query = state.get("query")
    retry = state["retry_count"]

    # 第1层：有没有生成 SQL
    if not query:
        return {"error": "没有生成 SQL 语句", "retry_count": retry + 1}

    # 第1层：语法能不能解析
    try:
        parsed = sqlglot.parse_one(query, dialect="mysql")
    except Exception as e:
        return {"error": f"语法错误：{e}", "retry_count": retry + 1}

    # 第2层：只允许 SELECT
    if parsed.key and parsed.key.upper() != "SELECT":
        return {"error": f"安全限制：只允许 SELECT，检测到 {parsed.key.upper()}", "retry_count": retry + 1}
    upper_sql = query.upper()
    for kw in DANGEROUS_KEYWORDS:
        if kw in upper_sql:
            return {"error": f"安全限制：出现危险关键字 {kw}", "retry_count": retry + 1}

    # 第3层：EXPLAIN 预演（不真正取数，先看能不能跑通）
    if db is None:
        return {"error": "数据库未连接，无法做 EXPLAIN 预演", "retry_count": retry + 1}
    try:
        db.run(f"EXPLAIN {query}")
    except Exception as e:
        return {"error": f"EXPLAIN 预演失败：{e}", "retry_count": retry + 1}

    print("【SQL 校验】：语法、安全、EXPLAIN 三层全部通过")
    return {"error": None, "retry_count": retry}


# 节点5：执行查询 
def execute_sql(state: SqlState) -> dict:
    if query_tool is None:
        return {"result": None, "error": "数据库未连接，无法执行查询"}
    try:
        result = query_tool.invoke(state["query"])
        return {"result": result, "error": None}
    except Exception as e:
        return {"result": None, "error": f"执行失败：{e}"}


# 节点6：结果校验（空 / 异常回炉） 
def validate_result(state: SqlState) -> dict:
    result = state.get("result")
    retry = state["retry_count"]
    if result is None or str(result).strip() == "" or "Error" in str(result):
        return {"error": "查询结果为空或执行异常", "retry_count": retry + 1}
    return {"error": None}


# 节点7：自然语言回答 
def answer_nl(state: SqlState) -> dict:
    prompt = PromptTemplate.from_template("""
        根据下面的数据库查询结果，用大白话简短回答用户问题。如果结果为空，就说没查到相关数据。
        用户问题：{question}
        查询结果：{result}
        回答：""")
    chain = prompt | llm
    resp = chain.invoke({"question": state["question"], "result": state["result"]})
    return {"answer": resp.content}


# 路由 
def route_validate(state: SqlState) -> str:
    """校验后：通过去执行；失败没到上限回炉重写，到上限结束"""
    if state["error"]:
        if state["retry_count"] >= MAX_RETRY:
            return "end"
        return "rewrite"
    return "execute"


def route_result(state: SqlState) -> str:
    """结果校验后：正常去回答；空/异常没到上限回炉重写"""
    if state["error"] and state["retry_count"] < MAX_RETRY:
        return "rewrite"
    return "answer"


# 组装图 
builder = StateGraph(SqlState)
builder.add_node("check_access", check_access)
builder.add_node("retrieve_schema", retrieve_schema)
builder.add_node("generate_sql", generate_sql)
builder.add_node("validate_sql", validate_sql)
builder.add_node("execute_sql", execute_sql)
builder.add_node("validate_result", validate_result)
builder.add_node("answer_nl", answer_nl)

builder.add_edge(START, "check_access")
builder.add_conditional_edges(
    "check_access", route_access, {"schema": "retrieve_schema", END: END}
)
builder.add_edge("retrieve_schema", "generate_sql")
builder.add_edge("generate_sql", "validate_sql")
builder.add_conditional_edges(
    "validate_sql", route_validate,
    {"execute": "execute_sql", "rewrite": "generate_sql", "end": END}
)
builder.add_edge("execute_sql", "validate_result")
builder.add_conditional_edges(
    "validate_result", route_result,
    {"answer": "answer_nl", "rewrite": "generate_sql"}
)
builder.add_edge("answer_nl", END)

graph = builder.compile()


# 交互式运行
if __name__ == "__main__":
    # 用户 ID 只在启动时输一次，后面每轮只输问题
    user_id = input("请输入用户ID：").strip()
    if user_id.lower() in {"exit", "quit", "q"}:
        print("再见！")
    else:
        while True:
            question = input("请输入问题：").strip()
            if question.lower() in {"exit", "quit", "q"}:
                print("再见！")
                break
            if not question:
                continue

            result = graph.invoke({
                "question": question,
                "user_id": user_id,
                "retry_count": 0,
            })

            # 有自然语言回答就算成功，否则显示失败原因
            status = "success" if result.get("answer") else "fail"
            reply = result.get("answer") or result.get("error")
            print("【状态】：", status)
            print("【AI回复】：", reply)
