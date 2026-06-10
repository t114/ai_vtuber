import os
import requests
import re
import wave
import subprocess
import json
from mediator_config import config, OLLAMA_API_URL, MODEL_NAME

def replace_pronunciation(text):
    """VOICEVOXが読み間違えやすいテック系英単語や固有名詞の読みをカタカナに置換する"""
    pronunciation_dict = {
        r'\bacer\b': 'エイサー',
        r'\basus\b': 'エイスース',
        r'\bgigabyte\b': 'ギガバイト',
        r'\bmsi\b': 'エムエスアイ',
        r'\bintel\b': 'インテル',
        r'\bamd\b': 'エーエムディー',
        r'\bnvidia\b': 'エヌビディア',
        r'\bgeforce\b': 'ジーフォース',
        r'\bradeon\b': 'ラデオン',
        r'\bryzen\b': 'ライゼン',
        r'\bepyc\b': 'エピック',
        r'\bgentoo\b': 'ジェンツー',
        r'\blinux\b': 'リナックス',
        r'\bwindows\b': 'ウィンドウズ',
        r'\bmacbook\b': 'マックブック',
        r'\bchrome\b': 'クローム',
        r'\bvisa\b': 'ビザ',
        r'\bmastercard\b': 'マスターカード',
        r'\bllm\b': 'エルエルエム',
        r'\bfmri\b': 'エフエムアールアイ',
        r'\bplos\b': 'プロス',
        r'\bplos\s+one\b': 'プロスワン',
        r'\bapi\b': 'エーピーアイ',
        r'\bsns\b': 'エスエヌエス',
        r'\bai\b': 'エーアイ',
        r'\bos\b': 'オーエス',
        r'\bpc\b': 'ピーシー',
        r'\bssd\b': 'エスエスディー',
        r'\bhdd\b': 'ハードディスク',
        r'\bcpu\b': 'シーピーユー',
        r'\bgpu\b': 'ジーピーユー',
        r'\bram\b': 'ラム',
        r'\busb\b': 'ユーエスビー',
        r'\bit\b': 'アイティー',
        r'\burl\b': 'ユーアールエル',
        r'\bmnp\b': 'エムエヌピー',
        r'\bsim\b': 'シム',
        r'\bdocomo\b': 'ドコモ',
        r'\bjal\b': 'ジャル',
        r'\bgeekom\b': 'ギークコム',
    }
    
    for pattern, replacement in pronunciation_dict.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
        
    return text

def get_kana_pronunciation_via_llm(text):
    """テキストに英字が含まれる場合、Ollamaを呼び出して英単語とカタカナ読みの対応マップ(JSON)を取得し置換する"""
    # 英字（a-z, A-Z）が含まれていない場合は即座に元のテキストを返す
    if not re.search(r'[a-zA-Z]', text):
        return text
        
    prompt = f"""【最重要指示】
与えられた日本語テキストに含まれる「すべての英単語」「すべてのアルファベット略称」「すべての英語の固有名詞・製品名」「すべての英数字トークン」を漏れなく抽出し、それらの「カタカナの読み」との対応関係をJSON辞書形式で出力してください。

【厳守事項】
- キー（辞書内の英字）は、必ず【純粋なアルファベット・数字・スペース・記号のみ】で構成し、日本語（漢字、ひらがな、カタカナ）を【絶対に】含まないでください。
- 製品の型番やモデル名（「A8」や「M4」など）は、「エイト」や「フォー」ではなく、日本国内で一般的な「エーハチ」「エムフォー」などのカタカナ読みにしてください。
- 「ドコmo」や「AI導入」のように日本語と英字が混ざっている部分からは、英字部分（「mo」や「AI」）のみをキーとして抽出し、対応するカタカナ読みを値に指定してください。
- 日本語部分（漢字、ひらがな、カタカナ）をキーに含めたり、日本語部分の読みを値に指定したりしないでください。
- 余計な説明やマークダウン記法(```json)は一切含めず、純粋なJSON辞書オブジェクト（{{ "キー": "値" }}）のみを出力してください。

【例】
入力: JALとドコモがやらかした！MNPで5,000マイルもらえる ahamo コラボプラン
出力: {{"JAL": "ジャル", "MNP": "エムエヌピー", "ahamo": "アハモ"}}

入力: EPYC CPUとGentoo Linuxの組み合わせは最強だし！
出力: {{"EPYC": "エピック", "CPU": "シーピーユー", "Gentoo": "ジェンツー", "Linux": "リナックス"}}

入力: GEEKOM A8とiPad M4の比較
出力: {{"GEEKOM": "ギークコム", "A8": "エーハチ", "iPad": "アイパッド", "M4": "エムフォー"}}

入力: NTTドコmoのタッグとAI導入
出力: {{"NTT": "エヌティーティー", "mo": "モ", "AI": "エーアイ"}}

元のテキスト:
{text}"""

    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "user", "content": prompt}
        ],
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.1,  # 低い温度で決定論的にする
            "num_predict": 256
        }
    }
    
    try:
        res = requests.post(OLLAMA_API_URL, json=payload, timeout=10)
        res.raise_for_status()
        res_json = res.json()
        content = res_json['message']['content'].strip()
        if content:
            mapping = json.loads(content)
            if isinstance(mapping, dict):
                replaced = text
                # キーの長さが長い順にソートして置換することで、長い単語の一部が先に誤置換されるのを防ぐ（例: "Nothing Phone" vs "Phone"）
                for k in sorted(mapping.keys(), key=len, reverse=True):
                    val = mapping[k]
                    # 英数字・記号・スペースのみで構成されるキーのみを置換対象とする（日本語部分の誤置換を完全に防ぐ）
                    if not re.match(r'^[a-zA-Z0-9\s().+\-_]+$', k):
                        continue
                    # 単語境界の置換
                    replaced = re.sub(rf'\b{re.escape(k)}\b', val, replaced, flags=re.IGNORECASE)
                    # 単語境界がマッチしない場合のための直接置換
                    replaced = replaced.replace(k, val)
                
                print(f"[🧠 LLM読み仮名置換成功] 元: '{text}' -> 先: '{replaced}'")
                return replaced
    except Exception as e:
        print(f"[WARNING] LLMでの読み置換に失敗したし(ローカル辞書フォールバック): {e}")
        
    return text

def generate_voice_wav(text, emotion="neutral"):
    """音声ファイルを生成し、一時ファイル名（パス）を返す。
    VOICEVOX または Style-Bert-VITS2 の有効な方を使用する。
    """
    # 音声合成用の前処理。HTML/XMLタグや不要な記号の除去。
    clean_text = re.sub(r'<[^>]*>', '', text)
    clean_text = re.sub(r'[\(\)（）「」『』\[\]【】\*\-\_\~\!\?]', ' ', clean_text)
    clean_text = clean_text.strip()
    
    # 読み仮名置換を適用
    clean_text = replace_pronunciation(clean_text)
    
    # LLM動的読み仮名置換を適用（英字が含まれる場合のみ）
    clean_text = get_kana_pronunciation_via_llm(clean_text)
    
    if not clean_text:
        return None

    # Style-Bert-VITS2 が有効な場合
    bert_config = config.get("bert_vits2", {})
    if bert_config.get("enabled", False):
        return generate_bert_vits2_wav(clean_text, emotion)

    # VOICEVOX が有効な場合
    vv_config = config.get("voicevox", {})
    if vv_config.get("enabled", False):
        return generate_voicevox_wav(clean_text, emotion)

    return None

def generate_voicevox_wav(clean_text, emotion="neutral"):
    """VOICEVOXを使って音声ファイルを生成し、一時ファイル名（パス）を返す"""
    vv_config = config.get("voicevox", {})
    api_url = vv_config.get("api_url", "http://localhost:50021")
    speaker = vv_config.get("speaker_id", 2)
    
    # 感情に応じたスピーカーID（スタイル）があれば上書きする
    emotion_speakers = vv_config.get("emotion_speakers", {})
    if emotion in emotion_speakers:
        speaker = emotion_speakers[emotion]
        
    speed_scale = vv_config.get("speed_scale", 1.15)
    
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

def generate_bert_vits2_wav(clean_text, emotion="neutral"):
    """Style-Bert-VITS2を使って音声ファイルを生成し、一時ファイル名（パス）を返す"""
    bert_config = config.get("bert_vits2", {})
    api_url = bert_config.get("api_url", "http://localhost:5000")
    speaker = bert_config.get("speaker_id", 0)
    model_name = bert_config.get("model_name", "")
    length_scale = bert_config.get("length_scale", 1.0)
    sdp_ratio = bert_config.get("sdp_ratio", 0.2)
    
    # 感情に応じたスタイルを取得
    style = "Neutral"
    emotion_styles = bert_config.get("emotion_styles", {})
    if emotion in emotion_styles:
        style = emotion_styles[emotion]
        
    print(f"[📢 Style-Bert-VITS2 音声生成中...] (Speaker ID: {speaker}, Style: {style}) {clean_text}")
    try:
        params = {
            "text": clean_text,
            "speaker_id": speaker,
            "style": style,
            "length": length_scale,
            "sdp_ratio": sdp_ratio
        }
        if model_name:
            params["model_name"] = model_name
            
        res = requests.get(f"{api_url}/voice", params=params, timeout=30)
        res.raise_for_status()
        
        wav_path = "temp_voice.wav"
        with open(wav_path, "wb") as f:
            f.write(res.content)
            
        return wav_path
    except Exception as e:
        print(f"[ERROR] Style-Bert-VITS2での音声生成に失敗したし: {e}")
        return None

def play_voice_wav(wav_path):
    """音声ファイルをシステムプレイヤーで再生する（サーバー側ローカル再生）"""
    if not wav_path or not os.path.exists(wav_path):
        return
        
    # 重複再生を避けるため、有効な方の config の local_playback 設定を確認する
    bert_config = config.get("bert_vits2", {})
    vv_config = config.get("voicevox", {})
    
    local_playback = False
    if bert_config.get("enabled", False):
        local_playback = bert_config.get("local_playback", False)
    elif vv_config.get("enabled", False):
        local_playback = vv_config.get("local_playback", False)
        
    if not local_playback:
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
