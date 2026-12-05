# CardOptimizer

Local API for a Chrome side panel that recommends a card for the current page.
Python 3.11+ is required.

pip install -r backend/requirements.txt
copy .env.example .env

Set CARD_OPTIMIZER_TOKEN in .env.
Set CARD_OPTIMIZER_EXTENSION_ORIGIN to chrome-extension://<unpacked id>.

Run scripts/start-backend.ps1. The API binds 127.0.0.1:8765.
Ollama is optional at 127.0.0.1:11434 with model qwen3:4b-instruct.

Load the unpacked extension/ folder in Chrome, open the side panel, and paste the token.
