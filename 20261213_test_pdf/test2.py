# 第三方集成
from langchain_community.document_loaders import UnstructuredWordDocumentLoader
# 切块
from langchain_text_splitters import RecursiveCharacterTextSplitter
import re
# 中文NLP工具箱
import jionlp as jio
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings

Document(
    page_content="正文文字……",          # 字符串，会被切、被转向量
    metadata={"source": "xxx.docx", "page_number": 1}   # 字典，不参与计算，只做标记
)








