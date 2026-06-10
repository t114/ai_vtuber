from pythonosc import udp_client

# 新しく接続を作り直す
client = udp_client.SimpleUDPClient("192.168.1.6", 39540)

# 手を振る命令を送る
client.send_message("/avatar/motion", "Waving")