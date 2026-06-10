# Ruri AI VTuber System (るりちゃん配信統合システム)

本プロジェクトは、自律型 AI VTuber「るり (Ruri)」のYouTube配信・雑談・OSCアバター制御を統合的に管理するシステムです。
最新のネットニュース（RSS）を収集して自動で面白おかしく語る「時事ネタ雑談ラジオモード」と、視聴者からのYouTubeコメントにリアルタイムで的確（かつ少し生意気に）応答する「対話モード」を搭載しています。

---

## 🚀 主な機能と特徴

1. **自律的な雑談発話 (時事ネタラジオ)**
   - RSSフィードから最新ニュースを自動収集し、るりちゃんのキャラクター性に合わせた話し言葉に変換して独り語りします。
   - LLM（Ollama）による自然な対話・感情判定と、読み仮名の自動置換（アルファベットや英単語のカタカナ化など）をサポート。

2. **マルチ音声合成エンジン対応**
   - **VOICEVOX**（四国めたん等のキャラクター音声）
   - **Style-Bert-VITS2 (Bert VITS2 JP Extra)**（あみたろ等の極めて高品質な感情付き音声）
   *設定ファイルで切り替えるだけで、`make start` 実行時に必要なエンジンを全自動で検知・バックグラウンド起動します。*

3. **Unity 3Dモデル連携 (OSC制御)**
   - 発話の感情（Joy, Angry, Sad, Wink, Heart等）やモーションコマンドを Unity アバター側へ OSC（Open Sound Control）経由で送信します。
   - Unity側で「uLipSync」などの口パクシステムと表情変更が競合しないよう、表情・モーションの個別送信オンオフ設定も完備しています。

4. **OBS連携リアルタイムオーバーレイ**
   - Ruriが動的に生成するコメント・立ち絵・感情エフェクト表示用のプレミアムHTMLオーバーレイ（`comment.html`）をローカルWebサーバーで自動ホストします。

5. **配信アーカイブの記憶システム (SQLiteメモリ)**
   - 配信で喋った内容や記憶は `ruri_memory.db` に蓄積され、次回配信やリスナーとの対話で「関連する記憶」として自動想起されます。

---

## 🛠 動作要件

- **OS**: Linux (Ubuntu等推奨) / Windows (WSL2)
- **Python**: 3.10以上
- **外部サービス・コンポーネント**:
  - **Ollama**: ローカル大規模言語モデルサーバー (Port 11434)
  - **Docker**: VOICEVOXエンジン使用時のコンテナ実行環境
  - **Style-Bert-VITS2**: 推論サーバー (Port 5000)
  - **Unity / VTube Studio**: OSCパケット受信アバター環境

---

## 📖 クイックスタート

### 1. 起動前チェック
あらかじめ Ollama サーバーが起動していることを確認してください。
```bash
make status  # VOICEVOXとOllamaの起動状態を確認できます
```

### 2. システムの起動
以下のコマンドをたたくと、設定に基づき音声合成サーバーを自動起動した上で、Ruriのメインプロセスが立ち上がります。
```bash
make start
```
起動後、ターミナルに YouTube ライブの配信ID/URL の入力を求められます。
そのまま **Enterキー** を押すと、模擬コメントが自動で流れ込む「テストデバッグモード」で開始されます。

### 3. コマンド一覧
`Makefile` にて各種タスクが管理されています。
```bash
make start          # 音声サーバーとるり本体の全自動起動
make run            # 音声サーバーの起動をスキップし、るり本体のみ直接実行
make sleep          # 配信終了後に記憶を整理・統合するスリープ（記憶固定）ルーチンを実行
make status         # 各種外部サービス（Ollama、VOICEVOX）の稼働ステータスチェック
make stop-voicevox  # VOICEVOX Dockerコンテナの停止
make emo_test       # アバター表情テスト用ユーティリティの実行
```

---

## ⚙️ 設定カスタマイズ (`ruri_config.yaml`)

プロジェクトの挙動はすべて [ruri_config.yaml](file:///home/reppu/aivtuber/ruri_config.yaml) でコントロールされます。

### 音声エンジンの切り替え例

#### **Style-Bert-VITS2（あみたろなど）を使用する場合**
```yaml
voicevox:
  enabled: false

bert_vits2:
  enabled: true
  api_url: "http://localhost:5000"
  model_name: "amitaro"              # model_assets内のディレクトリ名
  emotion_styles:                    # モデルの対応スタイル名に合わせる
    joy: "02"
    sad: "03"
    angry: "04"
    neutral: "Neutral"
```

#### **VOICEVOXを使用する場合**
```yaml
voicevox:
  enabled: true
  api_url: "http://localhost:50021"
  speaker_id: 2                      # 四国めたん ノーマル等
```

---

## 📂 プロジェクト構成

```
.
├── Makefile                # 起動・タスク実行マネージャー
├── ruri_config.yaml        # メイン設定ファイル (プロンプト、感情、APIポート)
├── vtuber_mediator.py      # 時事ネタRSS収集、対話制御の中心メインスクリプト
├── voice.py                # VOICEVOX/Style-Bert-VITS2 音声合成クライアント
├── unity_osc.py            # Unityアバター向けOSCトランスミッター
├── llm.py                  # Ollama 連携プロンプト生成 ＆ 感情抽出ロジック
├── ruri_memory.py          # SQLiteを用いた発言記憶管理モジュール
├── ruri_sleep.py           # 配信終了後の記憶定着・スリープスクリプト
├── comment.html            # OBSブラウザソース用の対話レイアウトHTML
└── overlay.py              # comment.html を動的ホストするWebサーバー
```

---

## 📝 ライセンス ＆ クレジット表記 (Licenses & Credits)

配信などで本システムから生成された音声を利用して公開・配信を行う際は、使用している音声エンジン・モデルの利用規約に基づき、**YouTube等の概要欄に以下のクレジット表記を行ってください。**

### 1. Style-Bert-VITS2「あみたろ」モデルを使用する場合
「あみたろの声素材工房」の規約に基づき、クレジットの記載が必須となっています。
*   **記載例**:
    > 音声合成モデル: あみたろ（あみたろの声素材工房: https://amitaro.net/ ）

### 2. VOICEVOX（めたん、つむぎ等）を使用する場合
VOICEVOXおよび各キャラクターの利用規約に基づき、クレジットの記載が必須となっています。
*   **記載例**:
    > 音声: VOICEVOX:四国めたん

*※なお、成人向けコンテンツ（NSFW）、宗教・政治的活動、特定の個人・集団を誹謗中傷する作品への音声利用は、それぞれのモデル規約で禁止されていますのでご注意ください。*

