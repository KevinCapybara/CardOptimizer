(() => {
  const LOCAL_API = "http://127.0.0.1:8765";
  const MAX_SCREENSHOT_EDGE = 768;
  const CATEGORIES = new Set([
    "grocery", "dining", "gas", "travel", "transit", "drugstore",
    "online_retail", "wholesale_club", "general_retail", "other"
  ]);
  const OBJECTIVE_LABELS = {
    instant_savings: "Instant Savings",
    long_term_usage: "Long-Term Usage"
  };
  const METRICS = [
    ["effective_earn_rate", "Effective earn rate", false],
    ["immediate_value_usd", "Immediate dollar value", true],
    ["eligible_credit_usd", "Eligible credit", true],
    ["recurring_rate", "Recurring rate", false],
    ["conditions", "Conditions", false],
    ["excluded", "Excluded benefits", false],
    ["reason", "Reason", false]
  ];

  const addSlot = document.getElementById("add-slot");
  const addBtn = document.getElementById("add-card");
  const analyzed = document.getElementById("analyzed");
  const spinner = document.getElementById("spinner");
  const statusEl = document.getElementById("status");
  const elapsedEl = document.getElementById("elapsed");
  const errorEl = document.getElementById("error");
  const results = document.getElementById("results");
  const manual = document.getElementById("manual");
  const currencyNote = document.getElementById("currency-note");
  const merchantInput = document.getElementById("merchant");
  const categoryInput = document.getElementById("category");
  const amountInput = document.getElementById("amount");
  const itemInput = document.getElementById("item");
  const useDetailsBtn = document.getElementById("use-details");
  const viewAll = document.getElementById("view-all");
  const catalog = document.getElementById("catalog");
  const runBtn = document.getElementById("run");

  let controller = null;
  let activeTabId = null;

  function setStatus(text) {
    statusEl.textContent = text || "";
  }

  function setError(text) {
    if (!text) {
      errorEl.hidden = true;
      errorEl.textContent = "";
      return;
    }
    errorEl.hidden = false;
    errorEl.textContent = text;
  }

  function setBusy(busy) {
    runBtn.disabled = busy;
    useDetailsBtn.disabled = busy;
    spinner.hidden = !busy;
  }

  function showPurchase(context) {
    const category = [...categoryInput.options].find((option) => option.value === context.category);
    analyzed.textContent = [
      context.item,
      context.merchant,
      context.amount_usd == null ? "" : "$" + context.amount_usd,
      category && category.textContent
    ].filter(Boolean).join(" · ");
    analyzed.hidden = !analyzed.textContent;
  }

  function showManual(fields, message) {
    merchantInput.value = fields.merchant || "";
    itemInput.value = fields.item || "";
    categoryInput.value = CATEGORIES.has(fields.category) ? fields.category : "";
    amountInput.value = fields.currency === "USD" ? (fields.amount || "") : "";
    currencyNote.hidden = !message;
    currencyNote.textContent = message;
    manual.hidden = false;
  }

  function plain(value) {
    if (value == null || value === "") return "Unknown";
    if (Array.isArray(value)) {
      return value.map((part) => {
        if (part == null) return "";
        if (typeof part === "string") return part;
        try { return JSON.stringify(part); } catch (err) { return String(part); }
      }).filter(Boolean).join("; ") || "Unknown";
    }
    if (typeof value === "object") {
      try { return JSON.stringify(value); } catch (err) { return "Unknown"; }
    }
    return String(value);
  }

  function moneyText(value) {
    if (value == null || value === "") return "Amount unknown";
    return "$" + String(value);
  }

  function termsLink(url) {
    if (typeof url !== "string") return null;
    if (!url.startsWith("http://") && !url.startsWith("https://")) return null;
    const link = document.createElement("a");
    link.className = "terms";
    link.href = url;
    link.target = "_blank";
    link.rel = "noreferrer noopener";
    link.textContent = "Official terms";
    return link;
  }

  function sameCard(evaluation, rec) {
    if (!evaluation || !rec) return false;
    if (rec.evaluation_id && (evaluation.id === rec.evaluation_id || evaluation.evaluation_id === rec.evaluation_id)) {
      return true;
    }
    if (rec.card_id && evaluation.card_id && evaluation.card_id === rec.card_id) return true;
    return false;
  }

  function findEvaluation(evaluations, rec) {
    for (let i = 0; i < evaluations.length; i += 1) {
      if (sameCard(evaluations[i], rec)) return evaluations[i];
    }
    return null;
  }

  function metricValue(evaluation, key, isMoney) {
    if (!evaluation) return isMoney ? "Amount unknown" : "Unknown";
    return isMoney ? moneyText(evaluation[key]) : plain(evaluation[key]);
  }

  function fillCompare(container, mine, other) {
    container.replaceChildren();
    const head = document.createElement("div");
    head.className = "cols";
    const blank = document.createElement("span");
    const mineHead = document.createElement("span");
    const otherHead = document.createElement("span");
    mineHead.textContent = mine ? (mine.product_name || mine.card_id || "This card") : "This card";
    otherHead.textContent = other ? (other.product_name || other.card_id || "Other card") : "Other card";
    head.append(blank, mineHead, otherHead);
    container.appendChild(head);

    METRICS.forEach(([key, label, isMoney]) => {
      const row = document.createElement("div");
      row.className = "metric";
      const name = document.createElement("span");
      name.textContent = label;
      const left = document.createElement("div");
      const right = document.createElement("div");
      const leftWho = document.createElement("span");
      const rightWho = document.createElement("span");
      leftWho.className = "who";
      rightWho.className = "who";
      leftWho.textContent = mineHead.textContent;
      rightWho.textContent = otherHead.textContent;
      const leftVal = document.createElement("div");
      const rightVal = document.createElement("div");
      leftVal.textContent = metricValue(mine, key, isMoney);
      rightVal.textContent = metricValue(other, key, isMoney);
      left.append(leftWho, leftVal);
      right.append(rightWho, rightVal);
      row.append(name, left, right);
      container.appendChild(row);
    });

    const termsRow = document.createElement("div");
    termsRow.className = "metric";
    const termsLabel = document.createElement("span");
    termsLabel.textContent = "Official terms";
    const leftTerms = document.createElement("div");
    const rightTerms = document.createElement("div");
    const leftLink = termsLink(mine && mine.terms_url);
    const rightLink = termsLink(other && other.terms_url);
    if (leftLink) leftTerms.appendChild(leftLink);
    else leftTerms.textContent = "Not available";
    if (rightLink) rightTerms.appendChild(rightLink);
    else rightTerms.textContent = "Not available";
    termsRow.append(termsLabel, leftTerms, rightTerms);
    container.appendChild(termsRow);
  }

  function renderRecommendation(rec, evaluations) {
    const longTerm = rec.objective === "long_term_usage";
    const article = document.createElement("article");
    article.className = longTerm ? "rec rec-longterm" : "rec rec-instant";
    const kicker = document.createElement("div");
    kicker.className = "rec-kicker";
    kicker.textContent = longTerm ? "Long-Term Usage" : "Instant Savings";
    const name = document.createElement("div");
    name.className = "rec-title";
    name.textContent = rec.product_name || rec.card_id || "Card";
    const headline = document.createElement("div");
    headline.className = "rec-headline";
    headline.textContent = rec.headline || "";
    const reason = document.createElement("p");
    reason.className = "reason";
    reason.textContent = rec.reason || "";
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = "Details";
    const label = document.createElement("label");
    label.textContent = "Compare with";
    const select = document.createElement("select");
    const mine = findEvaluation(evaluations, rec);
    const others = evaluations.filter((evaluation) => evaluation && !sameCard(evaluation, rec));
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = others.length ? "Select a card" : "No other cards";
    select.appendChild(placeholder);
    others.forEach((evaluation, index) => {
      const option = document.createElement("option");
      option.value = String(index);
      option.textContent = evaluation.product_name || evaluation.card_id || "Card";
      select.appendChild(option);
    });
    label.appendChild(select);
    const compare = document.createElement("div");
    compare.className = "compare";
    if (others.length) {
      select.value = "0";
      fillCompare(compare, mine, others[0]);
    } else {
      fillCompare(compare, mine, null);
    }
    select.addEventListener("change", () => {
      const index = Number(select.value);
      const other = Number.isInteger(index) ? others[index] : null;
      fillCompare(compare, mine, other || null);
    });
    details.append(summary, label, compare);
    article.append(kicker, name, headline, reason, details);
    return article;
  }

  function renderSuccess(body) {
    const evaluations = Array.isArray(body.evaluations) ? body.evaluations : [];
    const recs = Array.isArray(body.recommendations) ? body.recommendations : [];
    const ordered = [];
    ["instant_savings", "long_term_usage"].forEach((objective) => {
      const found = recs.find((rec) => rec && rec.objective === objective);
      if (found) ordered.push(found);
    });
    if (!ordered.length) {
      setError("The response did not include recommendations.");
      setStatus("Could not update recommendations.");
      return;
    }
    const fragment = document.createDocumentFragment();
    ordered.forEach((rec) => fragment.appendChild(renderRecommendation(rec, evaluations)));
    results.replaceChildren(fragment);
    results.hidden = false;
    results.classList.remove("fade");
    void results.offsetWidth;
    results.classList.add("fade");
    runBtn.textContent = "Run again";
    showPurchase(body.normalized_context);
    setError("");
    setStatus("Recommendations ready.");
    manual.hidden = true;
    catalog.hidden = false;
  }

  async function postJson(path, data, signal) {
    let response;
    try {
      response = await fetch(LOCAL_API + path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
        signal,
        redirect: "error"
      });
    } catch (error) {
      if (signal.aborted) throw error;
      throw new Error("CardOptimizer’s local backend is unreachable. Start scripts/start-backend.ps1 and try again.");
    }
    const body = await response.json().catch(() => null);
    if (!response.ok || !body) {
      throw new Error(body?.message || "The local backend returned an unexpected response. Restart scripts/start-backend.ps1 and try again.");
    }
    return body;
  }

  async function captureTab(tab, signal) {
    let screenshot;
    try {
      screenshot = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "jpeg", quality: 90 });
    } catch (error) {
      throw new Error("Chrome could not capture this tab. Click the CardOptimizer toolbar icon on the product tab, then click Run. " + error.message);
    }

    const [current] = await chrome.tabs.query({ active: true, windowId: tab.windowId });
    if (current?.id !== tab.id) throw new Error("The active tab changed. Click Run on the product tab.");
    signal.throwIfAborted();

    const prefix = "data:image/jpeg;base64,";
    if (!screenshot?.startsWith(prefix)) throw new Error("Chrome did not return a screenshot. Try again.");

    const image = new Image();
    image.src = screenshot;
    await image.decode();
    const scale = MAX_SCREENSHOT_EDGE / Math.max(image.naturalWidth, image.naturalHeight);
    if (scale < 1) {
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const drawing = canvas.getContext("2d");
      drawing.drawImage(image, 0, 0, canvas.width, canvas.height);
      screenshot = canvas.toDataURL("image/jpeg", 0.9);
    }
    signal.throwIfAborted();
    return screenshot.slice(prefix.length);
  }

  async function run(useDetails) {
    if (controller) return;
    const runController = new AbortController();
    controller = runController;
    const { signal } = runController;
    const timer = setTimeout(() => runController.abort(), 300000);
    const startedAt = Date.now();
    const clock = setInterval(() => {
      if (controller === runController) {
        elapsedEl.textContent = Math.floor((Date.now() - startedAt) / 1000) + "s";
      }
    }, 1000);
    setError("");
    results.hidden = true;
    analyzed.hidden = true;
    setBusy(true);

    try {
      let fields;
      if (useDetails) {
        fields = {
          merchant: merchantInput.value.trim(),
          item: itemInput.value.trim(),
          category: categoryInput.value,
          amount: amountInput.value.trim(),
          currency: "USD"
        };
        if (!fields.merchant || !fields.item || !CATEGORIES.has(fields.category) ||
            !/^\d+(?:\.\d{1,2})?$/.test(fields.amount)) {
          setStatus("Enter the merchant, product, category, and a valid USD amount.");
          return;
        }
      } else {
        manual.hidden = true;
        setStatus("Capturing the visible tab…");
        const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (tab?.id == null) throw new Error("Open a product tab, then click Run.");
        signal.throwIfAborted();
        activeTabId = tab.id;
        const image = await captureTab(tab, signal);
        setStatus("Reading the screenshot with Qwen vision…");
        const extraction = await postJson("/v1/extract", { image_base64: image }, signal);
        signal.throwIfAborted();
        fields = extraction.fields;
        if (fields.currency !== "USD" || fields.amount == null || !fields.merchant ||
            !fields.item || !CATEGORIES.has(fields.category)) {
          const currencyMessage = fields.currency && fields.currency !== "USD"
            ? "The screenshot shows " + fields.currency + ". Enter the equivalent amount in USD."
            : "Check the details from the screenshot and fill in any missing fields.";
          showManual(fields, currencyMessage);
          setStatus("Purchase details need review.");
          return;
        }
      }

      setStatus("Asking Qwen to compare the five cards…");
      const body = await postJson("/v1/recommendations", {
        client_run_id: crypto.randomUUID(),
        evidence: {
          merchant_hint: fields.merchant,
          item_hint: fields.item,
          category_hint: fields.category,
          amount: fields.amount,
          currency: fields.currency
        }
      }, signal);
      signal.throwIfAborted();
      if (body.status === "needs_input") {
        showManual(fields, body.message);
        setStatus("Purchase details need review.");
        return;
      }
      renderSuccess(body);
    } catch (error) {
      if (controller !== runController) return;
      setError(signal.aborted ? "The local model request timed out. Try again." : error.message);
      setStatus("Could not update recommendations.");
    } finally {
      clearTimeout(timer);
      clearInterval(clock);
      if (controller === runController) {
        elapsedEl.textContent = "";
        controller = null;
        setBusy(false);
      }
    }
  }

  function clearPurchase() {
    controller?.abort();
    controller = null;
    activeTabId = null;
    manual.hidden = true;
    results.hidden = true;
    analyzed.hidden = true;
    runBtn.textContent = "Run";
    elapsedEl.textContent = "";
    setBusy(false);
    setStatus("");
    setError("");
  }

  addBtn.addEventListener("click", () => {
    const note = document.createElement("p");
    note.textContent = "Coming soon";
    addSlot.replaceChildren(note);
  });

  viewAll.addEventListener("click", () => {
    const open = catalog.hidden;
    catalog.hidden = !open;
    viewAll.setAttribute("aria-expanded", open ? "true" : "false");
  });

  runBtn.addEventListener("click", () => run(false));
  useDetailsBtn.addEventListener("click", () => run(true));
  chrome.tabs.onActivated.addListener(({ tabId }) => {
    if (activeTabId !== null && tabId !== activeTabId) clearPurchase();
  });
  chrome.tabs.onUpdated.addListener((tabId, change) => {
    if (tabId === activeTabId && (change.status === "loading" || Object.hasOwn(change, "url"))) {
      clearPurchase();
    }
  });
})();
