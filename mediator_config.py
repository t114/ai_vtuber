import sys
import yaml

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
