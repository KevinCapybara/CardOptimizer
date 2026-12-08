# CardOptimizer

Built for the Berkeley AI Builders Hackathon (and created with Qoder), CardOptimizer recommends two of the five catalog cards for the purchase visible in Chrome. The screenshot and both model requests stay on your computer.

## Setup

1. Open Ollama. The default installed models are `qwen3-vl:2b-instruct` for vision and `qwen3:4b-instruct` for card selection. If your local tags differ, copy `.env.example` to `.env` and update the model names.
2. With Python 3.11 or later installed, run `.\scripts\start-backend.ps1` in PowerShell and leave it open. Chrome connects to the backend at `http://127.0.0.1:8765`. Setup requires no API token.
3. In Chrome, open `chrome://extensions`, enable Developer mode, and load the unpacked `extension` folder. If the extension is already installed, click its reload button.
4. Open a product page and scroll until the retailer, item, and current price are visible. Click the CardOptimizer toolbar icon, then click **Run**. The toolbar click lets Chrome grant temporary capture access to the tab. After switching tabs or sites, click the icon on the product tab again if Chrome needs to restore access.

Qwen vision reads the screenshot for the retailer, product, price, currency, and category. Qwen text receives those fields and the applicable reward rules and purchase estimates for all five cards. It picks one card for this purchase and a different card for repeat purchases. When details are missing or the screenshot shows a non-USD price, fill in the purchase details in the panel and choose **Compare these details**.

## How it works

Three parts: a Chrome side panel, a small local server, and Ollama running two Qwen models on your machine. Nothing leaves the computer.

**Models used:** a small vision model (Qwen 3 VL 2B) to read the screen, and a small text model (Qwen 3 4B) to pick the cards. Both run locally via Ollama.

**What happens when you click Run:**

1. Chrome screenshots the visible part of the product page and shrinks it down.
2. The vision model reads that screenshot and pulls out five facts: retailer, product, price, currency, and spending category.
3. If anything is missing, or the price isn't in USD, the panel stops and asks you to type the details yourself instead.
4. A math engine scores all five cards against those details — who earns what on this purchase, after caps, categories, and points-to-dollar conversions. This part is pure arithmetic, no AI.
5. The text model sees those computed numbers and chooses two cards: the best one for savings right now, and a different one for repeat purchases. It also writes a one-line reason for each.
6. Results appear as two cards you can expand and compare against the other three.
