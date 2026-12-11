/**
 * AegisOne — Content Script Plugin: WhatsApp Web Guard
 * ======================================================
 * Watches incoming WhatsApp Web messages, extracts text + any URLs, and scans them
 * through AegisOne's real models (same scanPageText/scanURL pipeline as everywhere
 * else) via the SCAN_WHATSAPP_BATCH message to the background worker.
 *
 * Image hover-scanning on WhatsApp is handled generically by image-guard.js (it no
 * longer excludes web.whatsapp.com) rather than duplicated here.
 *
 * initWhatsappGuard() is only ever called when the "WhatsApp Guard" toggle in the
 * popup is on (main.js checks storedPlugins.enableWhatsappGuard before calling this),
 * so turning that toggle off genuinely stops this from running at all - not just
 * silencing a log line, which is what the previous stub version of this file did.
 */

export function initWhatsappGuard() {
  if (location.hostname !== "web.whatsapp.com") return;
  if (window.__aegis_whatsapp_initialized) return;
  window.__aegis_whatsapp_initialized = true;

  const processedFingerprints = new Set();
  const retries = new Map();
  const messageQueue = [];
  let queueTimer = null;

  function safeSendMessage(msg) {
    if (typeof chrome === "undefined" || !chrome.runtime?.id) return Promise.resolve(null);
    try {
      return chrome.runtime.sendMessage(msg).catch(() => null);
    } catch (_) {
      return Promise.resolve(null);
    }
  }

  // Simple string hash for per-message dedup (not security-sensitive - only used to
  // avoid re-scanning the same bubble twice, same as elsewhere in the codebase).
  function simpleHash(str) {
    let hash = 0;
    for (let i = 0; i < str.length; i++) {
      hash = (hash << 5) - hash + str.charCodeAt(i);
      hash |= 0;
    }
    return "wsp_" + Math.abs(hash).toString(36);
  }

  function getActiveChatTitle() {
    const headerEl = document.querySelector("header div[title], header span[title], #main header span[dir]");
    return headerEl ? headerEl.getAttribute("title") || headerEl.innerText || "WhatsApp Chat" : "WhatsApp Chat";
  }

  // WhatsApp Web sometimes wraps outside links as https://l.wl.co/l?u=<real link>; the real destination is what must be scanned.
  function unwrapRedirector(href) {
    try {
      const u = new URL(href);
      if (u.hostname === "l.wl.co" || u.hostname === "l.facebook.com") {
        const real = u.searchParams.get("u");
        if (real && /^https?:\/\//i.test(real)) return real;
      }
    } catch (_) { /* keep as is */ }
    return href;
  }

  function getSender(bubble) {
    // WhatsApp stores "[10:45, 7/11/2026] Name: " on the message's text container.
    const holder = bubble.querySelector("[data-pre-plain-text]") || bubble.closest("[data-pre-plain-text]");
    const m = holder && /\]\s*(.*?):\s*$/.exec(holder.getAttribute("data-pre-plain-text") || "");
    return m ? m[1].slice(0, 80) : "";
  }

  function extractUrlsFromBubble(el, text) {
    const urls = new Set();
    el.querySelectorAll("a[href]").forEach(a => {
      const href = unwrapRedirector(a.getAttribute("href") || "");
      if (href && (href.startsWith("http://") || href.startsWith("https://")) && !href.includes("web.whatsapp.com")) {
        urls.add(href);
      }
    });
    if (text) {
      const urlRegex = /https?:\/\/[^\s<>"]+|www\.[^\s<>"]+/gi;
      (text.match(urlRegex) || []).forEach(m => {
        let u = m.replace(/[.,;!?)]+$/, "");
        if (!u.startsWith("http")) u = "http://" + u;
        urls.add(u);
      });
    }
    return Array.from(urls).slice(0, 6);
  }

  // Safe messages are left exactly as they are. A risky one gets a coloured outline and one small round icon; the
  // icon opens the exact reasons. (A text label on every message - "Checked: no threat found" - cluttered every chat.)
  function _ensureStyles() {
    if (document.getElementById("aegis-wsp-styles")) return;
    const st = document.createElement("style");
    st.id = "aegis-wsp-styles";
    st.textContent = `
      [data-aegis-risk="warn"] { outline: 2px solid rgba(245,158,11,.85) !important; outline-offset: 2px; border-radius: 8px; }
      [data-aegis-risk="danger"] { outline: 2px solid rgba(239,68,68,.95) !important; outline-offset: 2px; border-radius: 8px; }
      .aegis-wsp-dot { position: absolute; top: 3px; right: 3px; width: 18px; height: 18px; border-radius: 50%;
        display: flex; align-items: center; justify-content: center; font: 700 12px/1 -apple-system, "Segoe UI", sans-serif;
        color: #fff; cursor: pointer; z-index: 20; box-shadow: 0 1px 4px rgba(0,0,0,.4); border: 0; padding: 0; }
      .aegis-wsp-dot.warn { background: #f59e0b; } .aegis-wsp-dot.danger { background: #ef4444; }
      .aegis-wsp-pop { position: fixed; z-index: 2147483000; max-width: 340px; background: #111827; color: #e5e7eb;
        border-radius: 10px; padding: 12px 14px; font: 13px/1.45 -apple-system, "Segoe UI", Roboto, sans-serif;
        box-shadow: 0 8px 28px rgba(0,0,0,.5); border: 1px solid rgba(255,255,255,.08); }
      .aegis-wsp-pop h4 { margin: 0 0 6px; font-size: 13px; } .aegis-wsp-pop ul { margin: 0; padding-left: 16px; }
      .aegis-wsp-pop li { margin: 4px 0; } .aegis-wsp-pop .tip { margin-top: 8px; color: #9ca3af; font-size: 12px; }`;
    document.head.appendChild(st);
  }

  let _openPop = null;
  function _closePop() { if (_openPop) { _openPop.remove(); _openPop = null; } }
  document.addEventListener("click", (e) => { if (_openPop && !_openPop.contains(e.target)) _closePop(); }, true);

  function _showReasons(dot, level, riskScore, reasons) {
    _closePop();
    const pop = document.createElement("div");
    pop.className = "aegis-wsp-pop";
    const h = document.createElement("h4");
    h.textContent = level === "danger" ? `AegisOne: dangerous message (${riskScore}% risk)` : `AegisOne: be careful (${riskScore}% risk)`;
    h.style.color = level === "danger" ? "#f87171" : "#fbbf24";
    pop.appendChild(h);
    const ul = document.createElement("ul");
    (reasons.length ? reasons : ["A link or the wording in this message matches patterns seen in scams."]).forEach(r => {
      const li = document.createElement("li");
      li.textContent = String(r).slice(0, 400);       // text only: never build markup from server strings
      ul.appendChild(li);
    });
    pop.appendChild(ul);
    const tip = document.createElement("div");
    tip.className = "tip";
    tip.textContent = level === "danger"
      ? "Don't open the link or reply with any personal details. Ask the sender another way if you're unsure."
      : "Check who sent it and where the link really goes before you open it or type anything.";
    pop.appendChild(tip);
    document.body.appendChild(pop);
    const r = dot.getBoundingClientRect();
    pop.style.top = Math.min(window.innerHeight - pop.offsetHeight - 8, r.bottom + 6) + "px";
    pop.style.left = Math.max(8, Math.min(window.innerWidth - pop.offsetWidth - 8, r.right - pop.offsetWidth)) + "px";
    _openPop = pop;
  }

  function injectBadge(bubbleEl, verdict, riskScore, reasons) {
    if (!bubbleEl || verdict === "offline" || verdict === "scan_incomplete" || riskScore === -1) return;
    const isPhish = verdict === "phishing" || riskScore >= 76;
    const isWarn = !isPhish && (verdict === "suspicious" || riskScore >= 51);
    if (!isPhish && !isWarn) return;                   // safe: show nothing
    const level = isPhish ? "danger" : "warn";
    if (bubbleEl.dataset.aegisMarked) return;
    bubbleEl.dataset.aegisMarked = "1";
    _ensureStyles();
    if (isPhish) bubbleEl.dataset.aegisDanger = "1";
    // outline the speech bubble (the element around the text), not the full-width message row
    const box = bubbleEl.matches(".copyable-text") ? (bubbleEl.parentElement || bubbleEl)
      : (bubbleEl.querySelector(".copyable-text")?.parentElement || bubbleEl);
    if (box.dataset.aegisRisk) return;                  // the same bubble reached through another element: one icon only
    box.dataset.aegisRisk = level;
    if (isPhish) box.dataset.aegisDanger = "1";
    if (getComputedStyle(box).position === "static") box.style.position = "relative";
    bubbleEl = box;

    const dot = document.createElement("button");
    dot.type = "button";
    dot.className = `aegis-wsp-dot ${level}`;
    dot.textContent = isPhish ? "!" : "?";
    dot.title = `AegisOne: ${isPhish ? "dangerous" : "suspicious"} message (${riskScore}%) - click for details`;
    dot.setAttribute("aria-label", dot.title);
    dot.addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation();
      _showReasons(dot, level, riskScore, Array.isArray(reasons) ? reasons : (reasons ? [reasons] : []));
    });
    bubbleEl.appendChild(dot);
  }

  // A link inside a message that was judged dangerous is not opened without an explicit, informed choice.
  document.addEventListener("click", (ev) => {
    const a = ev.target instanceof Element ? ev.target.closest("a[href]") : null;
    if (!a || !a.closest("[data-aegis-danger='1']")) return;
    const href = unwrapRedirector(a.getAttribute("href") || "");
    ev.preventDefault();
    ev.stopImmediatePropagation();
    const go = window.confirm(`AegisOne blocked this link: it was flagged as dangerous.

${href.slice(0, 160)}

Open it anyway? (not recommended)`);
    if (go) window.open(href, "_blank", "noopener,noreferrer");
  }, true);

  function scanIncomingMessages() {
    const bubbles = document.querySelectorAll("div.message-in, div[data-id*='false'], div.copyable-text:not(.message-out)");

    bubbles.forEach(bubble => {
      if (bubble.dataset.aegisProcessed) return;

      const textEl = bubble.querySelector("span.selectable-text, div.selectable-text, span._ao3e");
      const rawText = textEl ? textEl.innerText.trim() : bubble.innerText.trim();
      if (!rawText || rawText.length < 2) return;

      const chatTitle = getActiveChatTitle();
      const urls = extractUrlsFromBubble(bubble, rawText);
      const fp = simpleHash(chatTitle + ":" + rawText);

      if (processedFingerprints.has(fp)) return;
      processedFingerprints.add(fp);
      bubble.dataset.aegisProcessed = "true";

      messageQueue.push({ text: rawText, urls, sender: getSender(bubble), chat_title: chatTitle, fingerprint: fp, bubbleEl: bubble });
    });

    if (messageQueue.length > 0 && !queueTimer) {
      queueTimer = setTimeout(flushBatchQueue, 1200);
    }
  }

  async function flushBatchQueue() {
    queueTimer = null;
    if (messageQueue.length === 0) return;

    // Messages that could not be scanned are released so the next pass picks them up again; they used to be marked
    // as done and were never checked (server briefly unreachable, or a scan that returned nothing for them).
    const release = (items) => items.forEach(it => {
      const n = (retries.get(it.fingerprint) || 0) + 1;
      retries.set(it.fingerprint, n);
      if (n > 3) return;                                // give up after 3 tries: no endless loop on a bad message
      processedFingerprints.delete(it.fingerprint);
      if (it.bubbleEl) delete it.bubbleEl.dataset.aegisProcessed;
    });

    const health = await safeSendMessage({ type: "CHECK_HEALTH" });
    if (!health || health.online === false) {
      messageQueue.splice(0).forEach(it => {            // offline does not count as a failed try
        processedFingerprints.delete(it.fingerprint);
        if (it.bubbleEl) delete it.bubbleEl.dataset.aegisProcessed;
      });
      queueTimer = setTimeout(() => { queueTimer = null; scanIncomingMessages(); }, 15000);
      return;
    }

    const currentBatch = messageQueue.splice(0, 15);
    const payloadMessages = currentBatch.map(item => ({
      text: item.text, urls: item.urls, sender: item.sender, chat_title: item.chat_title, fingerprint: item.fingerprint,
    }));

    const res = await safeSendMessage({ type: "SCAN_WHATSAPP_BATCH", payload: { messages: payloadMessages } });
    if (res?.ok && res.results) {
      const answered = new Set();
      res.results.forEach(r => {
        const matched = currentBatch.find(b => b.fingerprint === r.fingerprint);
        if (!matched) return;
        if (r.verdict === "scan_incomplete" || r.risk_score === -1) return;
        answered.add(matched.fingerprint);
        if (matched.bubbleEl) injectBadge(matched.bubbleEl, r.verdict, r.risk_score, r.reasons || r.reason);
      });
      release(currentBatch.filter(b => !answered.has(b.fingerprint)));
    } else {
      release(currentBatch);
    }

    // More than 15 waiting (a busy chat was just opened): keep going instead of waiting for the next new message.
    if (messageQueue.length > 0 && !queueTimer) queueTimer = setTimeout(flushBatchQueue, 300);
  }

  let scanTimer = null;
  const observer = new MutationObserver(() => { clearTimeout(scanTimer); scanTimer = setTimeout(scanIncomingMessages, 400); });

  function startObserver() {
    if (!document.body) { setTimeout(startObserver, 1000); return; }
    observer.observe(document.body, { childList: true, subtree: true });
    scanIncomingMessages();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", startObserver);
  } else {
    startObserver();
  }

  console.log("[AegisOne:WhatsAppGuard] Active — scanning incoming messages.");
}
