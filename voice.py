import os
import requests
import re
import wave
import subprocess
from mediator_config import config

def generate_voice_wav(text, emotion="neutral"):
    """VOICEVOXを使って音声ファイルを生成し、一時ファイル名（パス）を返す"""
    vv_config = config.get("voicevox", {})
    if not vv_config.get("enabled", False):
        return None
        
    api_url = vv_config.get("api_url", "http://localhost:50021")
    speaker = vv_config.get("speaker_id", 2)
    
    # 感情に応じたスピーカーID（スタイル）があれば上書きする
    emotion_speakers = vv_config.get("emotion_speakers", {})
    if emotion in emotion_speakers:
        speaker = emotion_speakers[emotion]
        
    speed_scale = vv_config.get("speed_scale", 1.15)
    
    # 音声合成用の前処理。HTML/XMLタグや不要な記号の除去。
    clean_text = re.sub(r'<[^>]*>', '', text)
    clean_text = re.sub(r'[\(\)（）「」『』\[\]【】\*\-\_\~\!\?]', ' ', clean_text)
    clean_text = clean_text.strip()
    
    if not clean_text:
        return None
        
    print(f"[📢 VOICEVOX 音声生成中...] (Style ID: {speaker}) {clean_text}")
    try:
        # 1. 音声合成用のクエリを作成
        query_res = requests.post(
            f"{api_url}/audio_query",
            params={"text": clean_text, "speaker": speaker},
            timeout=5
        )
        query_res.raise_for_status()
        query_data = query_res.json()
        
        # パラメータ調整
        query_data["speedScale"] = speed_scale
        
        # 2. 音声合成を実行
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
        print(f"[ERROR] VOICEVOXでの音声生成に失敗したし: {e}")
        return None

def play_voice_wav(wav_path):
    """音声ファイルをシステムプレイヤーで再生する（サーバー側ローカル再生）"""
    if not wav_path or not os.path.exists(wav_path):
        return
        
    # 重複再生を避けるため、configのlocal_playback設定を確認する
    vv_config = config.get("voicevox", {})
    if not vv_config.get("local_playback", False):
        return
        
    try:
        subprocess.run(
            ["pw-play", wav_path],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    except Exception:
        try:
            subprocess.run(
                ["aplay", wav_path],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        except Exception as play_err:
            print(f"[ERROR] 音声の再生に失敗したし: {play_err}")

def get_wav_duration(wav_path):
    """WAVファイルの再生時間（秒）を取得する。ファイルが壊れている、または存在しない場合は0.0を返す"""
    if not wav_path or not os.path.exists(wav_path):
        return 0.0
    try:
        with wave.open(wav_path, 'rb') as f:
            frames = f.getnframes()
            rate = f.getframerate()
            duration = frames / float(rate)
            return duration
    except Exception as e:
        print(f"[WARNING] WAV再生時間の取得に失敗: {e}")
        return 0.0
