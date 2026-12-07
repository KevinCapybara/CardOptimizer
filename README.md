# CardOptimizer

Built for the Berkeley AI Builders Hackathon, CardOptimizer recommends two of the five catalog cards for the purchase visible in Chrome. The screenshot and both model requests stay on your computer.

1. Open Ollama. The default installed models are `qwen3-vl:2b-instruct` for vision and `qwen3:4b-instruct` for card selection. If your local tags differ, copy `.env.example` to `.env` and update the model names.
2. With Python 3.11 or later installed, run `.\scripts\start-backend.ps1` in PowerShell and leave it open. Chrome connects to the backend at `http://127.0.0.1:8765`. Setup requires no API token.
3. In Chrome, open `chrome://extensions`, enable Developer mode, and load the unpacked `extension` folder. If the extension is already installed, click its reload button.
4. Open a product page and scroll until the retailer, item, and current price are visible. Click the CardOptimizer toolbar icon, then click **Run**. The toolbar click lets Chrome grant temporary capture access to the tab. After switching tabs or sites, click the icon on the product tab again if Chrome needs to restore access.

Qwen vision reads the screenshot for the retailer, product, price, currency, and category. Qwen text receives those fields and the applicable reward rules and purchase estimates for all five cards. It picks one card for this purchase and a different card for repeat purchases. When details are missing or the screenshot shows a non-USD price, fill in the purchase details in the panel and choose **Compare these details**.
