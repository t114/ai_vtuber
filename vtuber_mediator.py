import sys
import re
import time
import random
import signal
import threading
import pytchat
import os

# データベース初期化用
import ruri_memory
import chat_poster

# カスタム分割モジュール
from mediator_config import config
from shared_state import comment_queue, chat_history, add_to_history
from voice import generate_voice_wav, play_voice_wav, get_wav_duration
from web_scraper import get_trending_news, fetch_web_article, search_duckduckgo
from overlay import update_obs_overlay, create_premium_overlay_html, start_http_server, signal_handler
from llm import generate_soliloquy_talk, generate_comment_reply, generate_comment_reply_with_search
from text_utils import check_for_question, extract_emotion, get_bridge_phrase

# グローバル状態管理 (Mainスレッド専用)
chat_obj = None  # メインスレッドで作成するpytchatオブジェクト
next_news_item = None  # 次に喋る予定のニュース (Webからリスナーが送ってきたもの)
force_break_loop = False  # 現在のニュース雑談を中断するフラグ
chat_connection_time = None  # YouTubeチャットの接続成功時刻

# 模擬対話モード用の時間管理
last_mock_time = time.time()
next_mock_delay = random.randint(45, 70)

def check_and_fetch_comments():

    """メインスレッドで安全にチャットを監視（または模擬コメントを生成）"""
    global chat_obj, last_mock_time, next_mock_delay, chat_connection_time
    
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
            # sync_items() は内部でタイムスタンプ同期のスリープが入るため、
            # メインスレッドが何十秒もフリーズする原因になる。
            # そのため、get().items で直接ノンブロッキングにチャット一覧を取得する。
            data = chat_obj.get()
            if data and data.items:
                for c in data.items:
                    author = c.author.name
                    msg = c.message
                    msg_time = c.timestamp / 1000.0
                    
                    # 接続時刻より古いチャット（過去ログ）は無視する
                    if chat_connection_time and msg_time < chat_connection_time:
                        continue
                        
                    # 自分が投稿したニュース紹介メッセージ（URL入り）は無視する（無限ループ/自己誤認防止）
                    if "のニュースについて話してるし！この記事読んでみて？ URL:" in msg:
                        continue
                        
                    # ユーザーの活動を記録（初見詐欺防止・活動カウンター用）
                    ruri_memory.record_user_activity(author, msg)
                    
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
        
        video_id = None
        if video_input:
            match = re.search(r"(?:v=|\/)([a-zA-Z0-9_-]{11})", video_input)
            if match:
                video_id = match.group(1)
            else:
                video_id = video_input
                
            print(f"[📡 YouTubeチャット接続中...] 配信ID: {video_id} にメインスレッドから接続するし！")
            try:
                chat_obj = pytchat.create(video_id=video_id)
                chat_connection_time = time.time()
                print("[✨] YouTubeチャットの接続に成功したし！")
            except Exception as conn_err:
                print(f"[ERROR] 接続に失敗したし。デバッグモードに切り替えるね: {conn_err}")
                chat_obj = "mock"
        else:
            print("[🤖 デバッグモード] YouTube接続IDが空のため、模擬コメント割り込みを有効化するし！")
            chat_obj = "mock"
            
        # YouTubeチャット投稿の初期化
        chat_poster.init_youtube_client(video_id)
        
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
                
                # 現在喋っている記事のURLを配信のチャット欄に投稿
                if "url" in news and news["url"]:
                    chat_poster.post_article_url_to_chat(news["title"], news["url"])
                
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
                        
                        # 感情・表情テストコマンド (/test または直の感情キー /joy, /neutral など) およびモーションコマンドの処理
                        comment_stripped = user_comment.strip()
                        is_test_command = False
                        is_motion_command = False
                        target_emotion = None
                        target_motion = None
                        
                        vts_config = config.get("vts", {})
                        valid_emotions = list(vts_config.get("emotions", {}).keys())
                        
                        if comment_stripped.startswith("/gemini"):
                            # Geminiモード（メガネ状態）の手動トグル
                            is_test_command = True
                            parts = comment_stripped.split()
                            import shared_state
                            if len(parts) > 1:
                                arg = parts[1].lower()
                                if arg in ["on", "true", "1"]:
                                    shared_state.glasses_on = True
                                elif arg in ["off", "false", "0"]:
                                    shared_state.glasses_on = False
                            else:
                                shared_state.glasses_on = not shared_state.glasses_on
                                
                            state_str = "ON (Gemini Mode)" if shared_state.glasses_on else "OFF (Ollama Mode)"
                            reply = f"[joy]Geminiモード（メガネ状態）を {state_str} に切り替えたし！"
                            emotion, clean_reply = extract_emotion(reply)
                            print(f"るり(Geminiトグル応答): {clean_reply} (Glasses: {shared_state.glasses_on})")
                            
                            # 音声生成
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
                                smart_delay(remaining_wait)
                                
                            # 発話終了後にニュートラルに戻す（メガネ状態は維持）
                            update_obs_overlay(
                                mode="chat",
                                ruri_msg=clean_reply,
                                user_name=user_name,
                                user_comment=user_comment,
                                emotion="neutral"
                            )
                            interrupted = True
                            continue
                            
                        elif comment_stripped.startswith("/motion"):

                            is_test_command = True
                            is_motion_command = True
                            parts = comment_stripped.split()
                            target_motion = parts[1] if len(parts) > 1 else "list"
                        elif comment_stripped.startswith("/test"):
                            is_test_command = True
                            parts = comment_stripped.split()
                            target_emotion = parts[1] if len(parts) > 1 else "list"
                        elif comment_stripped.startswith("/"):
                            possible_emotion = comment_stripped[1:].lower()
                            if possible_emotion in valid_emotions:
                                is_test_command = True
                                target_emotion = possible_emotion
                                
                        if is_test_command:
                            if is_motion_command:
                                if target_motion == "list":
                                    reply = "[joy]指定可能なモーションの例は Waving などだよ！ `/motion モーション名` でUnityに直接送れるし！"
                                else:
                                    if re.match(r"^[a-zA-Z0-9_-]+$", target_motion):
                                        from unity_osc import send_unity_motion
                                        send_unity_motion(target_motion)
                                        reply = f"[joy]UnityのVRMアバターにモーション「{target_motion}」を送ったし！動いてるかな？"
                                    else:
                                        reply = f"[jitome]「{target_motion}」は無効なモーション名だし！英数字とハイフン、アンダースコアだけにしてね？"
                            elif target_emotion == "neutral":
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
                                    
                                article["url"] = url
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
                                self_keywords = [
                                    "スペック", "年齢", "趣味", "好きな", "好きか", "嫌いな", "嫌いか", 
                                    "サーバー", "住んでる", "住み着いた", "自己紹介", "るり", "ruri", 
                                    "設定", "お前", "あなた", "君", "自分", "開発者", "作者", "マスター",
                                    "おすすめ", "お勧め", "お気に入り", "得意な", "苦手な", "使っている", "使ってる",
                                    "動いている", "動いてる", "入っている", "入ってる", "導入している", "導入してる"
                                ]
                                is_self_q = any(k in q_keyword.lower() for k in self_keywords)
                                
                                # 質問回答時は自動でメガネ（Gemini Mode）をONにする
                                import shared_state
                                shared_state.glasses_on = True

                                if is_self_q:

                                    # どの自己紹介トピックか特定してq_keywordを綺麗にする
                                    self_topic = "自己紹介"
                                    if "年齢" in q_keyword:
                                        self_topic = "年齢"
                                    elif any(k in q_keyword for k in ["スペック", "サーバー", "cpu", "ram", "gpu", "os", "構成"]):
                                        self_topic = "スペック"
                                    elif "趣味" in q_keyword:
                                        self_topic = "趣味"
                                    elif any(k in q_keyword for k in ["好きな", "好きか", "おすすめ", "お勧め", "お気に入り", "好物"]):
                                        self_topic = "好きなもの"
                                    elif any(k in q_keyword for k in ["嫌いな", "嫌いか", "苦手"]):
                                        self_topic = "嫌いなもの"
                                    elif any(k in q_keyword for k in ["住んで", "住み着", "どこに"]):
                                        self_topic = "住んでいる場所"
                                    
                                    q_keyword = self_topic  # タイトルやLLM向けにきれいにする

                                    search_results = (
                                        "【るり（自分自身）のキャラクター設定・プロフィール情報】\n"
                                        f"- 名前: {config['character']['name']}\n"
                                        f"- 役割: {config['character']['role']}\n"
                                        f"- 年齢: {config['character']['age']}\n"
                                        f"- 趣味: {', '.join(config['character']['hobbies'])}\n"
                                        "- 住んでいるサーバーのスペック:\n"
                                        f"  - CPU: {config['character']['host_server']['cpu']}\n"
                                        f"  - RAM: {config['character']['host_server']['ram']}\n"
                                        f"  - ストレージ: {config['character']['host_server']['storage']}\n"
                                        f"  - GPU: {config['character']['host_server']['gpu']}\n"
                                        f"  - OS: {config['character']['host_server']['os']}\n"
                                        f"- 好きなもの: {', '.join(config['character']['likes'])}\n"
                                        f"- 嫌いなもの: {', '.join(config['character']['dislikes'])}\n"
                                        f"- 説明: {config['character']['description']}\n\n"
                                        "※ これはあなた（るり）自身の設定情報です。この設定情報をフルに活用して、"
                                        "知ったかぶりや一般論ではなく、あなた自身の言葉として自慢げに、また設定と矛盾しないように具体的に回答・解説してください。"
                                    )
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
                                    "is_self_q": is_self_q,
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
            import shared_state
            shared_state.glasses_on = False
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
