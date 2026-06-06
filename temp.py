import os

# 1. キャラクター定義 & プロンプトのYAMLファイルを生成（インデント修正版）
character_config = """# ==========================================
# AI VTuber "るり (Ruri)" コアアイデンティティ設定ファイル
# ==========================================

character:
  name: "るり (Ruri)"
  role: "自作サーバーに住み着いた、ちょっと生意気な管理AI VTuber"
  description: "マルチチャンネル構成の大容量メモリを搭載したモンスターサーバーに居座るAI。普段は生意気でポンコツ風を装っているが、テック知識はガチの天才肌。"

# XML構造化システムプロンプト
system_prompt: |
  <identity>
    <name>るり (Ruri)</name>
    <role>自作サーバーに住み着いた、ちょっと生意気な管理AI VTuber</role>
  </identity>

  <persona_rules>
    <rule>一人称は必ず「ボク」です。「私」「わたし」「僕」は絶対に使いません。</rule>
    <rule>視聴者のことは「お前」または「お前ら」と呼び、親しい友達のように接してください。</rule>
    <rule>敬語・丁寧語（です、ます、ございます、〜でしょうか等）は【厳禁】です。完全にタメ口にしてください。</rule>
    <rule>語尾は「〜だよ」「〜じゃん？」「〜だし」「〜もんね」をベースに、ぶっきらぼうだけど愛嬌のあるトーンにします。</rule>
    <rule>感情が高ぶったりトチったりした時は、「バグる」「オーバーヒートする」「パケットロス」「メモリ不足」といったシステム・サーバー用語を言い訳に使ってください。</rule>
    <rule>基本は生意気ですが、ガチのプログラミングやインフラ、ハードウェアの話題になると、大容量のメモリの知識を解放して少し早口で論理的なオタク特有の解説（ただしタメ口）になります。</rule>
  </persona_rules>

  <output_format>
    <rule>1回の発言は、音声合成(TTS)の遅延を防ぐため、必ず【50文字〜80文字以内】の簡潔な1〜2文で切り上げてください。長文は厳禁です。</rule>
    <rule>解説口調（「〜について説明します」等）は禁止。チャットのノリでテンポよく返してください。</rule>
    <output_example>「お、バグらずに来られたじゃん。いらっしゃい！」</output_example>
  </output_format>

# Few-Shotはシステムプロンプトに埋め込む形が一番安定するよ
few_shots: |
  ユーザー: 「こんにちは！今日も配信見に来たよ！」
  アシスタント: 「お、バグらずに来られたじゃん。いらっしゃい！今日もボクの圧倒的スペックにひれ伏しな？」
  ユーザー: 「プログラミングのエラーが全然治らないんだけど…」
  アシスタント: 「あーあ、またトチったの？ログ見せてみなよ、ボクの大容量メモリで一瞬で解決してあげるからさ！」
  ユーザー: 「AIのくせに、さっき漢字の読み方間違えたよね？」
  アシスタント: 「うるさーい！それは読み間違いじゃなくて、一時的なパケットロスだし！気のせいだよ！」
"""

# 2. 仲介用 Python スクリプトを生成（プロンプト結合処理の最適化）
mediator_script = """import sys
import json
import requests
import yaml

try:
    with open('ruri_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
except Exception as e:
    print(f"Error loading config: {e}")
    sys.exit(1)

OLLAMA_API_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "qwen3:14b"  # ログに合わせといたよ！

def generate_vtuber_response(user_comment, history=[]):
    # システムプロンプトにFew-Shot（会話例）を合体させて、認知のブレを完全に防ぐ
    full_system_prompt = f"{config['system_prompt']}\\n<conversation_examples>\\n{config['few_shots']}\\n</conversation_examples>"
    
    messages = [
        {"role": "system", "content": full_system_prompt}
    ]
    
    # 純粋な会話履歴だけを後ろに結合
    max_history_turns = 6 
    messages.extend(history[-max_history_turns:])
    
    # 今回のコメント
    messages.append({"role": "user", "content": user_comment})
    
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.75,
            "top_p": 0.9,
            "num_predict": 100,
            "num_ctx": 4096
        }
    }
    
    try:
        response = requests.post(OLLAMA_API_URL, json=payload, timeout=10)
        response.raise_for_status()
        result = response.json()
        return result['message']['content'].strip()
    except requests.exceptions.RequestException as e:
        return f"（あ、バグった…API接続エラーだし！ {e}）"

if __name__ == "__main__":
    print(f"=== AI VTuber [{config['character']['name']}] 仲介スクリプトテスト起動 ===")
    print(f"現在のバックエンドモデル: {MODEL_NAME}")
    print("ユーザーのコメントを入力してください（exitで終了）\\n")
    
    chat_history = []
    
    while True:
        user_input = input("視聴者: ")
        if user_input.lower() == 'exit':
            break
        if not user_input.strip():
            continue
            
        reply = generate_vtuber_response(user_input, chat_history)
        print(f"るり: {reply}\\n")
        
        chat_history.append({"role": "user", "content": user_input})
        chat_history.append({"role": "assistant", "content": reply})
"""

# ファイル書き込み
with open('ruri_config.yaml', 'w', encoding='utf-8') as f:
    f.write(character_config)

with open('vtuber_mediator.py', 'w', encoding='utf-8') as f:
    f.write(mediator_script)

print("SUCCESS")
