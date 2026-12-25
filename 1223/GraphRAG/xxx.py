for i in range(10):
    print(i)


# 生成器对象
def xxx():
    yield  10

for x in xxx():
    print(x)
# print(range(10))  # 惰性对象

