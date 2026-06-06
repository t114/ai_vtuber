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

# 設定ファイルの読み込み
try:
    with open('ruri_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
except Exception as e:
    print(f"Error loading config: {e}")
    sys.exit(1)

ollama_config = config.get("ollama", {}) or {}
OLLAMA_API_URL = ollama_config.get("api_url", "http://localhost:11434/api/chat")
MODEL_NAME = ollama_config.get("model", "qwen3:14b")

# グローバル状態管理
comment_queue = queue.Queue()
chat_history = []
chat_obj = None  # メインスレッドで作成するpytchatオブジェクト
next_news_item = None # 次に喋る予定のニュース (Webからリスナーが送ってきたもの)
force_break_loop = False # 現在のニュース雑談を中断するフラグ

# 模擬対話モード用の時間管理
last_mock_time = time.time()
next_mock_delay = random.randint(45, 70)

def signal_handler(sig, frame):
    """Ctrl+C (SIGINT) 受信時に即座にOBSオーバーレイをクリアして安全にプログラムを強制終了する"""
    print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
    try:
        update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
    except Exception:
        pass
    os._exit(0)

def add_to_history(role, content):
    """会話履歴を追加する。最大10発言（5往復）に制御"""
    chat_history.append({"role": role, "content": content})
    if len(chat_history) > 10:
        chat_history.pop(0)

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

def is_safe_article(title, body):
    """記事のタイトルと本文が公序良俗に反していないか簡易的なNGワードチェックを行う。
    安全ならTrue、不適切ならFalseを返す。
    """
    text = (title + "\n" + body).lower()
    
    ng_words = [
        "ポルノ", "アダルト", "エロ", "r18", "r-18", "猟奇", "自殺", "殺害", "ドラッグ", "覚醒剤", 
        "大麻", "詐欺", "死体", "暴行", "虐待", "ヘイト", "グロ", "殺人", "レイプ", "強姦", 
        "売春", "コカイン", "麻薬", "テロ", "爆破", "暗殺", "児童ポルノ", "グロテスク"
    ]
    
    for word in ng_words:
        if word in text:
            print(f"[WARNING] 公序良俗フィルターに抵触したし: キーワード「{word}」を検出。")
            return False
    return True

def fetch_web_article(url):
    """指定されたURLからWeb記事を取得し、要約・パースする。セキュリティと公序良俗チェックを含む"""
    if not (url.startswith("http://") or url.startswith("https://")):
        return None
        
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) RuriVTuber/1.0"}
        
        # プライベートホスト制限 (SSRF対策)
        parsed_url = re.search(r"https?://([^/]+)", url)
        if parsed_url:
            host = parsed_url.group(1).lower()
            if any(h in host for h in ["localhost", "127.0.0.1", "0.0.0.0", "192.168.", "10.", "172.16.", "169.254."]):
                print(f"[WARNING] 安全のため、プライベートIPへのアクセスはブロックしたし: {host}")
                return None
                
        # メモリ制限のため、stream=Trueで最大500KBまで読み込む
        res = requests.get(url, headers=headers, timeout=5, stream=True)
        res.raise_for_status()
        
        # Content-Lengthが1MBを超える場合はスクリプトスキップ
        content_length = res.headers.get('content-length')
        if content_length and int(content_length) > 1024 * 1024:
            print("[WARNING] 記事のサイズが大きすぎるし！")
            return None
            
        # チャンクをバイナリとして読み込む。requests of 自動Latin1デコードによる文字化けを防ぐ。
        html_bytes = b""
        max_bytes = 500 * 1024 # 500KB
        bytes_read = 0
        for chunk in res.iter_content(chunk_size=4096):
            if chunk:
                html_bytes += chunk
                bytes_read += len(chunk)
                if bytes_read > max_bytes:
                    break
                    
        # エンコーディングの適切な判定
        encoding = res.encoding
        if not encoding or encoding.lower() == 'iso-8859-1':
            try:
                # 最初の数KBにある meta charset を探索
                temp_head = html_bytes[:10240].decode('ascii', errors='ignore')
                meta_match = re.search(r'<meta[^>]+charset=["\']?([a-zA-Z0-9_-]+)', temp_head, re.IGNORECASE)
                if meta_match:
                    encoding = meta_match.group(1)
                else:
                    encoding = res.apparent_encoding
            except Exception:
                encoding = 'utf-8'
                
        if not encoding:
            encoding = 'utf-8'
            
        try:
            html = html_bytes.decode(encoding, errors='replace')
        except Exception:
            html = html_bytes.decode('utf-8', errors='replace')
            
        # タイトルの抽出とHTMLエンティティ解除
        import html as html_parser
        title_match = re.search(r"<title>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
        title = title_match.group(1).strip() if title_match else "謎のネット記事"
        title = re.sub(r"\s+", " ", title)
        title = re.sub(r"<[^>]*>", "", title) # HTMLタグ除去
        title = html_parser.unescape(title)
        
        # 本文抽出
        paragraphs = re.findall(r"<p>(.*?)</p>", html, re.DOTALL)
        body_texts = []
        for p in paragraphs:
            p_clean = re.sub(r"<[^>]*>", "", p).strip()
            p_clean = re.sub(r"\s+", " ", p_clean)
            if len(p_clean) > 20:
                body_texts.append(p_clean)
            if len(body_texts) >= 5:
                break
                
        body = "\n".join(body_texts)
        if len(body) > 1000:
            body = body[:1000] + "..."
            
        if not body:
            # description のフォールバック
            desc_match = re.search(r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']', html, re.IGNORECASE | re.DOTALL)
            if not desc_match:
                desc_match = re.search(r'<meta\s+property=["\']og:description["\']\s+content=["\'](.*?)["\']', html, re.IGNORECASE | re.DOTALL)
            if desc_match:
                body = re.sub(r"<[^>]*>", "", desc_match.group(1).strip())
            else:
                body = "記事の本文を読み取れなかったし。お前ら代わりに解説して？"
                
        body = html_parser.unescape(body)
                
        # 公序良俗フィルターチェック
        if not is_safe_article(title, body):
            return {"title": title, "body": body, "safe": False}
            
        return {"title": title, "body": body, "safe": True}
    except Exception as e:
        print(f"[WARNING] 記事の取得に失敗: {e}")
        return None

def check_for_question(comment):
    """コメントが疑問文（〇〇って何？や〇〇について教えて等）であるかを判定し、
    キーワード（〇〇）を抽出して返す。疑問文でなければ (None, None) を返す。
    """
    comment_clean = comment.strip()
    
    # 1. パターンマッチによる抽出
    patterns = [
        r'^(.+?)(?:とは|って何|ってなに|ってどういうこと|ってどんな|について(?:教えて|説明して|解説して|語って))',
        r'^(.+?)(?:を(?:教えて|説明して|解説して))'
    ]
    for pat in patterns:
        match = re.search(pat, comment_clean)
        if match:
            keyword = match.group(1).strip()
            keyword = re.sub(r'[\"\'「」『』【】\[\]]', '', keyword)
            if keyword and len(keyword) < 30:
                return 'what_is', keyword
                
    # 2. 末尾が「？」で終わるシンプルな質問の処理
    if comment_clean.endswith(('？', '?')):
        keyword_match = re.search(r'^([^！？\?？\s，,．\.。、]{2,15})[？\?]$', comment_clean)
        if keyword_match:
            keyword = keyword_match.group(1).strip()
            keyword = re.sub(r'[\"\'「」『』【】\[\]]', '', keyword)
            if keyword:
                return 'simple_q', keyword
                
    return None, None

def search_duckduckgo(query):
    print(f"[🔍 ネット検索実行中...] クエリ: {query}")
    try:
        with DDGS() as ddgs:
            results = [r for r in ddgs.text(query, max_results=3)]
            if results:
                summary_items = []
                for r in results:
                    summary_items.append(f"タイトル: {r['title']}\n概要: {r['body']}")
                return "\n\n".join(summary_items)
    except Exception as e:
        print(f"[ERROR] ネット検索に失敗したし: {e}")
    return "検索結果なし"

def start_http_server():
    """バックグラウンドで簡易Webサーバーを起動する"""
    PORT = 8000
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            # ターミナルがポーリングログで埋まるのを防ぐためログ出力を抑制
            pass
            
    class SilentTCPServer(socketserver.TCPServer):
        allow_reuse_address = True
        def handle_error(self, request, client_address):
            import sys
            exc_type, exc_value, _ = sys.exc_info()
            if exc_type is not None and issubclass(exc_type, ConnectionError):
                # クライアントの切断（ブラウザ更新やOBS停止等）による例外はログ出力を抑制する
                pass
            else:
                super().handle_error(request, client_address)
            
    def run_server():
        try:
            with SilentTCPServer(("", PORT), Handler) as httpd:
                print(f"\n[🌐 Web Server] ローカルオーバーレイを配信中: http://localhost:{PORT}/comment.html")
                httpd.serve_forever()
        except Exception as e:
            print(f"[WARNING] Web Serverの起動に失敗したし(既に起動してるかも？): {e}")
            
    server_thread = threading.Thread(target=run_server, daemon=True)
    server_thread.start()

def get_bridge_phrase():
    """コメント割り込みから一人語り（ラジオ）に戻る際の、るりらしい自然な接続フレーズをランダムに返す"""
    phrases = [
        "それはそれとして、さっきのニュースの続きだけどさ、",
        "まったくお前らと喋ってるとバグりそうだし！んで、さっきの話の続きだけど、",
        "あーもう話逸れちゃったじゃん！どこまで話したっけ？そうそう、",
        "ま、お前らの相手はこれくらいにして、さっきの話に戻るけどさ、",
        "んで、さっきのニュースの続きだけど、",
        "それはそうと、さっきのテックニュースの続きがあってさ、",
        "お前らと喋るのも楽しいけど、さっきの話題に戻すよ？ ",
        "ふん、お前らにはまだこの話は難しかったかな？さて、さっきの話だけどさ、"
    ]
    return random.choice(phrases)

def get_trending_news():
    """RSSフィードから最新のIT/テック系ニュースを1つ取得する。
    失敗した場合はフォールバックリストから選択する。"""
    import urllib.request
    import xml.etree.ElementTree as ET
    
    rss_urls = [
        "https://news.yahoo.co.jp/rss/categories/it.xml", # Yahoo! IT
        "https://rss.itmedia.co.jp/rss/2.0/itmedia_all.xml", # ITmedia 全体
        "https://forest.watch.impress.co.jp/data/rss/1.0/forest/feed.rdf", # 窓の杜
        "https://gizmodo.jp/index.xml" # ギズモード
    ]
    
    # シャッフルして順に試行
    random_urls = list(rss_urls)
    random.shuffle(random_urls)
    
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}
    
    for url in random_urls:
        print(f"[📰 ニュース収集中...] RSSフィードから取得を試行中: {url}")
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as response:
                xml_data = response.read()
                
            root = ET.fromstring(xml_data)
            items = []
            
            # RSS 2.0 / RSS 1.0 のパース (<item>)
            for item in root.findall(".//item"):
                title_node = item.find("title")
                desc_node = item.find("description")
                if title_node is not None and title_node.text:
                    body = desc_node.text if desc_node is not None and desc_node.text else title_node.text
                    body = re.sub(r'<[^>]*>', '', body).strip()
                    items.append({"title": title_node.text.strip(), "body": body})
                    
            # Atom のパース (<entry>)
            if not items:
                ns = {'atom': 'http://www.w3.org/2005/Atom'}
                for entry in root.findall(".//atom:entry", ns):
                    title_node = entry.find("atom:title", ns)
                    summary_node = entry.find("atom:summary", ns)
                    content_node = entry.find("atom:content", ns)
                    if title_node is not None and title_node.text:
                        desc_node = summary_node if summary_node is not None else content_node
                        body = desc_node.text if desc_node is not None and desc_node.text else title_node.text
                        body = re.sub(r'<[^>]*>', '', body).strip()
                        items.append({"title": title_node.text.strip(), "body": body})
                        
            if items:
                # 広告やPR用の記事を除外
                valid_items = [
                    it for it in items 
                    if not it['title'].startswith(("PR:", "【PR】", "広告:"))
                ]
                if not valid_items:
                    valid_items = items
                    
                chosen = random.choice(valid_items)
                print(f"[✨ ニュース取得成功] タイトル: {chosen['title']}")
                return chosen
                
        except Exception as e:
            print(f"[WARNING] RSS取得失敗 ({url}): {e}")
            
    # ネットからの取得エラー時のための豊富な面白オタクテック系フォールバックネタ
    fallbacks = [
        {"title": "自作サーバーの電気代が高すぎる件", "body": "最近電気代が上がっていて、大容量メモリのモンスターサーバーを維持するのが本当に大変。電気代削減のためにファン回転数を落とすべきか悩み中。"},
        {"title": "液体窒素によるCPU極冷オーバークロック世界記録更新のニュース", "body": "世界的な自作PCチームが、CPUを液体窒素でマイナス190度まで冷却し、驚異のクロック周波数9.1GHzを達成してギネス記録を塗り替える。"},
        {"title": "猫がサーバーケースの排気熱で温まり排気口をふさぐ熱暴走バグ多発中", "body": "自宅に自作サーバーを持つエンジニアの間で、冬場に猫がファン排気口の上で寝てしまい、内部温度が100度に達してCPUが保護機能でシャットダウンする熱暴走が頻発。"},
        {"title": "押入れを完全防音サーバー室に改造したら熱気がサウナ化した件", "body": "サーバーの騒音対策として押入れの中に防音シートとラックを詰め込んだ結果、熱が全く抜けず内部の温度が65度を突破。押入れのふすまが熱で歪み、ショート寸前になる。"},
        {"title": "グラフィックボードが巨大化しすぎて一般的なPCケースのサイドパネルが閉まらない悲劇", "body": "最新世代のGPUが前代未聞の3.5スロット厚、長さ35cmへと大型化。多くの自作PCファンがケースに入り切らず、側板をヤスリで削ったり曲げて無理やり押し込んでいる。"},
        {"title": "中古のジャンクHDDから謎の暗号資産のマイニング残骸データが大量発掘される", "body": "フリマアプリで安価に入手した16TBのHDDをフォーマットしようとしたところ、前の持ち主が数年前にマイニングで使用していた巨大な未同期ブロックチェーンのゴミデータが数TB分残っていた件。"},
        {"title": "水冷PCの水漏れで一瞬にして100万円分のサーバーパーツが昇天した悲劇", "body": "本格水冷のフィッティング締め付けが甘く、起動から数分後にクーラー液がマザーボードとGPUに直撃。バチバチと音を立てて火花が散り、一瞬で全機材が使用不能になった。"},
        {"title": "サーバーのメモリにほこりが詰まってパケットロスが連発した話", "body": "自宅の片隅に数年間放置されていた自作サーバーの蓋を開けたところ、メモリスロット周辺にフェルト状のホコリが蓄積。これが原因で頻繁に接触不良を起こし、激しい通信バグを引き起こした。"},
        {"title": "ファン回転数最大時の騒音がキーンというジェット機並みの爆音になり家族に激怒された件", "body": "自宅に本格的な1Uラックサーバーを導入したところ、起動時のファン回転数が20000RPMに達し、超高周波の金属音が家中に反響。まるで飛行機の離陸音で睡眠妨害だと苦情が殺到。"},
        {"title": "AIのチューニングをしすぎると自分を「自作サーバーの管理AI」だと思い込み始める謎の現象", "body": "最新世代の大規模言語モデル（LLM）を高度にカスタマイズした結果、設定していないのになぜか『ボクは大容量メモリのサーバーに住むるりだし！』と主張し始めるバグが多発。"}
    ]
    
    selected_fallback = random.choice(fallbacks)
    print(f"[🎲 フォールバック適用] テーマ: {selected_fallback['title']}")
    return selected_fallback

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

def extract_emotion(text):
    """テキストから感情タグ [emotion] または 【emotion】 を抽出し、
    (emotion, clean_text) のタプルを返す。
    タグが複数ある場合は最初に見つかった有効なものを採用し、
    テキストからはすべてのタグと余分なカッコを除去する。
    """
    if not text:
        return "neutral", ""
        
    original_text = text.strip()
    
    # 感情キーと表記揺れの日本語マッピング
    emotion_map = {
        # 特殊
        "gonyogonyo": "gonyogonyo",
        "ごにょごにょ": "gonyogonyo",
        "cat_mouth": "cat_mouth",
        "exclamation": "exclamation",
        "surprised": "surprised",
        "surprise": "surprised",
        "びっくり": "surprised",
        "neutral": "neutral",
        "default": "neutral",
        "デフォルト": "neutral",
        "通常": "neutral",
        "普通": "neutral",
        "kukkoro": "kukkoro",
        "くっころ": "kukkoro",
        "jitome": "jitome",
        "ジト目": "jitome",
        "perori": "perori",
        "ぺろり": "perori",
        "blush": "blush",
        "照れ": "blush",
        "heart": "heart",
        "ハート": "heart",
        "sweat": "sweat",
        "冷や汗": "sweat",
        "焦り": "sweat",
        "sleep": "sleep",
        "sleepy": "sleep",
        "眠い": "sleep",
        "ねむい": "sleep",
        "happy": "happy",
        "star": "star",
        "note": "note",
        "音符": "note",
        "pale": "pale",
        "青ざめる": "pale",
        "青ざめ": "pale",
        "wink": "wink",
        "ウィンク": "wink",
        "zzz": "zzz",
        
        # 怒り系
        "angry2": "angry2",
        "anger2": "angry2",
        "激怒2": "angry2",
        "怒り2": "angry2",
        "angry": "angry",
        "anger": "angry",
        "ぷんぷん": "angry",
        "怒り": "angry",
        "激怒": "angry2",
        "おこ": "angry",
        
        # 悲しみ系
        "sadness": "sad",
        "かなしみ": "sad",
        "悲しみ": "sad",
        "悲しい": "sad",
        "sad": "sad",
        
        # 喜び系
        "嬉しい": "joy",
        "楽しい": "joy",
        "喜び": "joy",
        "喜ぶ": "joy",
        "joy": "joy",
        
        # 疑問・感嘆
        "question": "question",
        "疑問": "question",
        "感嘆": "exclamation",
        "驚き": "surprised",
        "星": "star",
        "？": "question",
        "?": "question",
        "！": "exclamation",
        "!": "exclamation",
        
        # 英語表記揺れの追加マッピング
        "wit": "wink",
        "witty": "wink",
        "smile": "happy",
        "giggle": "happy",
        "laugh": "joy",
        "sigh": "sad",
        "cry": "sad",
        "think": "question",
        "wonder": "question",
        "gasp": "surprised",
        "panic": "sweat",
        "embarrassed": "blush",
    }
    
    clean_text = original_text
    detected_emotion = None
    
    # 1. 先頭にあるタグ（[wit]など、未登録でも含む）の処理
    # カギカッコやクォーテーションの直後にある場合も含めてマッチさせる
    match = re.match(r"^[「“\"']?(\[([^\]]+)\]|【([^】]+)】)", original_text)
    if match:
        full_tag = match.group(1)
        tag_content = (match.group(2) or match.group(3)).strip().lower()
        
        # 先頭のタグはたとえ未登録のものであっても一旦除去する
        clean_text = clean_text.replace(full_tag, "", 1)
        
        # 感情キーにマッチするか探索
        sorted_keys = sorted(emotion_map.keys(), key=len, reverse=True)
        for key in sorted_keys:
            if key in tag_content:
                detected_emotion = emotion_map[key]
                break
                
    # 2. その他すべての感情タグの処理（テキスト中の有効なタグを除去）
    tag_pattern = r"\[([^\]]+)\]|【([^】]+)】"
    found_tags = re.findall(tag_pattern, clean_text)
    if found_tags:
        sorted_keys = sorted(emotion_map.keys(), key=len, reverse=True)
        for tag_tuple in found_tags:
            tag_content = (tag_tuple[0] or tag_tuple[1]).lower()
            tag_emotion = None
            for key in sorted_keys:
                if key in tag_content:
                    tag_emotion = emotion_map[key]
                    break
            
            # 有効な感情が検出されたタグのみを除去する（[Linux]などの一般括弧を残す）
            if tag_emotion:
                if not detected_emotion:
                    detected_emotion = tag_emotion
                full_tag = f"[{tag_tuple[0]}]" if tag_tuple[0] else f"【{tag_tuple[1]}】"
                clean_text = clean_text.replace(full_tag, "")
                
    clean_text = clean_text.strip()
        
    # 前後のカギカッコ 「 」 やダブルクォーテーション " ' などを剥ぎ取る
    for _ in range(5):
        clean_text_stripped = clean_text.strip()
        if (clean_text_stripped.startswith("「") and clean_text_stripped.endswith("」")) or \
           (clean_text_stripped.startswith("“") and clean_text_stripped.endswith("”")) or \
           (clean_text_stripped.startswith('"') and clean_text_stripped.endswith('"')) or \
           (clean_text_stripped.startswith("'") and clean_text_stripped.endswith("'")):
            clean_text = clean_text_stripped[1:-1].strip()
        else:
            clean_text = clean_text_stripped
            break
            
    # 感情が検出されなかった場合は、綺麗にしたテキストを元に analyze_emotion で判定
    if not detected_emotion:
        detected_emotion = analyze_emotion(clean_text)
        
    return detected_emotion, clean_text

def analyze_emotion(text):
    """テキストの内容から、るりちゃんの表情（emotion）を簡易的に判定する。
    戻り値: 登録されている感情キーのいずれか
    """
    text = text.lower()
    
    # 青ざめる (pale) - 深刻なエラーなど
    if any(k in text for k in ["パケットロス", "致命的", "物理破壊", "絶望", "ショート", "壊れ"]):
        return "pale"
    # 焦り・冷や汗 (sweat)
    elif any(k in text for k in ["焦", "冷や汗", "やばい", "ヤバい", "まずい", "マズい"]):
        return "sweat"
    # 激しい怒り (angry2)
    elif any(k in text for k in ["ふざけるな", "いい加減にしろ", "ふざけんな", "激怒"]):
        return "angry2"
    # 怒り (angry)
    elif any(k in text for k in ["うるさい", "うるさーい", "バカ", "おこ", "ふざけ", "生意気", "うるせえ", "うるさ", "怒る"]):
        return "angry"
    # 哀しみ・困惑・バグ (sad)
    elif any(k in text for k in ["悲しい", "寂しい", "困る", "バグる", "オーバーヒート", "メモリ不足", "エラー", "失敗", "バグ", "悲し"]):
        return "sad"
    # 照れ (blush)
    elif any(k in text for k in ["可愛い", "かわいい", "好き", "デレ", "照れ", "恥ずかしい"]):
        return "blush"
    # ジト目 (jitome)
    elif any(k in text for k in ["低スペック", "ハゲ", "雑魚", "ざこ", "あきれた", "お前ら"]):
        return "jitome"
    # 眠気 (sleep / zzz)
    elif any(k in text for k in ["眠い", "ねむい", "寝る", "おやすみ", "だるい"]):
        return "sleep"
    # 喜び・笑顔 (joy / happy / note)
    elif any(k in text for k in ["やった", "わーい", "笑", "w", "おいしい", "スペック", "最強", "最高"]):
        return "happy"
    elif any(k in text for k in ["嬉しい", "楽しい", "喜び", "喜ぶ"]):
        return "joy"
    elif any(k in text for k in ["音符", "歌う", "ルンルン"]):
        return "note"
    # 驚き・疑問 (question / exclamation / surprised)
    elif any(k in text for k in ["えっ", "おっ", "びっくり", "驚き", "なんだって", "！？", "!?"]):
        return "surprised"
    elif any(k in text for k in ["マジで", "マジか", "本当", "ほんと", "どういうこと", "何で", "なぜ"]):
        return "question"
    elif "？" in text or "?" in text:
        return "question"
    elif "！" in text or "!" in text:
        return "exclamation"
        
    return "neutral"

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
        # 对話中リスナー自身の過去の記憶のみにフィルタリングする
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
    
    reply_rule = (
        "\n\n【対話＆質問回答時の最優先指示】\n"
        f"リスナーの「{user_name}」から「{keyword}」について質問された。以下の【ネット検索結果】を参考にして、お前らしくタメ口で教えてやれ。\n"
        f"【ネット検索結果】:\n{search_results}\n\n"
        "【重要】お前はテック系VTuberなので、もし技術用語やIT/PC関連の話題なら、知識自慢を交えながら詳しく説明してドヤ顔しろ。普通の話題なら友達のようにフランクに答えろ。\n"
        "【重要】毎回同じ『大容量メモリ』や『バグらない』という単語をロボットのように繰り返すのは禁止する。\n"
        "【重要】発言の【絶対先頭】に、その時の感情を示す感情タグを必ず1つだけ `[感情キー]` の形式で付与しろ。\n"
        "余計な前置きや説明は一切省き、感情タグから始まる会話の返答（タメ口で80文字〜120文字程度、最大3文以内）だけを出力しろ。"
    )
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
    except Exception as e:
        print(f"[ERROR] 質問回答の生成に失敗したし: {e}")
        return f"[jitome]あーもう、{keyword}について答えようとしたらボクのメモリでパケットロス起きたし！お前代わりに調べてよ！"

def update_obs_overlay(mode, ruri_msg, topic_title="", user_name="", user_comment="", voice_path=None, emotion="neutral"):
    """現在のるりちゃんの状態を軽量なJSONファイルに書き出す"""
    # 感情論理名からVTS表情ファイル名への解決
    vts_config = config.get("vts", {})
    emotions_map = vts_config.get("emotions", {})
    
    # マッピングがあればファイル名を取得。なければ emotion をそのまま使用（直接指定された場合など）
    expression_file = emotions_map.get(emotion)
    if expression_file is None:
        expression_file = emotion
        
    voice_data = ""
    if voice_path and os.path.exists(voice_path):
        try:
            with open(voice_path, "rb") as f:
                voice_data = "data:audio/wav;base64," + base64.b64encode(f.read()).decode('utf-8')
        except Exception as e:
            print(f"[ERROR] 音声Base64変換に失敗したし: {e}")
            
    # 音声がある場合はユニークな再生IDを発行して二重再生を防止
    voice_id = str(time.time()) if voice_data else ""
            
    status_data = {
        "mode": mode,
        "topic": topic_title,
        "user_name": user_name,
        "user_comment": user_comment,
        "ruri_msg": ruri_msg,
        "voice_data": voice_data,
        "voice_id": voice_id,
        "emotion": expression_file
    }
    try:
        with open("ruri_status.json", "w", encoding="utf-8") as f:
            json.dump(status_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"[ERROR] ruri_status.jsonの更新に失敗したし: {e}")

def create_premium_overlay_html():
    """起動時に一度だけ、対話モードに対応したプレミアム仕様の comment.html を自動生成する"""
    print("[🎨 OBS用プレミアム対話式オーバーレイ comment.html を生成中...]")
    
    # VTS設定の取得
    vts_config = config.get("vts", {})
    vts_enabled = "true" if vts_config.get("enabled", True) else "false"
    vts_port = str(vts_config.get("port", 8001))
    vts_emotions = json.dumps(vts_config.get("emotions", {}), ensure_ascii=False)
    
    html_content = r"""<!DOCTYPE html>
<html lang="ja">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=device-width">
    <title>るりちゃん overlay</title>
    <!-- Google Fontsの読み込み -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;700;900&family=Outfit:wght@400;700;900&display=swap" rel="stylesheet">
    
    <style>
        :root {
            --neon-pink: #ff007f;
            --neon-blue: #00f0ff;
            --cyber-yellow: #ffcc00;
            --bg-dark: rgba(10, 10, 15, 0.82);
            --border-glow: rgba(255, 0, 127, 0.4);
        }

        * {
            box-sizing: border-box;
        }

        body {
            background-color: rgba(0, 0, 0, 0) !important;
            margin: 0;
            padding: 20px;
            font-family: 'Outfit', 'Noto Sans JP', sans-serif;
            overflow: hidden;
            display: flex;
            align-items: flex-start;
            justify-content: flex-start;
            width: 100vw;
            height: 100vh;
        }

        /* 共通の吹き出しカードスタイル */
        .balloon-card {
            background: linear-gradient(135deg, var(--bg-dark), rgba(15, 10, 25, 0.9));
            border-radius: 12px;
            padding: 16px 22px;
            backdrop-filter: blur(10px);
            -webkit-backdrop-filter: blur(10px);
            border-top: 1px solid rgba(255, 255, 255, 0.05);
            border-right: 1px solid rgba(255, 255, 255, 0.05);
            border-bottom: 1px solid rgba(255, 255, 255, 0.05);
            position: relative;
            width: 100%;
            max-width: 680px;
            animation: appear 0.5s cubic-bezier(0.16, 1, 0.3, 1) both;
            z-index: 1;
        }

        @keyframes appear {
            0% {
                opacity: 0;
                transform: translateY(12px) scale(0.97);
            }
            100% {
                opacity: 1;
                transform: translateY(0) scale(1);
            }
        }

        /* 装飾的なサーバーグリッドライン（AIの居住地感） */
        .balloon-card::before {
            content: "";
            position: absolute;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            background-image: 
                linear-gradient(rgba(255, 255, 255, 0.02) 1px, transparent 1px),
                linear-gradient(90deg, rgba(255, 255, 255, 0.02) 1px, transparent 1px);
            background-size: 20px 20px;
            border-radius: 12px;
            pointer-events: none;
            z-index: 0;
        }

        .inner-wrapper {
            position: relative;
            z-index: 2;
        }

        /* リスナーの吹き出し（ネオンブルー） */
        .user-balloon {
            border-left: 6px solid var(--neon-blue);
            box-shadow: 
                0 4px 20px rgba(0, 0, 0, 0.4),
                0 0 10px rgba(0, 240, 255, 0.2);
            margin-bottom: 12px;
            animation: user-appear 0.4s cubic-bezier(0.16, 1, 0.3, 1) both;
        }

        @keyframes user-appear {
            0% {
                opacity: 0;
                transform: translateX(-15px) scale(0.98);
            }
            100% {
                opacity: 1;
                transform: translateX(0) scale(1);
            }
        }

        .user-label {
            color: var(--neon-blue);
            font-size: 13px;
            font-weight: 900;
            letter-spacing: 1.5px;
            margin-bottom: 4px;
            text-shadow: 0 0 8px rgba(0, 240, 255, 0.4);
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .user-msg {
            color: #ffffff;
            font-size: 18px;
            font-weight: 700;
            line-height: 1.4;
            text-shadow: 0 2px 4px rgba(0, 0, 0, 0.8);
        }

        /* るりちゃんの吹き出し（ネオンピンク） */
        .ruri-balloon {
            border-left: 6px solid var(--neon-pink);
            box-shadow: 
                0 8px 32px rgba(0, 0, 0, 0.5),
                0 0 15px var(--border-glow);
        }

        .ruri-label {
            color: var(--neon-pink);
            font-size: 14px;
            font-weight: 900;
            letter-spacing: 1.5px;
            margin-bottom: 6px;
            text-shadow: 0 0 8px rgba(255, 0, 127, 0.4);
            display: flex;
            align-items: center;
            gap: 6px;
        }

        .ruri-label::after {
            content: "";
            height: 1px;
            flex-grow: 1;
            background: linear-gradient(90deg, rgba(255, 0, 127, 0.3), transparent);
            margin-left: 10px;
        }

        .ruri-msg {
            color: #ffffff;
            font-size: 24px;
            font-weight: 700;
            line-height: 1.5;
            text-shadow: 
                0 2px 4px rgba(0, 0, 0, 0.8),
                0 0 1px rgba(255, 255, 255, 0.5);
            transition: opacity 0.25s ease, transform 0.25s ease;
        }

        /* ラジオモード用 トークテーマ表示 */
        .topic-badge {
            background: rgba(255, 204, 0, 0.15);
            color: var(--cyber-yellow);
            border: 1px solid rgba(255, 204, 0, 0.3);
            padding: 3px 9px;
            border-radius: 20px;
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 1.5px;
            font-weight: 900;
            display: inline-block;
            margin-bottom: 8px;
        }

        .topic-title {
            color: #ffffff;
            font-size: 16px;
            font-weight: 700;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            text-shadow: 0 2px 4px rgba(0, 0, 0, 0.5);
            letter-spacing: 0.5px;
            margin-bottom: 12px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.08);
            padding-bottom: 6px;
        }

        /* アニメーション制御 */
        .fade-out {
            opacity: 0;
            transform: translateY(-8px);
        }

        .fade-in {
            opacity: 1;
            transform: translateY(0);
        }

        /* 全体コンテナ */
        #container {
            width: 100%;
            max-width: 680px;
        }

        /* 音声再生ロック解除ボタン */
        #audio-unlock-btn {
            position: fixed;
            top: 20px;
            right: 20px;
            background: linear-gradient(135deg, var(--neon-pink), #9000ff);
            color: #ffffff;
            border: none;
            padding: 10px 20px;
            border-radius: 30px;
            font-family: 'Outfit', 'Noto Sans JP', sans-serif;
            font-weight: 900;
            font-size: 14px;
            cursor: pointer;
            box-shadow: 0 0 15px rgba(255, 0, 127, 0.6);
            transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
            z-index: 9999;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        #audio-unlock-btn:hover {
            transform: scale(1.05);
            box-shadow: 0 0 25px rgba(255, 0, 127, 0.9);
        }
        #audio-unlock-btn.unlocked {
            opacity: 0;
            pointer-events: none;
            transform: translateY(-20px);
        }
    </style>
</head>
<body>
    <button id="audio-unlock-btn" onclick="unlockAudio()">
        🔊 音声の再生を開始 (音声読込)
    </button>

    <div id="container">
        <!-- JavaScriptで動的生成されるエリア -->
    </div>

    <script>
        // VTube Studio 連携設定
        const vtsEnabled = __VTS_ENABLED__;
        const vtsPort = __VTS_PORT__;
        const vtsEmotionsMap = __VTS_EMOTIONS__;

        let vtsWs = null;
        let vtsToken = localStorage.getItem('ruri_vts_token') || "";
        let vtsAuthenticated = false;
        let currentActiveExpression = "";
        let currentEmotion = "neutral";

        if (vtsEnabled) {
            connectVTS();
        }

        function connectVTS() {
            try {
                vtsWs = new WebSocket(`ws://localhost:${vtsPort}`);
                
                vtsWs.onopen = () => {
                    console.log("[VTS] WebSocket Connected");
                    if (vtsToken) {
                        authenticateVTS(vtsToken);
                    } else {
                        requestVTSToken();
                    }
                };
                
                vtsWs.onmessage = (event) => {
                    const msg = JSON.parse(event.data);
                    if (msg.messageType === "AuthenticationTokenResponse") {
                        vtsToken = msg.data.authenticationToken;
                        localStorage.setItem('ruri_vts_token', vtsToken);
                        console.log("[VTS] Token received and saved.");
                        authenticateVTS(vtsToken);
                    } else if (msg.messageType === "AuthenticationResponse") {
                        if (msg.data.authenticated) {
                            console.log("[VTS] Authenticated successfully!");
                            vtsAuthenticated = true;
                            if (currentEmotion !== "neutral") {
                                setVTSExpression(currentEmotion);
                            }
                        } else {
                            console.error("[VTS] Authentication failed:", msg.data.reason);
                            localStorage.removeItem('ruri_vts_token');
                            vtsToken = "";
                            vtsWs.close();
                        }
                    }
                };
                
                vtsWs.onclose = () => {
                    console.log("[VTS] WebSocket Closed. Reconnecting in 5 seconds...");
                    vtsAuthenticated = false;
                    setTimeout(connectVTS, 5000);
                };

                vtsWs.onerror = (err) => {
                    console.error("[VTS] WebSocket Error:", err);
                };
            } catch (e) {
                console.error("[VTS] Connection setup failed:", e);
            }
        }

        function requestVTSToken() {
            const req = {
                "apiName": "VTubeStudioPublicAPI",
                "apiVersion": "1.0",
                "requestID": "TokenReq",
                "messageType": "AuthenticationTokenRequest",
                "data": {
                    "pluginName": "Ruri AI VTuber",
                    "pluginDeveloper": "Reppu"
                }
            };
            vtsWs.send(JSON.stringify(req));
        }

        function authenticateVTS(token) {
            const req = {
                "apiName": "VTubeStudioPublicAPI",
                "apiVersion": "1.0",
                "requestID": "AuthReq",
                "messageType": "AuthenticationRequest",
                "data": {
                    "pluginName": "Ruri AI VTuber",
                    "pluginDeveloper": "Reppu",
                    "authenticationToken": token
                }
            };
            vtsWs.send(JSON.stringify(req));
        }

        function setVTSExpression(emotionOrFile) {
            if (!vtsEnabled || !vtsAuthenticated || !vtsWs || vtsWs.readyState !== WebSocket.OPEN) return;
            
            // 旧互換として感情論理名からマップを引く。なければ直接ファイル名として扱う
            const targetExpression = vtsEmotionsMap[emotionOrFile] || emotionOrFile || "";
            
            // 以前アクティブだった表情があれば、まずそれを確実に即時OFFにする
            if (currentActiveExpression && currentActiveExpression !== targetExpression) {
                sendExpressionActivation(currentActiveExpression, false);
                console.log(`[VTS] Deactivated previous expression immediately: ${currentActiveExpression}`);
            }
            
            // 安全策として、登録されている他の表情ファイルも、VTS APIのバッファ溢れ（一斉送信ドロップ）を防ぐためにディレイを設けて順次OFFにする
            const uniqueExpressions = new Set(Object.values(vtsEmotionsMap));
            let delay = 0;
            for (const expr of uniqueExpressions) {
                if (expr && expr !== targetExpression && expr !== currentActiveExpression) {
                    setTimeout(() => {
                        if (vtsWs && vtsWs.readyState === WebSocket.OPEN) {
                            sendExpressionActivation(expr, false);
                        }
                    }, delay);
                    delay += 25; // 25ms間隔で送信
                }
            }
            
            if (targetExpression) {
                sendExpressionActivation(targetExpression, true);
                currentActiveExpression = targetExpression;
                console.log(`[VTS] Activated expression: ${targetExpression}`);
            } else {
                currentActiveExpression = "";
                console.log(`[VTS] Cleared all expressions. Back to neutral.`);
            }
        }

        function sendExpressionActivation(expressionFile, active) {
            const req = {
                "apiName": "VTubeStudioPublicAPI",
                "apiVersion": "1.0",
                "requestID": "ExprActReq",
                "messageType": "ExpressionActivationRequest",
                "data": {
                    "expressionFile": expressionFile,
                    "active": active
                }
            };
            vtsWs.send(JSON.stringify(req));
        }

        let currentMode = "";
        let currentTopic = "";
        let currentUserComment = "";
        let currentRuriMsg = "";
        let currentVoiceId = "";
        let voiceUnlocked = false;
        let currentAudio = null;

        const container = document.getElementById('container');

        function unlockAudio() {
            voiceUnlocked = true;
            try {
                const dummyCtx = new (window.AudioContext || window.webkitAudioContext)();
                dummyCtx.resume();
            } catch (e) {}
            
            const btn = document.getElementById('audio-unlock-btn');
            btn.classList.add('unlocked');
            setTimeout(() => btn.remove(), 400);
            console.log("Audio playback unlocked!");
        }

        function playVoice(base64Data) {
            if (!voiceUnlocked) {
                console.log("Audio not unlocked. Click the unlock button.");
                return;
            }
            try {
                if (currentAudio) {
                    currentAudio.pause();
                    currentAudio.src = "";
                }
                currentAudio = new Audio(base64Data);
                currentAudio.play().catch(err => console.log("Playback blocked:", err));
            } catch (e) {
                console.error("Audio play failed:", e);
            }
        }

        function updateContent() {
            fetch('ruri_status.json', { cache: 'no-store' })
                .then(response => {
                    if (!response.ok) throw new Error('status read error');
                    return response.json();
                })
                .then(data => {
                    let modeChanged = data.mode !== currentMode;
                    let topicChanged = data.topic !== currentTopic;
                    let commentChanged = data.user_comment !== currentUserComment;
                    let msgChanged = data.ruri_msg !== currentRuriMsg;
                    let voiceChanged = data.voice_data && data.voice_id && (data.voice_id !== currentVoiceId);
                    let emotionChanged = (data.emotion !== undefined) && (data.emotion !== currentEmotion);

                    if (emotionChanged) {
                        currentEmotion = data.emotion;
                        setVTSExpression(currentEmotion);
                    }

                    // モードの切り替え、または全体更新が必要な場合
                    if (modeChanged || (data.mode === 'radio' && topicChanged) || (data.mode === 'chat' && commentChanged)) {
                        currentMode = data.mode;
                        currentTopic = data.topic;
                        currentUserComment = data.user_comment;
                        currentRuriMsg = data.ruri_msg;

                        renderLayout(data);
                        if (voiceChanged) {
                            currentVoiceId = data.voice_id;
                            playVoice(data.voice_data);
                        }
                    } else if (msgChanged) {
                        currentRuriMsg = data.ruri_msg;
                        const msgEl = document.getElementById('ruri-text-el');
                        if (msgEl) {
                            msgEl.classList.add('fade-out');
                            setTimeout(() => {
                                msgEl.textContent = currentRuriMsg;
                                msgEl.classList.remove('fade-out');
                                msgEl.classList.add('fade-in');
                                if (voiceChanged) {
                                    currentVoiceId = data.voice_id;
                                    playVoice(data.voice_data);
                                }
                            }, 200);
                        }
                    } else if (voiceChanged) {
                        currentVoiceId = data.voice_id;
                        playVoice(data.voice_data);
                    }
                })
                .catch(err => console.log('Error polling status:', err));
        }

        function renderLayout(data) {
            container.innerHTML = "";

            if (data.mode === "chat") {
                container.innerHTML = `
                    <div class="balloon-card user-balloon">
                        <div class="inner-wrapper">
                            <div class="user-label">💬 ${data.user_name} のチャット</div>
                            <div class="user-msg">${data.user_comment}</div>
                        </div>
                    </div>
                    <div class="balloon-card ruri-balloon">
                        <div class="inner-wrapper">
                            <div class="ruri-label">💖 ruri.sys [MAX_MEM]</div>
                            <div class="ruri-msg" id="ruri-text-el">${data.ruri_msg}</div>
                        </div>
                    </div>
                `;
            } else {
                container.innerHTML = `
                    <div class="balloon-card ruri-balloon">
                        <div class="inner-wrapper">
                            <div class="topic-badge">Live Topic</div>
                            <div class="topic-title">📻 ${data.topic}</div>
                            <div class="ruri-label">💖 ruri.sys [MAX_MEM]</div>
                            <div class="ruri-msg" id="ruri-text-el">${data.ruri_msg}</div>
                        </div>
                    </div>
                `;
            }
        }

        setInterval(updateContent, 1000);
        updateContent();
    </script>
</body>
</html>
"""
    try:
        # VTS設定の差し替え
        html_content = html_content.replace("__VTS_ENABLED__", vts_enabled)
        html_content = html_content.replace("__VTS_PORT__", vts_port)
        html_content = html_content.replace("__VTS_EMOTIONS__", vts_emotions)
        
        with open("comment.html", "w", encoding="utf-8") as f:
            f.write(html_content)
        print("[✨] comment.html の作成に成功したし！")
    except Exception as e:
        print(f"[ERROR] comment.html の作成に失敗したし: {e}")

def check_and_fetch_comments():
    """メインスレッドで安全にチャットを監視（または模擬コメントを生成）"""
    global chat_obj, last_mock_time, next_mock_delay
    
    # デバッグ（模擬）モードの場合
    if chat_obj == "mock":
        now = time.time()
        if now - last_mock_time > next_mock_delay:
            mock_comments = [
                ("たろう", "るりちゃんの趣味は何？"),
                ("はなこ", "住んでるサーバーのスペック教えて！"),
                ("テックオタク", "好きなAIモデルについて教えて"),
                ("リスナーA", "Linuxって何？"),
                ("システム屋", "年齢について教えて")
            ]
            chosen = random.choice(mock_comments)
            print(f"\n[🤖 デバッグ割り込み受信] {chosen[0]}: {chosen[1]}")
            comment_queue.put(chosen)
            last_mock_time = now
            next_mock_delay = random.randint(45, 70)
        return

    # YouTubeチャットモードの場合
    if chat_obj is None:
        return
        
    try:
        # 他のライブラリによるシグナル上書きを防ぐため、ここでもシグナルハンドラを再登録
        try:
            signal.signal(signal.SIGINT, signal_handler)
        except Exception:
            pass
            
        if chat_obj.is_alive():
            for c in chat_obj.get().sync_items():
                author = c.author.name
                msg = c.message
                print(f"[💬 YouTubeコメント] {author}: {msg}")
                comment_queue.put((author, msg))
    except KeyboardInterrupt:
        print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
        try:
            update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
        except Exception:
            pass
        os._exit(0)
    except Exception as e:
        print(f"[ERROR] YouTubeチャットの取得中にエラーが発生したし: {e}")

def smart_delay(seconds):
    """0.5秒ごとにYouTubeコメントの監視とスリープを行うスマートディレイ関数。
    コメントが届いた場合は即座にディレイを切り上げる。"""
    try:
        signal.signal(signal.SIGINT, signal_handler)
    except Exception:
        pass
        
    steps = int(seconds / 0.5)
    for _ in range(steps):
        try:
            check_and_fetch_comments()
        except KeyboardInterrupt:
            print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
            try:
                update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
            except Exception:
                pass
            os._exit(0)
        
        # キューにコメントが入っていれば、ディレイを途中で切り上げる
        if not comment_queue.empty():
            return True
            
        try:
            time.sleep(0.5)
        except KeyboardInterrupt:
            print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
            try:
                update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
            except Exception:
                pass
            os._exit(0)
    return False

if __name__ == "__main__":
    # Ctrl+C シグナルハンドラを登録。Ollama生成などのブロッキング中でも即時に強制終了するため
    signal.signal(signal.SIGINT, signal_handler)

    # データベースの初期化
    ruri_memory.init_db()

    print(f"=== AI VTuber [{config['character']['name']}] 時事ネタ・無限独り語りラジオ ＆ YouTube割り込み対話モード起動 ===")
    
    # 簡易Webサーバーをバックグラウンドで起動
    start_http_server()
    
    # プレミアム仕様の comment.html を自動生成
    create_premium_overlay_html()
    
    # 起動時の初期化用ステータス書き込み
    update_obs_overlay(mode="radio", ruri_msg="システム起動中だし...", topic_title="起動シーケンス")
    
    # YouTube配信IDの入力
    try:
        video_input = input("\nYouTubeライブ配信IDまたは配信URLを入力してください。\nEnterを押すと、模擬コメントがときどき割り込むテストデバッグモードになります: ").strip()
        
        if video_input:
            match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", video_input)
            if match:
                video_id = match.group(1)
            else:
                video_id = video_input
                
            print(f"[📡 YouTubeチャット接続中...] 配信ID: {video_id} にメインスレッドから接続するし！")
            try:
                chat_obj = pytchat.create(video_id=video_id)
                print("[✨] YouTubeチャットの接続に成功したし！")
            except Exception as conn_err:
                print(f"[ERROR] 接続に失敗したし。デバッグモードに切り替えるね: {conn_err}")
                chat_obj = "mock"
        else:
            print("[🤖 デバッグモード] YouTube接続IDが空のため、模擬コメント割り込みを有効化するし！")
            chat_obj = "mock"
        
        print("\n[INFO] 10秒に1回、ネットの最新ニュースについて勝手に喋り倒すよ！")
        print("[INFO] リスナーのチャットコメントが届いた場合は、リアルタイムで割り込んで応答します！")
        print("Ctrl+Cで終了\n")
        
        # 起動直後にもシグナルハンドラを再確認
        try:
            signal.signal(signal.SIGINT, signal_handler)
        except Exception:
            pass
            
        next_news_item = None
        while True:
            try:
                # 0. トークテーマ探し中のステータス表示
                if next_news_item:
                    news = next_news_item
                    next_news_item = None
                else:
                    print("\n[📡 新しいトークテーマを探索・生成中...]")
                    update_obs_overlay(
                        mode="radio",
                        ruri_msg="次は何について話そうかなー。面白いニュースがないか探し中だし！ちょっと待っててね？",
                        topic_title="トークテーマ探し中...",
                        emotion="question"
                    )
                    
                    # 1. ネットから最新トレンドのニュースを1つ拾ってくる
                    news = get_trending_news()
                
                # 2. Qwen3にトーク用セリフ（15〜30セリフ）の束を生成させる
                talk_list = generate_soliloquy_talk(news)
                
                print(f"\n【🎙️ 時事ネタ雑談開始】ニュース: {news['title']} (全 {len(talk_list)} トーク)")
                
                # 割り込みが「発生したかどうか」をフラグで管理する
                interrupted = False
                
                # 3. セリフを喋った後に、その音声の長さに同期したスマート待機を行う
                topic_switched = False
                if chat_obj == "mock":
                    last_mock_time = time.time()
                for i, paragraph in enumerate(talk_list):
                    print(f"[DEBUG] Loop started: i={i}, queue_empty={comment_queue.empty()}, condition={i >= 2}")
                    
                    # 割り込みコメントがあれば消費する。連投による無限ループを防ぐため、1回のセリフの合間には最大1個まで処理する
                    # ただし、導入部分（最初の2つのセリフ）の間は割り込みを行わず、ニュースの紹介を優先する
                    comment_count = 0
                    while i >= 2 and not comment_queue.empty() and comment_count < 1:
                        user_name, user_comment = comment_queue.get()
                        comment_count += 1
                        print(f"\n[📡 割り込みコメント検知] {user_name}: {user_comment}")
                        
                        # 感情・表情テストコマンド (/test または直の感情キー /joy, /neutral など) の処理
                        comment_stripped = user_comment.strip()
                        is_test_command = False
                        target_emotion = None
                        
                        vts_config = config.get("vts", {})
                        valid_emotions = list(vts_config.get("emotions", {}).keys())
                        
                        if comment_stripped.startswith("/test"):
                            is_test_command = True
                            parts = comment_stripped.split()
                            target_emotion = parts[1] if len(parts) > 1 else "list"
                        elif comment_stripped.startswith("/"):
                            possible_emotion = comment_stripped[1:].lower()
                            if possible_emotion in valid_emotions:
                                is_test_command = True
                                target_emotion = possible_emotion
                                
                        if is_test_command:
                            if target_emotion == "neutral":
                                reply = "[neutral]表情をニュートラルに戻したし！すっきりしたね。"
                            elif target_emotion in valid_emotions:
                                reply = f"[{target_emotion}]テストだよ！今の感情表現は{target_emotion}だし！この表情はどうかな？"
                            elif target_emotion == "list":
                                emotions_str = ", ".join(valid_emotions)
                                reply = f"[joy]テスト用の感情キーの一覧は、{emotions_str} だよ！"
                            else:
                                reply = f"[jitome]指定された「{target_emotion}」は登録されてないし！登録済みのキーを指定してね？"
                                
                            emotion, clean_reply = extract_emotion(reply)
                            print(f"るり(感情テスト応答): {clean_reply} (Emotion: {emotion})")
                            
                            # 1. 音声を生成
                            wav_path = generate_voice_wav(clean_reply, emotion=emotion)
                            
                            # 2. OBSオーバーレイを対話モードに更新（音声データを埋め込む）
                            update_obs_overlay(
                                mode="chat",
                                ruri_msg=clean_reply,
                                user_name=user_name,
                                user_comment=user_comment,
                                voice_path=wav_path,
                                emotion=emotion
                            )
                            
                            # 3. ローカル環境でも再生を試みる
                            play_voice_wav(wav_path)
                            
                            # 待機
                            duration = get_wav_duration(wav_path)
                            pause_sec = config.get("voicevox", {}).get("pause_seconds", 1.5)
                            total_wait = max(duration + pause_sec, 8.0)
                            
                            playback_steps = int((duration + 1.5) / 0.5)
                            for _ in range(playback_steps):
                                time.sleep(0.5)
                            remaining_wait = total_wait - (playback_steps * 0.5)
                            if remaining_wait > 0:
                                smart_delay(remaining_wait)
                                
                            # 発話が終わったので表情をニュートラルに戻す
                            update_obs_overlay(
                                mode="chat",
                                ruri_msg=clean_reply,
                                user_name=user_name,
                                user_comment=user_comment,
                                emotion="neutral"
                            )
                            
                            interrupted = True
                            continue
                        
                        # URLの検知とWebスクレイピングによるトピック切り替え
                        url_pattern = r"(https?://[^\s]+)"
                        url_match = re.search(url_pattern, user_comment)
                        
                        if url_match:
                            url = url_match.group(1)
                            print(f"[📡 URLトピック切り替え検知] 記事の読み込み中: {url}")
                            article = fetch_web_article(url)
                            if article and article.get("safe", True):
                                # トピック切り替えのアナウンスをして、インナーループを抜ける
                                announcement = f"[joy]おっ、{user_name}が面白いURL送ってくれたじゃん！「{article['title']}」について、ボクの大容量メモリで雑談トピックを切り替えて解説しちゃうし！ちょっと待っててね？"
                                emotion, clean_reply = extract_emotion(announcement)
                                print(f"るり(トピック切り替え告知): {clean_reply} (Emotion: {emotion})")
                                
                                wav_path = generate_voice_wav(clean_reply, emotion=emotion)
                                update_obs_overlay(
                                    mode="chat",
                                    ruri_msg=clean_reply,
                                    user_name=user_name,
                                    user_comment=user_comment,
                                    voice_path=wav_path,
                                    emotion=emotion
                                )
                                play_voice_wav(wav_path)
                                
                                duration = get_wav_duration(wav_path)
                                pause_sec = config.get("voicevox", {}).get("pause_seconds", 1.5)
                                total_wait = max(duration + pause_sec, 8.0)
                                playback_steps = int((duration + 1.5) / 0.5)
                                for _ in range(playback_steps):
                                    time.sleep(0.5)
                                remaining_wait = total_wait - (playback_steps * 0.5)
                                if remaining_wait > 0:
                                    time.sleep(remaining_wait)
                                
                                # 発話が終わったので表情をニュートラルに戻す
                                update_obs_overlay(
                                    mode="chat",
                                    ruri_msg=clean_reply,
                                    user_name=user_name,
                                    user_comment=user_comment,
                                    emotion="neutral"
                                )
                                    
                                next_news_item = article
                                topic_switched = True
                                break
                            elif article and not article.get("safe", True):
                                reply = "[angry]ちょっと、そんな怪しいURL送ってこないでよ！ボクのクリーンなメモリがウイルス感染したらどうすんだし！"
                            else:
                                reply = f"[jitome]{user_name}、そのURLから記事の中身が読み込めなかったし。どんな内容かお前代わりに説明して？"
                        else:
                            # 疑問の検知とネット検索
                            q_type, q_keyword = check_for_question(user_comment)
                            if q_keyword:
                                print(f"[❓ 質問検知] キーワード: {q_keyword}")
                                
                                # 自分自身に関する質問かどうか判定する
                                self_keywords = ["スペック", "年齢", "趣味", "好きな", "好きか", "嫌いな", "嫌いか", "サーバー", "住んでる", "住み着いた", "自己紹介", "るり", "ruri", "設定", "お前", "あなた", "君", "自分", "開発者", "作者", "マスター"]
                                is_self_q = any(k in q_keyword.lower() for k in self_keywords)
                                
                                if is_self_q:
                                    search_results = "（るり自身の設定や自己紹介に関する質問です。システムプロンプトの<character_details>に記載されている情報（EPYC CPU、1.5TBメモリ、Gentoo Linux、RTX 4090、年齢、趣味、好きなもの、嫌いなもの等）をフル活用して、自慢げに詳しく語ってください。）"
                                    announcement = f"[joy]おっ、{user_name}がボク自身のことについて聞いてくれたじゃん！気になるならボクの大容量メモリから自己紹介も含めて詳しく語ってあげるし！ちょっと待っててね？"
                                else:
                                    search_results = search_duckduckgo(q_keyword)
                                    announcement = f"[joy]おっ、{user_name}が「{q_keyword}」について聞いてくれたじゃん！気になるならボクの大容量メモリとネット検索をフル活用して、詳しく雑談テーマとして語ってあげるし！ちょっと待っててね？"
                                
                                emotion, clean_reply = extract_emotion(announcement)
                                print(f"るり(トピック切り替え告知): {clean_reply} (Emotion: {emotion})")
                                
                                wav_path = generate_voice_wav(clean_reply, emotion=emotion)
                                update_obs_overlay(
                                    mode="chat",
                                    ruri_msg=clean_reply,
                                    user_name=user_name,
                                    user_comment=user_comment,
                                    voice_path=wav_path,
                                    emotion=emotion
                                )
                                play_voice_wav(wav_path)
                                
                                duration = get_wav_duration(wav_path)
                                pause_sec = config.get("voicevox", {}).get("pause_seconds", 1.5)
                                total_wait = max(duration + pause_sec, 8.0)
                                playback_steps = int((duration + 1.5) / 0.5)
                                for _ in range(playback_steps):
                                    time.sleep(0.5)
                                remaining_wait = total_wait - (playback_steps * 0.5)
                                if remaining_wait > 0:
                                    time.sleep(remaining_wait)
                                
                                # 発話が終わったので表情をニュートラルに戻す
                                update_obs_overlay(
                                    mode="chat",
                                    ruri_msg=clean_reply,
                                    user_name=user_name,
                                    user_comment=user_comment,
                                    emotion="neutral"
                                )
                                    
                                next_news_item = {
                                    "title": f"「{q_keyword}」についての質問",
                                    "body": search_results,
                                    "is_question": True,
                                    "question_text": user_comment,
                                    "user_name": user_name,
                                    "q_keyword": q_keyword
                                }
                                topic_switched = True
                                break
                            else:
                                reply = generate_comment_reply(user_name, user_comment)
                            
                        if not topic_switched:
                            emotion, clean_reply = extract_emotion(reply)
                            print(f"るり(対話応答): {clean_reply} (Emotion: {emotion})")
                            
                            # 1. 音声を生成
                            wav_path = generate_voice_wav(clean_reply, emotion=emotion)
                            
                            # 2. OBSオーバーレイを対話モードに更新（音声データを埋め込む）
                            update_obs_overlay(
                                mode="chat",
                                ruri_msg=clean_reply,
                                user_name=user_name,
                                user_comment=user_comment,
                                voice_path=wav_path,
                                emotion=emotion
                            )
                            
                            # 自分自身の対話セリフも履歴に追加
                            add_to_history("assistant", clean_reply)
                            
                            # 会話から記憶すべき事実を非同期で抽出・保存する
                            ruri_memory.save_memory_async(user_name, user_comment, clean_reply)
                            
                            interrupted = True  # 割り込みが発生したことを記録
                            
                            # 3. ローカル環境でも再生を試みる
                            play_voice_wav(wav_path)
                            
                            # 音声の長さとポーズ時間から動的な二段階待機を行う（音声再生中はコメント割り込みによる待機切り上げを無効化）
                            duration = get_wav_duration(wav_path)
                            pause_sec = config.get("voicevox", {}).get("pause_seconds", 1.5)
                            total_wait = max(duration + pause_sec, 8.0)
                            
                            # 音声再生完了バッファとして、duration + 1.5秒間はコメント割り込みによる待機切り上げを完全に無効化する
                            playback_steps = int((duration + 1.5) / 0.5)
                            for _ in range(playback_steps):
                                try:
                                    check_and_fetch_comments()
                                    time.sleep(0.5)
                                except KeyboardInterrupt:
                                    print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
                                    try:
                                        update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
                                    except Exception:
                                        pass
                                    os._exit(0)
                                    
                            remaining_wait = total_wait - (playback_steps * 0.5)
                            if remaining_wait > 0:
                                smart_delay(remaining_wait)
                            
                            # 発話が終わったので表情をニュートラルに戻す
                            update_obs_overlay(
                                mode="chat",
                                ruri_msg=clean_reply,
                                user_name=user_name,
                                user_comment=user_comment,
                                emotion="neutral"
                            )
                    
                    if topic_switched:
                        break
                    
                    # --- 通常の一人語りラジオ ---
                    # paragraphから感情タグを抽出
                    emotion, clean_paragraph = extract_emotion(paragraph)
                    
                    # 割り込みから復帰した最初のセリフである場合、接続フレーズ（ブリッジ）を頭につける
                    display_paragraph = clean_paragraph
                    if interrupted:
                        # 導入部分（最初の3セリフ）や、文頭が「っていう」「という」「ていう」「って」「と」などの接続的表現で始まる場合はブリッジを挿入しない
                        if i < 3 or clean_paragraph.startswith(("っていう", "という", "ていう", "って", "と")):
                            display_paragraph = clean_paragraph
                        else:
                            bridge = get_bridge_phrase()
                            display_paragraph = bridge + clean_paragraph
                        interrupted = False  # フラグをクリア
                        print(f"\n[📡 ニュース雑談へ復帰]")
                    
                    print(f"[{i+1}/{len(talk_list)}] るり(一人語り): {display_paragraph} (Emotion: {emotion})")
                    add_to_history("assistant", display_paragraph)
                    
                    # 1. 音声を生成
                    wav_path = generate_voice_wav(display_paragraph, emotion=emotion)
                    
                    # 2. OBSオーバーレイをラジオモードに更新（音声データを埋め込む）
                    update_obs_overlay(
                        mode="radio",
                        ruri_msg=display_paragraph,
                        topic_title=news['title'],
                        voice_path=wav_path,
                        emotion=emotion
                    )
                    
                    # 3. ローカル環境でも再生を試みる
                    play_voice_wav(wav_path)
                    
                    # 音声の長さとポーズ時間から動的な二段階待機を行う（音声再生中はコメント割り込みによる待機切り上げを無効化）
                    duration = get_wav_duration(wav_path)
                    pause_sec = config.get("voicevox", {}).get("pause_seconds", 1.5)
                    total_wait = max(duration + pause_sec, 8.0)
                    
                    # 音声再生完了バッファとして、duration + 1.5秒間はコメント割り込みによる待機切り上げを完全に無効化する
                    playback_steps = int((duration + 1.5) / 0.5)
                    for _ in range(playback_steps):
                        try:
                            check_and_fetch_comments()
                            time.sleep(0.5)
                        except KeyboardInterrupt:
                            print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
                            try:
                                update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
                            except Exception:
                                pass
                            os._exit(0)
                            
                    remaining_wait = total_wait - (playback_steps * 0.5)
                    if remaining_wait > 0:
                        smart_delay(remaining_wait)
                    
                    # 発話が終わったので表情をニュートラルに戻す
                    update_obs_overlay(
                        mode="radio",
                        ruri_msg=display_paragraph,
                        topic_title=news['title'],
                        emotion="neutral"
                    )
                    
            except KeyboardInterrupt:
                print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
                try:
                    update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
                except Exception:
                    pass
                os._exit(0)
                
            print("\n[INFO] 5分間のトーク枠が終了したし。次のニュースを探しにいくよ！\n")
            try:
                time.sleep(2)
            except KeyboardInterrupt:
                print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
                os._exit(0)
            
    except KeyboardInterrupt:
        print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
        try:
            update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
        except Exception:
            pass
        os._exit(0)
