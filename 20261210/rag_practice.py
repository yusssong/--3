# RAG 练习：一段一节，点每节上面的 "Run Cell" 单独运行
# 需要按顺序跑：第1节 → 第2节 → 第3节 → 第4节

PDF_PATH = r"D:\Student\GitHub_how\--3\20261210\宋Ultra DM-i用户手册261127.pdf"

# %% 第 1 节：读取 PDF
from langchain_community.document_loaders import PyMuPDFLoader

pages = PyMuPDFLoader(PDF_PATH).load()
print("总页数：", len(pages))
print("第一页的 metadata：", pages[0].metadata)
print("--- 第一页正文前 100 字 ---")
print(pages[0].page_content[:100])

# %% 第 2 节：切成小块
from langchain_text_splitters import RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", " ", ""],
    chunk_size=500,
    chunk_overlap=70,
)
chunks = splitter.split_documents(pages[:30])   # 先只玩前 30 页
print("切成了", len(chunks), "块")
print("--- 第 0 块 ---")
print(chunks[0].page_content)

# %% 第 3 节：把文字变成向量
from langchain_ollama import OllamaEmbeddings

emb = OllamaEmbeddings(model="qwen3-embedding:0.6b")

v = emb.embed_query("宋Ultra DM-i的电池容量是多少？")
print("维度：", len(v))
print("前5个数字：", v[:5])

# %% 第 3 节后半：算两句话有多像
import numpy as np

def cos(a, b):
    a, b = np.array(a), np.array(b)
    return float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))

texts = [
    "本车动力电池容量为71.8千瓦时",
    "电池包布置在车身底部，容量为71.8kWh",
    "充电口位于车身右后侧",
    "建议轮胎气压为2.5bar",
]
q = emb.embed_query("这车电池多大？")
vecs = emb.embed_documents(texts)

for t, vec in zip(texts, vecs):
    print(round(cos(q, vec), 4), t)

# %% 第 4 节：向量入库 + 检索
from langchain_community.vectorstores import Chroma

db = Chroma.from_documents(
    documents=chunks,
    embedding=emb,
    collection_name="song_ultra",
    persist_directory=r"D:\Student\GitHub_how\--3\20261210\demo\chroma_song",
)
print("入库条数：", db._collection.count())

for doc, score in db.similarity_search_with_score("这车电池多大？", k=3):
    print(f"\n距离 {score:.4f} | 第{doc.metadata['page']}页")
    print(doc.page_content[:120].replace("\n", " "))