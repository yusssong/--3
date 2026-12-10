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

for t, vec in zip(texts, vecs):
    print(round(cos(q, vec), 4), t)
