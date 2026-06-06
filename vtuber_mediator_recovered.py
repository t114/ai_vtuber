# Source Generated with Decompyle++
# File: vtuber_mediator.cpython-312.pyc (Python 3.12)

import sys
import json
import requests
import yaml
import time
import os
import random
import re
import queue
import signal
import wave
from duckduckgo_search import DDGS
import pytchat
import subprocess
import base64
import threading
from http.server import SimpleHTTPRequestHandler
import socketserver
import ruri_memory

try:
    f = open('ruri_config.yaml', 'r', encoding = 'utf-8')
    config = yaml.safe_load(f)
    
    try:
        None(None, None)
        if not config.get('ollama', { }):
            config.get('ollama', { })
        ollama_config = { }
        OLLAMA_API_URL = ollama_config.get('api_url', 'http://localhost:11434/api/chat')
        MODEL_NAME = ollama_config.get('model', 'qwen3:14b')
        comment_queue = queue.Queue()
        chat_history = []
        chat_obj = None
        next_news_item = None
        force_break_loop = False
        last_mock_time = time.time()
        next_mock_delay = random.randint(45, 70)
        
        def signal_handler(sig, frame):
            '''Ctrl+C (SIGINT) 受信時に即座にOBSオーバーレイをクリアして安全にプログラムを強制終了する'''
            print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
            
            try:
                update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                os._exit(0)
                return None
            except Exception:
                continue


        
        def add_to_history(role, content):
            '''会話履歴を追加する。最大10発言（5往復）に制御'''
            chat_history.append({
                'role': role,
                'content': content })
            if len(chat_history) > 10:
                chat_history.pop(0)
                return None

        
        def generate_voice_wav(text, emotion = ('neutral',)):
            '''VOICEVOXを使って音声ファイルを生成し、一時ファイル名（パス）を返す'''
            vv_config = config.get('voicevox', { })
            if not vv_config.get('enabled', False):
                return None
            api_url = vv_config.get('api_url', 'http://localhost:50021')
            speaker = vv_config.get('speaker_id', 2)
            emotion_speakers = vv_config.get('emotion_speakers', { })
            if emotion in emotion_speakers:
                speaker = emotion_speakers[emotion]
            speed_scale = vv_config.get('speed_scale', 1.15)
            clean_text = re.sub('<[^>]*>', '', text)
            clean_text = re.sub('[\\(\\)（）「」『』\\[\\]【】\\*\\-\\_\\~\\～\\!！\\?？]', ' ', clean_text)
            clean_text = clean_text.strip()
            if not clean_text:
                return None
            print(f'''[🔊 VOICEVOX 音声生成中...] (Style ID: {speaker}) {clean_text}''')
            
            try:
                query_res = requests.post(f'''{api_url}/audio_query''', params = {
                    'text': clean_text,
                    'speaker': speaker }, timeout = 5)
                query_res.raise_for_status()
                query_data = query_res.json()
                query_data['speedScale'] = speed_scale
                synth_res = requests.post(f'''{api_url}/synthesis''', params = {
                    'speaker': speaker }, json = query_data, timeout = 15)
                synth_res.raise_for_status()
                wav_path = 'temp_voice.wav'
                f = open(wav_path, 'wb')
                f.write(synth_res.content)
                
                try:
                    None(None, None)
                    return wav_path
                    with None:
                        if not None:
                            pass
                    
                    try:
                        return wav_path
                        
                        try:
                            pass
                        except Exception:
                            e = None
                            print(f'''[ERROR] VOICEVOXでの音声生成に失敗したし: {e}''')
                            e = None
                            del e
                            return None
                            e = None
                            del e





        
        def play_voice_wav(wav_path):
            '''音声ファイルをシステムプレイヤーで再生する（サーバー側ローカル再生）'''
            if not wav_path or os.path.exists(wav_path):
                return None
            vv_config = config.get('voicevox', { })
            if not vv_config.get('local_playback', False):
                return None
            
            try:
                subprocess.run([
                    'pw-play',
                    wav_path], check = True, stdout = subprocess.DEVNULL, stderr = subprocess.DEVNULL)
                return None
            except Exception:
                subprocess.run([
                    'aplay',
                    wav_path], check = True, stdout = subprocess.DEVNULL, stderr = subprocess.DEVNULL)
                return None
                except Exception:
                    play_err = None
                    print(f'''[ERROR] 音声の再生に失敗したし: {play_err}''')
                    play_err = None
                    del play_err
                    return None
                    play_err = None
                    del play_err


        
        def get_wav_duration(wav_path):
            '''WAVファイルの再生時間（秒）を取得する。ファイルが壊れている、または存在しない場合は0.0を返す'''
            if not wav_path or os.path.exists(wav_path):
                return 0
            
            try:
                f = wave.open(wav_path, 'rb')
                frames = f.getnframes()
                rate = f.getframerate()
                duration = frames / float(rate)
                
                try:
                    None(None, None)
                    return 
                    with None:
                        if not None, duration:
                            pass
                    
                    try:
                        return None
                        
                        try:
                            pass
                        except Exception:
                            print(f'''[WARNING] WAV再生時間の取得に失敗: {e}''')
                            None = None
                            del e
                            return 0
                            e = None
                            del e





        
        def is_safe_article(title, body):
            '''記事のタイトルと本文が公序良俗に反していないか簡易的なNGワードチェックを行う。
    安全ならTrue、不適切ならFalseを返す。
    '''
            text = (title + '\n' + body).lower()
            ng_words = [
                'ポルノ',
                'アダルト',
                'エロ',
                'r18',
                'r-18',
                '猟奇',
                '自殺',
                '殺害',
                'ドラッグ',
                '覚醒剤',
                '大麻',
                '詐欺',
                '死体',
                '暴行',
                '虐待',
                'ヘイト',
                'グロ',
                '殺人',
                'レイプ',
                '強姦',
                '売春',
                'コカイン',
                '麻薬',
                'テロ',
                '爆破',
                '暗殺',
                '児童ポルノ',
                'グロテスク']
            for word in ng_words:
                if not word in text:
                    continue
                print(f'''[WARNING] 公序良俗フィルターに抵触したし: キーワード「{word}」を検出。''')
                ng_words
                return False
            return True

        
        def fetch_web_article(url):
            '''指定されたURLからWeb記事を取得し、要約・パースする。セキュリティと公序良俗チェックを含む'''
            pass
        # WARNING: Decompyle incomplete

        
        def speak_text(text):
            '''(互換性用ラッパー) VOICEVOXを使って音声ファイルを生成し、再生する'''
            wav_path = generate_voice_wav(text)
            if wav_path:
                play_voice_wav(wav_path)
                return None

        
        def start_http_server():
            '''バックグラウンドで簡易Webサーバーを起動する'''
            pass
        # WARNING: Decompyle incomplete

        
        def get_bridge_phrase():
            '''コメント割り込みから一人語り（ラジオ）に戻る際の、るりらしい自然な接続フレーズをランダムに返す'''
            phrases = [
                'それはそれとして、さっきのニュースの続きだけどさ、',
                'まったくお前らと喋ってるとバグりそうだし！んで、さっきの話の続きだけど、',
                'あーもう話逸れちゃったじゃん！どこまで話したっけ？そうそう、',
                'ま、お前らの相手はこれくらいにして、さっきの話に戻るけどさ、',
                'んで、さっきのニュースの続きだけど、',
                'それはそうと、さっきのテックニュースの続きがあってさ、',
                'お前らと喋るのも楽しいけど、さっきの話題に戻すよ？ ',
                'ふん、お前らにはまだこの話は難しかったかな？さて、さっきの話だけどさ、']
            return random.choice(phrases)

        
        def search_duckduckgo(query):
            '''DuckDuckGoで検索を実行し、結果のサマリー（タイトルと要約）を文字列として返す'''
            print(f'''[🔍 ネット検索実行中...] クエリ: {query}''')
        # WARNING: Decompyle incomplete

        
        def check_for_question(comment):
            '''コメントが疑問文（〇〇って何？や〇〇について教えて等）であるかを判定し、
    キーワード（〇〇）を抽出して返す。疑問文でなければ (None, None) を返す。
    '''
            comment_clean = comment.strip()
            patterns = [
                '^(.+?)(?:とは|って何|ってなに|ってどういうこと|ってどんな|について(?:教えて|説明して|解説して|語って))',
                '^(.+?)(?:を(?:教えて|説明して|解説して))']
            for pat in patterns:
                match = re.search(pat, comment_clean)
                if not match:
                    continue
                keyword = match.group(1).strip()
                keyword = re.sub('[\\"\\\'「」『』【】\\[\\]]', '', keyword)
                if not keyword:
                    continue
                if not len(keyword) < 30:
                    continue
                
                return patterns, ('what_is', keyword)
            if comment_clean.endswith(('？', '?')) and keyword_match:
                keyword_match.group(1).strip() = re.search('^([^！？\\?？\\s，,．\\.。、]{2,15})[？\\?]$', comment_clean)
                keyword = re.sub('[\\"\\\'「」『』【】\\[\\]]', '', keyword)
                return ('simple_q', keyword)

        
        def get_trending_news():
            '''今話題のニュースをネットから1つランダムに拾ってくる'''
            keywords = [
                'AI 最新',
                'ガジェット 新作',
                '自作PC トレンド',
                'ネットの話題']
            target = random.choice(keywords)
            print(f'''[📰 ニュース収集中...] キーワード: {target}''')
        # WARNING: Decompyle incomplete

        
        def parse_json_array(raw_content):
            '''LLMの出力から堅牢にJSON配列 [...] を抽出してパースする'''
            raw_content = raw_content.strip()
        # WARNING: Decompyle incomplete

        
        def generate_soliloquy_talk(news_item):
            '''1つのニュースから、10秒ごとに話すトーク時間分の連続したセリフの束を一気に作る'''
            if not config.get('radio', { }):
                config.get('radio', { })
            radio_config = { }
            min_turns = radio_config.get('min_talk_turns', 15)
            max_turns = radio_config.get('max_talk_turns', 30)
            body_len = len(news_item.get('body', ''))
            if body_len <= 100:
                talk_turns = min_turns
            elif body_len >= 800:
                talk_turns = max_turns
            else:
                ratio = (body_len - 100) / 700
                talk_turns = int(min_turns + (max_turns - min_turns) * ratio)
            print(f'''[🧠 トーク内容を生成中...] テーマ: {news_item['title']} (分量: {body_len}文字 -> ターン数: {talk_turns})''')
            system_prompt = config.get('system_prompt', '')
            system_prompt = system_prompt.replace('1回の発言は、音声合成(TTS)の遅延を防ぐため、必ず【50文字〜80文字以内】の簡潔な1〜2文で切り上げてください。長文は厳禁です。', '出力全体の文字数制限はありません。ただし、生成するJSON配列の個々のセリフ（各要素）は、必ず【50文字〜80文字以内】の簡潔な1〜2文にしてください。')
            few_shots = config.get('few_shots', '')
            system_content = f'''{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}'''
            half_turns = talk_turns // 2
            if news_item.get('is_question'):
                user_name = news_item.get('user_name', 'リスナー')
                question_text = news_item.get('question_text', '')
                q_keyword = news_item.get('q_keyword', '')
                memory_context = ''
                
                try:
                    memories = ruri_memory.search_memories(user_name, question_text, limit = 3)
                    if memories:
                        print(f'''[🧠 関連する記憶を想起したし] {len(memories)}件の記憶をロード''')
                        memory_items = []
                        for mem in memories:
                            memory_items.append(f'''- {mem['user_name']}: {mem['content']}''')
                        memory_context = '\n【お前が覚えている関連する過去の事実・記憶（解説の途中でリスナーとの会話エピソードなどとして織り交ぜろ。覚えていないフリや矛盾した発言は避けろ）】:\n' + '\n'.join(memory_items) + '\n'
                    if not q_keyword:
                        q_keyword
                    topic_name = 'この質問'
                    ruri_prompt = f'''リスナーの「{user_name}」から「{question_text}」という質問をされた。\n以下の【ネット検索結果】を参考にして、その質問に対してお前が1人で生配信の雑談（独り語り）として詳しく解説・回答しているセリフを【必ず{talk_turns}個】作れ。\n'''
                    if memory_context:
                        ruri_prompt += memory_context
                    ruri_prompt += f'''【ネット検索結果】\n{news_item['body']}\n\n【出力フォーマット】\n必ず以下の形式の純粋なJSON配列（文字列のリスト）だけで出力しろ。余計な解説、挨拶、Markdownのコードブロック(```)の装飾は一切排除しろ。JSONパースエラーになるような文字は入れるな。絶対に「1個目のセリフ（質問に対する回答の導入）」などの日本語の説明（プレースホルダー）をそのまま出力するな！\n[\n  "[joy]おっ、お前らよく来たじゃん！今日は{topic_name}について詳しく解説するし！",\n  "[neutral]{topic_name}の仕組みや背景って、意外と知られてないことが多いんだよね。",\n  ...\n  "[wink]ってことで、これが{topic_name}の基本だし！もっと知りたかったら自分で勉強しなよ？"\n]\n【トークの最優先指示（重要）】\n1. お前は検索結果を無感情に読み上げるだけのAIではない！るりの強烈な主観、感情、オタク知識をたっぷり乗せて、リスナーの質問にドヤ顔で詳しく解説しながら、生配信で雑談しているように喋れ。\n2. 質問の解説・仕組み説明 of 比率を大幅に増やせ。単に検索結果を要約して『〜らしいよ』『〜だって』と伝聞だけで話し続けるのは【完全禁止】とする。{talk_turns}個のセリフのうち、前半から中盤（目安として最初の{half_turns}個のセリフ）は、質問対象の具体的な内容や仕組み、背景などをしっかりと掘り下げて解説・説明することに費やせ。\n3. 解説中も、るりのオタク気質とガチのテック知識を活かして、技術的な仕組みや用語をるりらしくタメ口で詳しく説明しろ。（例：「要するに〜ってことだし！」「裏でどんな処理が走ってるかって言うとね…」など）\n4. 前半から中盤の解説中（目安として最初の{half_turns}個のセリフ）は、脈絡のない自慢話や視聴者への直接の煽りは【一旦禁止】し、質問への真面目かつオタク的な解説に専念しろ。{half_turns + 1}個目のセリフ以降から、自慢話や煽りを解放してよいが、それらも質問テーマの文脈に関連付けた内容にしろ。\n5. {talk_turns}個のセリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは1文〜2文（50文字前後）でテンポよく途切れて話す前提にしろ。\n6. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回新しい情報やディテール、異なる視点からの解説を加えろ。\n7. 発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ（例: `[joy]`, `[jitome]`, `[angry]`, `[sad]` など）。文の途中に感情タグを入れるのは禁止する。'''
                topic_name = news_item.get('title', '今日のニュース')
                ruri_prompt = f'''今から渡す【ニュース】について、お前が1人で生配信の雑談（独り語り）をしているセリフを【必ず{talk_turns}個】作れ。\n【ニュース】\nタイトル: {news_item['title']}\n内容の概要: {news_item['body']}\n\n【出力フォーマット】\n必ず以下の形式の純粋なJSON配列（文字列のリスト）だけで出力しろ。余計な解説、挨拶、Markdownのコードブロック(```)の装飾は一切排除しろ。JSONパースエラーになるような文字は入れるな。絶対に「1個目のセリフ（ニュースの概要の紹介）」などの日本語の説明（プレースホルダー）をそのまま出力するな！\n[\n  "[joy]おっ、お前らよく来たじゃん！今日は「{topic_name}」について語るし！",\n  "[neutral]この「{topic_name}」に関するニュース、みんなはもうチェックした？",\n  ...\n  "[wink]ってことで、今回の「{topic_name}」についてはこんな感じだし！次は別の話題にいくね！"\n]\n【トークの最優先指示（重要）】\n1. お前はニュースを無感情に読み上げるニュースキャスターではない！るりの強烈な主観、感情、オタク知識をたっぷり乗せて、リスナーと生配信で雑談しているように喋れ。\n2. ニュースの解説・要点説明の比率を大幅に増やせ。ニュースを単に要約して『〜らしいよ』『〜だって』と伝聞だけで話し続けるのは【完全禁止】とする。{talk_turns}個のセリフのうち、前半から中盤（目安として最初の{half_turns}個のセリフ）は、ニュースの具体的な内容（bodyの詳細情報）、背景、技術的な仕組みや影響などをしっかりと掘り下げて解説・説明することに費やせ。その際も、るり自身のリアクションや驚きを織り交ぜろ。\n3. ニュースの解説中も、るりのオタク気質とガチのテック知識を活かして、技術的な仕組みや用語をるりらしくタメ口で詳しく説明しろ。（例：「要するに〜ってことだし！」「裏でどんな処理が走ってるかって言うとね…」など）\n4. 前半から中盤のニュース解説中（目安として最初の{half_turns}個のセリフ）は、脈絡のない自慢話（自分のサーバー自慢）や視聴者への直接の煽りは【一旦禁止】し、ニュース自体の解説・オタク知識の展開に専念しろ。{half_turns + 1}個目のセリフ以降から、自慢話や煽りを解放してよいが、それらもニュースの文脈に関連付けた内容にしろ。\n5. {talk_turns}個のセリフ全体で、ストーリーやトークの流れが起承転結で繋がるようにしろ。各セリフは1文〜2文（50文字前後）でテンポよく途切れて話す前提にしろ。\n6. セリフの間で同じ内容やキーワード、言い回しを何度も繰り返すのは【完全禁止】とする。毎回新しい情報やディテール、異なる視点からのオタク的な解説、または視聴者への新しいツッコミなどを展開して、話のバリエーションを豊かにしろ。'''
                payload = {
                    'model': MODEL_NAME,
                    'messages': [
                        {
                            'role': 'system',
                            'content': system_content },
                        {
                            'role': 'user',
                            'content': ruri_prompt }],
                    'stream': False,
                    'options': {
                        'temperature': 0.8,
                        'num_predict': 4096,
                        'repeat_penalty': 1.2 } }
                try:
                    signal.signal(signal.SIGINT, signal_handler)
                    
                    try:
                        res = requests.post(OLLAMA_API_URL, json = payload, timeout = 180)
                        raw_content = res.json()['message']['content'].strip()
                        talk_list = parse_json_array(raw_content)
                        if talk_list:
                            return talk_list
                        None(f'''[WARNING] JSONパース失敗。RAWレスポンス:\n{raw_content}''')
                        raise ValueError('生成された内容をJSON配列としてパースできませんでした。')
                        except Exception:
                            e = None
                            print(f'''[WARNING] 記憶の検索に失敗したし: {e}''')
                            e = None
                            del e
                            continue
                            e = None
                            del e
                        except Exception:
                            
                            try:
                                continue
                                
                                try:
                                    pass
                                except KeyboardInterrupt:
                                    print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                                    update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                                except Exception:
                                    pass

                                os._exit(0)
                                return None
                                except Exception:
                                    e = None
                                    print(f'''[ERROR] セリフの生成に失敗したし。デフォルトトーク（5セリフのみ）に切り替えるね: {e}''')
                                    if news_item.get('is_question'):
                                        user_name = news_item.get('user_name', 'リスナー')
                                        q_keyword = news_item.get('q_keyword', 'そのこと')
                                        del e
                                        return None
                                    del e
                                    return None
                                    None = 
                                    del e




        
        def extract_emotion(text):
            '''テキストから感情タグ [emotion] または 【emotion】 を抽出し、
    (emotion, clean_text) のタプルを返す。
    タグが複数ある場合は最初に見つかった有効なものを採用し、
    テキストからはすべてのタグと余分なカッコを除去する。
    '''
            if not text:
                return ('neutral', '')
            original_text = text.strip()
        # WARNING: Decompyle incomplete

        
        def analyze_emotion(text):
            '''テキストの内容から、るりちゃんの表情（emotion）を簡易的に判定する。
    戻り値: 登録されている感情キーのいずれか
    '''
            pass
        # WARNING: Decompyle incomplete

        
        def generate_comment_reply(user_name, user_comment):
            '''リスナーのコメントに対して、直前の一人語り・会話履歴を踏まえて返答を生成する'''
            pass
        # WARNING: Decompyle incomplete

        
        def generate_comment_reply_with_search(user_name, user_comment, keyword, search_results):
            '''質問に対して、ネットの検索結果を踏まえて返答を生成する'''
            print(f'''\n[🧠 質問返答を生成中...] {user_name} の質問: {keyword}''')
            system_prompt = config.get('system_prompt', '')
            few_shots = config.get('few_shots', '')
            reply_rule = f'''\n\n【対話＆質問回答時の最優先指示】\nリスナーの「{user_name}」から「{keyword}」について質問された。以下の【ネット検索結果】を参考にして、お前らしくタメ口で教えてやれ。\n【ネット検索結果】:\n{search_results}\n\n【重要】お前はテック系VTuberなので、もし技術用語やIT/PC関連の話題なら、知識自慢を交えながら詳しく説明してドヤ顔しろ。普通の話題なら友達のようにフランクに答えろ。\n【重要】毎回同じ『大容量メモリ』や『バグらない』という単語をロボットのように繰り返すのは禁止する。\n【重要】発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ。\n余計な前置きや説明は一切省き、感情タグから始まる会話の返答（タメ口で80文字〜120文字程度、最大3文以内）だけを出力しろ。'''
            system_content = f'''{system_prompt}\n\n【会話例と口調の参考にしろ】\n{few_shots}{reply_rule}'''
            messages = [
                {
                    'role': 'system',
                    'content': system_content }]
            messages.extend(chat_history)
            messages.append({
                'role': 'user',
                'content': f'''（リスナー「{user_name}」からの質問）\n{user_comment}''' })
            payload = {
                'model': MODEL_NAME,
                'messages': messages,
                'stream': False,
                'options': {
                    'temperature': 0.8,
                    'num_predict': 512 } }
            
            try:
                signal.signal(signal.SIGINT, signal_handler)
                
                try:
                    res = requests.post(OLLAMA_API_URL, json = payload, timeout = 30)
                    reply = res.json()['message']['content'].strip()
                    if reply.startswith('"') and reply.endswith('"'):
                        reply = reply[1:-1].strip()
                    return reply
                    except Exception:
                        
                        try:
                            continue
                            
                            try:
                                pass
                            except Exception:
                                e = None
                                print(f'''[ERROR] 質問回答の生成に失敗したし: {e}''')
                                del e
                                return None
                                None = 
                                del e





        
        def update_obs_overlay(mode, ruri_msg, topic_title, user_name, user_comment, voice_path, emotion = ('', '', '', None, 'neutral')):
            '''現在のるりちゃんの状態を軽量なJSONファイルに書き出す'''
            vts_config = config.get('vts', { })
            emotions_map = vts_config.get('emotions', { })
            expression_file = emotions_map.get(emotion)
        # WARNING: Decompyle incomplete

        
        def create_premium_overlay_html():
            '''起動時に一度だけ、対話モードに対応したプレミアム仕様の comment.html を自動生成する'''
            print('[🎨 OBS用プレミアム対話式オーバーレイ comment.html を生成中...]')
            vts_config = config.get('vts', { })
            vts_enabled = 'true' if vts_config.get('enabled', True) else 'false'
            vts_port = str(vts_config.get('port', 8001))
            vts_emotions = json.dumps(vts_config.get('emotions', { }), ensure_ascii = False)
            html_content = '<!DOCTYPE html>\n<html lang="ja">\n<head>\n    <meta charset="UTF-8">\n    <meta name="viewport" content="width=device-width, initial-scale=device-width">\n    <title>るりちゃん overlay</title>\n    <!-- Google Fontsの読み込み -->\n    <link rel="preconnect" href="https://fonts.googleapis.com">\n    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n    <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;700;900&family=Outfit:wght@400;700;900&display=swap" rel="stylesheet">\n    \n    <style>\n        :root {\n            --neon-pink: #ff007f;\n            --neon-blue: #00f0ff;\n            --cyber-yellow: #ffcc00;\n            --bg-dark: rgba(10, 10, 15, 0.82);\n            --border-glow: rgba(255, 0, 127, 0.4);\n        }\n\n        * {\n            box-sizing: border-box;\n        }\n\n        body {\n            background-color: rgba(0, 0, 0, 0) !important;\n            margin: 0;\n            padding: 20px;\n            font-family: \'Outfit\', \'Noto Sans JP\', sans-serif;\n            overflow: hidden;\n            display: flex;\n            align-items: flex-start;\n            justify-content: flex-start;\n            width: 100vw;\n            height: 100vh;\n        }\n\n        /* 共通の吹き出しカードスタイル */\n        .balloon-card {\n            background: linear-gradient(135deg, var(--bg-dark), rgba(15, 10, 25, 0.9));\n            border-radius: 12px;\n            padding: 16px 22px;\n            backdrop-filter: blur(10px);\n            -webkit-backdrop-filter: blur(10px);\n            border-top: 1px solid rgba(255, 255, 255, 0.05);\n            border-right: 1px solid rgba(255, 255, 255, 0.05);\n            border-bottom: 1px solid rgba(255, 255, 255, 0.05);\n            position: relative;\n            width: 100%;\n            max-width: 680px;\n            animation: appear 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;\n            z-index: 1;\n        }\n\n        @keyframes appear {\n            0% {\n                opacity: 0;\n                transform: translateY(12px) scale(0.97);\n            }\n            100% {\n                opacity: 1;\n                transform: translateY(0) scale(1);\n            }\n        }\n\n        /* 装飾的なサーバーグリッドライン（AIの居住地感） */\n        .balloon-card::before {\n            content: "";\n            position: absolute;\n            top: 0;\n            left: 0;\n            right: 0;\n            bottom: 0;\n            background-image: \n                linear-gradient(rgba(255, 255, 255, 0.02) 1px, transparent 1px),\n                linear-gradient(90deg, rgba(255, 255, 255, 0.02) 1px, transparent 1px);\n            background-size: 20px 20px;\n            border-radius: 12px;\n            pointer-events: none;\n            z-index: 0;\n        }\n\n        .inner-wrapper {\n            position: relative;\n            z-index: 2;\n        }\n\n        /* リスナーの吹き出し（ネオンブルー） */\n        .user-balloon {\n            border-left: 6px solid var(--neon-blue);\n            box-shadow: \n                0 4px 20px rgba(0, 0, 0, 0.4),\n                0 0 10px rgba(0, 240, 255, 0.2);\n            margin-bottom: 12px;\n            animation: user-appear 0.4s cubic-bezier(0.16, 1, 0.3, 1) both;\n        }\n\n        @keyframes user-appear {\n            0% {\n                opacity: 0;\n                transform: translateX(-15px) scale(0.98);\n            }\n            100% {\n                opacity: 1;\n                transform: translateX(0) scale(1);\n            }\n        }\n\n        .user-label {\n            color: var(--neon-blue);\n            font-size: 13px;\n            font-weight: 900;\n            letter-spacing: 1.5px;\n            margin-bottom: 4px;\n            text-shadow: 0 0 8px rgba(0, 240, 255, 0.4);\n            display: flex;\n            align-items: center;\n            gap: 6px;\n        }\n\n        .user-msg {\n            color: #ffffff;\n            font-size: 18px;\n            font-weight: 700;\n            line-height: 1.4;\n            text-shadow: 0 2px 4px rgba(0, 0, 0, 0.8);\n        }\n\n        /* るりちゃんの吹き出し（ネオンピンク） */\n        .ruri-balloon {\n            border-left: 6px solid var(--neon-pink);\n            box-shadow: \n                0 8px 32px rgba(0, 0, 0, 0.5),\n                0 0 15px var(--border-glow);\n        }\n\n        .ruri-label {\n            color: var(--neon-pink);\n            font-size: 14px;\n            font-weight: 900;\n            letter-spacing: 1.5px;\n            margin-bottom: 6px;\n            text-shadow: 0 0 8px rgba(255, 0, 127, 0.4);\n            display: flex;\n            align-items: center;\n            gap: 6px;\n        }\n\n        .ruri-label::after {\n            content: "";\n            height: 1px;\n            flex-grow: 1;\n            background: linear-gradient(90deg, rgba(255, 0, 127, 0.3), transparent);\n            margin-left: 10px;\n        }\n\n        .ruri-msg {\n            color: #ffffff;\n            font-size: 24px;\n            font-weight: 700;\n            line-height: 1.5;\n            text-shadow: \n                0 2px 4px rgba(0, 0, 0, 0.8),\n                0 0 1px rgba(255, 255, 255, 0.5);\n            transition: opacity 0.25s ease, transform 0.25s ease;\n        }\n\n        /* ラジオモード用 トークテーマ表示 */\n        .topic-badge {\n            background: rgba(255, 204, 0, 0.15);\n            color: var(--cyber-yellow);\n            border: 1px solid rgba(255, 204, 0, 0.3);\n            padding: 3px 9px;\n            border-radius: 20px;\n            font-size: 11px;\n            text-transform: uppercase;\n            letter-spacing: 1.5px;\n            font-weight: 900;\n            display: inline-block;\n            margin-bottom: 8px;\n        }\n\n        .topic-title {\n            color: #ffffff;\n            font-size: 16px;\n            font-weight: 700;\n            white-space: nowrap;\n            overflow: hidden;\n            text-overflow: ellipsis;\n            text-shadow: 0 2px 4px rgba(0, 0, 0, 0.5);\n            letter-spacing: 0.5px;\n            margin-bottom: 12px;\n            border-bottom: 1px solid rgba(255, 255, 255, 0.08);\n            padding-bottom: 6px;\n        }\n\n        /* アニメーション制御 */\n        .fade-out {\n            opacity: 0;\n            transform: translateY(-8px);\n        }\n\n        .fade-in {\n            opacity: 1;\n            transform: translateY(0);\n        }\n\n        /* 全体コンテナ */\n        #container {\n            width: 100%;\n            max-width: 680px;\n        }\n\n        /* 音声再生ロック解除ボタン */\n        #audio-unlock-btn {\n            position: fixed;\n            top: 20px;\n            right: 20px;\n            background: linear-gradient(135deg, var(--neon-pink), #9000ff);\n            color: #ffffff;\n            border: none;\n            padding: 10px 20px;\n            border-radius: 30px;\n            font-family: \'Outfit\', \'Noto Sans JP\', sans-serif;\n            font-weight: 900;\n            font-size: 14px;\n            cursor: pointer;\n            box-shadow: 0 0 15px rgba(255, 0, 127, 0.6);\n            transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);\n            z-index: 9999;\n            display: flex;\n            align-items: center;\n            gap: 8px;\n        }\n        #audio-unlock-btn:hover {\n            transform: scale(1.05);\n            box-shadow: 0 0 25px rgba(255, 0, 127, 0.9);\n        }\n        #audio-unlock-btn.unlocked {\n            opacity: 0;\n            pointer-events: none;\n            transform: translateY(-20px);\n        }\n    </style>\n</head>\n<body>\n    <button id="audio-unlock-btn" onclick="unlockAudio()">\n        🔊 音声の再生を開始 (音声読込)\n    </button>\n\n    <div id="container">\n        <!-- JavaScriptで動的生成されるエリア -->\n    </div>\n\n    <script>\n        // VTube Studio 連携設定\n        const vtsEnabled = __VTS_ENABLED__;\n        const vtsPort = __VTS_PORT__;\n        const vtsEmotionsMap = __VTS_EMOTIONS__;\n\n        let vtsWs = null;\n        let vtsToken = localStorage.getItem(\'ruri_vts_token\') || "";\n        let vtsAuthenticated = false;\n        let currentActiveExpression = "";\n        let currentEmotion = "neutral";\n\n        if (vtsEnabled) {\n            connectVTS();\n        }\n\n        function connectVTS() {\n            try {\n                vtsWs = new WebSocket(`ws://localhost:${vtsPort}`);\n                \n                vtsWs.onopen = () => {\n                    console.log("[VTS] WebSocket Connected");\n                    if (vtsToken) {\n                        authenticateVTS(vtsToken);\n                    } else {\n                        requestVTSToken();\n                    }\n                };\n                \n                vtsWs.onmessage = (event) => {\n                    const msg = JSON.parse(event.data);\n                    if (msg.messageType === "AuthenticationTokenResponse") {\n                        vtsToken = msg.data.authenticationToken;\n                        localStorage.setItem(\'ruri_vts_token\', vtsToken);\n                        console.log("[VTS] Token received and saved.");\n                        authenticateVTS(vtsToken);\n                    } else if (msg.messageType === "AuthenticationResponse") {\n                        if (msg.data.authenticated) {\n                            console.log("[VTS] Authenticated successfully!");\n                            vtsAuthenticated = true;\n                            if (currentEmotion !== "neutral") {\n                                setVTSExpression(currentEmotion);\n                            }\n                        } else {\n                            console.error("[VTS] Authentication failed:", msg.data.reason);\n                            localStorage.removeItem(\'ruri_vts_token\');\n                            vtsToken = "";\n                            vtsWs.close();\n                        }\n                    }\n                };\n                \n                vtsWs.onclose = () => {\n                    console.log("[VTS] WebSocket Closed. Reconnecting in 5 seconds...");\n                    vtsAuthenticated = false;\n                    setTimeout(connectVTS, 5000);\n                };\n\n                vtsWs.onerror = (err) => {\n                    console.error("[VTS] WebSocket Error:", err);\n                };\n            } catch (e) {\n                console.error("[VTS] Connection setup failed:", e);\n            }\n        }\n\n        function requestVTSToken() {\n            const req = {\n                "apiName": "VTubeStudioPublicAPI",\n                "apiVersion": "1.0",\n                "requestID": "TokenReq",\n                "messageType": "AuthenticationTokenRequest",\n                "data": {\n                    "pluginName": "Ruri AI VTuber",\n                    "pluginDeveloper": "Reppu"\n                }\n            };\n            vtsWs.send(JSON.stringify(req));\n        }\n\n        function authenticateVTS(token) {\n            const req = {\n                "apiName": "VTubeStudioPublicAPI",\n                "apiVersion": "1.0",\n                "requestID": "AuthReq",\n                "messageType": "AuthenticationRequest",\n                "data": {\n                    "pluginName": "Ruri AI VTuber",\n                    "pluginDeveloper": "Reppu",\n                    "authenticationToken": token\n                }\n            };\n            vtsWs.send(JSON.stringify(req));\n        }\n\n        function setVTSExpression(emotionOrFile) {\n            if (!vtsEnabled || !vtsAuthenticated || !vtsWs || vtsWs.readyState !== WebSocket.OPEN) return;\n            \n            // 旧互換として感情論理名からマップを引く。なければ直接ファイル名として扱う\n            const targetExpression = vtsEmotionsMap[emotionOrFile] || emotionOrFile || "";\n            \n            // 以前アクティブだった表情があれば、まずそれを確実に即時OFFにする\n            if (currentActiveExpression && currentActiveExpression !== targetExpression) {\n                sendExpressionActivation(currentActiveExpression, false);\n                console.log(`[VTS] Deactivated previous expression immediately: ${currentActiveExpression}`);\n            }\n            \n            // 安全策として、登録されている他の表情ファイルも、VTS APIのバッファ溢れ（一斉送信ドロップ）を防ぐためにディレイを設けて順次OFFにする\n            const uniqueExpressions = new Set(Object.values(vtsEmotionsMap));\n            let delay = 0;\n            for (const expr of uniqueExpressions) {\n                if (expr && expr !== targetExpression && expr !== currentActiveExpression) {\n                    setTimeout(() => {\n                        if (vtsWs && vtsWs.readyState === WebSocket.OPEN) {\n                            sendExpressionActivation(expr, false);\n                        }\n                    }, delay);\n                    delay += 25; // 25ms間隔で送信\n                }\n            }\n            \n            if (targetExpression) {\n                sendExpressionActivation(targetExpression, true);\n                currentActiveExpression = targetExpression;\n                console.log(`[VTS] Activated expression: ${targetExpression}`);\n            } else {\n                currentActiveExpression = "";\n                console.log(`[VTS] Cleared all expressions. Back to neutral.`);\n            }\n        }\n\n        function sendExpressionActivation(expressionFile, active) {\n            const req = {\n                "apiName": "VTubeStudioPublicAPI",\n                "apiVersion": "1.0",\n                "requestID": "ExprActReq",\n                "messageType": "ExpressionActivationRequest",\n                "data": {\n                    "expressionFile": expressionFile,\n                    "active": active\n                }\n            };\n            vtsWs.send(JSON.stringify(req));\n        }\n\n        let currentMode = "";\n        let currentTopic = "";\n        let currentUserComment = "";\n        let currentRuriMsg = "";\n        let currentVoiceId = "";\n        let voiceUnlocked = false;\n        let currentAudio = null;\n\n        const container = document.getElementById(\'container\');\n\n        function unlockAudio() {\n            voiceUnlocked = true;\n            try {\n                const dummyCtx = new (window.AudioContext || window.webkitAudioContext)();\n                dummyCtx.resume();\n            } catch (e) {}\n            \n            const btn = document.getElementById(\'audio-unlock-btn\');\n            btn.classList.add(\'unlocked\');\n            setTimeout(() => btn.remove(), 400);\n            console.log("Audio playback unlocked!");\n        }\n\n        function playVoice(base64Data) {\n            if (!voiceUnlocked) {\n                console.log("Audio not unlocked. Click the unlock button.");\n                return;\n            }\n            try {\n                if (currentAudio) {\n                    currentAudio.pause();\n                    currentAudio.src = "";\n                }\n                currentAudio = new Audio(base64Data);\n                currentAudio.play().catch(err => console.log("Playback blocked:", err));\n            } catch (e) {\n                console.error("Audio play failed:", e);\n            }\n        }\n\n        function updateContent() {\n            fetch(\'ruri_status.json\', { cache: \'no-store\' })\n                .then(response => {\n                    if (!response.ok) throw new Error(\'status read error\');\n                    return response.json();\n                })\n                .then(data => {\n                    let modeChanged = data.mode !== currentMode;\n                    let topicChanged = data.topic !== currentTopic;\n                    let commentChanged = data.user_comment !== currentUserComment;\n                    let msgChanged = data.ruri_msg !== currentRuriMsg;\n                    let voiceChanged = data.voice_data && data.voice_id && (data.voice_id !== currentVoiceId);\n                    let emotionChanged = (data.emotion !== undefined) && (data.emotion !== currentEmotion);\n\n                    if (emotionChanged) {\n                        currentEmotion = data.emotion;\n                        setVTSExpression(currentEmotion);\n                    }\n\n                    // モードの切り替え、または全体更新が必要な場合\n                    if (modeChanged || (data.mode === \'radio\' && topicChanged) || (data.mode === \'chat\' && commentChanged)) {\n                        currentMode = data.mode;\n                        currentTopic = data.topic;\n                        currentUserComment = data.user_comment;\n                        currentRuriMsg = data.ruri_msg;\n\n                        renderLayout(data);\n                        if (voiceChanged) {\n                            currentVoiceId = data.voice_id;\n                            playVoice(data.voice_data);\n                        }\n                    } else if (msgChanged) {\n                        currentRuriMsg = data.ruri_msg;\n                        const msgEl = document.getElementById(\'ruri-text-el\');\n                        if (msgEl) {\n                            msgEl.classList.add(\'fade-out\');\n                            setTimeout(() => {\n                                msgEl.textContent = currentRuriMsg;\n                                msgEl.classList.remove(\'fade-out\');\n                                msgEl.classList.add(\'fade-in\');\n                                if (voiceChanged) {\n                                    currentVoiceId = data.voice_id;\n                                    playVoice(data.voice_data);\n                                }\n                            }, 200);\n                        }\n                    } else if (voiceChanged) {\n                        currentVoiceId = data.voice_id;\n                        playVoice(data.voice_data);\n                    }\n                })\n                .catch(err => console.log(\'Error polling status:\', err));\n        }\n\n        function renderLayout(data) {\n            container.innerHTML = "";\n\n            if (data.mode === "chat") {\n                container.innerHTML = `\n                    <div class="balloon-card user-balloon">\n                        <div class="inner-wrapper">\n                            <div class="user-label">💬 ${data.user_name} のチャット</div>\n                            <div class="user-msg">${data.user_comment}</div>\n                        </div>\n                    </div>\n                    <div class="balloon-card ruri-balloon">\n                        <div class="inner-wrapper">\n                            <div class="ruri-label">🤖 ruri.sys [MAX_MEM]</div>\n                            <div class="ruri-msg" id="ruri-text-el">${data.ruri_msg}</div>\n                        </div>\n                    </div>\n                `;\n            } else {\n                container.innerHTML = `\n                    <div class="balloon-card ruri-balloon">\n                        <div class="inner-wrapper">\n                            <div class="topic-badge">Live Topic</div>\n                            <div class="topic-title">📢 ${data.topic}</div>\n                            <div class="ruri-label">🤖 ruri.sys [MAX_MEM]</div>\n                            <div class="ruri-msg" id="ruri-text-el">${data.ruri_msg}</div>\n                        </div>\n                    </div>\n                `;\n            }\n        }\n\n        setInterval(updateContent, 1000);\n        updateContent();\n    </script>\n</body>\n</html>\n'
            
            try:
                html_content = html_content.replace('__VTS_ENABLED__', vts_enabled)
                html_content = html_content.replace('__VTS_PORT__', vts_port)
                html_content = html_content.replace('__VTS_EMOTIONS__', vts_emotions)
                f = open('comment.html', 'w', encoding = 'utf-8')
                f.write(html_content)
                
                try:
                    None(None, None)
                    print('[✨] comment.html の作成に成功したし！')
                    return None
                    with None:
                        if not None:
                            pass
                    
                    try:
                        continue
                    except Exception:
                        e = None
                        print(f'''[ERROR] comment.html の作成に失敗したし: {e}''')
                        e = None
                        del e
                        return None
                        e = None
                        del e




        
        def check_and_fetch_comments():
            '''メインスレッドで安全にチャットを監視（またはモックコメントを生成）'''
            global last_mock_time, next_mock_delay
            if chat_obj == 'mock':
                now = time.time()
                if now - last_mock_time > next_mock_delay:
                    mock_comments = [
                        ('たろう', 'るりちゃんの趣味は何？'),
                        ('はなこ', '住んでるサーバーのスペック教えて！'),
                        ('テックオタク', '好きなAIモデルについて教えて'),
                        ('リスナーA', 'Linuxって何？'),
                        ('システム屋', '年齢について教えて')]
                    chosen = random.choice(mock_comments)
                    print(f'''\n[🔧 デバッグ割り込み受信] {chosen[0]}: {chosen[1]}''')
                    comment_queue.put(chosen)
                    last_mock_time = now
                    next_mock_delay = random.randint(45, 70)
                return None
        # WARNING: Decompyle incomplete

        
        def smart_delay(seconds):
            '''0.5秒ごとにYouTubeコメントの監視とスリープを行うスマート待機関数。
    コメントが届いた場合は即座に待機を切り上げる。'''
            
            try:
                signal.signal(signal.SIGINT, signal_handler)
                steps = int(seconds / 0.5)
                for _ in range(steps):
                    check_and_fetch_comments()
                    if not comment_queue.empty():
                        range(steps)
                        return True
                    time.sleep(0.5)
                return False
            except Exception:
                continue
                except KeyboardInterrupt:
                    print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                    update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                except Exception:
                    pass
                os._exit(0)
                continue
                except KeyboardInterrupt:
                    print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                    update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                except Exception:
                    pass
                os._exit(0)
                continue


        if __name__ == '__main__':
            signal.signal(signal.SIGINT, signal_handler)
            ruri_memory.init_db()
            print(f'''=== AI VTuber [{config['character']['name']}] 時事ネタ・無限独り語りラジオ ＋ YouTube割り込み対話モード起動 ===''')
            start_http_server()
            create_premium_overlay_html()
            update_obs_overlay(mode = 'radio', ruri_msg = 'システム起動中だし...', topic_title = '起動シーケンス')
            
            try:
                video_input = input('\nYouTubeライブ配信ID（または配信URL）を入力してください。\n（Enterを押すと、モックコメントがときどき割り込むテストデバッグモードになります）: ').strip()
                if video_input:
                    match = re.search('(?:v=|\\/)([a-zA-Z0-9_-]{11})', video_input)
                    if match:
                        video_id = match.group(1)
                    else:
                        video_id = video_input
                    print(f'''[📺 YouTubeチャット接続中...] 配信ID: {video_id} にメインスレッドから接続するし！''')
                    
                    try:
                        chat_obj = pytchat.create(video_id = video_id)
                        print('[✨] YouTubeチャットの接続に成功したし！')
                        
                        try:
                            pass
                        chat_obj = 'mock'
                        print('\n[INFO] 10秒に1回、ネットの最新ニュースについて勝手に喋り倒すよ。')
                        print('[INFO] リスナーのチャットコメントが届いた場合は、リアルタイムで割り込んで応答します！')
                        print('Ctrl+Cで終了。\n')
                        try:
                            signal.signal(signal.SIGINT, signal_handler)
                            
                            try:
                                next_news_item = None
                                
                                try:
                                    if next_news_item:
                                        news = next_news_item
                                        next_news_item = None
                                    else:
                                        print('\n[🧠 新しいトークテーマを探索＆生成中...]')
                                        update_obs_overlay(mode = 'radio', ruri_msg = '次は何について話そうかなー。面白いニュースがないか探し中だし！ちょっと待ってね！', topic_title = 'トークテーマ探し中...', emotion = 'question')
                                        news = get_trending_news()
                                    talk_list = generate_soliloquy_talk(news)
                                    print(f'''\n【🎙️ 時事ネタ雑談開始】 ニュース: {news['title']} (全 {len(talk_list)} トーク)''')
                                    interrupted = False
                                    topic_switched = False
                                    if chat_obj == 'mock':
                                        last_mock_time = time.time()
                                    for i, paragraph in enumerate(talk_list):
                                        print(f'''[DEBUG] Loop started: i={i}, queue_empty={comment_queue.empty()}, condition={i >= 2}''')
                                        comment_count = 0
                                        if i >= 2 and comment_queue.empty() and comment_count < 1:
                                            (user_name, user_comment) = comment_queue.get()
                                            comment_count += 1
                                            print(f'''\n[💥 割り込みコメント検知] {user_name}: {user_comment}''')
                                            comment_stripped = user_comment.strip()
                                            is_test_command = False
                                            target_emotion = None
                                            vts_config = config.get('vts', { })
                                            valid_emotions = list(vts_config.get('emotions', { }).keys())
                                            if comment_stripped.startswith('/test'):
                                                is_test_command = True
                                                parts = comment_stripped.split()
                                                target_emotion = parts[1] if len(parts) > 1 else 'list'
                                            elif comment_stripped.startswith('/'):
                                                possible_emotion = comment_stripped[1:].lower()
                                                if possible_emotion in valid_emotions:
                                                    is_test_command = True
                                                    target_emotion = possible_emotion
                                            if is_test_command:
                                                if target_emotion == 'neutral':
                                                    reply = '[neutral]表情をニュートラルに戻したし！すっきりしたね。'
                                                elif target_emotion in valid_emotions:
                                                    reply = f'''[{target_emotion}]テストだよ！今の感情表現は{target_emotion}だし！この表情はどうかな。'''
                                                elif target_emotion == 'list':
                                                    emotions_str = ', '.join(valid_emotions)
                                                    reply = f'''[joy]テスト用の感情キーの一覧は、{emotions_str} だよ！'''
                                                else:
                                                    reply = f'''[jitome]指定された「{target_emotion}」は登録されてないし！登録済みのキーを指定してね！'''
                                                (emotion, clean_reply) = extract_emotion(reply)
                                                print(f'''るり(感情テスト応答): {clean_reply} (Emotion: {emotion})''')
                                                wav_path = generate_voice_wav(clean_reply, emotion = emotion)
                                                update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, voice_path = wav_path, emotion = emotion)
                                                play_voice_wav(wav_path)
                                                duration = get_wav_duration(wav_path)
                                                pause_sec = config.get('voicevox', { }).get('pause_seconds', 1.5)
                                                total_wait = max(duration + pause_sec, 8)
                                                playback_steps = int((duration + 1.5) / 0.5)
                                                for _ in range(playback_steps):
                                                    time.sleep(0.5)
                                                remaining_wait = total_wait - playback_steps * 0.5
                                                if remaining_wait > 0:
                                                    smart_delay(remaining_wait)
                                                update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, emotion = 'neutral')
                                                interrupted = True
                                                continue
                                            url_pattern = '(https?://[^\\s]+)'
                                            url_match = re.search(url_pattern, user_comment)
                                            if url_match:
                                                url = url_match.group(1)
                                                print(f'''[🌐 URLトピック切り替え検知] 記事の読み込み中: {url}''')
                                                article = fetch_web_article(url)
                                                if article and article.get('safe', True):
                                                    announcement = f'''[joy]おっ、{user_name}が面白いURL送ってくれたじゃん！「{article['title']}」について、ボクの大容量メモリで雑談トピックを切り替えて解説しちゃうし！ちょっと待っててね！'''
                                                    (emotion, clean_reply) = extract_emotion(announcement)
                                                    print(f'''るり(トピック切り替え告知): {clean_reply} (Emotion: {emotion})''')
                                                    wav_path = generate_voice_wav(clean_reply, emotion = emotion)
                                                    update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, voice_path = wav_path, emotion = emotion)
                                                    play_voice_wav(wav_path)
                                                    duration = get_wav_duration(wav_path)
                                                    pause_sec = config.get('voicevox', { }).get('pause_seconds', 1.5)
                                                    total_wait = max(duration + pause_sec, 8)
                                                    playback_steps = int((duration + 1.5) / 0.5)
                                                    for _ in range(playback_steps):
                                                        time.sleep(0.5)
                                                    remaining_wait = total_wait - playback_steps * 0.5
                                                    if remaining_wait > 0:
                                                        time.sleep(remaining_wait)
                                                    update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, emotion = 'neutral')
                                                    next_news_item = article
                                                    topic_switched = True
                                                elif not article and article.get('safe', True):
                                                    reply = '[angry]ちょっと、そんな怪しいURL送ってこないでよね！ボクのクリーンなメモリがウイルス感染したらどうすんのさ！'
                                                else:
                                                    reply = f'''[jitome]{user_name}、そのURLから記事の中身が読み込めなかったし。どんな内容かお前代わりに説明して？'''
                                            else:
                                                (q_type, q_keyword) = check_for_question(user_comment)
                                                if q_keyword:
                                                    print(f'''[❓ 質問検知] キーワード: {q_keyword}''')
                                                    self_keywords = [
                                                        'スペック',
                                                        '年齢',
                                                        '趣味',
                                                        '好きなもの',
                                                        '嫌いなもの',
                                                        'サーバー',
                                                        '住んでる',
                                                        '住み着いた',
                                                        '自己紹介',
                                                        'るり',
                                                        'ruri',
                                                        '設定']
                                                    is_self_q = (lambda .0: pass# WARNING: Decompyle incomplete
)(self_keywords())
                                                    (emotion, clean_reply) = extract_emotion(announcement)
                                                    print(f'''るり(トピック切り替え告知): {clean_reply} (Emotion: {emotion})''')
                                                    wav_path = generate_voice_wav(clean_reply, emotion = emotion)
                                                    update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, voice_path = wav_path, emotion = emotion)
                                                    play_voice_wav(wav_path)
                                                    duration = get_wav_duration(wav_path)
                                                    pause_sec = config.get('voicevox', { }).get('pause_seconds', 1.5)
                                                    total_wait = max(duration + pause_sec, 8)
                                                    playback_steps = int((duration + 1.5) / 0.5)
                                                    for _ in range(playback_steps):
                                                        time.sleep(0.5)
                                                    remaining_wait = total_wait - playback_steps * 0.5
                                                    if remaining_wait > 0:
                                                        time.sleep(remaining_wait)
                                                    update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, emotion = 'neutral')
                                                    next_news_item = {
                                                        'title': f'''「{q_keyword}」についての質問''',
                                                        'body': search_results,
                                                        'is_question': True,
                                                        'question_text': user_comment,
                                                        'user_name': user_name,
                                                        'q_keyword': q_keyword }
                                                    topic_switched = True
                                                else:
                                                    reply = generate_comment_reply(user_name, user_comment)
                                                    if not topic_switched:
                                                        (emotion, clean_reply) = extract_emotion(reply)
                                                        print(f'''るり(対話応答): {clean_reply} (Emotion: {emotion})''')
                                                        wav_path = generate_voice_wav(clean_reply, emotion = emotion)
                                                        update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, voice_path = wav_path, emotion = emotion)
                                                        add_to_history('assistant', clean_reply)
                                                        ruri_memory.save_memory_async(user_name, user_comment, clean_reply)
                                                        interrupted = True
                                                        play_voice_wav(wav_path)
                                                        duration = get_wav_duration(wav_path)
                                                        pause_sec = config.get('voicevox', { }).get('pause_seconds', 1.5)
                                                        total_wait = max(duration + pause_sec, 8)
                                                        playback_steps = int((duration + 1.5) / 0.5)
                                                        for _ in range(playback_steps):
                                                            check_and_fetch_comments()
                                                            time.sleep(0.5)
                                                            
                                                            try:
                                                                continue
                                                                remaining_wait = total_wait - playback_steps * 0.5
                                                                if remaining_wait > 0:
                                                                    smart_delay(remaining_wait)
                                                                update_obs_overlay(mode = 'chat', ruri_msg = clean_reply, user_name = user_name, user_comment = user_comment, emotion = 'neutral')
                                                                if i >= 2 and comment_queue.empty() and comment_count < 1:
                                                                    continue
                                                                    
                                                                    try:
                                                                        if topic_switched:
                                                                            pass
                                                                        else:
                                                                            (emotion, clean_paragraph) = extract_emotion(paragraph)
                                                                            display_paragraph = clean_paragraph
                                                                            if interrupted:
                                                                                if i < 3 or clean_paragraph.startswith(('っていう', 'という', 'ていう', 'って', 'と、')):
                                                                                    display_paragraph = clean_paragraph
                                                                                else:
                                                                                    bridge = get_bridge_phrase()
                                                                                    display_paragraph = bridge + clean_paragraph
                                                                                interrupted = False
                                                                                print('\n[🔄 ニュース雑談へ復帰]')
                                                                            print(f'''[{i + 1}/{len(talk_list)}] るり(一人語り): {display_paragraph} (Emotion: {emotion})''')
                                                                            add_to_history('assistant', display_paragraph)
                                                                            wav_path = generate_voice_wav(display_paragraph, emotion = emotion)
                                                                            update_obs_overlay(mode = 'radio', ruri_msg = display_paragraph, topic_title = news['title'], voice_path = wav_path, emotion = emotion)
                                                                            play_voice_wav(wav_path)
                                                                            duration = get_wav_duration(wav_path)
                                                                            pause_sec = config.get('voicevox', { }).get('pause_seconds', 1.5)
                                                                            total_wait = max(duration + pause_sec, 8)
                                                                            playback_steps = int((duration + 1.5) / 0.5)
                                                                            for _ in range(playback_steps):
                                                                                check_and_fetch_comments()
                                                                                time.sleep(0.5)
                                                                                
                                                                                try:
                                                                                    continue
                                                                                    remaining_wait = total_wait - playback_steps * 0.5
                                                                                    if remaining_wait > 0:
                                                                                        smart_delay(remaining_wait)
                                                                                    update_obs_overlay(mode = 'radio', ruri_msg = display_paragraph, topic_title = news['title'], emotion = 'neutral')
                                                                                    continue
                                                                                    
                                                                                    try:
                                                                                        print('\n[INFO] 5分間のトーク枠が終了したし。次のニュースを探しにいくよ！\n')
                                                                                        
                                                                                        try:
                                                                                            time.sleep(2)
                                                                                            
                                                                                            try:
                                                                                                continue
                                                                                                return None
                                                                                                with None:
                                                                                                    if not None:
                                                                                                        pass
                                                                                                
                                                                                                try:
                                                                                                    continue
                                                                                                except Exception:
                                                                                                    e = None
                                                                                                    print(f'''Error loading config: {e}''')
                                                                                                    sys.exit(1)
                                                                                                    e = None
                                                                                                    del e
                                                                                                    continue
                                                                                                    e = None
                                                                                                    del e
                                                                                                    except Exception:
                                                                                                        conn_err = None
                                                                                                        print(f'''[ERROR] 接続に失敗したし。デバッグモードに切り替えるね: {conn_err}''')
                                                                                                        chat_obj = 'mock'
                                                                                                        
                                                                                                        try:
                                                                                                            conn_err = None
                                                                                                            del conn_err
                                                                                                            continue
                                                                                                            conn_err = None
                                                                                                            del conn_err
                                                                                                            
                                                                                                            try:
                                                                                                                except Exception:
                                                                                                                    
                                                                                                                    try:
                                                                                                                        continue
                                                                                                                        
                                                                                                                        try:
                                                                                                                            except KeyboardInterrupt:
                                                                                                                                print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                                                                                                                                update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                                                                                                                            except Exception:
                                                                                                                                pass
                                                                                                                            os._exit(0)
                                                                                                                            
                                                                                                                            try:
                                                                                                                                continue
                                                                                                                                
                                                                                                                                try:
                                                                                                                                    except KeyboardInterrupt:
                                                                                                                                        print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                                                                                                                                        update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                                                                                                                                    except Exception:
                                                                                                                                        pass
                                                                                                                                    os._exit(0)
                                                                                                                                    
                                                                                                                                    try:
                                                                                                                                        continue
                                                                                                                                        
                                                                                                                                        try:
                                                                                                                                            pass
                                                                                                                                        except KeyboardInterrupt:
                                                                                                                                            print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                                                                                                                                            update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                                                                                                                                        except Exception:
                                                                                                                                            pass

                                                                                                                                        os._exit(0)
                                                                                                                                        
                                                                                                                                        try:
                                                                                                                                            continue
                                                                                                                                            
                                                                                                                                            try:
                                                                                                                                                except KeyboardInterrupt:
                                                                                                                                                    print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                                                                                                                                                    os._exit(0)
                                                                                                                                                    
                                                                                                                                                    try:
                                                                                                                                                        continue
                                                                                                                                                        
                                                                                                                                                        try:
                                                                                                                                                            pass
                                                                                                                                                        except KeyboardInterrupt:
                                                                                                                                                            print('\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！')
                                                                                                                                                            update_obs_overlay(mode = 'radio', ruri_msg = '配信終了したし！お疲れ様ー！', topic_title = '配信終了')
                                                                                                                                                        except Exception:
                                                                                                                                                            pass

                                                                                                                                                        os._exit(0)
                                                                                                                                                        return None
























