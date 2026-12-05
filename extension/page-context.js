function extractPageContext() {
  const clip = (value) => {
    if (value == null) return null;
    const text = String(value).replace(/\s+/g, " ").trim();
    return text ? text.slice(0, 300) : null;
  };

  const round2 = (n) => Math.round(n * 100) / 100;

  const oneNumber = (value) => {
    if (typeof value === "number" && isFinite(value)) return round2(value);
    if (value == null || typeof value === "object") return null;
    const text = String(value).trim();
    if (!text || /\d\s*[-–—]\s*\d|\d\s+to\s+\d/i.test(text)) return null;
    const parts = text.replace(/,/g, "").match(/\d+(?:\.\d+)?/g);
    if (!parts || parts.length !== 1) return null;
    const n = Number(parts[0]);
    return isFinite(n) ? round2(n) : null;
  };

  const asText = (value) => {
    if (value == null) return null;
    if (typeof value === "string" || typeof value === "number") return String(value);
    if (Array.isArray(value)) return asText(value[0]);
    if (typeof value === "object") return asText(value["@value"] || value.name || value.text);
    return null;
  };

  const typesOf = (node) => {
    const raw = node && node["@type"];
    const list = Array.isArray(raw) ? raw : raw ? [raw] : [];
    return list.map((t) => String(t).split("/").pop().toLowerCase());
  };

  const metaContent = (selector) => {
    const el = document.querySelector(selector);
    return el ? el.getAttribute("content") : null;
  };

  const struck = (el) => {
    for (let node = el; node && node.nodeType === 1; node = node.parentElement) {
      if (node.tagName === "S" || node.tagName === "DEL" || node.tagName === "STRIKE") return true;
      if ((node.getAttribute("style") || "").includes("line-through")) return true;
    }
    try {
      return getComputedStyle(el).textDecorationLine.includes("line-through");
    } catch (e) {
      return false;
    }
  };

  const skipPrice = (node) => {
    if (node.billingDuration != null) return true;
    const blob = JSON.stringify({
      unitCode: node.unitCode,
      unitText: node.unitText,
      priceType: node.priceType,
      priceComponentType: node.priceComponentType
    }).toLowerCase();
    return /installment|per month|\/mo|strikethrough|listprice|msrp|shipping|delivery/.test(blob)
      || /\bmon(th)?\b/.test(String(node.unitCode || node.unitText || "").toLowerCase());
  };

  const currencyOf = (node) => clip(asText(node && (node.priceCurrency || node.currency)));

  const pushPrice = (list, amount, currency) => {
    if (amount == null) return;
    list.push({ amount, currency: currency || null });
  };

  const pricesFromOffer = (offer) => {
    const found = [];
    if (!offer || typeof offer !== "object" || Array.isArray(offer)) return found;
    const types = typesOf(offer);
    if (types.some((t) => /shipping|delivery/.test(t)) || skipPrice(offer)) return found;

    if (types.includes("aggregateoffer")) {
      const low = oneNumber(offer.lowPrice);
      const high = oneNumber(offer.highPrice);
      if (low != null && low === high) pushPrice(found, low, currencyOf(offer));
      return found;
    }

    const specs = offer.priceSpecification;
    const specList = Array.isArray(specs) ? specs : specs ? [specs] : [];
    specList.forEach((spec) => {
      if (!spec || typeof spec !== "object" || skipPrice(spec)) return;
      pushPrice(found, oneNumber(spec.price), currencyOf(spec) || currencyOf(offer));
    });
    if (!found.length) pushPrice(found, oneNumber(offer.price), currencyOf(offer));
    return found;
  };

  const walkEntities = (data, out) => {
    if (!data || typeof data !== "object") return;
    if (Array.isArray(data)) {
      data.forEach((item) => walkEntities(item, out));
      return;
    }
    out.push(data);
    if (data["@graph"]) walkEntities(data["@graph"], out);
  };

  const entities = [];
  document.querySelectorAll('script[type="application/ld+json"]').forEach((script) => {
    try {
      walkEntities(JSON.parse(script.textContent), entities);
    } catch (e) {}
  });

  const accepted = new Set(["product", "offer", "restaurant", "menuitem", "aggregateoffer"]);
  let productName = null;
  const offerPrices = [];
  entities.forEach((node) => {
    const types = typesOf(node);
    if (!types.some((t) => accepted.has(t))) return;
    if (!productName && types.includes("product")) productName = asText(node.name);
    const offers = [];
    if (types.includes("offer") || types.includes("aggregateoffer")) offers.push(node);
    const nested = node.offers;
    (Array.isArray(nested) ? nested : nested ? [nested] : []).forEach((offer) => offers.push(offer));
    offers.forEach((offer) => offerPrices.push(...pricesFromOffer(offer)));
  });

  const choosePrice = (prices) => {
    const amounts = [...new Set(prices.map((price) => price.amount))];
    if (amounts.length !== 1) return { amount: null, currency: null };
    const currencies = [...new Set(prices.map((price) => price.currency).filter(Boolean))];
    return { amount: amounts[0], currency: currencies.length === 1 ? currencies[0] : null };
  };

  const parseMoney = (text) => {
    const s = String(text || "").replace(/\s+/g, " ").trim();
    if (!s || s.length > 40) return null;
    if (/shipping|delivery|tax|installment|monthly|subtotal|\bmo\b|\/\s*mo|per\s+month|was|compare/i.test(s)) return null;
    if (/\d\s*[-–—]\s*\d|\d\s+to\s+\d/i.test(s)) return null;
    if (!/(?:USD|EUR|GBP|CAD|AUD|JPY|CNY|[$€£])\s*\d|\d[\d,]*(?:\.\d+)?\s*(?:USD|EUR|GBP|CAD|AUD|JPY|CNY)/i.test(s)) return null;
    const amount = oneNumber(s);
    if (amount == null) return null;
    const code = s.match(/\b(USD|EUR|GBP|CAD|AUD|JPY|CNY)\b/i);
    return { amount, currency: code ? code[1].toUpperCase() : null };
  };

  const ownText = (el) => {
    let text = "";
    el.childNodes.forEach((node) => {
      if (node.nodeType === 3) text += node.nodeValue;
    });
    return text.replace(/\s+/g, " ").trim();
  };

  const domOrderTotal = () => {
    const labelRe = /^(order total|grand total|cart total|estimated total|total due|amount due|total)\s*[:|]?\s*(.*)$/i;
    const found = [];
    const nodes = document.body ? document.body.querySelectorAll("span, div, dt, th, p, strong, b, label, td") : [];
    for (let i = 0; i < nodes.length && i < 4000; i++) {
      const el = nodes[i];
      if (struck(el)) continue;
      const labelText = ownText(el);
      if (!labelText || labelText.length > 80) continue;
      const match = labelText.match(labelRe);
      if (!match || /shipping|delivery|tax|installment|monthly|subtotal/i.test(match[1])) continue;
      const inline = match[2] ? parseMoney(match[2]) : null;
      if (inline) {
        found.push(inline);
        continue;
      }
      if (match[2]) continue;
      const row = el.parentElement;
      if (!row || struck(row)) continue;
      const nearby = [];
      row.querySelectorAll("span, b, strong, dd, td, div, p").forEach((child) => {
        if (child === el || struck(child)) return;
        const price = parseMoney(ownText(child));
        if (price) nearby.push(price);
      });
      const unique = [...new Set(nearby.map((price) => price.amount))];
      if (unique.length === 1) found.push(nearby[0]);
      else if (unique.length > 1) return { amount: null, currency: null };
    }
    return choosePrice(found);
  };

  const hostname = clip(location.hostname.replace(/^www\./i, ""));
  const priced = offerPrices.length ? choosePrice(offerPrices) : domOrderTotal();
  const h1 = document.querySelector("h1");

  return {
    page_url: clip(location.origin + location.pathname),
    hostname,
    title: clip(document.title),
    merchant_hint: clip(metaContent('meta[property="og:site_name"]') || metaContent('meta[name="application-name"]') || hostname),
    item_hint: clip(productName || (h1 ? h1.textContent : null)),
    category_hint: null,
    amount: priced.amount,
    currency: priced.currency
  };
}

extractPageContext();
