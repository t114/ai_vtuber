import sqlite3
import json
import requests
import time
import threading
import yaml

# 設定ファイルの読み込み
try:
    with open('ruri_config.yaml', 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
except Exception:
    config = {}

ollama_config = config.get("ollama", {}) or {}
OLLAMA_CHAT_URL = ollama_config.get("api_url", "http://localhost:11434/api/chat")
OLLAMA_EMBED_URL = OLLAMA_CHAT_URL.replace("/api/chat", "/api/embed")
MODEL_NAME = ollama_config.get("model", "qwen3:14b")

def init_db():
    """データベースとテーブルの初期化"""
    try:
        conn = sqlite3.connect("ruri_memory.db")
        cursor = conn.cursor()
        
        # memories テーブルの作成
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_name TEXT,
            content TEXT,
            embedding TEXT,
            emotion TEXT,
            importance REAL,
            created_at REAL,
            last_accessed REAL,
            access_count INTEGER DEFAULT 0,
            category TEXT DEFAULT 'episodic'
        )
        """)
        
        # category カラムの追加（既存データベース of マイグレーション用）
        try:
            cursor.execute("ALTER TABLE memories ADD COLUMN category TEXT DEFAULT 'episodic'")
        except sqlite3.OperationalError:
            pass
            
        # memory_links テーブルの作成
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS memory_links (
            source_id INTEGER,
            target_id INTEGER,
            similarity REAL,
            PRIMARY KEY (source_id, target_id)
        )
        """)
        
        # user_activities テーブルの作成（初見判定用）
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS user_activities (
            user_name TEXT PRIMARY KEY,
            first_seen REAL,
            last_seen REAL,
            prev_seen REAL,
            message_count INTEGER DEFAULT 1,
            last_message TEXT,
            prev_message TEXT
        )
        """)
        
        conn.commit()
        conn.close()
        print("[💾 データベース] ruri_memory.db の初期化に成功したし！")
    except Exception as e:
        print(f"[ERROR] データベースの初期化に失敗したし: {e}")

def get_ollama_embedding(text):
    """Ollamaの /api/embed を呼び出してL2正規化ベクトルを取得する"""
    try:
        payload = {
            "model": MODEL_NAME,
            "input": text
        }
        res = requests.post(OLLAMA_EMBED_URL, json=payload, timeout=15)
        res.raise_for_status()
        data = res.json()
        embeddings = data.get("embeddings")
        if embeddings and len(embeddings) > 0:
            return embeddings[0]
    except Exception as e:
        print(f"[WARNING] 埋め込みベクトルの生成に失敗したし: {e}")
    return None

def cosine_similarity(vec1, vec2):
    """L2正規化ベクトル同士のコサイン類似度（ドット積）を計算"""
    if not vec1 or not vec2 or len(vec1) != len(vec2):
        return 0.0
    return sum(a * b for a, b in zip(vec1, vec2))

def search_memories(user_name, query_text, limit=3):
    """
    クエリテキストとセマンティックに類似する過去の記憶を検索する。
    発言ユーザー名の一致、新しさ（Freshness）、想起回数を考慮したスコアリングを行う。
    """
    query_vector = get_ollama_embedding(query_text)
    if not query_vector:
        return []

    try:
        conn = sqlite3.connect("ruri_memory.db")
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM memories")
        rows = cursor.fetchall()
        conn.close()
    except Exception as e:
        print(f"[ERROR] 記憶の検索中にデータベース読み込み失敗: {e}")
        return []

    scored_memories = []
    now = time.time()

    for row in rows:
        try:
            mem_vector = json.loads(row["embedding"])
        except Exception:
            continue

        # コサイン類似度計算
        similarity = cosine_similarity(query_vector, mem_vector)

        # 時間減衰（半減期14日）
        days_elapsed = (now - row["created_at"]) / 86400.0
        freshness = (2.0 ** (-days_elapsed / 14.0)) * 0.3 + 0.7  # 0.7〜1.0

        # 特定ユーザーに対する一致ボーナス
        user_boost = 1.35 if row["user_name"] == user_name else 1.0

        # アクセス頻度（想起されやすさ）のボーナス
        freq_boost = min(1.2, 1.0 + row["access_count"] * 0.03)

        # 総合スコア
        score = similarity * freshness * user_boost * freq_boost

        # コサイン類似度が一定以上（例えば0.35以上）のもののみ有効とする
        if similarity >= 0.35:
            scored_memories.append((row, score))

    # スコア順にソートして上位limit件を取得
    scored_memories.sort(key=lambda x: x[1], reverse=True)
    top_results = scored_memories[:limit]

    # 想起された記憶の統計情報を更新
    if top_results:
        try:
            conn = sqlite3.connect("ruri_memory.db")
            cursor = conn.cursor()
            for row, _ in top_results:
                cursor.execute(
                    "UPDATE memories SET last_accessed = ?, access_count = access_count + 1 WHERE id = ?",
                    (now, row["id"])
                )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"[WARNING] 記憶のアクセス統計の更新に失敗したし: {e}")

    # 呼び出し元が扱いやすい辞書のリストとして返す
    return [dict(row) for row, _ in top_results]

def save_memory_worker(user_name, user_comment, ruri_response):
    """
    バックグラウンドスレッドで実行される事実抽出および保存ワーカー。
    会話から覚えるべき事実があれば抽出し、SQLiteに保存する。
    """
    extract_prompt = (
        "お前はAI VTuber「るり」の記憶整理システム（Backman）だ。直前の会話から、「リスナー自身（コメント主）に関する客観的な事実や重要な情報、状況、予定、好み」のみを1点だけ、日本語で簡潔に抽出してください。\n\n"
        "【重要ルール】\n"
        "1. リスナー自身についての事実（例：「自作PCを組み立てる予定」「最近PCが重い」「将来AI開発をしたい」など）のみを抽出してください。\n"
        "2. AI「るり」自身に関する情報（るりが住んでいるサーバーのスペック、るりの趣味、るりのおすすめ品、るり自身の状態など）は、絶対に抽出しないでください（るり側の情報はリスナーの事実ではありません）。\n"
        "3. リスナーの質問や単なる挨拶など、新しい事実情報が抽出できない場合は、必ず「NONE」と出力してください。\n\n"
        "【出力フォーマット】\n"
        "- 抽出できるリスナーの事実がある場合： [抽出した簡潔な事実のみを出力]\n"
        "- 事実がない場合： NONE\n\n"
        "【出力例】\n"
        "会話例1:\n"
        "【リスナー】: はなこ\n"
        "【コメント】: 住んでるサーバーのスペック教えて！\n"
        "【るりの返答】: ボクの住むサーバーはCPUがAMD EPYC 9654で96コア192スレッドだよ！\n"
        "出力: NONE\n\n"
        "会話例2:\n"
        "【リスナー】: システム屋\n"
        "【コメント】: 今度自作PC用に液体窒素買ってみる予定\n"
        "【るりの返答】: お、極冷オーバークロックに挑戦するわけ？やるじゃん！\n"
        "出力: 自作PC用に液体窒素を購入する予定がある\n\n"
        "会話例3:\n"
        "【リスナー】: たろう\n"
        "【コメント】: おすすめのラーメン屋ある？\n"
        "【るりの返答】: ラーメンなら「ラーメン二郎」が最強じゃん！\n"
        "出力: NONE\n\n"
        "会話例4:\n"
        "【リスナー】: 花子\n"
        "【コメント】: 最近パソコンの動作が重いんだよね。\n"
        "【るりの返答】: メモリ不足じゃない？ボクは1.5TBもあるからサクサクだけどね。\n"
        "出力: パソコンの動作が重いと感じている\n\n"
        "余計な説明や前置き、解説、「出力: 」などのプレフィックスは一切出力せず、結果（NONE または 事実そのもの）のみを一行で出力してください。"
    )

    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": extract_prompt},
            {"role": "user", "content": f"【リスナー】: {user_name}\n【コメント】: {user_comment}\n【るりの返答】: {ruri_response}"}
        ],
        "stream": False,
        "options": {
            "temperature": 0.0,
            "num_predict": 100
        }
    }

    try:
        res = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=25)
        res.raise_for_status()
        reply = res.json()['message']['content'].strip()

        # NONE でなく、抽出された事実がある場合のみ保存
        if reply and "NONE" not in reply.upper() and len(reply) > 5:
            # 前後の余分な引用符などを除去
            fact = reply.strip('"').strip("'").strip()
            
            # もしモデルが間違えてプレフィックスを出力した場合は自動でトリミングする
            prefixes_to_strip = [
                "事実:", "事実：", 
                f"ユーザー名: {user_name}、事実: ", f"ユーザー名:{user_name}、事実: ",
                f"ユーザー名: {user_name}、", f"ユーザー名:{user_name}、",
                f"ユーザー名: {user_name}, ", f"ユーザー名:{user_name},",
                "ユーザー名: はなこ、事実: ", "ユーザー名: はなこ、",
                "ユーザー名はなこは、", "ユーザー名はなこ、"
            ]
            for prefix in prefixes_to_strip:
                if fact.startswith(prefix):
                    fact = fact[len(prefix):].strip()
            
            # 不要な語尾やピリオド等の整形
            fact = fact.rstrip("。").strip()

            print(f"\n[🧠 記憶整理] {user_name} について新しい事実を覚えたし: 「{fact}」")
            
            # ベクトル生成
            vector = get_ollama_embedding(fact)
            if vector:
                now = time.time()
                conn = sqlite3.connect("ruri_memory.db")
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO memories (user_name, content, embedding, emotion, importance, created_at, last_accessed) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (user_name, fact, json.dumps(vector), "neutral", 0.5, now, now)
                )
                conn.commit()
                conn.close()
        
    except Exception as e:
        print(f"[WARNING] 記憶の自動整理に失敗したし: {e}")

def save_memory_async(user_name, user_comment, ruri_response):
    """非同期で記憶の自動整理スレッドを開始する"""
    t = threading.Thread(
        target=save_memory_worker,
        args=(user_name, user_comment, ruri_response),
        daemon=True
    )
    t.start()

def get_user_any_fact(user_name):
    """データベースから該当ユーザーの最も新しい事実を1件直接取得する。存在しない場合は None を返す。"""
    try:
        conn = sqlite3.connect("ruri_memory.db")
        cursor = conn.cursor()
        cursor.execute("SELECT content FROM memories WHERE user_name = ? ORDER BY created_at DESC LIMIT 1", (user_name,))
        row = cursor.fetchone()
        conn.close()
        if row:
            return row[0]
    except Exception as e:
        print(f"[WARNING] ユーザーの過去記憶の直接取得に失敗したし: {e}")
    return None

def record_user_activity(user_name, message):
    """ユーザーの発言を記録し、発言回数や最終発言日時を更新する"""
    try:
        now = time.time()
        conn = sqlite3.connect("ruri_memory.db")
        cursor = conn.cursor()
        
        # 既存レコードがあるか確認
        cursor.execute("SELECT message_count, last_seen, last_message FROM user_activities WHERE user_name = ?", (user_name,))
        row = cursor.fetchone()
        
        if row:
            # 更新
            count = row[0] + 1
            prev_seen = row[1]
            prev_message = row[2]
            cursor.execute("""
                UPDATE user_activities 
                SET last_seen = ?, prev_seen = ?, message_count = ?, last_message = ?, prev_message = ? 
                WHERE user_name = ?
            """, (now, prev_seen, count, message, prev_message, user_name))
        else:
            # 新規追加（初めての発言）
            cursor.execute("""
                INSERT INTO user_activities (user_name, first_seen, last_seen, prev_seen, message_count, last_message, prev_message)
                VALUES (?, ?, ?, ?, 1, ?, ?)
            """, (user_name, now, now, now, message, ""))
            
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[WARNING] ユーザー活動の記録に失敗したし: {e}")

def get_user_activity(user_name):
    """ユーザーの活動情報を取得する。存在しない場合は None を返す。"""
    try:
        conn = sqlite3.connect("ruri_memory.db")
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM user_activities WHERE user_name = ?", (user_name,))
        row = cursor.fetchone()
        conn.close()
        if row:
            return dict(row)
    except Exception as e:
        print(f"[WARNING] ユーザー活動情報の取得に失敗したし: {e}")
    return None
