(() => {
  const DEFAULT_BASE = "http://127.0.0.1:8765";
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
  const pageLabel = document.getElementById("page-label");
  const analyzed = document.getElementById("analyzed");
  const spinner = document.getElementById("spinner");
  const statusEl = document.getElementById("status");
  const errorEl = document.getElementById("error");
  const results = document.getElementById("results");
  const manual = document.getElementById("manual");
  const currencyNote = document.getElementById("currency-note");
  const merchantInput = document.getElementById("merchant");
  const categoryInput = document.getElementById("category");
  const amountInput = document.getElementById("amount");
  const currencyInput = document.getElementById("currency");
  const catalogMsg = document.getElementById("catalog-msg");
  const viewAll = document.getElementById("view-all");
  const catalog = document.getElementById("catalog");
  const cardList = document.getElementById("card-list");
  const apiBaseInput = document.getElementById("api-base");
  const apiTokenInput = document.getElementById("api-token");
  const saveBtn = document.getElementById("save-settings");
  const settingsSaved = document.getElementById("settings-saved");
  const settingsNote = document.getElementById("settings-note");
  const allowBtn = document.getElementById("allow-site");
  const permissionNote = document.getElementById("permission-note");
  const runBtn = document.getElementById("run");

  const state = {
    gen: 0,
    ctrl: null,
    hadResult: false,
    pageKey: "",
    tabUrl: "",
    edited: blankEdited()
  };

  function blankEdited() {
    return { merchant: false, category: false, amount: false, currency: false };
  }

  function clip(value, max) {
    if (value == null) return "";
    const text = String(value).replace(/\s+/g, " ").trim();
    return text.length > max ? text.slice(0, max) : text;
  }

  function stripUrl(url) {
    if (!url || typeof url !== "string") return "";
    try {
      const parsed = new URL(url);
      return parsed.origin + parsed.pathname;
    } catch (err) {
      return url.split("#")[0].split("?")[0].slice(0, 300);
    }
  }

  function httpUrl(url) {
    if (!url || typeof url !== "string") return "";
    try {
      const parsed = new URL(url);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
      return parsed.origin + parsed.pathname;
    } catch (err) {
      return "";
    }
  }

  function pageKey(url) {
    return httpUrl(url) || stripUrl(url);
  }

  function cleanBase(value) {
    try {
      const parsed = new URL(String(value || "").trim());
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
      const path = parsed.pathname === "/" ? "" : parsed.pathname.replace(/\/$/, "");
      return parsed.origin + path;
    } catch (err) {
      return "";
    }
  }

  function currentApi() {
    return {
      base: cleanBase(apiBaseInput.value) || DEFAULT_BASE,
      token: apiTokenInput.value.trim()
    };
  }

  function authHeaders(token, json) {
    const headers = {};
    if (json) headers["Content-Type"] = "application/json";
    if (token) headers.Authorization = "Bearer " + token;
    return headers;
  }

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
    spinner.hidden = !busy;
    if (!busy) setRunLabel();
  }

  function setRunLabel() {
    runBtn.textContent = state.hadResult ? "Run again" : "Run";
  }

  function setAnalyzed(name, hostname) {
    const merchant = clip(name, 200);
    const host = clip(hostname, 253);
    if (merchant) {
      analyzed.hidden = false;
      analyzed.textContent = "Analyzed merchant: " + merchant;
      return;
    }
    if (host) {
      analyzed.hidden = false;
      analyzed.textContent = "Analyzed page: " + host;
    }
  }

  function setPageLabel(title, url) {
    const clean = url ? stripUrl(url) : "";
    const key = url ? pageKey(url) : "";
    if (key) {
      if (state.pageKey && key !== state.pageKey) clearEdits();
      state.pageKey = key;
      state.tabUrl = url;
    }
    const titleClean = clip(title, 180);
    pageLabel.replaceChildren();
    if (!titleClean && !clean) {
      pageLabel.textContent = "Current tab";
      return;
    }
    if (titleClean) {
      const titleNode = document.createElement("span");
      titleNode.textContent = titleClean;
      pageLabel.appendChild(titleNode);
    }
    if (clean) {
      const urlNode = document.createElement("span");
      urlNode.className = "url";
      urlNode.textContent = clean;
      pageLabel.appendChild(urlNode);
    }
  }

  async function refreshLabel() {
    try {
      const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
      const tab = tabs && tabs[0];
      if (!tab) {
        setPageLabel("", "");
        return;
      }
      setPageLabel(tab.title, tab.url);
    } catch (err) {
      setPageLabel("", "");
    }
  }

  function clearEdits() {
    state.edited = blankEdited();
    merchantInput.value = "";
    categoryInput.value = "";
    amountInput.value = "";
    currencyInput.value = "";
    currencyNote.hidden = true;
    currencyNote.textContent = "";
    manual.hidden = true;
  }

  function snapshot() {
    return {
      key: state.pageKey,
      edited: Object.assign({}, state.edited),
      merchant: merchantInput.value,
      category: categoryInput.value,
      amount: amountInput.value,
      currency: currencyInput.value
    };
  }

  function parseUserAmount(raw) {
    const text = String(raw || "").trim();
    if (text === "") return { ok: true, value: null };
    if (!/^(?:0|[1-9]\d*)(?:\.\d{1,2})?$/.test(text)) return { ok: false, value: null };
    return { ok: true, value: text };
  }

  function evidenceAmount(value) {
    if (value == null || value === "") return null;
    if (typeof value === "number") {
      if (!Number.isFinite(value) || value <= 0) return null;
      return String(value);
    }
    const text = String(value).trim();
    if (!/^\d+(?:\.\d+)?$/.test(text)) return null;
    if (Number(text) <= 0) return null;
    return text;
  }

  function normCurrency(value) {
    const text = clip(value, 8).toUpperCase();
    return /^[A-Z]{3}$/.test(text) ? text : null;
  }

  function evidenceFrom(raw, tab) {
    const src = raw && typeof raw === "object" ? raw : {};
    const pageUrl = httpUrl(src.page_url || (tab && tab.url) || "");
    let hostname = clip(src.hostname, 253);
    if (!hostname && pageUrl) {
      try { hostname = new URL(pageUrl).hostname; } catch (err) { hostname = ""; }
    }
    return {
      page_url: pageUrl,
      hostname: hostname,
      title: clip(src.title || (tab && tab.title) || "", 300),
      merchant_hint: clip(src.merchant_hint, 200),
      item_hint: clip(src.item_hint, 200),
      category_hint: clip(src.category_hint, 80),
      amount: evidenceAmount(src.amount),
      currency: normCurrency(src.currency)
    };
  }

  function showManual(prefill, currencyProblem) {
    manual.hidden = false;
    if (prefill) {
      if (!state.edited.merchant && !merchantInput.value && prefill.merchant) {
        merchantInput.value = clip(prefill.merchant, 200);
      }
      if (!state.edited.category && !categoryInput.value && CATEGORIES.has(prefill.category)) {
        categoryInput.value = prefill.category;
      }
      if (!currencyProblem && !state.edited.amount && !amountInput.value && prefill.amount) {
        amountInput.value = String(prefill.amount);
      }
      if (!currencyProblem && !state.edited.currency && prefill.currency === "USD") {
        currencyInput.value = "USD";
      }
    }
    if (currencyProblem) {
      currencyNote.hidden = false;
      currencyNote.textContent = "This page is priced in " + currencyProblem + ". Enter the amount in USD.";
      if (!state.edited.currency) currencyInput.value = "";
    } else {
      currencyNote.hidden = true;
      currencyNote.textContent = "";
    }
  }

  function cardArray(data) {
    if (Array.isArray(data)) return data;
    if (!data || typeof data !== "object") return null;
    const keys = ["cards", "items", "data", "summaries"];
    for (let i = 0; i < keys.length; i += 1) {
      if (Array.isArray(data[keys[i]])) return data[keys[i]];
    }
    return null;
  }

  function cardName(card) {
    return clip(card.product_name || card.name || card.title || card.card_id || card.id || "Card", 200);
  }

  function renderCards(cards) {
    cardList.replaceChildren();
    catalogMsg.hidden = true;
    const groups = new Map();
    cards.forEach((card) => {
      if (!card || typeof card !== "object") return;
      const issuer = clip(card.issuer || card.issuer_name || "", 80) || "Cards";
      if (!groups.has(issuer)) groups.set(issuer, []);
      groups.get(issuer).push(card);
    });
    groups.forEach((items, issuer) => {
      const group = document.createElement("section");
      if (issuer !== "Cards") {
        const heading = document.createElement("h3");
        heading.textContent = issuer;
        group.appendChild(heading);
      }
      const list = document.createElement("ul");
      items.forEach((card) => {
        const item = document.createElement("li");
        item.textContent = cardName(card);
        list.appendChild(item);
      });
      group.appendChild(list);
      cardList.appendChild(group);
    });
  }

  async function loadCatalog() {
    const api = currentApi();
    try {
      const res = await fetch(api.base + "/v1/cards", { headers: authHeaders(api.token, false) });
      if (!res.ok) throw new Error("status");
      const data = await res.json();
      const cards = cardArray(data);
      if (!cards) throw new Error("shape");
      renderCards(cards);
    } catch (err) {
      cardList.replaceChildren();
      catalogMsg.hidden = false;
      catalogMsg.textContent = "Catalog unavailable";
    }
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
    const article = document.createElement("article");
    const kicker = document.createElement("p");
    kicker.className = "kicker";
    kicker.textContent = OBJECTIVE_LABELS[rec.objective] || plain(rec.objective);
    const name = document.createElement("h2");
    name.textContent = rec.product_name || rec.card_id || "Card";
    const headline = document.createElement("p");
    headline.className = "headline";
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

  function renderSuccess(body, evidence) {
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
    state.hadResult = true;
    setRunLabel();
    setAnalyzed(evidence.merchant_hint, evidence.hostname);
    setError("");
    setStatus("Recommendations ready.");
    manual.hidden = true;
    catalog.hidden = true;
    viewAll.hidden = false;
    viewAll.setAttribute("aria-expanded", "false");
  }

  function errorMessage(res, body) {
    if (body && typeof body.message === "string" && body.message.trim()) return body.message.trim();
    if (res.status === 401) return "The API token was rejected.";
    if (res.status === 503) return "The catalog is unavailable.";
    return "The request failed (" + res.status + "). Try again.";
  }

  function handleNeedsInput(info, evidence) {
    const ctx = info && info.normalized_context && typeof info.normalized_context === "object"
      ? info.normalized_context
      : {};
    const problem = evidence.currency && evidence.currency !== "USD" ? evidence.currency : "";
    showManual({
      merchant: ctx.merchant || evidence.merchant_hint || "",
      category: ctx.category || evidence.category_hint || "",
      amount: ctx.amount_usd || ctx.amount || evidence.amount || "",
      currency: "USD"
    }, problem || null);
    const missing = Array.isArray(info.missing_fields)
      ? info.missing_fields.filter((field) => typeof field === "string")
      : [];
    const message = info && typeof info.message === "string" && info.message.trim()
      ? info.message.trim()
      : "More detail is needed before the cards can be compared.";
    setStatus(missing.length ? message + " Missing: " + missing.join(", ") + "." : message);
    setAnalyzed(ctx.merchant || evidence.merchant_hint, evidence.hostname);
  }

  async function persistSettings() {
    const base = cleanBase(apiBaseInput.value);
    if (!base) return false;
    const token = apiTokenInput.value.trim();
    await chrome.storage.local.set({ apiBase: base, apiToken: token });
    apiBaseInput.value = base;
    return true;
  }

  async function onRun() {
    const myGen = ++state.gen;
    if (state.ctrl) state.ctrl.abort();
    const ctrl = new AbortController();
    state.ctrl = ctrl;
    const timer = setTimeout(() => ctrl.abort(), 60000);
    const clientRunId = crypto.randomUUID();
    const snap = snapshot();
    const stale = () => myGen !== state.gen;
    setBusy(true);
    setError("");
    setStatus("Reading this page…");

    try {
      const saved = await persistSettings();
      if (stale()) return;
      if (!saved) {
        setError("Enter an http or https API base.");
        setStatus("Could not update recommendations.");
        return;
      }

      let tab = null;
      try {
        const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
        tab = tabs && tabs[0] ? tabs[0] : null;
      } catch (err) {
        tab = null;
      }
      if (stale()) return;
      if (!tab) {
        showManual(null, null);
        setStatus("The current tab is unavailable. Enter the purchase details and run again.");
        return;
      }

      const tabKey = pageKey(tab.url || "");
      const useOverrides = !snap.key || !tabKey || snap.key === tabKey;
      let extracted = null;
      let tabChanged = false;
      try {
        const injected = await chrome.scripting.executeScript({
          target: { tabId: tab.id },
          files: ["page-context.js"]
        });
        const now = await chrome.tabs.get(tab.id);
        if (stale()) return;
        const same = now && now.id === tab.id && pageKey(now.url || "") === pageKey(tab.url || "");
        if (!same) tabChanged = true;
        else {
          const result = injected && injected[0] ? injected[0].result : null;
          if (result && typeof result === "object") extracted = result;
        }
      } catch (err) {
        extracted = null;
      }
      if (stale()) return;
      if (tabChanged) {
        showManual(null, null);
        setStatus("The tab changed before the page could be read. Run again.");
        return;
      }

      const hasOverride = useOverrides && (snap.edited.merchant || snap.edited.category || snap.edited.amount);
      if (!extracted && !hasOverride) {
        showManual(null, null);
        setStatus("This page could not be read. Enter the purchase details and run again.");
        return;
      }

      let amountOverride = null;
      if (useOverrides && snap.edited.amount) {
        const parsed = parseUserAmount(snap.amount);
        if (!parsed.ok) {
          setError("Enter a positive USD amount, or 0 if you mean zero.");
          showManual(null, null);
          setStatus("Check the amount and run again.");
          return;
        }
        amountOverride = parsed.value;
      }

      const evidence = evidenceFrom(extracted, tab);
      const overrides = {};
      if (useOverrides && snap.edited.merchant) {
        overrides.merchant = clip(snap.merchant, 200);
        evidence.merchant_hint = overrides.merchant;
      }
      if (useOverrides && snap.edited.category && CATEGORIES.has(snap.category)) {
        overrides.category = snap.category;
        evidence.category_hint = overrides.category;
      }
      if (useOverrides && snap.edited.amount) {
        overrides.amount = amountOverride;
        evidence.amount = amountOverride;
      }
      if (useOverrides && snap.edited.currency && snap.currency === "USD") {
        overrides.currency = "USD";
        evidence.currency = "USD";
      }

      const foreign = evidence.currency && evidence.currency !== "USD";
      const switched = overrides.currency === "USD";
      if (foreign && !switched) {
        showManual({
          merchant: evidence.merchant_hint,
          category: evidence.category_hint,
          amount: "",
          currency: "USD"
        }, evidence.currency);
        setStatus("Switch the currency to USD, then run again.");
        return;
      }
      if (foreign && switched && !snap.edited.amount) evidence.amount = null;

      setStatus("Comparing 5 cards…");
      const api = currentApi();
      const res = await fetch(api.base + "/v1/recommendations", {
        method: "POST",
        headers: authHeaders(api.token, true),
        body: JSON.stringify({
          client_run_id: clientRunId,
          evidence: evidence,
          overrides: overrides
        }),
        signal: ctrl.signal
      });
      if (stale()) return;
      let body = null;
      try { body = await res.json(); } catch (err) { body = null; }
      if (stale()) return;

      const needs = body && (body.status === "needs_input" || (body.needs_input && body.needs_input.status === "needs_input"));
      if (needs) {
        handleNeedsInput(body.status === "needs_input" ? body : body.needs_input, evidence);
        return;
      }
      if (body && body.status === "ok") {
        renderSuccess(body, evidence);
        return;
      }
      if (!res.ok || (body && body.status && body.status !== "ok")) {
        setError(errorMessage(res, body));
        setStatus("Could not update recommendations.");
        return;
      }
      if (body && Array.isArray(body.recommendations)) {
        renderSuccess(body, evidence);
        return;
      }
      setError("The response could not be read.");
      setStatus("Could not update recommendations.");
    } catch (err) {
      if (stale()) return;
      if (err && err.name === "AbortError") setError("The request timed out. Try again.");
      else setError("Could not reach the API. Check the API base and token.");
      setStatus("Could not update recommendations.");
    } finally {
      clearTimeout(timer);
      if (!stale()) setBusy(false);
    }
  }

  addBtn.addEventListener("click", () => {
    const note = document.createElement("p");
    note.textContent = "Coming soon";
    addSlot.replaceChildren(note);
  });

  merchantInput.addEventListener("input", () => { state.edited.merchant = true; });
  categoryInput.addEventListener("change", () => { state.edited.category = true; });
  amountInput.addEventListener("input", () => { state.edited.amount = true; });
  currencyInput.addEventListener("change", () => { state.edited.currency = true; });

  viewAll.addEventListener("click", () => {
    const open = catalog.hidden;
    catalog.hidden = !open;
    viewAll.setAttribute("aria-expanded", open ? "true" : "false");
  });

  saveBtn.addEventListener("click", async () => {
    try {
      const ok = await persistSettings();
      if (!ok) {
        setError("Enter an http or https API base.");
        return;
      }
      settingsSaved.textContent = "Saved locally.";
      setError("");
      loadCatalog();
    } catch (err) {
      setError("Settings could not be saved.");
    }
  });

  allowBtn.addEventListener("click", async () => {
    let pattern = "";
    try {
      const parsed = new URL(state.tabUrl || "");
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        permissionNote.hidden = false;
        permissionNote.textContent = "This page is not an http or https site. Enter the purchase details manually.";
        manual.hidden = false;
        return;
      }
      pattern = parsed.origin + "/*";
    } catch (err) {
      permissionNote.hidden = false;
      permissionNote.textContent = "The current tab URL is unavailable. Enter the purchase details manually.";
      manual.hidden = false;
      return;
    }
    try {
      const granted = await chrome.permissions.request({ origins: [pattern] });
      permissionNote.hidden = false;
      if (!granted) {
        permissionNote.textContent = "Access was not granted. Enter the purchase details manually.";
        manual.hidden = false;
        return;
      }
      permissionNote.textContent = "This site can be read on the next Run.";
      refreshLabel();
    } catch (err) {
      permissionNote.hidden = false;
      permissionNote.textContent = "Access was not granted. Enter the purchase details manually.";
      manual.hidden = false;
    }
  });

  runBtn.addEventListener("click", onRun);

  chrome.tabs.onActivated.addListener(() => { refreshLabel(); });
  chrome.tabs.onUpdated.addListener(() => { refreshLabel(); });

  const origin = chrome.runtime.getURL("").replace(/\/$/, "");
  settingsNote.textContent = "Put the same token in the backend and set the backend CORS origin to this extension's chrome-extension:// id (" + origin + ").";

  chrome.storage.local.get({ apiBase: DEFAULT_BASE, apiToken: "" }).then((stored) => {
    apiBaseInput.value = cleanBase(stored.apiBase) || DEFAULT_BASE;
    apiTokenInput.value = stored.apiToken || "";
    loadCatalog();
  }).catch(() => {
    loadCatalog();
  });

  refreshLabel();
})();
