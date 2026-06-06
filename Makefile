.PHONY: help run start-voicevox stop-voicevox status start sleep emo_test

help:
	@echo "=== Ruri AI VTuber Execution Manager ==="
	@echo "Available commands:"
	@echo "  make start          - Start VOICEVOX (if not running) and Ruri AI VTuber"
	@echo "  make run            - Run Ruri AI VTuber directly"
	@echo "  make start-voicevox - Run VOICEVOX Engine in Docker (background)"
	@echo "  make stop-voicevox  - Stop VOICEVOX Engine Docker container"
	@echo "  make status         - Check status of VOICEVOX and Ollama services"
	@echo "  make sleep          - Run memory consolidation (sleep) routine for Ruri"
	@echo "  make emo_test       - Run VTube Studio & VOICEVOX emotion test utility"

run:
	@.venv/bin/python3 vtuber_mediator.py

sleep:
	@.venv/bin/python3 ruri_sleep.py

emo_test:
	@.venv/bin/python3 test_vts_emotions.py

start-voicevox:
	@if docker ps -a --format '{{.Names}}' | grep -Eq "^voicevox-engine$$"; then \
		echo "VOICEVOX container already exists. Starting it..."; \
		docker start voicevox-engine; \
	else \
		echo "Creating and running new VOICEVOX container..."; \
		docker run -d --name voicevox-engine -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-ubuntu20.04-latest; \
	fi

stop-voicevox:
	@echo "Stopping VOICEVOX container..."
	@docker stop voicevox-engine || true

status:
	@echo "=== Service Status ==="
	@echo -n "VOICEVOX Engine (Port 50021): "
	@curl -s --connect-timeout 2 http://localhost:50021/version >/dev/null && echo "Running" || echo "Stopped"
	@echo -n "Ollama (Port 11434):          "
	@curl -s --connect-timeout 2 http://localhost:11434/api/tags >/dev/null && echo "Running" || echo "Stopped"
	@echo -n "Docker Container Status:      "
	@docker ps -a -f name=voicevox-engine --format "{{.Status}}" || echo "Not Found"

start:
	@if ! curl -s --connect-timeout 2 http://localhost:50021/version >/dev/null; then \
		$(MAKE) start-voicevox; \
		echo "Waiting for VOICEVOX to be ready..."; \
		until curl -s --connect-timeout 2 http://localhost:50021/version >/dev/null; do sleep 1; done; \
	fi
	@echo "VOICEVOX is ready!"
	@echo "Starting Ruri..."
	@.venv/bin/python3 vtuber_mediator.py
