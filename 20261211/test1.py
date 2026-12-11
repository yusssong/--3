from pymilvus import MilvusClient

client = MilvusClient(uri="http://192.168.2.100:19530")

print(client.get_server_version())

client.close()

