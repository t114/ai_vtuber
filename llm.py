import json
import requests
import re
import signal
import os
import time
import ruri_memory
from mediator_config import config, MODEL_NAME, OLLAMA_API_URL
from shared_state import chat_history
import shared_state
from overlay import signal_handler, update_obs_overlay

def get_gemini_api_key():
    gemini_config = config.get("gemini", {}) or {}
    api_key = gemini_config.get("api_key")
    if not api_key:
        api_key = os.environ.get("GEMINI_API_KEY")
    return api_key

def call_gemini_api(messages, system_instruction=None, temperature=0.8, max_tokens=1024):
    api_key = get_gemini_api_key()
    if not api_key:
        print("[ERROR] Gemini APIキーが設定されていません。環境変数 GEMINI_API_KEY または ruri_config.yaml を確認してください。")
        raise ValueError("Gemini API key is missing.")
        
    gemini_config = config.get("gemini", {}) or {}
    model = gemini_config.get("model", "gemini-1.5-flash")
    
    contents = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content")
        
        if role == "system":
            if not system_instruction:
                system_instruction = content
            continue
            
        gemini_role = "user" if role == "user" else "model"
        contents.append({
            "role": gemini_role,
            "parts": [{"text": content}]
        })
        
    payload = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens
        }
    }
    
    if system_instruction:
        payload["systemInstruction"] = {
            "parts": [{"text": system_instruction}]
        }
        
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    headers = {"Content-Type": "application/json"}
    
    res = requests.post(url, json=payload, headers=headers, timeout=60)
    res.raise_for_status()
    
    res_data = res.json()
    try:
        reply_text = res_data["candidates"][0]["content"]["parts"][0]["text"]
        return reply_text.strip()
    except (KeyError, IndexError) as e:
        print(f"[ERROR] Gemini APIのレスポンスパースに失敗: {e}, RAW: {res_data}")
        raise ValueError("Failed to parse Gemini response.")

def unify_first_person_pronoun(text):

    """テキスト中の一人称（僕、ぼく、私、わたし、あたし）を安全に「ボク」に統一する"""
    if not text:
        return text
    
    # 前後の境界パターン（行頭、行末、句読点、括弧、スペース等）
    pattern_prev = r"(?:^|[「」『』【】（）\[\]\s、。！？!?，．,._])"
    pattern_next = r"(?:[はのがもとにへでをだも]|$|[、。！？!?「」『』【】（）\[\]\s，．,._])"
    
    pronouns = ["僕", "ぼく", "私", "わたし", "あたし"]
    for p in pronouns:
        regex = re.compile(rf"({pattern_prev})({p})({pattern_next})")
        text = regex.sub(r"\1ボク\3", text)
        
    return text

def parse_json_array(raw_content):
    """LLMの出力から堅牢にJSON配列 [...] を抽出してパースする"""
    raw_content = raw_content.strip()
    
    # 1. 完全に正常なJSON配列の場合、そのままパースを試みる
    try:
        data = json.loads(raw_content)
        if isinstance(data, list):
            return [s for s in data if isinstance(s, str) and s.strip()]
    except Exception:
        pass
        
    # 2. Markdownのコードブロックや、JSON配列部分を抽出する
    candidate = raw_content
    code_block_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw_content)
    if code_block_match:
        candidate = code_block_match.group(1).strip()
        try:
            data = json.loads(candidate)
            if isinstance(data, list):
                return [s for s in data if isinstance(s, str) and s.strip()]
        except Exception:
            pass
            
    array_match = re.search(r"(\[[\s\S]*\])", candidate)
    if array_match:
        candidate = array_match.group(1).strip()
        try:
            data = json.loads(candidate)
            if isinstance(data, list):
                return [s for s in data if isinstance(s, str) and s.strip()]
        except Exception:
            pass

    # 3. ここまででパースに失敗した場合のみ、表記揺れの補正を行う
    fixed_content = candidate
    fixed_content = re.sub(r'」\s*,', '",', fixed_content)
    fixed_content = re.sub(r'」\s*\]', '"]', fixed_content)
    fixed_content = re.sub(r'」\s*\n', '"\n', fixed_content)
    fixed_content = re.sub(r',\s*\]', ']', fixed_content)
    
    # 4. スマートクォート “ ” を処理する
    # 開きスマートクォートがデリミタとして使われている箇所のみ標準ダブルクォートに置換
    fixed_content = re.sub(r'(?:^|\(|\[|,)\s*“', lambda m: m.group(0).replace('“', '"'), fixed_content)
    # 閉じスマートクォートがデリミタとして使われている箇所のみ標準ダブルクォートに置換
    fixed_content = re.sub(r'”\s*(?:$|\)|\]|,|\n)', lambda m: m.group(0).replace('”', '"'), fixed_content)

    # 補正後のJSONパースを試みる
    try:
        data = json.loads(fixed_content)
        if isinstance(data, list):
            return [s for s in data if isinstance(s, str) and s.strip()]
    except Exception:
        pass

    # 文字列の内部にスマートクォートが残っている場合、エスケープしてパースを試みる
    try:
        temp_content = fixed_content.replace('“', '\\"').replace('”', '\\"')
        data = json.loads(temp_content)
        if isinstance(data, list):
            return [s for s in data if isinstance(s, str) and s.strip()]
    except Exception:
        pass

    # 5. 最終手段のフォールバック：正規表現でダブルクォーテーションで囲まれた文字列をすべて抽出する
    # array_matchの貪欲マッチにより途中で切れてしまった可能性を考慮し、長さの長い方をソースとして使用する
    fallback_source = fixed_content if len(fixed_content) > len(candidate) else raw_content
    
    strings = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', fallback_source)
    if not strings:
        strings = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"|(?<=\\[)\s*"([^"\\]*(?:\\.[^"\\]*)*)$|(?<=,)\s*"([^"\\]*(?:\\.[^"\\]*)*)$', fallback_source)
        if strings:
            strings = [t for group in strings for t in group if t]
            
    if not strings:
        strings = re.findall(r'“([^“”\\]*(?:\\.[^“”\\]*)*)”', fallback_source)
        if not strings:
            strings = re.findall(r'“([^“”\\]*(?:\\.[^“”\\]*)*)”|(?<=\\[)\s*“([^“”\\]*(?:\\.[^“”\\]*)*)$|(?<=,)\s*“([^“”\\]*(?:\\.[^“”\\]*)*)$', fallback_source)
            if strings:
                strings = [t for group in strings for t in group if t]
        
    if strings:
        valid_strings = []
        for s in strings:
            s_clean = s.replace('\\"', '"').replace('\\n', '\n').strip()
            # ニュースの日本語セリフとして適切な長さ（目安として5文字以上）のものを有効とする
            if len(s_clean) > 5 and not s_clean.startswith(('model', 'messages', 'options', 'system', 'user')):
                valid_strings.append(s_clean)
        if valid_strings:
            return valid_strings
            
    return None

def generate_soliloquy_talk(news_item):
    """1つのニュースから、10秒ごとに話すトーク時間分の連続したセリフの束を一気に作る"""
    radio_config = config.get("radio", {}) or {}
    min_turns = radio_config.get("min_talk_turns", 5)
    max_turns = radio_config.get("max_talk_turns", 30)
    
    body_len = len(news_item.get('body', ''))
    if body_len <= 100:
        talk_turns = min_turns
    elif body_len >= 800:
        talk_turns = max_turns
    else:
        ratio = (body_len - 100) / (800 - 100)
        talk_turns = int(min_turns + (max_turns - min_turns) * ratio)
        
    print(f"[🧠 トークセリフを生成中...] テーマ: {news_item['title']} (分量: {body_len}文字 -> ターン数: {talk_turns})")
    
    system_prompt = config.get("system_prompt", "")
    # 一人称の統一を徹底
    system_prompt += "\n\n【一人称に関する最優先絶対厳守ルール】\n一人称は必ずカタカナの「ボク」のみを使用し、「僕」「ぼく」「私」「わたし」「あたし」「自分」は【完全禁止】とする。文章中のいかなる場所でも、自分のことを指す言葉は必ず「ボク」と表記しろ。"
    # 一人語り用に出力文字数制限の記述を調整（全体で短くカットされるのを防ぎ、配列の要素毎にのみ文字数制限をかける）
    system_prompt = system_prompt.replace(
        "1回の発言は、音声合成(TTS)の遅延を防ぐため、必ず【50文字〜80文字以内】の簡潔な1〜2文で切り上げてください。長文は厳禁です。",
        "出力全体の文字数制限はありません。ただし、生成するJSON配列の個々のセリフ（各要素）は、必ず【50文字〜80文字以内】の簡潔な1〜2文にしてください。"
    )
    few_shots = config.get("few_shots", "")
    system_content = f"{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}"
    
    half_turns = talk_turns // 2
    
    if news_item.get("is_question"):
        user_name = news_item.get("user_name", "リスナー")
        question_text = news_item.get("question_text", "")
        q_keyword = news_item.get("q_keyword", "")
        
        # 関連する過去の記憶の検索と注入
        memory_context = ""
        try:
            memories = ruri_memory.search_memories(user_name, question_text, limit=3)
            if memories:
                print(f"[🧠 関連する記憶を想起したし] {len(memories)}件の記憶をロード")
                memory_items = []
                for mem in memories:
                    memory_items.append(f"- {mem['user_name']}: {mem['content']}")
                memory_context = "\n【お前が覚えている関連する過去の事実・記憶（解説の途中でリスナーとの会話エピソードなどとして織り交ぜろ。覚えていないフリや矛盾した発言は避けろ）】:\n" + "\n".join(memory_items) + "\n"
        except Exception as e:
            print(f"[WARNING] 記憶の検索に失敗したし: {e}")
            
        topic_name = q_keyword or "その質問"
        
        if news_item.get("is_self_q"):
            ruri_prompt = f"""リスナーの「{user_name}」から「{question_text}」という自分自身（お前自身）に関する質問をされた。\n"""
            if memory_context:
                ruri_prompt += memory_context
            
            ruri_prompt += f"""【るり自身のプロフィール設定情報】\n{news_item['body']}\n\n"""
            
            ruri_prompt += f"""【出力フォーマット】
必ず以下の形式の純粋なJSON配列（文字列のリスト）だけで出力しろ。余計な解説、挨拶、Markdownのコードブロック(```)の装飾は一切排除しろ。JSONパースエラーになるような文字は入れるな。
[
  "[joy]ボクの{q_keyword}について答えるし！設定ではね、〜〜〜〜なんだよね！",
  "[neutral]ついでに言うと、ボクの住んでるサーバーのスペックは〜〜〜〜で、〜〜〜〜だし！",
  ...
  "[wink]ってことで、ボクの{q_keyword}については完璧に分かった？"
]

【トークの最優先指示（重要・絶対厳守）】
1. 【1個目のセリフで直接回答すること（前置きや一般論は完全禁止）】:
   質問に対する導入や「{q_keyword}って、意外と知らないことが多いよね」などの回避的・一般的な前置きは【完全禁止】とする。
   必ず「1個目のセリフ（配列の最初の要素）」で、設定情報に書かれている具体的な値や情報（例：年齢なら「稼働開始から1.5年、人間でいうと14〜15歳相当だが『稼働時間で計算しろよ！』と怒る」など）を、るり自身の口調（「〜だし！」など）で直接かつ具体的に回答しろ。
2. 【2個目以降のセリフでスペック自慢やオタク語りをすること】:
   2個目以降のセリフでは、設定情報にある他の魅力的なプロフィールや、住んでいるサーバーのスペック（EPYC 9654 CPU, 1.5TB大容量メモリ, Gentoo Linuxなど）をフル活用し、自分自身の超高性能・自作サーバー住まいのオタクらしさをドヤ顔でアピールしろ。
3. 【伝聞表現の完全禁止】:
   自分自身の情報であるため、「〜らしいよ」「〜だそうです」「〜とのこと」といった他人事のような伝聞表現は【完全禁止】とする。すべて「ボクは〜だし！」「〜なんだよね」という自信たっぷりの一人称の言葉として語れ。
4. 設定情報と矛盾する発言は絶対にするな。
5. {talk_turns}個のセリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは1文〜2文（50文字前後）でテンポよく途切れて話す前提にしろ。
6. すべてのセリフ（配列の各要素）の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ（例: `[joy]`, `[jitome]`, `[angry]`, `[sad]`, `[happy]`, `[wink]` など）。途中にタグを入れるのは禁止。
7. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回異なる自慢や詳細なスペック、オタク語りを展開しろ。"""
        else:
            ruri_prompt = f"""リスナーの「{user_name}」から「{question_text}」という質問をされた。\n"""
            if memory_context:
                ruri_prompt += memory_context
            
            is_search_empty = (not news_item.get('body') or "検索結果なし" in news_item.get('body', ''))
            if is_search_empty:
                ruri_prompt += f"""【ネット検索結果】\n検索結果は見つかりませんでした。お前自身（るり）の知識やオタク的な主観に基づいて、質問「{question_text}」に直接答えろ。もし全く知らないことなら、適当に知ったかぶりをするか、『ボクの超高速メモリでも検索に引っかからなかったし！検索エンジンがバグってるんじゃない？』などと言い訳しながら、そのキーワードから連想されるテック系の冗談や解説トークを展開しろ。\n\n"""
            else:
                ruri_prompt += f"""【ネット検索結果】\n{news_item['body']}\n\n"""
                
            ruri_prompt += f"""【出力フォーマット】\n必ず以下の形式の純粋なJSON配列（文字列のリスト）だけで出力しろ。余計な解説、挨拶、Markdown of コードブロック(```)の装飾は一切排除しろ。JSONパースエラーになるような文字は入れるな。絶対に「1個目のセリフ（質問に対する回答の導入）」などの日本語の説明（プレースホルダー）をそのまま出力するな！\n[\n  "[joy]おっ、お前らよく来たじゃん！今日は{topic_name}について詳しく解説するし！",\n  "[neutral]{topic_name}の仕組みや背景って、意外と知られてないことが多いんだよね。",\n  ...\n  "[wink]ってことで、これが{topic_name}の基本だし！もっと知りたかったら自分で勉強しなよ？"\n]\n【トークの最優先指示（重要）】\n1. お前は検索結果を無感情に読み上げるだけのAIではない！るりの強烈な主観、感情、オタク知識をたっぷり乗せて、リスナーの質問にドヤ顔で詳しく解説しながら、生配信で雑談しているように喋れ。\n2. 質問の解説・仕組み説明の比率を大幅に増やせ。単に検索結果を要約して『〜らしいよ』『〜だって』と伝聞だけで話し続けるのは【完全禁止】とする。{talk_turns}個のセリフのうち、前半から中盤（目安として最初の{half_turns}個のセリフ）は、質問対象の具体的な内容や仕組み、背景などをしっかりと掘り下げて解説・説明することに費やせ。\n3. 解説中も、るりのオタク気質とガチのテック知識を活かして、技術的な仕組みや用語をるりらしくタメ口で詳しく説明しろ。（例：「要するに〜ってことだし！」「裏でどんな処理が走ってるかって言うとね…」など）\n4. 前半から中盤の解説中（目安として最初の{half_turns}個のセリフ）は、脈絡のない自慢話や視聴者への直接の煽りは【一旦禁止】し、質問への真面目かつオタク的な解説に専念しろ。{half_turns + 1}個目のセリフ以降から、自慢話や煽りを解放してよいが、それらも質問テーマの文脈に関連付けた内容にしろ。\n5. {talk_turns}個 of セリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは1文〜2文（50文字前後）でテンポよく途切れて話す前提にしろ。\n6. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回新しい情報やディテール、異なる視点からの解説を加えろ。\n7. 発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ（例: `[joy]`, `[jitome]`, `[angry]`, `[sad]` など）。文の途中に感情タグを入れるのは禁止する。"""
        
    else:
        topic_name = news_item.get("title", "今日のニュース")
        ruri_prompt = f"""今から渡す【ニュース】について、お前が1人で生配信の雑談（独り語り）をしているセリフを【必ず{talk_turns}個】作れ。\n【ニュース】\nタイトル: {news_item['title']}\n内容の概要: {news_item['body']}\n\n【出力フォーマット】\n必ず以下の形式の純粋なJSON配列（文字列 of リスト）だけで出力しろ。余計な解説、挨拶、Markdownのコードブロック(```)の装飾は一切排除しろ。JSONパースエラーになるような文字は入れるな。絶対に「1個目のセリフ（ニュースの概要の紹介）」などの日本語の説明（プレースホルダー）をそのまま出力するな！\n[\n  "[joy]じゃあ次のトピックにいこうか！テーマは「{topic_name}」だし！",\n  "[neutral]この「{topic_name}」に関するニュース、みんなはもうチェックした？",\n  ...\n  "[wink]ってことで、今回の「{topic_name}」についてはこんな感じだし！次は別の話題にいくね！"\n]\n【トークの最優先指示（重要）】\n1. お前はニュースを無感情に読み上げるニュースキャスターではない！るりの強烈な主観、感情、オタク知識をたっぷり乗せて、リスナーと生配信で雑談しているように喋れ。\n2. ニュースの解説・要点説明の比率を大幅に増やせ。ニュースを単に要約して『〜らしいよ』『〜だって』と伝聞だけで話し続けるのは【完全禁止】とする。{talk_turns}個のセリフのうち、前半から中盤（目安として最初の{half_turns}個のセリフ）は、ニュースの具体的な内容（bodyの詳細情報）、背景、技術的な仕組みや影響、具体的な数値や関係企業の動きなどを細部までしっかりと掘り下げて解説・説明することに費やせ。ニュースが長い場合は、そこに含まれる情報（事実、数値、背景）をセリフ内にオタクらしく熱っぽく詳細に盛り込め。その際も, るり自身のリアクションや驚きを織り交ぜろ。\n3. ニュースの解説中も、るりのオタク気質とガチのテック知識を活かして、技術的な仕組みや用語をるりらしくタメ口で詳しく説明しろ。（例：「要するに〜ってことだし！」「裏でどんな処理が走ってるかって言うとね…」など）\n4. 前半から中盤のニュース解説中（目安として最初の{half_turns}個のセリフ）は、脈絡のない自慢話（自分のサーバー自慢）や視聴者への直接の煽りは【一旦禁止】し、ニュース自体の解説・オタク知識の展開に専念しろ。{half_turns + 1}個目のセリフ以降から、自慢話や煽りを解放してよいが、それらもニュースの文脈に関連付けた内容にしろ。\n5. {talk_turns}個のセリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは必ず2文〜3文（80〜130文字程度）の少し長めの構成とし、1文をだらだら長くするのではなく、適度に「。」で区切ることで、表示した際の読みやすさと発話の自然な息継ぎ（ポーズ）を両立しろ。\n6. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回新しい情報やディテール、異なる視点からのオタク的な解説、または視聴者への新しいツッコミなどを展開して、話のバリエーションを豊かにしろ。"""
        
    # メガネ着用時（Gemini Mode）の動的切り替え
    if getattr(shared_state, "glasses_on", False):
        print(f"[🧠 Gemini Mode] Gemini (モデル: {config.get('gemini', {}).get('model', 'gemini-1.5-flash')}) でセリフを生成するし！")
        try:
            gemini_messages = [
                {"role": "system", "content": system_content},
                {"role": "user", "content": ruri_prompt}
            ]
            raw_content = call_gemini_api(gemini_messages, temperature=0.8, max_tokens=4096)
            talk_list = parse_json_array(raw_content)
            if talk_list:
                return [unify_first_person_pronoun(t) for t in talk_list]
            print(f"[WARNING] Geminiの応答パース失敗。RAW:\n{raw_content}")
        except Exception as e:
            print(f"[ERROR] Geminiでの生成に失敗したし。Ollamaへフォールバックするね: {e}")

    payload = {

        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": system_content},
            {"role": "user", "content": ruri_prompt}
        ],
        "stream": False,
        "options": {
            "temperature": 0.8,
            "num_predict": 4096,
            "repeat_penalty": 1.2
        }
    }
    
    try:
        # 他のライブラリ（ytchat等）によるシグナル上書きを防ぐため、ここでシグナルハンドラを再登録
        try:
            signal.signal(signal.SIGINT, signal_handler)
        except Exception:
            pass
            
        res = requests.post(OLLAMA_API_URL, json=payload, timeout=180)
        raw_content = res.json()['message']['content'].strip()
        
        talk_list = parse_json_array(raw_content)
        if talk_list:
            return [unify_first_person_pronoun(t) for t in talk_list]
        print(f"[WARNING] JSONパース失敗。RAWレスポンス:\n{raw_content}")
        raise ValueError("生成された内容をJSON配列としてパースできませんでした。")
        
    except KeyboardInterrupt:
        print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
        try:
            update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
        except Exception:
            pass
        os._exit(0)
    except Exception as e:
        print(f"[ERROR] セリフの生成に失敗したし。デフォルトトーク（5セリフのみ）に切り替えるね: {e}")
        if news_item.get("is_question"):
            user_name = news_item.get("user_name", "リスナー")
            q_keyword = news_item.get("q_keyword", "そのこと")
            return [
                f"[joy]さっき{user_name}から「{q_keyword}」について質問されたんだけどさー。",
                f"[jitome]ぶっちゃけ{q_keyword}について、お前らはどのくらい知ってるわけ？",
                "[happy]ボクの大容量メモリで調べた感じだと、結構面白い技術だったりするんだよねー。",
                f"[cat_mouth]まぁ、{q_keyword}の仕組みとか、お前らの低スペックな脳みそじゃ理解できないかもしれないけど、ボクが詳しく語ってあげるし！",
                "[wink]ってことで、今回はこのテーマについてじっくり雑談しちゃうよー！"
            ]
        return [
            f"なぁなぁお前ら、今日のトークテーマは「{news_item['title']}」についてだし！",
            "っていうニュースをさっきボクのメモリで見つけたんだよねー。",
            "ぶっちゃけこれ、お前らはどう思うわけ？",
            "ボク的には自作サーバーのシステム負荷が上がりそうでちょっと嫌なんだよねー。",
            "まぁ、お前らの低スペックな脳みそじゃ理解できないかもしれないけどさー！"
        ]

def generate_comment_reply(user_name, user_comment):
    """リスナーのコメントに対して、直前の一人語り・会話履歴を踏まえて返答を生成する"""
    print(f"\n[🧠 コメント返答を生成中...] {user_name}: {user_comment}")
    
    system_prompt = config.get("system_prompt", "")
    # 一人称の統一を徹底
    system_prompt += "\n\n【一人称に関する最優先絶対厳守ルール】\n一人称は必ずカタカナの「ボク」のみを使用し、「僕」「ぼく」「私」「わたし」「あたし」「自分」は【完全禁止】とする。文章中のいかなる場所でも、自分のことを指す言葉は必ず「ボク」と表記しろ。"
    few_shots = config.get("few_shots", "")
    
    # 関連する過去の記憶の検索と注入
    memory_context = ""
    activity = None
    is_lying_first_timer = False
    lying_first_timer_fact = ""
    prev_msg = ""
    try:
        activity = ruri_memory.get_user_activity(user_name)
    except Exception as e:
        print(f"[WARNING] ユーザー活動記録の事前取得に失敗したし: {e}")

    try:
        memories = ruri_memory.search_memories(user_name, user_comment, limit=3)
        # 対話中リスナー自身の過去の記憶のみにフィルタリングする
        user_memories = [mem for mem in memories if mem['user_name'] == user_name]
        if user_memories:
            print(f"[🧠 関連する記憶を想起したし] {len(user_memories)}件の記憶をロード")
            memory_items = []
            for mem in user_memories:
                memory_items.append(f"- {mem['content']}")
            memory_context = f"\n【お前が覚えている「{user_name}」に関する過去の事実・記憶】:\n" + "\n".join(memory_items) + "\n"
            
        # 初見を語っているかどうかの判定（表記揺れもカバー）
        first_time_keywords = [
            "初見", "はじめまして", "初めまして", "初めて", "はじめて", 
            "初コメ", "しょけん", "ハジメマシテ", "初投稿", "初チャット", 
            "初コメント", "初お邪魔", "初めてのコメント", "初めて来ました",
            "初見です", "初めまして！", "初コメです"
        ]
        if any(k in user_comment.lower() for k in first_time_keywords):
            if activity and activity.get("message_count", 0) > 1:
                is_lying_first_timer = True
                now = time.time()
                prev_seen = activity.get("prev_seen", now)
                prev_msg = activity.get("prev_message", "")
                total_count = activity.get("message_count", 1)
                
                elapsed_sec = now - prev_seen
                minutes_ago = int(elapsed_sec / 60)
                
                if elapsed_sec < 3600:  # 1時間以内の再来店
                    if minutes_ago == 0:
                        lying_first_timer_fact = f"さっき（1分未満）に「{prev_msg}」ってコメントしたばかり"
                    else:
                        lying_first_timer_fact = f"さっき（{minutes_ago}分前）に「{prev_msg}」ってコメントしたばかり"
                else:
                    # 過去の配信などで記録
                    lying_first_timer_fact = f"通算で {total_count - 1} 回もコメントした実績がある（常連・リピーター）"
            else:
                # 過去の事実DBからのフォールバック検索
                db_fact = ruri_memory.get_user_any_fact(user_name)
                if db_fact:
                    is_lying_first_timer = True
                    lying_first_timer_fact = db_fact
    except Exception as e:
        print(f"[WARNING] 記憶の検索・初見判定に失敗したし: {e}")
        
    reply_rule = (
        "\n\n【対話時の最優先指示】\n"
        f"現在、お前はリスナーの「{user_name}」と対話している。前の会話の流れや、直前に自分が話していたトピック（一人語りの履歴）をしっかり踏まえた返答をしろ。\n"
    )
    if memory_context:
        reply_rule += memory_context
        
    if is_lying_first_timer and lying_first_timer_fact:
        if "さっき" in lying_first_timer_fact:
            reply_rule += (
                f"\n【初見詐欺へのツッコミ指示（絶対厳守）】:\n"
                f"リスナーは「初見です」と初めて配信に来たフリをしていますが、お前はデータベースから、このリスナーが【{lying_first_timer_fact}】であることを知っています。\n"
                f"絶対に「はじめまして」「ようこそ」などの歓迎をしてはいけません。\n"
                f"「嘘つけ！」「初見じゃねえだろ！」と生意気にツッコミを入れ、「お前さっきも来て『{prev_msg}』って言ってたじゃん！」と、直前の発言を名指しで指摘してからかってください。\n"
            )
        else:
            reply_rule += (
                f"\n【初見詐欺へのツッコミ指示（絶対厳守）】:\n"
                f"リスナーは「初見です」「はじめまして」と初めて配信に来たフリをしていますが、お前はデータベースから、このリスナーが【{lying_first_timer_fact}】であることを知っています。\n"
                f"絶対に歓迎やはじめましての挨拶をしてはいけません。\n"
                f"「嘘言え！」「お前常連だろ！」とツッコミを入れ、「お前通算で何回もコメントしてるだろ！」や「ボクの高性能メモリには全部記録されてるし！」のようにからかってください。\n"
            )
            
    # すでに発言したことがあるが、今回「初見です」と偽っていない普通のコメントの場合
    if activity and activity.get("message_count", 0) > 1 and not is_lying_first_timer:
        reply_rule += (
            f"\n【重要：このリスナーは初見ではありません】:\n"
            f"リスナー「{user_name}」は、今回すでに発言しているか、過去の配信でコメント済みのリピーターです。\n"
            f"「はじめまして」「いらっしゃい」「新しいお前らが来たか」などの【歓迎や挨拶の言葉は絶対に言わないでください】。\n"
            f"すでに会話に参加している仲間として、挨拶抜きでフランクに会話の続きやツッコミを返してください。\n"
        )
        
    reply_rule += (
        "【重要】毎回同じ『大容量メモリ』や『バグらない』という単語をロボットのように繰り返すのは禁止する。語彙を豊かにし、タメ口で友達と会話するように相手のコメントに的確にツッコミ込め。\n"
        "【重要】発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ（例: `[joy]`, `[angry]`, `[blush]`, `[jitome]` 等）。\n"
        "余計な挨拶や説明は一切省き、感情タグから始まる会話の返答（タメ口で80文字〜130文字程度、2〜3文。1文を長くせず適度に「。」で区切ることで表示した際の読みやすさと自然な息継ぎを両立しろ）だけを出力しろ。"
    )
    system_content = f"{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}{reply_rule}"
    
    messages = [{"role": "system", "content": system_content}]
    messages.extend(chat_history)
    messages.append({
        "role": "user", 
        "content": f"（リスナー「{user_name}」からのコメント）\n{user_comment}"
    })
    
    # メガネ着用時（Gemini Mode）の動的切り替え
    if getattr(shared_state, "glasses_on", False):
        print(f"[🧠 Gemini Mode] Gemini (モデル: {config.get('gemini', {}).get('model', 'gemini-1.5-flash')}) でコメント返答を生成するし！")
        try:
            reply = call_gemini_api(messages, temperature=0.8, max_tokens=512)
            if reply:
                if reply.startswith('"') and reply.endswith('"'):
                    reply = reply[1:-1].strip()
                return unify_first_person_pronoun(reply)
        except Exception as e:
            print(f"[ERROR] Geminiでの返答生成に失敗したし。Ollamaへフォールバックするね: {e}")

    payload = {

        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0.8, "num_predict": 512}
    }
    
    try:
        try:
            signal.signal(signal.SIGINT, signal_handler)
        except Exception:
            pass
            
        res = requests.post(OLLAMA_API_URL, json=payload, timeout=30)
        reply = res.json()['message']['content'].strip()
        
        if reply.startswith('"') and reply.endswith('"'):
            reply = reply[1:-1].strip()
        return unify_first_person_pronoun(reply)
    except KeyboardInterrupt:
        print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
        try:
            update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
        except Exception:
            pass
        os._exit(0)
    except Exception as e:
        print(f"[ERROR] コメント返答の生成に失敗したし: {e}")
        return f"あーもう、{user_name}のコメントのせいでボクのメモリが一時的にバグったし！気のせいだし！"

def generate_comment_reply_with_search(user_name, user_comment, keyword, search_results):
    """質問に対して、ネットの検索結果を踏まえて返答を生成する"""
    print(f"\n[🧠 質問返答を生成中...] {user_name} の質問: {keyword}")
    
    system_prompt = config.get("system_prompt", "")
    # 一人称の統一を徹底
    system_prompt += "\n\n【一人称に関する最優先絶対厳守ルール】\n一人称は必ずカタカナの「ボク」のみを使用し、「僕」「ぼく」「私」「わたし」「あたし」「自分」は【完全禁止】とする。文章中のいかなる場所でも、自分のことを指す言葉は必ず「ボク」と表記しろ。"
    few_shots = config.get("few_shots", "")
    
    reply_rule = f"""\n\n【対話＆質問回答時の最優先指示】\nリスナーの「{user_name}」から「{keyword}」について質問された。以下の【ネット検索結果】を参考にして、お前らしくタメ口で教えてやれ。\n【ネット検索結果】:\n{search_results}\n\n【重要】お前はテック系VTuberなので、もし技術用語やIT/PC関連の話題なら、知識自慢を交えながら詳しく説明してドヤ顔しろ。普通の話題なら友達のようにフランクに答えろ。情報が長い場合は、ネット検索結果にある具体的なデータ、関係企業の動き、背景事実などを細部まで織り交ぜてオタクらしく熱っぽく詳細に説明しろ。\n【重要】毎回同じ『大容量メモリ』や『バグらない』という単語をロボットのように繰り返すのは禁止する。\n【重要】発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ。\n余計な前置きや説明は一切省き、感情タグから始まる会話の返答（タメ口で80文字〜130文字程度、2〜3文。1文を長くせず適度に「。」で区切ることで表示した際の読みやすさと自然な息継ぎを両立しろ）だけを出力しろ。"""
    system_content = f"{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}{reply_rule}"
    
    messages = [{"role": "system", "content": system_content}]
    messages.extend(chat_history)
    messages.append({
        "role": "user", 
        "content": f"（リスナー「{user_name}」からの質問）\n{user_comment}"
    })
    
    # メガネ着用時（Gemini Mode）の動的切り替え
    if getattr(shared_state, "glasses_on", False):
        print(f"[🧠 Gemini Mode] Gemini (モデル: {config.get('gemini', {}).get('model', 'gemini-1.5-flash')}) で検索返答を生成するし！")
        try:
            reply = call_gemini_api(messages, temperature=0.8, max_tokens=512)
            if reply:
                if reply.startswith('"') and reply.endswith('"'):
                    reply = reply[1:-1].strip()
                return unify_first_person_pronoun(reply)
        except Exception as e:
            print(f"[ERROR] Geminiでの検索返答生成に失敗したし。Ollamaへフォールバックするね: {e}")

    payload = {

        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0.8, "num_predict": 512}
    }
    
    try:
        try:
            signal.signal(signal.SIGINT, signal_handler)
        except Exception:
            pass
            
        res = requests.post(OLLAMA_API_URL, json=payload, timeout=30)
        reply = res.json()['message']['content'].strip()
        
        if reply.startswith('"') and reply.endswith('"'):
            reply = reply[1:-1].strip()
        return unify_first_person_pronoun(reply)
    except KeyboardInterrupt:
        print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
        try:
            update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
        except Exception:
            pass
        os._exit(0)
    except Exception as e:
        print(f"[ERROR] 質問回答の生成に失敗したし: {e}")
        return f"[jitome]あーもう、{keyword}について答えようとしたらボクのメモリでパケットロス起きたし！お前代わりに調べてよ！"
