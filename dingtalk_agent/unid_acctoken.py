"""钉钉接口封装文件"""

import os
from pathlib import Path

import requests
from dotenv import load_dotenv

import json    
load_dotenv(Path(__file__).with_name(".env"))

UNID_APP_ID = os.getenv("DINGDING_ID")
UNID_APP_SECRET = os.getenv("DINGDING_SECRET")

ROBOT_CODE = os.getenv("DINGDING_ROBOT_CODE")     # 机器人的 AppKey（ding 开头）
WEBHOOK_URL = os.getenv("DINGDING_WEBHOOK")       # 自定义机器人 webhook 地址


def get_acctoken():
    url = "https://api.dingtalk.com/v1.0/oauth2/accessToken"
    header = {
        "Content-Type":"application/json"
    }
    json_data = {
        "appKey" : UNID_APP_ID,
        "appSecret" : UNID_APP_SECRET
    }
    return requests.post(url=url,json=json_data,headers=header).json()

def get_unid(userid,accessToken):
    url = "https://oapi.dingtalk.com/topapi/v2/user/get"
    header = {
        "Content-Type":"application/x-www-form-urlencoded;charset=utf-8"
    }
    data = {
        "userid":userid,
        "access_token":accessToken
    }
    return requests.post(url=url,data=data,headers=header).json()
# ----------------------------- 待办类 -------------------------------------
# 1.创建待办  
def creat_task(unionId,accessToken,subject="接入钉钉待办",description="应用可以调用该接口发起一个钉钉待办任务",due_time=None,executor_ids=None):
    url = f'https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks'
    header = {
        "x-acs-dingtalk-access-token":accessToken,
        "Content-Type":"application/json"
    }
    data = {
    "subject" : subject,
    "description" : description,
    "detailUrl" : {
        "appUrl" : "https://www.dingtalk.com",
        "pcUrl" : "https://www.dingtalk.com"
  }}
    if due_time is not None:        # 截止时间,毫秒时间戳(选填)
        data["dueTime"] = int(due_time)
    if executor_ids:                # 执行人 unionId 列表(选填),给别人建待办时传
        data["executorIds"] = executor_ids
        data["notifyConfigs"] = {"dingNotify": "1"}   # 应用内DING通知对方
    res = requests.post(url=url,headers=header,json=data)
    return res

# 2.更新待办（subject/description/done/due_time 都可不传,不传就不改这一项）
def update_task(unionId,accessToken,taskId,subject=None,description=None,done=None,due_time=None):
    url = f"https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks/{taskId}"

    header = {
        "x-acs-dingtalk-access-token":accessToken,
        "Content-Type":"application/json"
    }
    data = {}
    if subject is not None:
        data["subject"] = subject
    if description is not None:
        data["description"] = description
    if done is not None:
        data["done"] = done
    if due_time is not None:
        data["dueTime"] = int(due_time)
    res = requests.put(url=url,headers=header,json=data)
    return res

# 3.删除待办
def delete_task(unionId,accessToken,taskId):
    
    url = f"https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks/{taskId}"
    header = {
            "x-acs-dingtalk-access-token":accessToken,
            "Content-Type":"application/json"
    }
    res = requests.delete(url=url,headers=header)
    return res

# 4.查询待办（is_done=True 查已完成, False 查未完成）
def get_task(unionId,accessToken,is_done=True):
    url = f"https://api.dingtalk.com/v1.0/todo/users/{unionId}/org/tasks/query"
    header = {
            "x-acs-dingtalk-access-token":accessToken,
            "Content-Type":"application/json"
        }
    data = {
            "isDone" : is_done,
            "roleTypes": [["creator"], ["executor"], ["participant"]]
    }
    res = requests.post(url=url,headers=header,json=data)
    return res


import time
# ----------------------------- 签到类 -------------------------------------
# 5.签到
def check_in(accessToken,department_id=1):
    url = f'https://oapi.dingtalk.com/checkin/record'
    header = {
        "Content-Type":"application/x-www-form-urlencoded;charset=utf-8"
    }
    data = {
        "access_token":accessToken,
        "department_id":department_id,
        "end_time":int(time.time() * 1000),
        "start_time":int(time.time() * 1000) - 24 * 3600 * 1000
    }
    res = requests.get(url=url,headers=header,params=data)
    return res

# ----------------------------- 信息类 -------------------------------------
# 6.获取部门用户基础信息
def get_user_info(accessToken):
    url = f'https://oapi.dingtalk.com/topapi/user/listsimple'
    header = {
        'Content-Type':'application/x-www-form-urlencoded;charset=utf-8'
    }
    data = {
        "access_token":accessToken,
        "dept_id":1, # 部门ID
        "cursor":0, # 分页游标
        "size":10 # 每页大小
    }
    res = requests.post(url=url,headers=header,data=data)
    return res

# 7.机器人发送单聊消息
def send_robot_oto(accessToken,robotCode,userId,content):
    url = 'https://api.dingtalk.com/v1.0/robot/oToMessages/batchSend'
    header = {
        "x-acs-dingtalk-access-token":accessToken,
        "Content-Type":"application/json"
    }
    data = {
        "robotCode":robotCode, # 机器人的AppKey
        "userIds":[userId], # 员工userid,一次最多20个
        "msgKey":"sampleText", # 文本消息模板
        "msgParam":json.dumps({"content":content},ensure_ascii=False) # 注意是字符串
    }
    res = requests.post(url=url,headers=header,json=data)
    return res

# 8.机器人发送群聊消息
def send_robot_group(accessToken,robotCode,openConversationId,content):
    url = 'https://api.dingtalk.com/v1.0/robot/groupMessages/send'
    header = {
        "x-acs-dingtalk-access-token":accessToken,
        "Content-Type":"application/json"
    }
    data = {
        "robotCode":robotCode,
        "openConversationId":openConversationId, # 群的会话ID
        "msgKey":"sampleText",
        "msgParam":json.dumps({"content":content},ensure_ascii=False)
    }
    res = requests.post(url=url,headers=header,json=data)
    return res

# 9.自定义机器人webhook发群消息
def send_robot_webhook(content):
    data = {
        "msgtype":"text",
        "text":{"content":content}
    }
    res = requests.post(url=WEBHOOK_URL,json=data)
    return res

# 10.创建公告
def create_notice(accessToken,operation_userid,title,content):
    url = 'https://oapi.dingtalk.com/topapi/blackboard/create'
    params = {
        "access_token":accessToken
    }
    header = {
        "Content-Type":"application/json"
    }
    data = {
        "create_request":{
            "operation_userid":operation_userid,      # 操作人userId,必须是公告管理员
            "title":title,                            # 公告标题
            "content":content,                        # 公告内容
            "blackboard_receiver":{"deptid_list":[-1]} # -1=根部门,发全员
        }
    }
    res = requests.post(url=url,headers=header,params=params,json=data)
    return res






if __name__ =="__main__":
    accessToken = get_acctoken().get("accessToken")
    unid = get_unid("212002274223281480",accessToken).get("result").get("unionid")
    
    # 1.创建待办
    # res = creat_task(unid,accessToken)
    # print(res.status_code)
    # print(res.json())
    
    # 2.更新代办
    # result = creat_task(unid,accessToken).json()
    # task_id = result.get("id") # TASK_ID
    # res2 = update_task(unid,accessToken,task_id,subject="更新钉钉待办",done=True)
    # print(res2.status_code) # 状态码
    # print(res2.json()) # 响应字典
    
    # 3.删除待办
    # result = creat_task(unid,accessToken).json()
    # task_id = result.get("id") # TASK_ID
    # res3 = delete_task(unid,accessToken,task_id)
    # print(res3.status_code)
    # print(res3.json())
    
    # 4.查询待办
    # res4 = get_task(unid,accessToken)
    # print(res4.status_code)
    # print(res4.json())
    
    # 5.签到
    # res5 = check_in(accessToken)
    # print(res5.status_code)
    # print(res5.json())
    
    # 6.获取部门用户信息
    # res6 = get_user_info(accessToken)
    # print(res6.status_code)
    # print(res6.json())

    # 7.机器人单聊消息
    # for u in res6.json().get("result").get("list"):
    # res7 = send_robot_oto(accessToken,ROBOT_CODE,u.get("userid"),"测试单聊消息")
    # 取人名，状态码，该条消息流水号（查看发送记录）
    # print(u.get("name"), res7.status_code, res7.json().get("processQueryKey"))

    # 8.机器人群聊消息
    # cid = "cidreim+MQzZKGAUInkiXSgDQ=="
    # res8 = send_robot_group(accessToken,ROBOT_CODE,cid,"欢迎秦媛媛进入行新林老农场群")
    # print(res8.status_code)
    # print(res8.json())

    # 9.自定义机器人webhook
    # res9 = send_robot_webhook("欢迎秦媛媛加入团队！")
    # print(res9.status_code)
    # print(res9.json())

    # 10.创建公告
    res10 = create_notice(accessToken,"212002274223281480","测试公告","秦媛媛狗蛋")
    print(res10.status_code)
    print(res10.json())