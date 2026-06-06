import sys
import os
import time
import yaml
import requests
import json
import base64

# 設定ファイルの読み込み
try:
    with open('ruri_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
except Exception as e:
    print(f"Error loading config: {e}")
    sys.exit(1)

api_url = config.get("voicevox", {}).get("api_url", "http://localhost:50021")
speaker_id = config.get("voicevox", {}).get("speaker_id", 2)
emotion_speakers = config.get("voicevox", {}).get("emotion_speakers", {})
emotions_map = config.get("vts", {}).get("emotions", {})

def generate_voice_wav(text, speaker):
    try:
        # 1. audio_query
        query_res = requests.post(
            f"{api_url}/audio_query",
            params={"text": text, "speaker": speaker},
            timeout=5
        )
        query_res.raise_for_status()
        query_data = query_res.json()
        query_data["speedScale"] = 1.15
        
        # 2. synthesis
        synth_res = requests.post(
            f"{api_url}/synthesis",
            params={"speaker": speaker},
            json=query_data,
            timeout=15
        )
        synth_res.raise_for_status()
        
        wav_path = "temp_voice.wav"
        with open(wav_path, "wb") as f:
            f.write(synth_res.content)
        return wav_path
    except Exception as e:
        print(f"VoiceVox generation failed (Make sure VoiceVox is running at {api_url}): {e}")
        return None

def update_obs_overlay(ruri_msg, emotion):
    expression_file = emotions_map.get(emotion, emotion)
    voice_data = ""
    voice_path = "temp_voice.wav"
    if os.path.exists(voice_path):
        try:
            with open(voice_path, "rb") as f:
                voice_data = "data:audio/wav;base64," + base64.b64encode(f.read()).decode('utf-8')
        except Exception as e:
            print(f"Error converting audio to base64: {e}")
            
    status_data = {
        "mode": "chat",
        "topic": "感情・表情テストモード",
        "user_name": "テスター",
        "user_comment": f"/test {emotion}",
        "ruri_msg": ruri_msg,
        "voice_data": voice_data,
        "voice_id": str(time.time()),
        "emotion": expression_file
    }
    try:
        with open("ruri_status.json", "w", encoding="utf-8") as f:
            json.dump(status_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error writing ruri_status.json: {e}")

print("==================================================")
print("=== VTube Studio & VOICEVOX 感情テストスクリプト ===")
print("==================================================")
print("\n利用可能な感情キー:")
valid_emotions = [key for key in emotions_map.keys() if key == "neutral" or emotions_map[key]]
for i, key in enumerate(valid_emotions):
    print(f"{i+1:02d}. {key} ({emotions_map.get(key) or 'None'})")
print("-" * 50)
print("※注意: このスクリプトは、OBSで comment.html などのオーバーレイを表示している状態で動作します。")
print("また、VTube Studio や VOICEVOX が起動している必要があります。")

try:
    while True:
        emotion = input("\nテストしたい感情キーを入力してください (終了するには Ctrl+C または exit): ").strip().lower()
        if not emotion or emotion == "exit":
            break
            
        if emotion not in emotions_map:
            print(f"警告: 「{emotion}」は有効な感情キーではありません。")
            continue
            
        speaker = emotion_speakers.get(emotion, speaker_id)
        test_text = f"テストだよ！今の感情表現は {emotion} だし！この表情はどうかな？"
        
        print(f"\n[🔊] 音声生成中: '{test_text}' (スピーカーID: {speaker})...")
        wav = generate_voice_wav(test_text, speaker)
        if wav:
            print(f"[✨] オーバーレイ状態を更新中... (感情: {emotion})")
            update_obs_overlay(test_text, emotion)
            
            # 発話と表示の時間（6秒間）を待つ
            print("発話終了を待機しています（6秒間）...")
            time.sleep(6.0)
            
            print("[🔄] 表情をニュートラルに戻します...")
            status_data = {
                "mode": "chat",
                "topic": "感情・表情テストモード",
                "user_name": "テスター",
                "user_comment": f"/test {emotion}",
                "ruri_msg": test_text,
                "voice_data": "",
                "voice_id": "",
                "emotion": ""
            }
            try:
                with open("ruri_status.json", "w", encoding="utf-8") as f:
                    json.dump(status_data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                print(f"Error resetting ruri_status.json: {e}")
            print("ニュートラルへのリセット完了。")
            
except KeyboardInterrupt:
    print("\nテスト終了。")
