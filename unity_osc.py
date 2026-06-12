import re
import socket
import random
from pythonosc import udp_client
from mediator_config import config

# Unity config reading
unity_config = config.get("unity", {}) or {}
enabled = unity_config.get("enabled", False)
ip = unity_config.get("ip", "192.168.1.6")
port = unity_config.get("port", 39540)
motion_address = unity_config.get("motion_address", "/avatar/motion")
expression_address = unity_config.get("expression_address", "/avatar/expression")
talking_motions = unity_config.get("talking_motions", ["Talking1", "Talking2", "Talking3"])
emotions_map = unity_config.get("emotions", {}) or {}
send_expression = unity_config.get("send_expression", True)
send_motion = unity_config.get("send_motion", True)

client = None

def validate_ip(ip_str):
    """Validate IPv4 address format."""
    # Simple regex validation
    if not re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$", ip_str):
        return False
    # Verify range 0-255 for each octet
    parts = ip_str.split('.')
    return all(0 <= int(part) <= 255 for part in parts)

def validate_port(port_val):
    """Validate port range (1-65535)."""
    try:
        p = int(port_val)
        return 1 <= p <= 65535
    except (TypeError, ValueError):
        return False

# Initialize Client
if enabled:
    if not validate_ip(ip):
        print(f"[OSC ERROR] Invalid Unity IP address configured: {ip}. Unity OSC disabled.")
        enabled = False
    elif not validate_port(port):
        print(f"[OSC ERROR] Invalid Unity Port configured: {port}. Unity OSC disabled.")
        enabled = False
    else:
        try:
            client = udp_client.SimpleUDPClient(ip, int(port))
            print(f"[OSC] Initialized Unity OSC Client pointing to {ip}:{port}")
        except Exception as e:
            print(f"[OSC ERROR] Failed to initialize Unity OSC Client: {e}. Unity OSC disabled.")
            enabled = False

def send_unity_motion(motion_name):
    """Send a raw motion name command directly to Unity OSC."""
    global enabled, client, send_motion
    if not enabled or not client or not send_motion:
        return
    
    # Input validation: Motion name must be alphanumeric with dashes/underscores
    if not re.match(r"^[a-zA-Z0-9_-]+$", motion_name):
        print(f"[OSC WARNING] Rejected unsafe motion name input: '{motion_name}'")
        return

    try:
        client.send_message(motion_address, motion_name)
        print(f"[OSC] Sent motion command to Unity: {motion_address} -> {motion_name}")
    except Exception as e:
        print(f"[OSC ERROR] Failed to send motion command to Unity: {e}")

def send_unity_emotion(emotion_name, is_speaking=False):
    """Map a standard emotion to its configured Unity expression and send it to expression_address.
    Also sends corresponding motion updates to motion_address. If no specific motion applies,
    and is_speaking is True, randomly selects a motion from talking_motions.
    """
    global enabled, client, send_expression
    if not enabled or not client:
        return

    # 1. Resolve and send expression to /avatar/expression
    if send_expression:
        mapped_expression = emotions_map.get(emotion_name)
        # If no mapping or mapped to empty, fallback to the emotion name itself
        if not mapped_expression:
            mapped_expression = emotion_name
            
        # Standardize/validate the resolved expression string
        if not mapped_expression:
            mapped_expression = "Neutral"

        # Input validation: Expression name must be alphanumeric with dashes/underscores
        if not re.match(r"^[a-zA-Z0-9_-]+$", mapped_expression):
            print(f"[OSC WARNING] Rejected unsafe expression name input: '{mapped_expression}'")
            return

        try:
            client.send_message(expression_address, mapped_expression)
            print(f"[OSC] Sent expression command to Unity: {expression_address} -> {mapped_expression}")
        except Exception as e:
            print(f"[OSC ERROR] Failed to send expression command to Unity: {e}")

    # 2. Resolve and send motion to /avatar/motion
    mapped_motion = emotions_map.get(emotion_name)
    if not mapped_motion:
        mapped_motion = emotion_name
    if not mapped_motion:
        mapped_motion = "Neutral"

    # If the emotion resolves to "Neutral", it means there is no specific motion.
    if mapped_motion == "Neutral":
        if is_speaking:
            # Randomly select a talking motion if we are speaking
            if talking_motions:
                selected_motion = random.choice(talking_motions)
            else:
                selected_motion = "Neutral"
        else:
            # Stays neutral (idle) when not speaking
            selected_motion = "Neutral"
    else:
        # If there is a specific non-neutral motion mapped, use that
        selected_motion = mapped_motion

    send_unity_motion(selected_motion)


def send_unity_glasses(is_on):
    """OSCの/avatar/expressionに対して、メガネ用のExpression名を送信する"""
    global enabled, client, expression_address
    if not enabled or not client:
        return
        
    gemini_config = config.get("gemini", {}) or {}
    if is_on:
        expr_name = gemini_config.get("glasses_osc_on_expression", "glasses_on")
    else:
        expr_name = gemini_config.get("glasses_osc_off_expression", "glasses_off")
        
    try:
        # 表情名としてのバリデーション（英数字、ハイフン、アンダースコア）
        if not re.match(r"^[a-zA-Z0-9_-]+$", expr_name):
            print(f"[OSC WARNING] Rejected unsafe glasses expression name: '{expr_name}'")
            return
            
        client.send_message(expression_address, expr_name)
        print(f"[OSC] Sent glasses command to Unity: {expression_address} -> {expr_name}")
    except Exception as e:
        print(f"[OSC ERROR] Failed to send glasses command to Unity: {e}")

