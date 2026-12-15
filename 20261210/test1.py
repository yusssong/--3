# --------------------------------读pdf-------------------------------

from langchain_community.document_loaders import PyMuPDFLoader

pdf_path = r"D:\User\78257\Desktop\model3\20261210\宋Ultra DM-i用户手册261127.pdf"
pages = PyMuPDFLoader(pdf_path).load()


# print("类型：",type(pages))
# print("页数：",len(pages)) 
# print("第一页内容",pages[0])



# -------------------------------chunk---------------------------------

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


# --------------------------------转向量-------------------------------

from langchain_ollama import OllamaEmbeddings

emb = OllamaEmbeddings(model="qwen3-embedding:0.6b")
# 不写base_url默认localhost:11434


v = emb.embed_query("宋Ultra DM-i的电池容量是多少？") # embed_query处理用户提问
# print("维度：", len(v))
# print("前5个数字：", v[:5])

# # 打印
# 维度： 1024
# 前5个数字： [0.0027868745, -0.035586793, -0.008436418, -0.087460674, 0.046012286]


# --------------------------------算相似度-------------------------------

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

# 问题->向量，向量与库内比对，返回最像 的k=3条
# 距离越小越像
for doc, score in db.similarity_search_with_score("这车是用的什么电池？", k=3): # 问题
    print(f"\n距离 {score:.4f} | 第{doc.metadata['page']}页")
    print(doc.page_content[:120].replace("\n", " "))




