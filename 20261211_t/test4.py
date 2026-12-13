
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
    metadata={...},        ← 这里十几项，每项几百字节
    page_content='...'     ← 你真正想看的
)
'''
for i, doc in enumerate(res, 1): # i从1开始编号
    page = doc.metadata.get("page", -1) + 1 # 页码从0开始，加1
    text = doc.page_content[:60].replace("\n", " ") # 取正文前60个字符
    print(f"[{i}] 第{page}页 | {text}")










