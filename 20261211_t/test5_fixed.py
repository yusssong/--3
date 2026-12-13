"""test5 混合检索（dense + sparse/BM25）本地可跑版

与老师原版的差别（四处）：
  1. 删掉原第 8 行 `from langchain_core.embeddings import OllamaEmbeddings`（会 ImportError）
  2. base_url / uri 从 192.168.1.105 改成 localhost
  3. 697 块分批入库（32/批），一次性全喂会把 Ollama 压崩
  4. 补上原文件缺失的查询部分，并显式指定 ranker_type="rrf"
"""
import time

from langchain_milvus import Milvus, BM25BuiltInFunction
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.document_loaders import PyMuPDFLoader

PDF = r"D:\User\78257\Desktop\model3\20261210\宋Ultra DM-i用户手册261127.pdf"
URI = "http://localhost:19530"
COLLECTION = "car_info"
BATCH = 32

# 1) 两个向量分支：dense 交给 Ollama，sparse 交给 Milvus 自己算
embeddings = OllamaEmbeddings(
    model="qwen3-embedding:0.6b",
    base_url="http://localhost:11434",
)

# 2) 读 + 切
documents = PyMuPDFLoader(PDF).load()
chunks = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=70,
    separators=["\n\n", "\n", "。", "！", "？", " ", ""],
).split_documents(documents)
print(f"切块: {len(chunks)}")

# 3) 首批建表：drop_old=True 保证重复跑不会翻倍
t0 = time.time()
vectorstore = Milvus.from_documents(
    documents=chunks[:BATCH],
    embedding=embeddings,
    builtin_function=BM25BuiltInFunction(
        analyzer_params={"type": "chinese"}
    ),
    vector_field=["dense", "sparse"],
    connection_args={"uri": URI},
    collection_name=COLLECTION,
    drop_old=True,
)
print(f"建表 + 首批 {len(chunks[:BATCH])} 块: {time.time() - t0:.1f}s")

# 4) 其余分批追加
for i in range(BATCH, len(chunks), BATCH):
    batch = chunks[i:i + BATCH]
    vectorstore.add_documents(batch)
    print(f"  {min(i + BATCH, len(chunks))}/{len(chunks)}")
print(f"入库完成: {time.time() - t0:.1f}s")


# 5) 查询：必须显式指定 rrf，否则默认 weighted 排序器第二次调用就报错
def show(query: str, k: int = 3) -> None:
    print(f"\n==== {query}")
    results = vectorstore.similarity_search_with_score(
        query, k=k, ranker_type="rrf"
    )
    for doc, score in results:
        page = doc.metadata.get("page", -1) + 1
        text = doc.page_content[:50].replace("\n", " ")
        print(f"  {score:.5f} | 第{page}页 | {text}")


if __name__ == "__main__":
    for q in [
        "汽车的冰箱位置在哪？",
        "车顶行李架最大载荷是多少？",
        "轮胎气压多少",
        "空调怎么开",
    ]:
        show(q)