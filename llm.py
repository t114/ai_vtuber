import json
import requests
import re
import signal
import os
import ruri_memory
from mediator_config import config, MODEL_NAME, OLLAMA_API_URL
from shared_state import chat_history
from overlay import signal_handler, update_obs_overlay

def parse_json_array(raw_content):
    """LLMの出力から堅牢にJSON配列 [...] を抽出してパースする"""
    raw_content = raw_content.strip()
    
    try:
        data = json.loads(raw_content)
        if isinstance(data, list):
            return [s for s in data if isinstance(s, str) and s.strip()]
    except Exception:
        pass
    
    code_block_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", raw_content)
    if code_block_match:
        content_inside = code_block_match.group(1).strip()
        try:
            data = json.loads(content_inside)
            if isinstance(data, list):
                return [s for s in data if isinstance(s, str) and s.strip()]
        except Exception:
            raw_content = content_inside
            
    array_match = re.search(r"(\[[\s\S]*\])", raw_content)
    if array_match:
        json_str = array_match.group(1).strip()
        try:
            data = json.loads(json_str)
            if isinstance(data, list):
                return [s for s in data if isinstance(s, str) and s.strip()]
        except Exception:
            fixed_str = re.sub(r",\s*\]", "]", json_str)
            try:
                data = json.loads(fixed_str)
                if isinstance(data, list):
                    return [s for s in data if isinstance(s, str) and s.strip()]
            except Exception:
                pass
                
    # 最終手段のフォールバック：正規表現でダブルクォーテーションで囲まれた文字列をすべて抽出する
    # (LLMの出力が途中でカットされたり閉じ括弧が欠落してJSONパースに失敗した場合でも、極力テキストを救済する)
    strings = re.findall(r'"([^"\\]*(?:\\.[^"\\]*)*)"', raw_content)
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
    min_turns = radio_config.get("min_talk_turns", 15)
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
        ruri_prompt = f"""リスナーの「{user_name}」から「{question_text}」という質問をされた。\n"""
        if memory_context:
            ruri_prompt += memory_context
        
        is_search_empty = (not news_item.get('body') or "検索結果なし" in news_item.get('body', ''))
        if is_search_empty:
            ruri_prompt += f"""【ネット検索結果】\n検索結果は見つかりませんでした。お前自身（るり）の知識やオタク的な主観に基づいて、質問「{question_text}」に直接答えろ。もし全く知らないことなら、適当に知ったかぶりをするか、『ボクの超高速メモリでも検索に引っかからなかったし！検索エンジンがバグってるんじゃない？』などと言い訳しながら、そのキーワードから連想されるテック系の冗談や解説トークを展開しろ。\n\n"""
        else:
            ruri_prompt += f"""【ネット検索結果】\n{news_item['body']}\n\n"""
            
        ruri_prompt += f"""【出力フォーマット】\n必ず以下の形式の純粋なJSON配列（文字列のリスト）だけで出力しろ。余計な解説、挨拶、Markdownのコードブロック(```)の装飾 is 一切排除しろ。JSONパースエラーになるような文字は入れるな。絶対に「1個目のセリフ（質問に対する回答の導入）」などの日本語の説明（プレースホルダー）をそのまま出力するな！\n[\n  "[joy]おっ、お前らよく来たじゃん！今日は{topic_name}について詳しく解説するし！",\n  "[neutral]{topic_name}の仕組みや背景って、意外と知られてないことが多いんだよね。",\n  ...\n  "[wink]ってことで、これが{topic_name}の基本だし！もっと知りたかったら自分で勉強しなよ？"\n]\n【トークの最優先指示（重要）】\n1. お前は検索結果を無感情に読み上げるだけのAIではない！るりの強烈な主観、感情、オタク知識をたっぷり乗せて、リスナーの質問にドヤ顔で詳しく解説しながら、生配信で雑談しているように喋れ。\n2. 質問の解説・仕組み説明の比率を大幅に増やせ。単に検索結果を要約して『〜らしいよ』『〜だって』と伝聞だけで話し続けるのは【完全禁止】とする。{talk_turns}個のセリフのうち、前半から中盤（目安として最初の{half_turns}個のセリフ）は、質問対象の具体的な内容や仕組み、背景などをしっかりと掘り下げて解説・説明することに費やせ。\n3. 解説中も、るりのオタク気質とガチのテック知識を活かして、技術的な仕組みや用語をるりらしくタメ口で詳しく説明しろ。（例：「要するに〜ってことだし！」「裏でどんな処理が走ってるかって言うとね…」など）\n4. 前半から中盤の解説中（目安として最初の{half_turns}個のセリフ）は、脈絡のない自慢話や視聴者への直接の煽りは【一旦禁止】し、質問への真面目かつオタク的な解説に専念しろ。{half_turns + 1}個目のセリフ以降から、自慢話や煽りを解放してよいが、それらも質問テーマの文脈に関連付けた内容にしろ。\n5. {talk_turns}個のセリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは1文〜2文（50文字前後）でテンポよく途切れて話す前提にしろ。\n6. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回新しい情報やディテール、異なる視点からの解説を加えろ。\n7. 発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ（例: `[joy]`, `[jitome]`, `[angry]`, `[sad]` など）。文の途中に感情タグを入れるのは禁止する。"""
        
    else:
        topic_name = news_item.get("title", "今日のニュース")
        ruri_prompt = f"""今から渡す【ニュース】について、お前が1人で生配信の雑談（独り語り）をしているセリフを【必ず{talk_turns}個】作れ。\n【ニュース】\nタイトル: {news_item['title']}\n内容の概要: {news_item['body']}\n\n【出力フォーマット】\n必ず以下の形式の純粋なJSON配列（文字列のリスト）だけで出力しろ。余計な解説、挨拶、Markdownのコードブロック(```)の装飾は一切排除しろ。JSONパースエラーになるような文字は入れるな。絶対に「1個目のセリフ（ニュースの概要の紹介）」などの日本語の説明（プレースホルダー）をそのまま出力するな！\n[\n  "[joy]おっ、お前らよく来たじゃん！今日は「{topic_name}」について語るし！",\n  "[neutral]この「{topic_name}」に関するニュース、みんなはもうチェックした？",\n  ...\n  "[wink]ってことで、今回の「{topic_name}」についてはこんな感じだし！次は別の話題にいくね！"\n]\n【トークの最優先指示（重要）】\n1. お前はニュースを無感情に読み上げるニュースキャスターではない！るりの強烈な主観、感情、オタク知識をたっぷり乗せて、リスナーと生配信で雑談しているように喋れ。\n2. ニュースの解説・要点説明の比率を大幅に増やせ。ニュースを単に要約して『〜らしいよ』『〜だって』と伝聞だけで話し続けるのは【完全禁止】とする。{talk_turns}個のセリフのうち、前半から中盤（目安として最初の{half_turns}個のセリフ）は、ニュースの具体的な内容（bodyの詳細情報）、背景、技術的な仕組みや影響などをしっかりと掘り下げて解説・説明することに費やせ。その際も、るり自身のリアクションや驚きを織り交ぜろ。\n3. ニュースの解説中も、るりのオタク気質とガチのテック知識を活かして、技術的な仕組みや用語をるりらしくタメ口で詳しく説明しろ。（例：「要するに〜ってことだし！」「裏でどんな処理が走ってるかって言うとね…」など）\n4. 前半から中盤のニュース解説中（目安として最初の{half_turns}個のセリフ）は、脈絡のない自慢話（自分のサーバー自慢）や視聴者への直接の煽りは【一旦禁止】し、ニュース自体の解説・オタク知識の展開に専念しろ。{half_turns + 1}個目のセリフ以降から、自慢話や煽りを解放してよいが、それらもニュースの文脈に関連付けた内容にしろ。\n5. {talk_turns}個のセリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは1文〜2文（50文字前後）でテンポよく途切れて話す前提にしろ。\n6. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回新しい情報やディテール、異なる視点からのオタク的な解説、または視聴者への新しいツッコミなどを展開して、話のバリエーションを豊かにしろ。"""
        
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
            return talk_list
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
    few_shots = config.get("few_shots", "")
    
    # 関連する過去の記憶の検索と注入
    memory_context = ""
    is_lying_first_timer = False
    lying_first_timer_fact = ""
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
            # データベースからこのユーザー名の過去の事実を直接引く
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
        reply_rule += (
            f"\n【初見詐欺へのツッコミ指示（絶対厳守）】:\n"
            f"リスナーは「初見です」「はじめまして」等と初めて配信に来たフリをしていますが、お前は以前にこのリスナーが「{lying_first_timer_fact}」という話を話したことを覚えています。\n"
            f"したがって、絶対に「はじめまして」「ようこそ」などの歓迎をしてはいけません。\n"
            f"「嘘つけ！」「初見じゃねえだろ！」などと生意気にツッコミを入れ、「前は『{lying_first_timer_fact}』って言ってたじゃん！」のように、この過去の事実を具体的に名指しで指摘してからかってください。\n"
        )
        
    reply_rule += (
        "【重要】毎回同じ『大容量メモリ』や『バグらない』という単語をロボットのように繰り返すのは禁止する。語彙を豊かにし、タメ口で友達と会話するように相手のコメントに的確にツッコミ込め。\n"
        "【重要】発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ（例: `[joy]`, `[angry]`, `[blush]`, `[jitome]` 等）。\n"
        "余計な挨拶や説明は一切省き、感情タグから始まる会話の返答（タメ口で50文字〜80文字程度、1〜2文）だけを出力しろ。"
    )
    system_content = f"{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}{reply_rule}"
    
    messages = [{"role": "system", "content": system_content}]
    messages.extend(chat_history)
    messages.append({
        "role": "user", 
        "content": f"（リスナー「{user_name}」からのコメント）\n{user_comment}"
    })
    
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
        return reply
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
    few_shots = config.get("few_shots", "")
    
    reply_rule = f"""\n\n【対話＆質問回答時の最優先指示】\nリスナーの「{user_name}」から「{keyword}」について質問された。以下の【ネット検索結果】を参考にして、お前らしくタメ口で教えてやれ。\n【ネット検索結果】:\n{search_results}\n\n【重要】お前はテック系VTuberなので、もし技術用語やIT/PC関連の話題なら、知識自慢を交えながら詳しく説明してドヤ顔しろ。普通の話題なら友達のようにフランクに答えろ。\n【重要】毎回同じ『大容量メモリ』や『バグらない』という単語をロボットのように繰り返すのは禁止する。\n【重要】発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ。\n余計な前置きや説明は一切省き、感情タグから始まる会話の返答（タメ口で80文字〜120文字程度、最大3文以内）だけを出力しろ。"""
    system_content = f"{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}{reply_rule}"
    
    messages = [{"role": "system", "content": system_content}]
    messages.extend(chat_history)
    messages.append({
        "role": "user", 
        "content": f"（リスナー「{user_name}」からの質問）\n{user_comment}"
    })
    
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
        return reply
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
