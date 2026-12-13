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
# text =""" 
# LangChain: 一个让你的LLM变得更强大的开源框架。
# LangChain 就是一个 LLM 编程框架，你想开发一个基于LLM应用，需要什么组件它都有，直接使用就行；甚至针对常规的应用流程，它利用链(LangChain中Chain的由来)这个概念已经内置标准化方案了。
# 下面我们从新兴的大语言模型（LLM）技术栈的角度来看看为何它的理念这么受欢迎。
# """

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
