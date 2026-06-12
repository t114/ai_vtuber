import os
import json
import base64
import time
import socketserver
import threading
from http.server import SimpleHTTPRequestHandler
from mediator_config import config

def signal_handler(sig, frame):
    """Ctrl+C (SIGINT) 受信時に即座にOBSオーバーレイをクリアして安全にプログラムを強制終了する"""
    print("\n\n[INFO] ラジオ配信を終了するよ！お疲れ様ー！")
    try:
        update_obs_overlay(mode="radio", ruri_msg="配信終了したし！お疲れ様ー！", topic_title="配信終了")
    except Exception:
        pass
    os._exit(0)

def update_obs_overlay(mode, ruri_msg, topic_title="", user_name="", user_comment="", voice_path=None, emotion="neutral"):
    """現在のるりちゃんの状態を軽量なJSONファイルに書き出す"""
    # Unity OSCへの表情/モーション送信
    try:
        from unity_osc import send_unity_emotion
        send_unity_emotion(emotion, is_speaking=(voice_path is not None))
    except Exception as e:
        print(f"[ERROR] Unity OSC送信中にエラーが発生したし: {e}")

    # Unity OSCへのメガネ送信
    try:
        import shared_state
        from unity_osc import send_unity_glasses
        send_unity_glasses(getattr(shared_state, "glasses_on", False))
    except Exception as e:
        print(f"[ERROR] Unity OSC メガネ送信中にエラーが発生したし: {e}")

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
        "emotion": expression_file,
        "glasses_on": getattr(shared_state, "glasses_on", False)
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
    
    gemini_config = config.get("gemini", {}) or {}
    glasses_vts_expr = gemini_config.get("glasses_vts_expression", "glasses.exp3.json")

    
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
            transition: all 0.5s ease;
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
            transition: all 0.5s ease;
        }

        .ruri-label::after {
            content: "";
            height: 1px;
            flex-grow: 1;
            background: linear-gradient(90deg, rgba(255, 0, 127, 0.3), transparent);
            margin-left: 10px;
            transition: all 0.5s ease;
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

        /* Geminiモード時のテーマ切り替え */
        .balloon-card.ruri-balloon.gemini-mode {
            border-left: 6px solid #b026ff !important;
            box-shadow: 
                0 8px 32px rgba(0, 0, 0, 0.5),
                0 0 15px rgba(176, 38, 255, 0.5) !important;
        }
        
        .balloon-card.ruri-balloon.gemini-mode .ruri-label {
            color: #d896ff !important;
            text-shadow: 0 0 8px rgba(176, 38, 255, 0.6) !important;
        }

        .balloon-card.ruri-balloon.gemini-mode .ruri-label::after {
            background: linear-gradient(90deg, rgba(176, 38, 255, 0.4), transparent) !important;
        }

        /* Geminiモードインジケーター */
        .gemini-indicator {
            display: none;
            background: rgba(176, 38, 255, 0.25);
            color: #e5b3ff;
            border: 1px solid rgba(176, 38, 255, 0.5);
            padding: 2px 8px;
            border-radius: 20px;
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 1.5px;
            font-weight: 900;
            margin-left: 10px;
            animation: pulse 2.5s infinite;
        }

        .balloon-card.ruri-balloon.gemini-mode .gemini-indicator {
            display: inline-flex;
            align-items: center;
        }

        @keyframes pulse {
            0% { opacity: 0.6; box-shadow: 0 0 2px rgba(176, 38, 255, 0.2); }
            50% { opacity: 1; box-shadow: 0 0 8px rgba(176, 38, 255, 0.6); }
            100% { opacity: 0.6; box-shadow: 0 0 2px rgba(176, 38, 255, 0.2); }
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
        const glassesVtsExpression = "__GLASSES_VTS_EXPR__";

        let vtsWs = null;
        let vtsToken = localStorage.getItem('ruri_vts_token') || "";
        let vtsAuthenticated = false;
        let vtsActiveExpressions = new Set();
        let currentEmotion = "neutral";
        let glassesStateLocal = false;
        let lastGlassesState = false;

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
                    try {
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
                                requestVTSExpressionState();
                                if (currentEmotion !== "neutral") {
                                    setVTSExpression(currentEmotion);
                                }
                                // 初期接続完了時にメガネ状態を同期
                                syncVTSGlasses(glassesStateLocal);
                            } else {
                                console.error("[VTS] Authentication failed:", msg.data.reason);
                                localStorage.removeItem('ruri_vts_token');
                                vtsToken = "";
                                vtsWs.close();
                            }
                        } else if (msg.messageType === "ExpressionStateResponse") {
                            if (msg.data && msg.data.expressions) {
                                vtsActiveExpressions.clear();
                                for (const expr of msg.data.expressions) {
                                    if (expr.active) {
                                        vtsActiveExpressions.add(expr.file);
                                    }
                                }
                                console.log("[VTS] Synced active expressions:", Array.from(vtsActiveExpressions));
                            }
                        }
                    } catch (e) {
                        console.error("[VTS] Error parsing message:", e);
                    }
                };
                
                vtsWs.onclose = () => {
                    console.log("[VTS] WebSocket Closed. Reconnecting in 5 seconds...");
                    vtsAuthenticated = false;
                    vtsMessageQueue = [];
                    vtsProcessingQueue = false;
                    vtsActiveExpressions.clear();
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
            try {
                vtsWs.send(JSON.stringify(req));
            } catch (e) {
                console.error("[VTS] Failed to send TokenReq:", e);
            }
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
            try {
                vtsWs.send(JSON.stringify(req));
            } catch (e) {
                console.error("[VTS] Failed to send AuthReq:", e);
            }
        }

        function requestVTSExpressionState() {
            const req = {
                "apiName": "VTubeStudioPublicAPI",
                "apiVersion": "1.0",
                "requestID": "ExprStateReq",
                "messageType": "ExpressionStateRequest",
                "data": {
                    "details": false
                }
            };
            vtsMessageQueue.push(req);
            processVTSQueue();
        }

        let vtsMessageQueue = [];
        let vtsProcessingQueue = false;

        function processVTSQueue() {
            if (vtsProcessingQueue || vtsMessageQueue.length === 0) return;
            if (!vtsWs || vtsWs.readyState !== WebSocket.OPEN) {
                vtsMessageQueue = [];
                vtsProcessingQueue = false;
                return;
            }
            vtsProcessingQueue = true;
            const req = vtsMessageQueue.shift();
            try {
                vtsWs.send(JSON.stringify(req));
            } catch (e) {
                console.error("[VTS] WebSocket send error:", e);
                vtsProcessingQueue = false;
                vtsMessageQueue = [];
                return;
            }
            setTimeout(() => {
                vtsProcessingQueue = false;
                processVTSQueue();
            }, 80); // 80ms delay between messages to respect VTube Studio rate limit (15 req/sec)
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
            vtsMessageQueue.push(req);
            
            if (active) {
                vtsActiveExpressions.add(expressionFile);
            } else {
                vtsActiveExpressions.delete(expressionFile);
            }
            
            processVTSQueue();
        }

        function setVTSExpression(emotionOrFile) {
            if (!vtsEnabled || !vtsAuthenticated || !vtsWs || vtsWs.readyState !== WebSocket.OPEN) return;
            
            // 感情論理名から表情ファイル名への解決
            const targetExpression = (emotionOrFile in vtsEmotionsMap) ? vtsEmotionsMap[emotionOrFile] : (emotionOrFile || "");
            
            console.log(`[VTS] setVTSExpression: emotionOrFile="${emotionOrFile}", targetExpression="${targetExpression}"`);
            
            // 1. ターゲット表情以外の現在アクティブな表情をすべてOFFにする
            // ※ メガネ用表情ファイル（glassesVtsExpression）は排他制御の対象から除外！
            for (const activeExpr of vtsActiveExpressions) {
                if (activeExpr !== targetExpression && activeExpr !== glassesVtsExpression) {
                    sendExpressionActivation(activeExpr, false);
                    console.log(`[VTS] Queued deactivation for: ${activeExpr}`);
                }
            }
            
            // 2. ターゲット表情をONにする（空文字でない、かつメガネ用表情ファイルでない場合のみ）
            if (targetExpression && targetExpression !== glassesVtsExpression) {
                if (!vtsActiveExpressions.has(targetExpression)) {
                    sendExpressionActivation(targetExpression, true);
                    console.log(`[VTS] Queued activation for: ${targetExpression}`);
                } else {
                    console.log(`[VTS] Expression already active: ${targetExpression}`);
                }
            }
        }

        function syncVTSGlasses(isGlassesOn) {
            if (!vtsEnabled || !vtsAuthenticated || !vtsWs || vtsWs.readyState !== WebSocket.OPEN || !glassesVtsExpression) return;
            
            if (isGlassesOn !== lastGlassesState) {
                lastGlassesState = isGlassesOn;
                sendExpressionActivation(glassesVtsExpression, isGlassesOn);
                console.log(`[VTS] Sent glasses activation: ${glassesVtsExpression} -> ${isGlassesOn}`);
            }
        }

        function updateUIForGlasses(isGlassesOn) {
            const ruriBalloons = document.querySelectorAll('.ruri-balloon');
            ruriBalloons.forEach(el => {
                if (isGlassesOn) {
                    el.classList.add('gemini-mode');
                } else {
                    el.classList.remove('gemini-mode');
                }
            });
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

                    // メガネ状態（Glasses ON）の同期
                    if (data.glasses_on !== undefined) {
                        syncVTSGlasses(data.glasses_on);
                        if (data.glasses_on !== glassesStateLocal) {
                            glassesStateLocal = data.glasses_on;
                            updateUIForGlasses(glassesStateLocal);
                        }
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
            const geminiClass = glassesStateLocal ? "gemini-mode" : "";

            if (data.mode === "chat") {
                container.innerHTML = `
                    <div class="balloon-card user-balloon">
                        <div class="inner-wrapper">
                            <div class="user-label">💬 ${data.user_name} のチャット</div>
                            <div class="user-msg">${data.user_comment}</div>
                        </div>
                    </div>
                    <div class="balloon-card ruri-balloon ${geminiClass}">
                        <div class="inner-wrapper">
                            <div class="ruri-label">
                                💖 ruri.sys [MAX_MEM]
                                <span class="gemini-indicator">🔮 Gemini Mode</span>
                            </div>
                            <div class="ruri-msg" id="ruri-text-el">${data.ruri_msg}</div>
                        </div>
                    </div>
                `;
            } else {
                container.innerHTML = `
                    <div class="balloon-card ruri-balloon ${geminiClass}">
                        <div class="inner-wrapper">
                            <div class="topic-badge">Live Topic</div>
                            <div class="topic-title">📻 ${data.topic}</div>
                            <div class="ruri-label">
                                💖 ruri.sys [MAX_MEM]
                                <span class="gemini-indicator">🔮 Gemini Mode</span>
                            </div>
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
        html_content = html_content.replace("__GLASSES_VTS_EXPR__", glasses_vts_expr)
        
        with open("comment.html", "w", encoding="utf-8") as f:
            f.write(html_content)
        print("[✨] comment.html の作成に成功したし！")
    except Exception as e:
        print(f"[ERROR] comment.html の作成に失敗したし: {e}")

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


