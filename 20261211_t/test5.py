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



