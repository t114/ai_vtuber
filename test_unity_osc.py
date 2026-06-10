import time
import threading
from pythonosc import dispatcher
from pythonosc import osc_server
import unity_osc

# Test tracking
received_messages = []

def handle_motion(address, *args):
    print(f"[TEST RECEIVER] Received OSC message: address={address}, args={args}")
    received_messages.append((address, args))

# Setup OSC dispatcher and server
disp = dispatcher.Dispatcher()
disp.map("/avatar/motion", handle_motion)
disp.map("/avatar/expression", handle_motion)

# Bind receiver to localhost
server_ip = "127.0.0.1"
server_port = 39540

server = osc_server.ThreadingOSCUDPServer((server_ip, server_port), disp)
server_thread = threading.Thread(target=server.serve_forever, daemon=True)
server_thread.start()

print(f"[TEST] Local OSC test receiver started at {server_ip}:{server_port}")

# Temporarily override unity_osc settings for testing on localhost
original_enabled = unity_osc.enabled
original_client = unity_osc.client
original_ip = unity_osc.ip
original_port = unity_osc.port
original_send_expression = getattr(unity_osc, 'send_expression', True)
original_send_motion = getattr(unity_osc, 'send_motion', True)

# Re-initialize unity_osc client pointing to localhost for this test
unity_osc.enabled = True
unity_osc.ip = "127.0.0.1"
unity_osc.port = 39540
unity_osc.send_expression = True
unity_osc.send_motion = True
unity_osc.emotions_map = {"joy": "Joy", "sad": "Sad", "neutral": "Neutral"}
unity_osc.talking_motions = ["Talking1", "Talking2", "Talking3"]
unity_osc.client = unity_osc.udp_client.SimpleUDPClient(unity_osc.ip, unity_osc.port)

try:
    print("\n[TEST] 1. Testing send_unity_motion('Waving')...")
    unity_osc.send_unity_motion("Waving")
    time.sleep(0.5)
    
    print("\n[TEST] 2. Testing send_unity_emotion('joy', is_speaking=True)...")
    unity_osc.send_unity_emotion("joy", is_speaking=True)
    time.sleep(0.5)

    print("\n[TEST] 3. Testing send_unity_emotion('neutral', is_speaking=True) -> expecting a random Talking motion...")
    unity_osc.send_unity_emotion("neutral", is_speaking=True)
    time.sleep(0.5)

    print("\n[TEST] 4. Testing send_unity_emotion('neutral', is_speaking=False) -> expecting Neutral motion...")
    unity_osc.send_unity_emotion("neutral", is_speaking=False)
    time.sleep(0.5)

    print("\n[TEST] 5. Testing send_unity_motion with unsafe string (injection check)...")
    unity_osc.send_unity_motion("Waving; rm -rf /") # Should be rejected
    time.sleep(0.5)

    # Verification
    print("\n=== Test Results ===")
    print(f"Received messages list: {received_messages}")
    
    # We expect:
    # 1. Waving (motion) -> 1 msg
    # 2. joy (expression="Joy" + motion="Joy") -> 2 msgs
    # 3. neutral (expression="Neutral" + motion=Talking1/2/3) -> 2 msgs
    # 4. neutral (expression="Neutral" + motion="Neutral") -> 2 msgs
    # Total: 7 messages
    assert len(received_messages) == 7, f"Expected 7 messages, got {len(received_messages)}"
    
    # Msg 0: motion Waving
    assert received_messages[0] == ("/avatar/motion", ("Waving",))
    
    # Msg 1-2: joy
    assert received_messages[1] == ("/avatar/expression", ("Joy",))
    assert received_messages[2] == ("/avatar/motion", ("Joy",))
    
    # Msg 3-4: neutral (speaking)
    assert received_messages[3] == ("/avatar/expression", ("Neutral",))
    assert received_messages[4][0] == "/avatar/motion"
    assert received_messages[4][1][0] in ["Talking1", "Talking2", "Talking3"]
    
    # Msg 5-6: neutral (silent)
    assert received_messages[5] == ("/avatar/expression", ("Neutral",))
    assert received_messages[6] == ("/avatar/motion", ("Neutral",))
    
    print("\n[SUCCESS] All OSC communication, random talking motions, and validation checks passed successfully!")

finally:
    # Shutdown server
    server.shutdown()
    server.server_close()
    
    # Restore original settings
    unity_osc.enabled = original_enabled
    unity_osc.client = original_client
    unity_osc.ip = original_ip
    unity_osc.port = original_port
    unity_osc.send_expression = original_send_expression
    unity_osc.send_motion = original_send_motion
    print("[TEST] Cleaned up and restored original configuration state.")
