"""三类钉钉办公工具（分级加载）。

主 Agent 的工具列表里只挂三个“分类入口”：
    todo_tools / checkin_tools / notice_tools

每个入口有两种用法：
    1) 不传参数      → 返回这一类下所有具体工具的名称、参数说明、描述（目录）
    2) 传 tool_name + arguments(JSON 字符串) → 执行对应的具体工具

这样主 Agent 一开始只看见 3 个分类，10 个具体接口的描述和参数是“用到哪类才看哪类”。
具体执行时调用的是你在 unid_acctoken.py 里写好的那 10 个接口。
"""

import json
import os
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.tools import tool

import unid_acctoken as dj
from user_context import get_current_user

load_dotenv(Path(__file__).with_name(".env"))      # 先加载 .env，下面 os.getenv 才读得到
GROUP_CID = os.getenv("DINGDING_GROUP_CID", "")    # 要发消息的群（.env 里配）


# ----------------------------- 公共小工具 -------------------------------------
def _token():
    return dj.get_acctoken().get("accessToken")


def _union_id(user_id, token):
    """钉钉 userid → unionId（待办接口要求用 unionId）"""
    try:
        return dj.get_unid(user_id, token).get("result", {}).get("unionid", "")
    except Exception:
        return ""


def _brief(j, limit=1500):
    """把接口返回压成一小段 JSON 文本，方便模型阅读"""
    return json.dumps(j, ensure_ascii=False)[:limit]


def _to_bool(v):
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "1", "是", "yes", "完成", "已完成")


def _resolve_union_ids(executors):
    """把「姓名 / userid」转成 unionId 列表。

    executors 可以写「秦媛媛」或「秦媛媛,宋宛芸」。名字先去部门成员名单里查 userid，
    再调 get_unid 换成 unionId。返回 (union_ids, 没找到的, 名单里的名字)。
    """
    token = _token()
    names = [x.strip() for x in str(executors).replace("，", ",").split(",") if x.strip()]
    users = (dj.get_user_info(token).json().get("result") or {}).get("list") or []
    name_to_uid = {u.get("name"): u.get("userid") for u in users}
    all_uids = {u.get("userid") for u in users}

    union_ids, not_found = [], []
    for item in names:
        uid = name_to_uid.get(item) or (item if item in all_uids else "")
        union_id = _union_id(uid, token) if uid else ""
        if union_id:
            union_ids.append(union_id)
        else:
            not_found.append(item)
    return union_ids, not_found, list(name_to_uid)


# ----------------------------- 待办类 · 具体工具 -------------------------------------
def _create_todo(subject, description="", due_time="", executors=""):
    token = _token()
    union_id = _union_id(get_current_user(), token)
    if not union_id:
        return "失败：没查到当前用户的 unionId"
    kwargs = {"subject": subject}
    if description:
        kwargs["description"] = description
    if due_time:
        kwargs["due_time"] = int(due_time)
    if executors:
        union_ids, not_found, names = _resolve_union_ids(executors)
        if not_found:
            return f"没找到这些人：{not_found}。部门里现有的同事有：{names}"
        kwargs["executor_ids"] = union_ids
    res = dj.creat_task(union_id, token, **kwargs)
    j = res.json()
    task_id = j.get("id") or j.get("taskId")
    if res.status_code == 200 and task_id:
        who = f"，已指派给 {executors}" if executors else ""
        return f"已创建待办《{subject}》，taskId={task_id}{who}"
    return f"创建失败：{_brief(j)}"


def _update_todo(task_id, subject="", description="", done=None, due_time=""):
    token = _token()
    union_id = _union_id(get_current_user(), token)
    if not union_id:
        return "失败：没查到当前用户的 unionId"
    kwargs = {}
    if subject:
        kwargs["subject"] = subject
    if description:
        kwargs["description"] = description
    if done is not None:
        kwargs["done"] = _to_bool(done)
    if due_time:
        kwargs["due_time"] = int(due_time)
    if not kwargs:
        return "失败：没有传要修改的内容（subject / description / done / due_time 至少给一个）"
    res = dj.update_task(union_id, token, task_id, **kwargs)
    j = res.json()
    if res.status_code == 200:
        return f"已更新待办 {task_id}：{_brief(j)}"
    return f"更新失败：{_brief(j)}"


def _delete_todo(task_id):
    token = _token()
    union_id = _union_id(get_current_user(), token)
    if not union_id:
        return "失败：没查到当前用户的 unionId"
    res = dj.delete_task(union_id, token, task_id)
    if res.status_code == 200:
        return f"已删除待办 {task_id}"
    return f"删除失败：{res.status_code} {res.text[:300]}"


def _list_todos(is_done=False):
    token = _token()
    union_id = _union_id(get_current_user(), token)
    if not union_id:
        return "失败：没查到当前用户的 unionId"
    res = dj.get_task(union_id, token, is_done=_to_bool(is_done))
    j = res.json()
    cards = j.get("todoCards") or []
    if not cards:
        return f"没有查到待办（is_done={is_done}）。"
    lines = []
    for c in cards:
        due = c.get("dueTime")
        due_text = ""
        if due:
            try:
                due_text = " 截止=" + datetime.fromtimestamp(int(due) / 1000).strftime("%Y-%m-%d %H:%M")
            except Exception:
                due_text = f" 截止={due}"
        lines.append(
            f"- {c.get('subject')} | taskId={c.get('taskId')} | "
            f"{'已完成' if c.get('isDone') else '未完成'}{due_text}"
        )
    return "\n".join(lines)


# ----------------------------- 签到类 · 具体工具 -------------------------------------
def _get_checkin_record():
    token = _token()
    res = dj.check_in(token)
    j = res.json()
    if j.get("errcode") not in (0, None):
        return f"查询失败：{_brief(j)}"
    return _brief(j, 2000)


# ----------------------------- 消息通知类 · 具体工具 -------------------------------------
def _send_group_message(content):
    token = _token()
    if not GROUP_CID:
        return "失败：.env 里没有配置 DINGDING_GROUP_CID"
    res = dj.send_robot_group(token, dj.ROBOT_CODE, GROUP_CID, content)
    j = res.json()
    if j.get("processQueryKey"):
        return f"已发到群里：{content}"
    return f"群消息发送失败：{_brief(j)}"


def _send_oto_message(user_id, content):
    token = _token()
    res = dj.send_robot_oto(token, dj.ROBOT_CODE, user_id, content)
    j = res.json()
    if j.get("processQueryKey"):
        return f"已单聊发给 {user_id}：{content}"
    return f"单聊消息发送失败：{_brief(j)}"


def _send_webhook_message(content):
    res = dj.send_robot_webhook(content)
    j = res.json()
    if j.get("errcode") == 0:
        return f"已通过 webhook 发到群里：{content}"
    return f"webhook 发送失败：{_brief(j)}（内容里要包含你设置的关键词，比如“测试”）"


def _create_announcement(title, content):
    token = _token()
    res = dj.create_notice(token, get_current_user(), title, content)
    j = res.json()
    if j.get("errcode") == 0:
        return f"已创建公告《{title}》"
    return f"创建公告失败：{_brief(j)}"


def _get_department_users():
    token = _token()
    res = dj.get_user_info(token)
    j = res.json()
    lst = (j.get("result") or {}).get("list") or []
    if not lst:
        return f"没查到部门用户：{_brief(j)}"
    return "\n".join(f"{u.get('name')}：{u.get('userid')}" for u in lst)


# ----------------------------- 三个分类的目录 -------------------------------------
TODO_TOOLS = {
    "create_todo": {
        "func": _create_todo,
        "desc": "创建一条钉钉待办；可以给自己建，也可以指派给同事（传 executors 姓名）",
        "params": "subject(str,必填) 待办标题；description(str,选填) 描述；due_time(int,选填) 截止时间（毫秒时间戳）；executors(str,选填) 执行人姓名或userid，多个用逗号隔开（给同事建待办时传，会自动DING通知对方）",
    },
    "update_todo": {
        "func": _update_todo,
        "desc": "修改一条待办（标题/描述/完成状态/截止时间，只改你传的字段）",
        "params": "task_id(str,必填) 待办ID；subject(str,选填)；description(str,选填)；done(bool,选填) true=标记完成；due_time(int,选填) 毫秒时间戳",
    },
    "delete_todo": {
        "func": _delete_todo,
        "desc": "删除一条待办",
        "params": "task_id(str,必填) 待办ID",
    },
    "list_todos": {
        "func": _list_todos,
        "desc": "查询当前用户的待办列表",
        "params": "is_done(bool,选填,默认 false) false=未完成，true=已完成",
    },
}

CHECKIN_TOOLS = {
    "get_checkin_record": {
        "func": _get_checkin_record,
        "desc": "查询当前用户最近 24 小时的签到（考勤打卡）记录",
        "params": "无参数，传 {} 即可",
    },
}

NOTICE_TOOLS = {
    "send_group_message": {
        "func": _send_group_message,
        "desc": "用机器人往固定群（.env 里的 DINGDING_GROUP_CID）发一条文本消息",
        "params": "content(str,必填) 要发的文字",
    },
    "send_oto_message": {
        "func": _send_oto_message,
        "desc": "用机器人给指定员工发一条单聊消息",
        "params": "user_id(str,必填) 对方的钉钉 userid；content(str,必填) 文字",
    },
    "send_webhook_message": {
        "func": _send_webhook_message,
        "desc": "通过自定义机器人 webhook 往群里发一条文本消息（内容要带关键词，如“测试”）",
        "params": "content(str,必填) 要发的文字",
    },
    "create_announcement": {
        "func": _create_announcement,
        "desc": "以当前用户身份创建一条钉钉企业公告（发全体）",
        "params": "title(str,必填) 公告标题；content(str,必填) 公告内容",
    },
    "get_department_users": {
        "func": _get_department_users,
        "desc": "查询部门里的员工名单（姓名 + userid）",
        "params": "无参数，传 {} 即可",
    },
}


def _catalog(category, tools_dict):
    """把某一类的工具名称、参数、描述拼成一段文字返回给主 Agent。"""
    lines = [f"【{category}】可用工具（把下面内容看完后，再调用本工具，传 tool_name 和 arguments 来执行）："]
    for name, info in tools_dict.items():
        lines.append(f"- {name}：{info['desc']}。参数：{info['params']}")
    return "\n".join(lines)


def _dispatch(category, tools_dict, tool_name="", arguments=""):
    if not tool_name:
        return _catalog(category, tools_dict)
    info = tools_dict.get(tool_name)
    if not info:
        return f"没有叫 {tool_name} 的工具。{category}可用：{', '.join(tools_dict)}"
    try:
        args = json.loads(arguments) if arguments else {}
        if not isinstance(args, dict):
            return 'arguments 必须是 JSON 对象字符串，例如 {"subject": "交周报"}'
        return str(info["func"](**args))
    except Exception as e:
        return f"执行 {tool_name} 出错：{e}"


# ----------------------------- 主 Agent 看到的三个分类工具 -------------------------------------
@tool
def todo_tools(tool_name: str = "", arguments: str = "") -> str:
    """待办类工具入口（创建/更新/删除/查询钉钉待办）。

    用法：第一次先不带参数调用它，它会返回待办类里所有具体工具的名称、参数说明和描述；
    看完后再调用它，传 tool_name（具体工具名）和 arguments（JSON 字符串）执行。
    """
    return _dispatch("待办类", TODO_TOOLS, tool_name, arguments)


@tool
def checkin_tools(tool_name: str = "", arguments: str = "") -> str:
    """签到类工具入口（查询考勤打卡记录）。

    用法：第一次先不带参数调用它，它会返回签到类里所有具体工具的名称、参数说明和描述；
    看完后再调用它，传 tool_name（具体工具名）和 arguments（JSON 字符串）执行。
    """
    return _dispatch("签到类", CHECKIN_TOOLS, tool_name, arguments)


@tool
def notice_tools(tool_name: str = "", arguments: str = "") -> str:
    """消息通知类工具入口（发群消息/单聊/公告、查员工名单）。

    用法：第一次先不带参数调用它，它会返回消息通知类里所有具体工具的名称、参数说明和描述；
    看完后再调用它，传 tool_name（具体工具名）和 arguments（JSON 字符串）执行。
    """
    return _dispatch("消息通知类", NOTICE_TOOLS, tool_name, arguments)