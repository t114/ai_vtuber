# Ruri AI VTuber System (るりちゃん配信統合システム)

本プロジェクトは、自律型 AI VTuber「るり (Ruri)」のYouTube生配信・雑談・アバターOSC制御を統合的に管理するシステムです。
新しいプロジェクト（Hermes Agent仕様）への完全リプレースに際し、既存システムのアーキテクチャ、設計思想、データフロー、およびコンポーネント連携仕様を解析しやすくするためにドキュメント化しています。

---

## 🛠 システムアーキテクチャ ＆ データフロー

システムは複数の独立したモジュールが協調し、ノンブロッキングな対話と自律的な雑談、およびリアルタイムなアバター制御を実現しています。

```mermaid
graph TD
    A[vtuber_mediator.py<br>メインループ ＆ チャット監視] -->|1. ニュース収集/検索| B[web_scraper.py]
    A -->|2. コメント割り込み監視| C[comment_queue]
    A -->|3. プロンプト生成指示| D[llm.py]
    A -->|5. 音声合成要求| E[voice.py]
    A -->|6. アバター表情同期| F[overlay.py]
    
    D -->|Ollama経由| G[ローカルLLM]
    D -->|REST経由| H[Gemini API]
    D -->|過去の会話想起| I[ruri_memory.py<br>SQLite]
    
    E -->|音声データ生成| J[VOICEVOX / Style-Bert-VITS2]
    
    F -->|ステータス書き出し| K[ruri_status.json]
    F -->|WebSocket 8001| L[VTube Studio API]
    F -->|UDP 39540| M[Unity OSC]
```

### 1. メイン実行ループ (`vtuber_mediator.py`)
システムのエントリーポイントであり、以下の自律雑談ループとチャット割り込みループをスマートディレイ（`smart_delay`）を用いて並行処理します。

*   **時事ネタ雑談ループ (自律駆動)**
    1. `web_scraper.py` でRSSフィードから最新のトレンドニュースを1件取得。
    2. `llm.py` にニューステキストを渡し、感情タグ付きの連続発話用セリフ配列（15〜30文程度）をJSON配列として一括生成させる。
    3. 生成されたセリフ配列をループで1文ずつ音声合成し、再生時間＋ポーズのディレイをとりながら発話。
*   **チャット割り込み対話ループ (イベント駆動)**
    1. バックグラウンドで YouTube ライブチャット（`pytchat`）またはデバッグ用模擬コメントを監視し、スレッドセーフな `comment_queue` に投入。
    2. 独り語り雑談ループの合間（3発話目以降）に、キュー内のコメントを処理。
    3. コメントが「質問」や「URL」などの特定トリガーを満たす場合、自律雑談を中断して即座に対話応答、あるいは記事読み込みによるトピック切り替えを実行。

### 2. LLM 制御 ＆ 動的モデル切り替え (Geminiモード) (`llm.py`)
Ruriが賢さを必要とする場面（またはチャットコマンドによる指示）において、応答生成を行うバックエンドモデルを動的に切り替えます。

*   **Ollama (ローカルLLM)**: 通常の時事雑談やフランクな対話で使用 (`dsasai/llama3-elyza-jp-8b:latest`)。
*   **Gemini API (クラウドLLM)**: 賢さが必要な時（またはメガネ着用指令時）に使用 (`gemini-1.5-flash`）。
*   **動的切り替えと安全設計**:
    *   `shared_state.glasses_on` フラグが `True` になった場合、 `requests` パッケージによる REST API 経由で Gemini API にルーティングします。
    *   外部ライブラリ（`google-generativeai`）への依存を排除し、標準的な `requests` で堅牢に記述。
    *   Gemini API キー未設定や接続エラー等の例外発生時には、自動でキャッチしてローカルの Ollama に即座にフォールバックさせ、配信が停止する致命的バグを防止します。

### 3. 表情（Expression）＆ アバター制御仕様
アバターの制御は VTube Studio API (WebSocket) および Unity OSC (UDP) の双方をサポートし、Python側の状態とリアルタイムに同期します。

#### **VTube Studio 連携 (comment.html 経由)**
*   `overlay.py` が簡易Webサーバーをホストし、OBS向けのブラウザソース `comment.html` を配信。
*   `comment.html` 内のJavaScriptが VTube Studio API (WebSocket ポート: 8001) に常時接続し、 `ruri_status.json` の状態を毎秒ポーリング。
*   **感情の排他制御**: `setVTSExpression()` が作動し、感情キー（joy, angry等）に対応する表情ファイル（例: `smile.exp3.json`）をアクティベートする際、それ以外の感情表情をすべて自動で非アクティベート（排他処理）します。
*   **メガネの非排他同時制御**: `glasses_vts_expression`（例: `glasses.exp3.json`）は排他消去の対象から除外し、メガネを着用したままで笑顔や怒りなどの表情の重ね合わせを可能にしています。`ruri_status.json` の `glasses_on` ステータスに連動して `InjectParameterDataRequest` を送信します。

#### **Unity OSC 連携 (unity_osc.py 経由)**
*   UDP (ポート: 39540) で Unity 側に OSC メッセージを直接送信。
*   表情切り替え (`/avatar/expression`) と モーション・口パク同期 (`/avatar/motion`) の個別制御。
*   **メガネ制御**: `/avatar/expression` 宛てに `"glasses_on"` / `"glasses_off"` を送信して BlendShape や衣装オブジェクトをトグルします。

### 4. 長期記憶 ＆ リスナー活動管理 (`ruri_memory.py`)
リスナーとの親密感を高め、配信に継続性を持たせるための SQLite ストレージシステムです。

*   **SQLite テーブルスキーマ**:
    *   `memories`: 対話から抽出したエピソード記憶。リスナー名、発言、アシスタントの返答などを非同期で蓄積・保存し、類似度やキーワードでロードします。
    *   `user_activity`: リスナーの活動記録。メッセージ回数（`message_count`）、最後にコメントした時刻（`prev_seen`）、最後のコメント内容（`prev_message`）などを管理。
*   **初見詐欺防止ツッコミロジック**:
    リスナーがコメントで「はじめまして」「初見です」と挨拶した際、 `user_activity` から過去のコメント履歴を検索。
    過去にコメント履歴（通算回数が2回以上、または1時間以内の再来店など）がある場合、歓迎の挨拶を**完全禁止**し、「嘘つけ！さっきも『〇〇』って言ってたじゃん！」とデータベースの事実を名指しで指摘してからかうメタ対話を自動で展開します。

---

## 📂 ソースコード構成 ＆ 役割マッピング

*   [vtuber_mediator.py](file:///home/reppu/aivtuber/vtuber_mediator.py): 
    配信のオーケストレーター。YouTubeチャットの監視、スレッド駆動のキュー消費、自律雑談ループ、チャットコマンドのハンドリング、および感情/メガネの自動・手動トグルの調整を管理します。
*   [llm.py](file:///home/reppu/aivtuber/llm.py): 
    LLM API クライアント。一人称の「ボク」への強制統一（`unify_first_person_pronoun`）、堅牢なJSON配列の抽出パース（`parse_json_array`）、Ollama/Gemini へのリクエストペイロード構築、およびフォールバックエラー処理を担います。
*   [overlay.py](file:///home/reppu/aivtuber/overlay.py): 
    OBSオーバーレイホスト。静的ファイルおよび動的JSON（`ruri_status.json`）をポーリング配信する HTTP サーバーをバックグラウンドでホストし、VTS連携やデザインエフェクトを含む `comment.html` の生成を管理します。
*   [unity_osc.py](file:///home/reppu/aivtuber/unity_osc.py): 
    OSCトランスミッター。表情名や口パクモーションを Unity に送信するほか、 `/avatar/expression` に対する `"glasses_on"` / `"glasses_off"` の送信を担当します。
*   [voice.py](file:///home/reppu/aivtuber/voice.py): 
    音声合成処理。VOICEVOX または Style-Bert-VITS2 APIを叩いてwavファイルを生成し、再生および発話時間（duration）の取得を行います。
*   [ruri_memory.py](file:///home/reppu/aivtuber/ruri_memory.py): 
    SQLiteデータベースラッパー。リスナーの活動カウンタ更新、直前の発言履歴保存、およびエピソード記憶の非同期保存（`save_memory_async`）をハンドリングします。
*   [ruri_sleep.py](file:///home/reppu/aivtuber/ruri_sleep.py): 
    記憶整理スクリプト。配信終了後にSQLite内の細切れの対話データを整理・要約・統合し、次回配信に引き継ぐ「知識」に変換する長期記憶整理プロセスを実装しています。
*   [shared_state.py](file:///home/reppu/aivtuber/shared_state.py): 
    スレッドセーフなグローバルステート管理。チャットの履歴、割り込みキュー、および `glasses_on` フラグを保持します。

---

## ⚙️ 設定カスタマイズ (`ruri_config.yaml`)

本プロジェクトで使用されている主要な設定ブロックの定義です。

```yaml
# VOICEVOX 連携設定
voicevox:
  enabled: false
  api_url: "http://localhost:50021"
  speaker_id: 2
  pause_seconds: 1.5

# Style-Bert-VITS2 連携設定
bert_vits2:
  enabled: true
  api_url: "http://localhost:5000"
  model_name: "amitaro"
  emotion_styles:
    joy: "02"
    happy: "02"
    angry: "04"
    sad: "03"
    neutral: "Neutral"

# VTube Studio アバター表情ファイルマッピング
vts:
  enabled: true
  port: 8001
  emotions:
    joy: "smile.exp3.json"
    happy: "XD.exp3.json"
    angry: "angry.exp3.json"
    neutral: ""

# Unity OSC 連携設定
unity:
  enabled: true
  ip: "192.168.1.6"
  port: 39540
  motion_address: "/avatar/motion"
  expression_address: "/avatar/expression"
  talking_motions:
    - "Talking1"
    - "Talking2"
  emotions:
    joy: "Joy"
    happy: "Happy"
    neutral: "Neutral"

# Gemini 連携 ＆ メガネ着用制御設定
gemini:
  model: "gemini-1.5-flash"
  api_key: ""              # 空の場合は環境変数 GEMINI_API_KEY を参照
  glasses_vts_expression: "glasses.exp3.json" # VTS用表情ファイル
  glasses_osc_on_expression: "glasses_on"    # Unity用 Expression文字列
  glasses_osc_off_expression: "glasses_off"  # Unity用 Expression文字列
```

---

## 📝 新プロジェクト (Hermes Agent) への移植時の注意点・推奨アプローチ

1.  **非同期アーキテクチャの導入**:
    現在のPythonスレッド＋キューによる割り込みはシンプルですが、複雑なツール呼び出し（Web検索、記憶操作、アバター制御）を行うエージェントにする場合、 `asyncio` ベースの非同期I/O（Websockets、OSC、LLM API、SQLiteのすべてを `async/await` 化）に移行することを強く推奨します。
2.  **Tool Use (Function Calling)**:
    現在のシステムでは「質問検知 -> DuckDuckGo」「URL検知 -> スクレイパー」を正規表現と条件分岐で固定ルーティングしていますが、Hermes Agent では LLM の Tool Use 機能を利用して、エージェント自身が必要に応じて `search_web` や `retrieve_memory`、 `set_avatar_glasses` 等の関数を自発的に呼び出すようにすると、コードの柔軟性が飛躍的に向上します。
3.  **状態管理の厳格化**:
    `glasses_on` のような衣装・アバター状態や、対話履歴（`chat_history`）の管理は、シングルトンパターンの `AgentState` クラス等でカプセル化し、エージェントモデルのコンテキストウィンドウの消費を防ぐために適宜要約（Summarization）する仕組みを入れてください。
