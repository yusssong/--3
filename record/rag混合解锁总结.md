# RAG总结



## 一、配置Milvus数据库+Attu图形界面

1.新建个人文件夹 D:\milvus

2.打开Docker Desktop ，等左下角变成绿色的 Engine running

3.配置镜像源--setting--Docker engine： apply-重启

```
{
  "registry-mirrors": [
    "https://docker.1ms.run",
    "https://docker.m.daocloud.io"
  ]
}
```

4.直接在微信群内下载文件或https://raw.githubusercontent.com/milvus-io/milvus/master/scripts/standalone_embed.bat内打开复制代码到本地文件夹命令 `standalone.bat`

5.打开 D:\milvus 文件夹  - 在地址栏输入cmd回车，打入

```
standalone.bat start
```

直到窗口出现`Start successfully` 

6.回到 Docker Desktop，点开 Containers 页面，看到 `milvus-standalone` 左边是绿点、状态显示 running/healthy，说明数据库启动成功。（也可以在浏览器打开 `http://localhost:9091/healthz`，页面显示 `OK` 就是通的）

7.继续在同一个 cmd 窗口输入下面这行命令，启动 Attu 图形界面：

```
docker run -d --name attu -p 3000:3000 -e MILVUS_URL=host.docker.internal:19530 zilliz/attu:v2.5
```

第一次会自动下载镜像，等窗口里输出一长串字符（容器 ID）就表示启动成功。

8.打开浏览器访问 `http://localhost:3000`，在地址栏填 `host.docker.internal:19530`， 进入界面。

9.安装 Python 客户端：用 VS Code 打开项目文件夹，按 `Ctrl+~` 打开终端，在终端中执行：

```
uv pip install pymilvus
```

（没有用 uv 环境的话，就用 `pip install pymilvus`）

10.验证连接：新建 `test.py`，粘贴下面的代码并运行，打印出版本号就说明整条链路通了：

```
from pymilvus import MilvusClient

client = MilvusClient(uri="http://127.0.0.1:19530")
print("服务端版本:", client.get_server_version())
client.close()
```

## 二、跑通RAG（20261210周四）

| 环节 | 用的东西                                                     |
| ---- | ------------------------------------------------------------ |
| 加载 | `PyMuPDFLoader`（PDF，每页一个 Document）、`UnstructuredWordDocumentLoader`（docx） |
| 清洗 | 正则去折行、`jionlp`、`clean-text`                           |
| 切块 | `RecursiveCharacterTextSplitter`，chunk_size=500 / overlap=70 |
| 嵌入 | `OllamaEmbeddings` qwen3-embedding:0.6b，1024 维             |
| 存储 | Chroma（本地数据库）                                         |
| 检索 | `as_retriever(k=3)`、手算余弦相似度                          |

```
# --------------------------------读pdf--------------------------------------

from langchain_community.document_loaders import PyMuPDFLoader

pdf_path = r"D:\Student\GitHub_how\--3\20261210\宋Ultra DM-i用户手册261127.pdf"
pages = PyMuPDFLoader(pdf_path).load()


# print("类型：",type(pages))
# print("页数：",len(pages)) 
# print("第一页内容",pages[0])



# -------------------------------chunk---------------------------------------

from langchain_text_splitters import RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", " ", ""], # 切分符号优先级
    chunk_size=500, # 每块最多字符数
    chunk_overlap=70,# 相邻块重叠字数
)
chunks = splitter.split_documents(pages[100:160]) # 先取前30页

# print("切成了", len(chunks), "块\n")
# for i, c in enumerate(chunks[:9]):
#     print(f"--- 第{i+1}块（来自第{c.metadata['page']+1}页）---")
#     print(c.page_content)

# print("--- 第0块 ---")
# print(chunks[0])


# --------------------------------转向量-------------------------------------

from langchain_ollama import OllamaEmbeddings

emb = OllamaEmbeddings(model="qwen3-embedding:0.6b")
# 不写base_url默认localhost:11434


v = emb.embed_query("宋Ultra DM-i的电池容量是多少？") # embed_query处理用户提问
# print("维度：", len(v))
# print("前5个数字：", v[:5])

# # 打印
# 维度： 1024
# 前5个数字： [0.0027868745, -0.035586793, -0.008436418, -0.087460674, 0.046012286]


# --------------------------------算相似度------------------------------------

import numpy as np

def cos(a, b):
    a, b = np.array(a), np.array(b)
    # 余弦相似度
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))

texts = [
    "本车动力电池容量为71.8千瓦时",
    "电池包布置在车身底部，容量为71.8kWh",
    "充电口位于车身右后侧",
    "建议轮胎气压为2.5bar",
]

q = emb.embed_query("这车电池多大？")
vecs = emb.embed_documents(texts)

# for t, vec in zip(texts, vecs):
#     print(round(cos(q, vec), 4), t) # 比较相似度，保留四位学小数，输出相似度以及对应句子

# ----------------------------------入库+检索---------------------------------

from langchain_community.vectorstores import Chroma

db = Chroma.from_documents( # Chroma本地数据库，建库
    documents=chunks, # 块 入库
    embedding=emb, # 模型 - 与做余弦同一个
    collection_name="song_ultra_v2", # 表名（不要重复运，每个名字就运一次）
    persist_directory=r"D:\Student\GitHub_how\--3\20261210\demo\chroma_song", # 库
)
print("入库条数：", db._collection.count()) # 确认是不是真写进去

# 问题->向量，向量与库内比对，返回最像的k=3条
# 距离越小越像
for doc, score in db.similarity_search_with_score("这车是用的什么电池？", k=3): # 问题
    print(f"\n距离 {score:.4f} | 第{doc.metadata['page']}页")
    print(doc.page_content[:120].replace("\n", " "))
```

![image-20261213183544672](rag混合解锁总结.assets/image-20261213183544672.png)

## 三、RAG混合检索（20261211周五）

### test1：读pdf --> 数据清洗 --> 切块chunk --> 向量化

拉取向量模型qwen3-embedding:0.6b（加镜像）：

```
ollama pull modelscope.cn/Qwen/Qwen3-Embedding-0.6B-GGUF
```

```
from langchain_community.document_loaders import UnstructuredWordDocumentLoader

from langchain_text_splitters import RecursiveCharacterTextSplitter

import re 

import jionlp as jio

from langchain_core.documents import Document


from langchain_ollama import OllamaEmbeddings

# 加载文档
loader = UnstructuredWordDocumentLoader(r"D:\User\78257\Desktop\model3\20261211_t\峨眉山讲解词.docx")
data = loader.load()


# 清洗循环
cleaned_documents = []
for doc in data: # `doc` 是单个 Document
    cleaned_content = jio.clean_text(doc.page_content) # 去掉 HTML 标签、多余空白、不可见字符、全半角混排
    cleaned_documents.append(Document(
        page_content=cleaned_content, # 清洗后的文本放入新建的 Document
        metadata=doc.metadata # 原始元数据（页码、文件名等）原样保留
    ))



# 切块
text_splitter = RecursiveCharacterTextSplitter(
    # 设置分隔符，这里使用 ".!?" 来匹配句子结束符号  
    separators=["\n\n", "\n", "(?<=\。！？ )", " ", ""],
    # 每块最多500字符
    chunk_size=200,
    # 相邻两块的重叠字符数量   
    chunk_overlap=75,
    # 设置是否长内容优先
    length_function=len # 用字符数计量，不是 token
)

texts = text_splitter.split_documents(cleaned_documents[:10]) # 执行块切分，只取前10页
print(type(texts)) # <class 'list'>


print(texts[0]) # 第一块的内容 + metadata
print(type(texts[0])) # <class 'Document'>


embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://127.0.0.1:11434")
print(embeddings.embed_documents([texts[0].page_content])) # 第一块的向量

vec = embeddings.embed_documents([texts[0].page_content])
print("块数:", len(texts))
print("向量维度:", len(vec[0]))
print("前 5 个值:", [round(x, 4) for x in vec[0][:5]])
print("向量长度:", round(sum(x*x for x in vec[0]) ** 0.5, 4))

```

![image-20261213182014680](rag混合解锁总结.assets/image-20261213182014680.png)

![image-20261213181755280](rag混合解锁总结.assets/image-20261213181755280.png)

### test2:写入Milvus（travel_knowledge_base)

导两个数据库相关依赖

```
pip install pymilvus

pip install langchain_milvus
```

测试Milvus在本机是否能启动，确认成功后注释掉，进入下一步

```
from pymilvus import MilvusClient

client = MilvusClient(uri="http://127.0.0.1:19530")

print(client.get_server_version())

client.close()
```

![image-20261213182522239](rag混合解锁总结.assets/image-20261213182522239.png)

```
from langchain_milvus import Milvus
from langchain_community.document_loaders import UnstructuredWordDocumentLoader

from langchain_text_splitters import RecursiveCharacterTextSplitter

import re 

import jionlp as jio

from langchain_core.documents import Document

from langchain_ollama import OllamaEmbeddings

loader = UnstructuredWordDocumentLoader(r"D:\User\78257\Desktop\model3\20261211_t\峨眉山讲解词.docx",mode="paged")
data = loader.load()

cleaned_documents = []
for doc in data:
    cleaned_content = jio.clean_text(doc.page_content)
    cleaned_documents.append(Document(
        page_content=cleaned_content,
        metadata=doc.metadata
    ))

text_splitter = RecursiveCharacterTextSplitter(
    # 设置分隔符，这里使用 ".!?" 来匹配句子结束符号
    separators=["\n\n", "\n", "(?<=\。！？ )", " ", ""],
    # 设置每个片段的最大长度 chunk_size 一般根据文档内容或大小来设置,
    chunk_size=500,
    # 设置每个片段之间的重叠字符数量   chunk_overlap = chunk_size * 10% 或 15%
    chunk_overlap=75,
    # 设置是否长内容优先
    length_function=len
)

split_docs = text_splitter.split_documents(cleaned_documents[:5])

embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://127.0.0.1:11434")

vector= Milvus.from_documents(
    documents=split_docs,
    embedding=embeddings,
    connection_args={
        "uri": "http://127.0.0.1:19530"
    },
    collection_name="travel_knowledge_base",
    enable_dynamic_field=True

)
print("向量数据库创建成功！")
```

![image-20261213184025972](rag混合解锁总结.assets/image-20261213184025972.png)

![image-20261213183846024](rag混合解锁总结.assets/image-20261213183846024.png)

### test3：检索器  --> 工具 --> 接入deepseek 的 agent

```
#检索向量数据库的内容
import os
from dotenv import load_dotenv
load_dotenv(r"D:\User\78257\Desktop\model3\20261211_t\.env")
from langchain_milvus import Milvus

from langchain_ollama import OllamaEmbeddings

from langchain.tools import tool

from langchain_core.tools.retriever import create_retriever_tool

from langchain_openai import ChatOpenAI

from langchain.agents import create_agent

embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://127.0.0.1:11434")

llm = ChatOpenAI(model="deepseek-flash",api_key=os.getenv("API_KEY"),base_url="https://api.deepseek.com")

vector = Milvus(
    embedding_function=embeddings,
    connection_args={
        "uri": "http://127.0.0.1:19530"
    },
    collection_name="travel_knowledge_base"
)

# 每次返回最相似的4条
retriever = vector.as_retriever(search_kwargs={"k": 4})

# 检索调试
res = retriever.invoke("峨眉山有哪些景点？")

# 包装成工具
retriever_tool = create_retriever_tool(
    retriever,
    name="travel_knowledge_base",# 工具名
    description="当你搜索旅游相关的知识的时候你就可以调用该工具查询旅游知识库"
)


# 接上agent
agent = create_agent(
    tools=[retriever_tool],
    model=llm,
)
res = agent.invoke({"messages": [("user", "峨眉山有哪些景点？")]})

# print(res) # 查看完整响应
'''
{"messages": [
    HumanMessage("峨眉山有哪些景点？"),
    AIMessage(tool_calls=[{"name": "travel_knowledge_base", ...}]),   # 决定查库
    ToolMessage("第一章 峨眉山概况…"),                                # 查回来的内容
    AIMessage("峨眉山的主要景点有…")                                  # 最终答案
]}
'''
print(res["messages"][-1].content) # 只打印AIMessage
```

![image-20261213200226216](rag混合解锁总结.assets/image-20261213200226216.png)

### test4：BM25单路召回（jieba分词）

安装BM25 检索算法库

```
uv pip install rank_bm25
```

```
from langchain_community.retrievers import BM25Retriever

from langchain_community.document_loaders import PyMuPDFLoader

from langchain_text_splitters import RecursiveCharacterTextSplitter

import jieba
# 读pdf
loader = PyMuPDFLoader(r"D:\User\78257\Desktop\model3\20261210\宋Ultra DM-i用户手册261127.pdf")
documents = loader.load()
# 切块
text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=70,
    separators=["\n\n", "\n", "。", "！", "？", " ", ""]
)
chunks = text_splitter.split_documents(documents)

# 分词函数，用于分词，英文有空格天然分词，中文没有
# 不切词的话：单个词永远匹配不到
def chinese_tokenizer(text: str):
    return [word for word in jieba.cut(text) if word.strip()]

bm25_retriever = BM25Retriever.from_documents(chunks,preprocess_func=chinese_tokenizer)

res = bm25_retriever.invoke("汽车的冰箱位置在哪？")
# print(res)
'''
Document(
    metadata={...},        ← 十几项，每项几百字节
    page_content='...'     ← 真正想看的
)
'''
for i, doc in enumerate(res, 1): # i从1开始编号
    page = doc.metadata.get("page", -1) + 1 # 页码从0开始，加1
    text = doc.page_content[:60].replace("\n", " ") # 取正文前60个字符
    print(f"[{i}] 第{page}页 | {text}")
```

![image-20261213203249198](rag混合解锁总结.assets/image-20261213203249198.png)

### test5：混合检索（dense + sparse双字段入库）

```
from langchain_milvus import Milvus,BM25BuiltInFunction
from langchain_ollama import OllamaEmbeddings

from langchain_text_splitters import RecursiveCharacterTextSplitter


from langchain_community.document_loaders import PyMuPDFLoader

embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://127.0.0.1:11434")


loader = PyMuPDFLoader(r"D:\User\78257\Desktop\model3\20261210\宋Ultra DM-i用户手册261127.pdf")
documents = loader.load()[320:360] # 太多了加载崩溃只取40页

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=70,
    separators=["\n\n", "\n", "。", "！", "？", " ", ""]
)

chunks = text_splitter.split_documents(documents)

# 建表
vectorstore = Milvus.from_documents(
    documents=chunks, # 切好的块
    embedding=embeddings,# 算dense向量，ollama
    builtin_function=BM25BuiltInFunction(# 算sparse向量，milvus内置
        analyzer_params={"type": "chinese"}
    ),
    vector_field=["dense", "sparse"],# 向量字段名
    connection_args={
        "uri": "http://127.0.0.1:19530"
    },
    collection_name="car_info", # 表名
    drop_old=True,# 不 删除旧表
    )

print(vectorstore.similarity_search("空调怎么开", k=2, ranker_type="rrf"))
print(vectorstore.similarity_search("冰箱在哪", k=2, ranker_type="rrf"))
```

![image-20261213210319442](rag混合解锁总结.assets/image-20261213210319442.png)

![image-20261213210235861](rag混合解锁总结.assets/image-20261213210235861.png)