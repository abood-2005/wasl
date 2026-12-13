// English or Arabic for the seller site. Loaded in <head> before the page, after arabic.js.
//
// Each browser remembers its choice (the first time: the browser's own language). In Arabic
// the page goes right to left and every text the page shows is looked up in arabic.js, as it
// appears: the page's own text, messages, buttons, confirm boxes and the charts. The code
// itself stays in English, so values sent to the server never change.
(() => {
  const KEY = "mooda-seller-language";
  let saved = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {
    // Storage blocked: follow the browser.
  }
  const browserArabic = (navigator.language || "").toLowerCase().startsWith("ar");
  const language = saved === "ar" || saved === "en" ? saved : browserArabic ? "ar" : "en";
  const arabic = language === "ar";

  window.moodaLanguage = language;
  document.documentElement.lang = language;
  document.documentElement.dir = arabic ? "rtl" : "ltr";

  function setLanguage(next) {
    try {
      localStorage.setItem(KEY, next);
    } catch {
      // Without storage the choice lasts until the page closes.
    }
    window.location.reload();
  }

  // The switch: in the header beside Sign out, and on the sign-in page.
  function addSwitch() {
    if (document.querySelector(".language-switch")) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "sign-out-button language-switch";
    button.lang = arabic ? "en" : "ar";
    button.setAttribute("translate", "no");
    button.textContent = arabic ? "English" : "العربية";
    button.title = arabic ? "Show the seller site in English" : "عرض موقع البائع بالعربية";
    button.addEventListener("click", () => setLanguage(arabic ? "en" : "ar"));
    const signOut = document.querySelector("#seller-sign-out");
    const signIn = document.querySelector(".form-panel");
    if (signOut) signOut.before(button);
    else if (signIn) signIn.prepend(button);
  }

  window.moodaTranslate = (text) => text;
  if (!arabic) {
    document.addEventListener("DOMContentLoaded", addSwitch);
    return;
  }

  const source = window.moodaArabic ?? { words: {}, patterns: [] };
  const words = new Map(Object.entries(source.words));
  const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  // The longest fixed text first, so "Change {} orders to..." is tried before "Change {}".
  const patterns = source.patterns
    .map(([english, arabicText, strict]) => ({
      match: new RegExp(`^${english.split("{}").map(escape).join("(.+?)")}$`, "s"),
      fixed: english.replaceAll("{}", "").length,
      arabic: arabicText,
      strict: strict === "strict"
    }))
    .sort((a, b) => b.fixed - a.fixed);
  const LATIN = /[A-Za-z]/;
  // Where one message joins another: " · ", "; " (the activity log), or the end of a sentence.
  const JOIN = /( · |; |[.?!]\s)/;
  const cache = new Map();
  // ", " outside brackets: "2 × T-shirt (Black, size Large), 1 × Cap" is two pieces.
  const LIST = Symbol("list");
  function splitList(text) {
    const pieces = [];
    let depth = 0;
    let start = 0;
    for (let index = 0; index < text.length; index += 1) {
      const char = text[index];
      if (char === "(") depth += 1;
      else if (char === ")") depth = Math.max(0, depth - 1);
      else if (depth === 0 && char === "," && text[index + 1] === " ") {
        pieces.push(text.slice(start, index));
        start = index + 2;
      }
    }
    pieces.push(text.slice(start));
    return pieces;
  }

  function balanced(part) {
    let open = 0;
    for (const char of part) {
      if (char === "(") open += 1;
      else if (char === ")" && --open < 0) return false;
    }
    return open === 0;
  }

  function byPattern(text, depth, acrossJoins) {
    for (const pattern of patterns) {
      const found = pattern.match.exec(text);
      if (!found) continue;
      // First the patterns whose parts are single texts; a part holding two messages
      // ("{} off" around "2 orders · 4,000 IQD") is tried only after splitting fails.
      if (!acrossJoins && found.slice(1).some((part) => JOIN.test(part))) continue;
      // Each part keeps its brackets whole: "price {} ({})" isn't "price 1 (was 2), stock 3 (...)".
      if (!found.slice(1).every(balanced)) continue;
      const parts = found.slice(1).map((part) => lookUp(part, depth + 1) ?? part);
      // A short, general pattern ("{} in {}") only fits when its parts are numbers or
      // already Arabic, never someone's product or customer name.
      if (pattern.strict && parts.some((part) => LATIN.test(part))) continue;
      const result = pattern.arabic.replace(/\{(\d)\}/g, (_, number) => parts[number - 1]);
      // A general pattern ("{}: {}") that changed nothing leaves the text to the others.
      if (result !== text) return result;
    }
    return null;
  }

  // The Arabic for one text, or null when it isn't known.
  function lookUp(text, depth = 0) {
    if (words.has(text)) return words.get(text);
    // Deep enough for the activity log: "ORD-1001: 2 × T-shirt (Black, size Large), ...".
    if (depth > 12) return null;
    const single = byPattern(text, depth, false);
    if (single !== null) return single;
    // "Black 3": a known word and a number; "Baghdad 5,000 IQD": and an amount.
    const counted = /^(.*\D) (\d[\d,]*)( IQD)?$/.exec(text);
    if (counted && words.has(counted[1])) {
      return `${words.get(counted[1])} ${counted[2]}${counted[3] ? " د.ع" : ""}`;
    }
    // A known text with a full stop after it.
    if (text.length > 1 && text.endsWith(".") && !text.endsWith("..")) {
      const inner = lookUp(text.slice(0, -1), depth + 1);
      if (inner !== null && inner !== text.slice(0, -1)) return `${inner}.`;
    }
    // Joined parts: "Active · two-step on", "stock 0 → 6; sizes ...", several sentences in one
    // message, and, inside a longer text, a list: "Black, size Large" (not inside brackets).
    for (const [splitter, joiner] of [
      [" · ", " · "],
      ["; ", "؛ "],
      [/(?<=[.?!])\s+(?=\S)/, " "],
      [depth > 0 ? LIST : null, "، "]
    ]) {
      if (!splitter) continue;
      const pieces = splitter === LIST ? splitList(text) : text.split(splitter);
      if (pieces.length < 2) continue;
      const done = pieces.map((piece) => lookUp(piece, depth + 1));
      if (done.some((piece) => piece !== null)) {
        return done.map((piece, index) => piece ?? pieces[index]).join(joiner);
      }
    }
    return byPattern(text, depth, true);
  }

  // The text in Arabic, keeping the spaces around it; the text itself when unknown.
  function translate(text) {
    if (typeof text !== "string" || !LATIN.test(text)) return text;
    if (cache.has(text)) return cache.get(text);
    const trimmed = text.trim().replace(/\s+/g, " ");
    const found = lookUp(trimmed);
    const result = found === null ? text : text.replace(text.trim(), () => found);
    if (cache.size > 5000) cache.clear();
    cache.set(text, result);
    return result;
  }
  window.moodaTranslate = translate;

  const SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "CODE", "PRE"]);
  const ATTRIBUTES = ["placeholder", "title", "aria-label", "alt"];
  const keep = (element) => !element || element.closest("[translate='no'], [contenteditable='true']");

  function translateText(node) {
    const parent = node.parentElement;
    if (!parent || SKIP.has(parent.tagName) || keep(parent)) return;
    const next = translate(node.data);
    if (next !== node.data) node.data = next;
  }

  function translateElement(element) {
    if (SKIP.has(element.tagName) || keep(element)) return;
    for (const name of ATTRIBUTES) {
      const value = element.getAttribute(name);
      if (value) {
        const next = translate(value);
        if (next !== value) element.setAttribute(name, next);
      }
    }
    if (element.matches("input[type='button'], input[type='submit']") && element.value) {
      element.value = translate(element.value);
    }
  }

  function translateTree(root) {
    if (root.nodeType === Node.TEXT_NODE) {
      translateText(root);
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    translateElement(root);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.nodeType === Node.TEXT_NODE) translateText(node);
      else translateElement(node);
    }
  }

  // Everything the page adds or changes later: lists, messages, dialogs.
  new MutationObserver((changes) => {
    for (const change of changes) {
      if (change.type === "childList") change.addedNodes.forEach(translateTree);
      else if (change.type === "characterData") translateText(change.target);
      else translateElement(change.target);
    }
  }).observe(document.documentElement, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ATTRIBUTES
  });

  // Confirm, alert and prompt boxes.
  for (const name of ["alert", "confirm", "prompt"]) {
    const original = window[name].bind(window);
    window[name] = (message, ...rest) => original(translate(String(message ?? "")), ...rest);
  }

  // Dates the page writes with "en-GB": Arabic month and day names, with 0–9 digits.
  const ARABIC_DATES = "ar-IQ-u-nu-latn";
  for (const name of ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"]) {
    const original = Date.prototype[name];
    Date.prototype[name] = function (locales, options) {
      return original.call(this, locales === "en-GB" ? ARABIC_DATES : locales, options);
    };
  }

  // Charts draw on a canvas, not the page: their labels and tooltips are translated here.
  const translateLabel = (value) => (typeof value === "string" ? translate(value) : value);
  const wrapped = new WeakSet();
  const wrap = (callback) => {
    if (typeof callback !== "function" || wrapped.has(callback)) return callback;
    const translated = function (...args) {
      const value = callback.apply(this, args);
      return Array.isArray(value) ? value.map(translateLabel) : translateLabel(value);
    };
    wrapped.add(translated);
    return translated;
  };
  const chartPlugin = {
    id: "moodaArabic",
    beforeUpdate(chart) {
      const { data, options } = chart;
      if (Array.isArray(data.labels)) data.labels = data.labels.map(translateLabel);
      for (const dataset of data.datasets ?? []) dataset.label = translateLabel(dataset.label);
      const plugins = options?.plugins;
      if (!plugins) return;
      if (plugins.legend) plugins.legend.rtl = true;
      if (plugins.tooltip) {
        plugins.tooltip.rtl = true;
        const callbacks = plugins.tooltip.callbacks;
        if (callbacks) {
          for (const name of ["title", "label", "footer"]) {
            if (typeof callbacks[name] === "function") callbacks[name] = wrap(callbacks[name]);
          }
        }
      }
    }
  };

  document.addEventListener("DOMContentLoaded", () => {
    addSwitch();
    translateTree(document.documentElement);
    if (typeof window.Chart === "function") window.Chart.register(chartPlugin);
  });
})();
