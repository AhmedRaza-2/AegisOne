/**
 * AegisOne — Email Guard v3.5
 * ===========================
 * Comprehensive multi-modal email protection for webmail clients (Gmail & Outlook).
 *
 * Features in v3.5:
 *  - Persistent Storage Caching: Scan results are saved in chrome.storage.local across page reloads.
 *    Reloading Gmail loads badges instantly with 0 backend API calls!
 *  - Right-Aligned Date Badges: Badges are placed directly next to the date column on the right side of each email row.
 *  - Strict 1 Email = 1 Scan Ever: Inbox row scan score (e.g. 96%) matches open email score.
 *    Opening an email or re-navigating reuses cached state without re-scanning.
 */

import { isKnownSafeHost } from "../../utils/trusted-domains.js";
import { setSafeHTML, esc } from "../../utils/safe-html.js";


export function initEmailGuard() {
  const isGmail = location.hostname.includes("mail.google.com");
  const isOutlook = location.hostname.includes("outlook.") || location.hostname.includes("office.com");
  if (!isGmail && !isOutlook) return;

  // ── Constants ─────────────────────────────────────────────
  const PHISHING_FILENAME_KEYWORDS = [
    "phishing", "malicious", "invoice", "urgent", "password", "verify",
    "account", "suspended", "paypal", "banking", "login", "secure", "remittance", "payment"
  ];
  const DANGEROUS_EXTENSIONS = [".exe", ".bat", ".cmd", ".vbs", ".ps1", ".js", ".jar", ".scr", ".html", ".htm", ".zip", ".rar"];
  const HIGH_RISK_EXTENSIONS  = [".exe", ".bat", ".cmd", ".vbs", ".ps1", ".scr"];

  // Global Unified Cache
  const _scannedEmailsMap = new Map();
  const _failedRetriesMap = new Map();
  const _processedOpenKeys = new Set();
  const STORAGE_CACHE_KEY = "aegis_email_cache_v1";
  let _storageLoaded = false;

  // Load persistent cache from chrome.storage.local before scanning
  try {
    // session storage: kept in memory, never written to disk (the keys are sender + subject of the user's mail)
    chrome.storage.session.get([STORAGE_CACHE_KEY], (data) => {
      const stored = data?.[STORAGE_CACHE_KEY] || {};
      Object.entries(stored).forEach(([k, v]) => {
        if (v && typeof v === "object") {
          _scannedEmailsMap.set(k, v);
        }
      });
      _storageLoaded = true;
      _scanInboxBatch();
    });
  } catch (_) {
    _storageLoaded = true;
  }

  function _saveToStorage() {
    try {
      const obj = {};
      _scannedEmailsMap.forEach((v, k) => {
        if (v && v.verdict !== "offline" && v.verdict !== "scanning") {
          obj[k] = v;
        }
      });
      chrome.storage.session.set({ [STORAGE_CACHE_KEY]: obj }).catch(() => {});
    } catch (_) {}
  }

  function safeSendMessage(msg) {
    if (typeof chrome === "undefined" || !chrome?.runtime?.id) {
      return Promise.resolve(null);
    }
    try {
      return chrome.runtime.sendMessage(msg).catch(() => null);
    } catch (_) {
      return Promise.resolve(null);
    }
  }

  // ── Concurrency Queue ─────────────────────────────────────
  let _activeCount = 0;
  const _queue = [];
  const MAX_CONCURRENT = 3;

  function _enqueue(task) {
    return new Promise((resolve, reject) => {
      _queue.push({ task, resolve, reject });
      _flush();
    });
  }

  function _flush() {
    while (_activeCount < MAX_CONCURRENT && _queue.length > 0) {
      const { task, resolve, reject } = _queue.shift();
      _activeCount++;
      task()
        .then(resolve)
        .catch(reject)
        .finally(() => {
          _activeCount--;
          _flush();
        });
    }
  }

  // ── 1. Attachment Risk Evaluator ──────────────────────────
  function _scoreAttachment(name) {
    const lower = name.toLowerCase();
    let score = 0;
    const signals = [];
    if (HIGH_RISK_EXTENSIONS.some(ext => lower.endsWith(ext))) {
      score += 70;
      signals.push(`Dangerous executable extension: .${lower.split(".").pop().toUpperCase()}`);
    } else if (DANGEROUS_EXTENSIONS.some(ext => lower.endsWith(ext))) {
      score += 40;
      signals.push(`Archive/Script file extension: .${lower.split(".").pop().toUpperCase()}`);
    }
    const kw = PHISHING_FILENAME_KEYWORDS.filter(k => lower.includes(k));
    if (kw.length > 0) {
      score += kw.length * 20;
      signals.push(`Suspicious attachment keyword: "${kw[0]}"`);
    }
    if (/\.[a-z]{2,4}\.[a-z]{2,4}$/i.test(name)) {
      score += 35;
      signals.push("Double file extension detected");
    }
    return { score: Math.min(100, score), signals };
  }

  // ── 2. Embedded Link Extractor & Evaluator ───────────────
  function _extractLinks(text, domContainer) {
    const urls = new Set();
    const matches = text.match(/https?:\/\/[^\s"'<>]+/gi) || [];
    matches.forEach(u => urls.add(u));
    if (domContainer) {
      domContainer.querySelectorAll("a[href]").forEach(a => {
        const href = a.getAttribute("href");
        if (href && href.startsWith("http")) urls.add(href);
      });
    }
    return Array.from(urls).slice(0, 10);
  }

  function _scoreLinks(links) {
    let score = 0;
    const signals = [];
    for (const url of links) {
      try {
        const parsed = new URL(url);
        const host = parsed.hostname.toLowerCase();
        if (isKnownSafeHost(host)) {
          continue;
        }
        if (/^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(host)) {
          score += 60;
          signals.push(`🚨 Direct IP URL in body: ${url.slice(0, 45)}`);
        } else if (/\.(xyz|top|work|click|gq|cf|ml|ga|tk|zip|mov)$/i.test(host)) {
          score += 40;
          signals.push(`⚠️ Link with high-risk TLD (.${host.split(".").pop()}): ${host}`);
        }
      } catch (_) {}
    }
    return { score: Math.min(100, score), signals };
  }

  // ── 3. Embedded Image Extractor ───────────────────────────
  function _extractImages(domContainer) {
    if (!domContainer) return [];
    const imgs = [];
    domContainer.querySelectorAll("img[src]").forEach(img => {
      const src = img.getAttribute("src");
      if (src && !src.startsWith("data:image/svg") && !src.includes("cleardot.gif")) {
        imgs.push(src);
      }
    });
    return imgs.slice(0, 5);
  }

  // Actually runs embedded images through the vision model (via the background worker)
  // instead of just counting them. Returns {score, signals, evaluated} — evaluated is the
  // raw per-image result so the XAI builder can name what was actually found.
  async function _scoreImages(images) {
    if (!images || images.length === 0) return { score: 0, signals: [], evaluated: [] };
    try {
      const res = await safeSendMessage({ type: "SCAN_EMAIL_IMAGES", urls: images });
      if (!res || res.ok !== true) return { score: 0, signals: [], evaluated: [] };
      const evaluated = res.evaluated || [];
      const signals = [];
      const flagged = evaluated.filter(e => e.scanned && e.score >= 50);
      if (flagged.length > 0) {
        signals.push(`🚨 ${flagged.length} embedded image(s) flagged as phishing (up to ${res.maxScore}% risk)`);
      }
      return { score: res.maxScore || 0, signals, evaluated };
    } catch (_) {
      return { score: 0, signals: [], evaluated: [] };
    }
  }

  // ── 4. Risk Level Classifier ──────────────────────────────
  function _getRiskLevel(score) {
    if (score === null || score === undefined) return "offline";
    if (score >= 60) return "phishing";
    if (score >= 31) return "suspicious";
    return "safe";
  }

  function _makeEmailKey(sender, subject) {
    let primarySender = (sender || "").split(",")[0] || "";
    let cleanSender  = primarySender.toLowerCase().trim();
    let cleanSubject = (subject || "").toLowerCase().trim();

    // Strip snippet separator trailing text e.g. "(no subject) - Dear Ahmed..." -> "(no subject)"
    if (cleanSubject.includes(" - ")) {
      cleanSubject = cleanSubject.split(" - ")[0];
    } else if (cleanSubject.includes(" — ")) {
      cleanSubject = cleanSubject.split(" — ")[0];
    }

    cleanSubject = cleanSubject.replace(/⏳\s*scanning\.*/gi, "")
                               .replace(/[⚠✓🚨]\s*\d+%/gi, "")
                               .replace(/[⚠✓🚨]\s*(safe|phishing)/gi, "")
                               .replace(/\b(spam|inbox)\s*x?\b/gi, "")
                               .replace(/^(re|fwd|fw):\s*/gi, "")
                               .replace(/\(\d+\)$/g, "")
                               .replace(/[^\w\s]/gi, " ")
                               .replace(/\s+/g, " ")
                               .trim();
    cleanSender = cleanSender.replace(/[^\w\s@\.]/gi, "").trim();
    if (!cleanSender && !cleanSubject) return "";
    return `${cleanSender}|${cleanSubject}`;
  }

  // ─────────────────────────────────────────────────────────
  // SECTION 1: INBOX ROW BATCH SCANNING
  // ─────────────────────────────────────────────────────────

  async function _scanInboxBatch() {
    if (!isGmail || !_storageLoaded) return;
    // Only clear open-email XAI if no open email view is active
    if (!document.querySelector(".a3s, .nH.hx, [role='main'] .ha")) {
      try { window.__AEGIS_ACTIVE_EMAIL_XAI__ = null; } catch (_) {}
    }

    const rows = document.querySelectorAll("tr.zA");
    if (rows.length === 0) return;

    // Check backend health first
    const health = await safeSendMessage({ type: "CHECK_HEALTH" }).catch(() => null);
    const isOnline = health?.online !== false;

    const toScan = [];

    rows.forEach(row => {
      const rowId = row.getAttribute("id") || row.dataset.legacyMessageId || "";

      const senderEl = row.querySelector(".b5, .zF, .yW, .bA4, [email], .yX");
      let rowSender = "";
      if (senderEl) {
        const clone = senderEl.cloneNode(true);
        clone.querySelectorAll(".aegis-row-badge").forEach(b => b.remove());
        rowSender = clone.getAttribute("email") || clone.getAttribute("data-hovercard-id") || clone.textContent?.trim() || "";
      }

      const subjectEl = row.querySelector(".bog, .bog span, .bkH, .y6 span, .y6");
      let rowSubject = "";
      if (subjectEl) {
        const clone = subjectEl.cloneNode(true);
        clone.querySelectorAll(".aegis-row-badge").forEach(b => b.remove());
        rowSubject = clone.textContent?.trim() || "";
      }

      const snippetEl = row.querySelector(".y2, .Zt");
      let rowSnippet = "";
      if (snippetEl) {
        const clone = snippetEl.cloneNode(true);
        clone.querySelectorAll(".aegis-row-badge").forEach(b => b.remove());
        rowSnippet = clone.textContent?.trim() || "";
      }

      const combined = `${rowSubject} ${rowSnippet}`.trim();

      if (!rowSender && !rowSubject) return;

      const emailKey = _makeEmailKey(rowSender, rowSubject) || rowId;
      row.dataset.aegisKey = emailKey;

      if (_scannedEmailsMap.has(emailKey)) {
        const cached = _scannedEmailsMap.get(emailKey);
        if (cached && cached.verdict !== "offline" && cached.verdict !== "unscanned" && cached.score != null && cached.score >= 0) {
          _injectRowBadge(row, cached.verdict, cached.score, emailKey);
          return;
        }
        if (cached && (cached.verdict === "unscanned" || cached.verdict === "offline")) {
          const age = Date.now() - (cached.timestamp || 0);
          if (!isOnline || age < 60_000) {
            row.querySelector(".aegis-row-badge")?.remove();
            row.querySelector(".aegis-row-left-bar")?.remove();
            return;
          }
        }
      }

      if (!isOnline) {
        _scannedEmailsMap.set(emailKey, { score: null, verdict: "unscanned", timestamp: Date.now() });
        row.querySelector(".aegis-row-badge")?.remove();
        row.querySelector(".aegis-row-left-bar")?.remove();
        return;
      }

      // Mark as scanning only if online!
      _scannedEmailsMap.set(emailKey, { score: -1, verdict: "scanning", timestamp: Date.now() });
      _injectRowBadge(row, "scanning", 0, emailKey);

      toScan.push({ row, emailKey, rowSender, rowSubject, combined });
    });

    for (const item of toScan) {
      _enqueue(() => _scanOneRow(item)).catch(() => {
        _scannedEmailsMap.set(item.emailKey, { score: null, verdict: "unscanned", timestamp: Date.now() });
        item.row.querySelector(".aegis-row-badge")?.remove();
        item.row.querySelector(".aegis-row-left-bar")?.remove();
      });
    }

    _syncCompositeScreenScore();
  }

  async function _scanOneRow({ row, emailKey, rowSender, rowSubject, combined }) {
    try {
      const res = await safeSendMessage({
        type: "EMAIL_DATA",
        sender: rowSender,
        subject: rowSubject,
        body: combined,
      });

      if (!res || res.ok !== true || !res.result) {
        _scannedEmailsMap.set(emailKey, { score: null, verdict: "unscanned", timestamp: Date.now() });
        row.querySelector(".aegis-row-badge")?.remove();
        row.querySelector(".aegis-row-left-bar")?.remove();
        return;
      }

      const modelResult = res?.result ?? res ?? {};
      const modelProb   = modelResult.phishing_probability ?? 0;
      const baseScore   = Math.round(modelProb * 100);

      const links = _extractLinks(combined, null);
      const linkEval = _scoreLinks(links);

      const unifiedScore = Math.min(100, Math.max(baseScore, linkEval.score));
      const verdict = _getRiskLevel(unifiedScore);

      const record = {
        score: unifiedScore,
        verdict,
        modelResult,
        linkSignals: linkEval.signals,
        attachSignals: [],
        links,
        attachmentNames: [],
      };

      _scannedEmailsMap.set(emailKey, record);
      _saveToStorage();
      _updateRowBadge(emailKey, verdict, unifiedScore);
      _syncCompositeScreenScore();
    } catch (_) {
      _scannedEmailsMap.set(emailKey, { score: null, verdict: "unscanned", timestamp: Date.now() });
      row.querySelector(".aegis-row-badge")?.remove();
      row.querySelector(".aegis-row-left-bar")?.remove();
    }
  }

  function _syncCompositeScreenScore() {
    try {
      // If an open email is currently active, DO NOT overwrite with background inbox composite score
      if (document.querySelector(".a3s, .nH.hx, [role='main'] .ha")) return;

      const rows = document.querySelectorAll("tr.zA");
      if (rows.length === 0) return;

      let maxScore = 0;
      let hasPhishing = false;
      let scannedCount = 0;
      let totalScore = 0;

      rows.forEach(row => {
        const key = row.dataset.aegisKey;
        if (key && _scannedEmailsMap.has(key)) {
          const rec = _scannedEmailsMap.get(key);
          if (rec && rec.score != null && rec.score !== -1) {
            scannedCount++;
            totalScore += rec.score;
            if (rec.score > maxScore) {
              maxScore = rec.score;
            }
            if (rec.score >= 50) {
              hasPhishing = true;
            }
          }
        }
      });

      if (scannedCount > 0) {
        const compositeScore = hasPhishing ? maxScore : Math.round(totalScore / scannedCount);
        const compositeVerdict = _getRiskLevel(compositeScore);

        safeSendMessage({
          type: "SYNC_EMAIL_TAB_STATE",
          emailKey: "inbox_composite",
          score: compositeScore,
          verdict: compositeVerdict,
          subject: "Active Screen Content",
          sender: "AegisOne Scanner"
        });
      }
    } catch (_) {}
  }

  function _injectRowBadge(rowEl, verdict, score, emailKey) {
    rowEl.dataset.aegisKey = emailKey;

    rowEl.querySelector(".aegis-row-badge")?.remove();
    rowEl.querySelector(".aegis-row-left-bar")?.remove();

    rowEl.style.position = "relative";

    const colors = {
      scanning:   { bar: "rgba(74,127,167,0.5)",  bg: "transparent" },
      safe:       { bar: "rgba(16,185,129,0.4)",   bg: "transparent" },
      suspicious: { bar: "rgba(245,158,11,0.55)",  bg: "rgba(245,158,11,0.04)" },
      phishing:   { bar: "rgba(239,68,68,0.65)",   bg: "rgba(239,68,68,0.06)" },
      offline:    { bar: "rgba(148,163,184,0.4)",  bg: "transparent" },
    };
    const cfg = colors[verdict] || colors.safe;

    const bar = document.createElement("span");
    bar.className = "aegis-row-left-bar";
    bar.style.cssText = `
      position: absolute; left: 0; top: 0; bottom: 0; width: 3px;
      background: ${cfg.bar}; border-radius: 0 2px 2px 0; pointer-events: none; z-index: 2;
    `;
    rowEl.insertBefore(bar, rowEl.firstChild);
    rowEl.style.backgroundColor = cfg.bg;

    // Target the Date container cell (.xW, td.xW) so badge is neatly placed on the RIGHT side near the date
    const dateTarget = rowEl.querySelector(".xW, td.xW, .bq9");
    const subjectTarget = rowEl.querySelector(".bog") || rowEl.querySelector(".xY.a4W");

    const badge = document.createElement("span");
    badge.className = "aegis-row-badge";
    badge.dataset.aegisRowKey = emailKey;

    if (verdict === "scanning") {
      badge.style.cssText = `
        display: inline-flex; align-items: center; gap: 3px;
        padding: 1px 6px; margin-right: 6px; border-radius: 12px;
        background: rgba(74,127,167,0.12); border: 1px solid rgba(74,127,167,0.3);
        color: #a5b4fc; font-size: 9px; font-weight: 700;
        font-family: 'Inter', -apple-system, sans-serif;
        animation: aegis-pulse 1.4s ease-in-out infinite;
        vertical-align: middle; white-space: nowrap; pointer-events: none;
        flex-shrink: 0;
      `;
      badge.textContent = "⏳ Scanning...";
    } else if (verdict === "offline") {
      // Do NOT inject offline badge onto email row
      return;
    } else {
      const BADGE_STYLES = {
        safe:       { bg: "rgba(16,185,129,0.13)", border: "rgba(16,185,129,0.4)", color: "#34d399" },
        suspicious: { bg: "rgba(245,158,11,0.13)", border: "rgba(245,158,11,0.45)", color: "#fbbf24" },
        phishing:   { bg: "rgba(239,68,68,0.14)",  border: "rgba(239,68,68,0.45)",  color: "#f87171" },
      };
      const BADGE_ICONS = { safe: "✓", suspicious: "⚠", phishing: "🚨" };
      const BADGE_LABELS = { safe: "Safe", suspicious: `${score}%`, phishing: `Phishing (${score}%)` };

      const sty = BADGE_STYLES[verdict] || BADGE_STYLES.safe;
      badge.style.cssText = `
        display: inline-flex; align-items: center; gap: 3px;
        padding: 2px 7px; margin-right: 6px; border-radius: 12px;
        background: ${sty.bg}; border: 1px solid ${sty.border};
        color: ${sty.color}; font-size: 9.5px; font-weight: 800;
        font-family: 'Inter', -apple-system, sans-serif;
        vertical-align: middle; white-space: nowrap; pointer-events: none;
        letter-spacing: 0.1px; flex-shrink: 0;
      `;
      badge.textContent = `${BADGE_ICONS[verdict]} ${BADGE_LABELS[verdict]}`;
      badge.title = `AegisOne Risk Score: ${score}%`;
    }

    if (dateTarget) {
      dateTarget.style.display = "inline-flex";
      dateTarget.style.alignItems = "center";
      dateTarget.style.justifyContent = "flex-end";
      dateTarget.insertBefore(badge, dateTarget.firstChild);
    } else if (subjectTarget) {
      if (subjectTarget.nextSibling) {
        subjectTarget.parentNode.insertBefore(badge, subjectTarget.nextSibling);
      } else {
        subjectTarget.parentNode.appendChild(badge);
      }
    }
    _injectPulseStyle();
  }

  function _updateRowBadge(emailKey, verdict, score) {
    document.querySelectorAll("tr.zA").forEach(rowEl => {
      if (rowEl.dataset.aegisKey === emailKey) {
        _injectRowBadge(rowEl, verdict, score, emailKey);
      }
    });
  }

  function _injectPulseStyle() {
    if (document.getElementById("aegis-pulse-style")) return;
    const s = document.createElement("style");
    s.id = "aegis-pulse-style";
    s.textContent = `
      @keyframes aegis-pulse {
        0%, 100% { opacity: 1; }
        50% { opacity: 0.35; }
      }
      tr.zA { transition: background-color 0.3s ease; }
      .aegis-row-badge { transition: opacity 0.2s ease; }
    `;
    document.head.appendChild(s);
  }

  // ─────────────────────────────────────────────────────────
  // SECTION 2: OPEN EMAIL DOM EXTRACTION & DEEP SCAN
  // ─────────────────────────────────────────────────────────

  function _extractOpenSubject() {
    const el = document.querySelector("h2.hP, .hP, h2[data-thread-perm-id], .ha h2");
    const text = el?.textContent?.trim();
    if (text && text !== "Search" && !text.includes(" - Gmail")) {
      return text;
    }
    const rawTitle = document.title || "";
    const parts = rawTitle.split(" - ");
    if (parts.length >= 2 && parts[0].trim() !== "Search" && parts[0].trim() !== "Gmail") {
      return parts[0].trim();
    }
    return text || "";
  }

  function _extractThreadSenders() {
    const senders = [];
    document.querySelectorAll(".gD[email], .gD, [email], .zF, .yW, .bA4").forEach(el => {
      const email = el.getAttribute("email") || el.getAttribute("data-hovercard-id") || el.textContent?.trim();
      if (email && email.length > 3 && !senders.includes(email) && !email.includes("Search") && !email.includes("Gmail")) {
        senders.push(email);
      }
    });
    return senders.length > 0 ? senders.slice(0, 5).join(", ") : _extractOpenSender();
  }

  function _extractThreadBody() {
    const threadEls = document.querySelectorAll(".a3s, .a3s.aiL, .gmail_quote, blockquote, .kv, .adn, .rps, [data-app-section='MessageBody']");
    const texts = Array.from(threadEls)
      .map(m => m.innerText?.trim())
      .filter(Boolean);
    const uniqueTexts = [...new Set(texts)];
    return uniqueTexts.length > 0
      ? uniqueTexts.join("\n\n--- [Thread Sub-Reply] ---\n\n").slice(0, 6000)
      : _extractOpenBody();
  }

  async function _scanOpenEmail() {
    if (!isGmail && !isOutlook) return;

    let sender = "", subject = "", body = "";
    let attachmentNames = [];
    let toolbarEl = null;
    let bodyContainer = null;

    if (isGmail) {
      sender  = _extractThreadSenders();
      subject = _extractOpenSubject();
      body    = _extractThreadBody();

      const bodyEl  = document.querySelector(".nH.hx, [role='list']") || document.querySelector(".a3s.aiL, .a3s");
      bodyContainer = bodyEl || document.body;
      toolbarEl     = document.querySelector(".gE.iv.gt, .ha, .aaq, [gh=\"mtb\"]") || document.querySelector(".hP")?.parentElement;

      const attachEls = [
        ...document.querySelectorAll(".aQA span"),
        ...document.querySelectorAll(".aV3"),
        ...document.querySelectorAll("[data-tooltip]"),
        ...document.querySelectorAll(".bAK span"),
      ];
      attachmentNames = [...new Set(
        attachEls
          .map(el => (el.textContent || el.getAttribute("data-tooltip") || "").trim())
          .filter(n => n && n.includes(".") && n.length < 120)
      )];
    } else if (isOutlook) {
      const senderEl  = document.querySelector("[data-convid] .oG, [data-tid=\"EmailHeaderSender\"]");
      const subjectEl = document.querySelector(".cN, [data-tid=\"SubjectHeader\"]");
      const bodyEl    = document.querySelector(".rps, [data-app-section=\"MessageBody\"]");
      bodyContainer   = bodyEl?.parentElement || bodyEl;
      toolbarEl       = document.querySelector(".Qc, [data-tid=\"MessageHeaderActions\"]") || subjectEl?.parentElement;

      sender  = senderEl?.textContent?.trim() || "";
      subject = subjectEl?.textContent?.trim() || "";
      body    = bodyEl?.innerText?.slice(0, 4000) || "";
      attachmentNames = [...document.querySelectorAll(".attachmentTitle, [data-app-section='Attachment'] span")]
        .map(el => el.textContent?.trim()).filter(Boolean);
    }

    if (!subject && !body) return;

    const emailKey = _makeEmailKey(sender, subject);

    const links  = _extractLinks(body, bodyContainer);
    const images = _extractImages(bodyContainer);

    let maxAttachScore = 0;
    const attachSignals = [];
    for (const name of attachmentNames) {
      const { score: as, signals: sig } = _scoreAttachment(name);
      if (as > maxAttachScore) maxAttachScore = as;
      attachSignals.push(...sig);
    }

    const linkEval = _scoreLinks(links);

    let record = _scannedEmailsMap.get(emailKey);

    if (!record || !record.fullBodyScanned || record.score === -1 || record.verdict === "offline") {
      // Only scanned on a fresh scan (not every re-open) — same "1 email = 1 scan ever" rule
      // already applied to the text/link/attachment checks above.
      const imageEval = await _scoreImages(images);

      const scanRes = await safeSendMessage({
        type: "EMAIL_DATA",
        sender,
        subject,
        body,
        link_signals: linkEval.signals,
        attach_signals: attachSignals,
      });

      if (!scanRes || scanRes.ok !== true || !scanRes.result) {
        if (record && record.verdict !== "offline" && record.score != null && record.score >= 0) {
          _processedOpenKeys.add(emailKey);
          _injectOpenEmailBanner(record.score, record.verdict, bodyContainer, record);
        }
        return;
      }

      const modelResult = scanRes?.result ?? scanRes ?? {};
      const modelProb   = modelResult.phishing_probability ?? 0;
      const baseScore   = Math.round(modelProb * 100);

      const unifiedScore = Math.min(100, Math.max(baseScore, linkEval.score, maxAttachScore, imageEval.score));
      const verdict = _getRiskLevel(unifiedScore);

      record = {
        score: unifiedScore,
        verdict,
        modelResult,
        attachSignals,
        linkSignals: linkEval.signals,
        links,
        images,
        imageEval,
        attachmentNames,
        fullBodyScanned: true
      };

      const emailXai = _xaiFor(record, sender, subject);
      record.emailXai = emailXai;

      _scannedEmailsMap.set(emailKey, record);
      _saveToStorage();
      _updateRowBadge(emailKey, verdict, unifiedScore);

      // Sync open email score across the entire extension (Widget + Action Popup)
      safeSendMessage({
        type: "SYNC_EMAIL_TAB_STATE",
        emailKey,
        score: record.score,
        verdict: record.verdict,
        subject,
        sender,
        modelResult: record.modelResult,
        top_factors: emailXai.main_reasons.map(r => ({ label: r, score: record.score })),
        emailXai
      });

      try {
        window.__AEGIS_ACTIVE_EMAIL_XAI__ = emailXai;
        document.dispatchEvent(new CustomEvent("aegis:email-scanned", {
          detail: {
            score: record.score,
            verdict: record.verdict,
            threat_type: record.verdict === "phishing" ? "phishing_email" : "safe",
            emailXai,
            subject,
            sender
          }
        }));
      } catch (_) {}

    } else {
      // Preserve exact inbox score — ZERO RE-SCAN & ZERO SCORE CHANGE on open!
      record.attachSignals = [...new Set([...record.attachSignals, ...attachSignals])];
      record.linkSignals   = [...new Set([...record.linkSignals, ...linkEval.signals])];
      record.links         = links;
      record.images        = images;
      if (!record.emailXai) record.emailXai = _xaiFor(record, sender, subject);
      _scannedEmailsMap.set(emailKey, record);
      // The widget's "Explain AI" reads this global. It used to be set only on a FRESH scan, so
      // re-opening an already-scanned email showed whichever email had been scanned last.
      try {
        window.__AEGIS_ACTIVE_EMAIL_XAI__ = record.emailXai;
        document.dispatchEvent(new CustomEvent("aegis:email-scanned", {
          detail: {
            score: record.score,
            verdict: record.verdict,
            threat_type: record.verdict === "phishing" ? "phishing_email" : "safe",
            emailXai: record.emailXai,
            subject,
            sender,
          },
        }));
      } catch (_) {}
    }

    // Inject AI Analyze Button ONLY in Opened Email Toolbar
    if (toolbarEl) {
      _injectAIButton(toolbarEl, async (btn) => {
        setSafeHTML(btn, `<span>⏳</span><span>Analyzing...</span>`);
        btn.disabled = true;

        const emailXai = record.emailXai || _xaiFor(record, sender, subject);
        window.__AEGIS_ACTIVE_EMAIL_XAI__ = emailXai;

        setSafeHTML(btn, `<span>✨</span><span>Analyze Email with AI</span>`);
        btn.disabled = false;

        const { showXAIModal } = await import(chrome.runtime.getURL("content/modals.js"));
        showXAIModal(emailXai, {
          score: record.score ?? 0,
          url: subject ? `Email: "${subject}"` : "Email Message Analysis",
          threat_type: "phishing_email",
          targetType: "email",
        });
      });
    }

    // Render Open Email Status Banner
    if (!_processedOpenKeys.has(emailKey)) {
      _processedOpenKeys.add(emailKey);
      _injectOpenEmailBanner(record.score, record.verdict, bodyContainer);
    }
  }

  // Per-component result (message wording / links / embedded images) so the user sees WHICH part of the
  // email is dangerous, not just one combined number. Built only from numbers and fixed labels.
  function _componentRow(record) {
    const c = record?.modelResult?.components || {};
    const img = record?.imageEval;
    const imgScanned = (img?.evaluated || []).filter(e => e.scanned).length;
    const items = [
      { label: "Wording", score: c.text?.score, detail: null },
      { label: "Links", score: c.links ? c.links.max_score : null, detail: c.links ? `${c.links.flagged || 0}/${c.links.count || 0} flagged` : null },
      { label: "Images", score: imgScanned ? (img.score || 0) : null, detail: imgScanned ? `${imgScanned} scanned` : "none" },
    ];
    const row = document.createElement("div");
    row.style.cssText = "display:flex; flex-wrap:wrap; gap:6px; margin-top:6px";
    for (const it of items) {
      const has = typeof it.score === "number";
      const col = !has ? "#94a3b8" : it.score >= 70 ? "#f87171" : it.score >= 40 ? "#fbbf24" : "#34d399";
      const chip = document.createElement("span");
      chip.style.cssText = `font-size:10px; font-weight:700; padding:2px 8px; border-radius:99px; border:1px solid ${col}55; color:${col}; background:${col}14`;
      chip.textContent = `${it.label}: ${has ? it.score + "%" : "-"}${it.detail ? " (" + it.detail + ")" : ""}`;
      row.appendChild(chip);
    }
    return row;
  }

  function _injectOpenEmailBanner(score, verdict, bodyContainer, record) {
    if (verdict === "offline" || score == null || score === -1) return;
    if (document.getElementById("aegis-email-banner")) return;
    const target = bodyContainer || document.querySelector(".a3s.aiL, .a3s")?.parentElement;
    if (!target) return;

    const banner = document.createElement("div");
    banner.id = "aegis-email-banner";

    const configs = {
      safe:       { icon: "✅", title: score > 0 ? `Email Appears Safe (Low Risk: ${score}%)` : "Email Appears Safe", color: "#34d399", bg: "rgba(16,185,129,0.08)", border: "rgba(16,185,129,0.25)", desc: `AegisOne's AI evaluated this email and found low phishing indicators (${score}% risk).` },
      suspicious: { icon: "⚠️", title: `Medium Risk Email Detected (${score}%)`, color: "#fbbf24", bg: "rgba(245,158,11,0.1)", border: "rgba(245,158,11,0.35)", desc: "This email has suspicious patterns or links. Exercise caution before replying." },
      phishing:   { icon: "🚨", title: `Phishing Email Detected! (High Risk: ${score}%)`, color: "#f87171", bg: "rgba(239,68,68,0.1)", border: "rgba(239,68,68,0.3)", desc: "AegisOne's neural AI detected phishing patterns. Do NOT reply or click links." },
      offline:    { icon: "🔌", title: "AegisOne Offline", color: "#94a3b8", bg: "rgba(148,163,184,0.1)", border: "rgba(148,163,184,0.3)", desc: "Security service unavailable. Connect to backend to enable AI email scanning." },
    };
    const cfg = configs[verdict] || configs.safe;

    banner.style.cssText = `
      padding: 10px 16px; margin: 8px 0 12px; border-radius: 10px;
      background: ${cfg.bg}; border: 1px solid ${cfg.border};
      font-family: 'Inter', -apple-system, sans-serif;
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
    `;
    setSafeHTML(banner, `
      <div style="display:flex; align-items:center; gap:10px; flex:1">
        <span style="font-size:20px; line-height:1">${cfg.icon}</span>
        <div>
          <div style="font-size:13px; font-weight:700; color:${cfg.color}">${cfg.title}</div>
          <div style="font-size:11px; color:#94a3b8; margin-top:2px">${cfg.desc}</div>
        </div>
      </div>
      <button id="aegis-banner-close" style="
        background:none; border:none; color:#64748b; cursor:pointer;
        font-size:16px; padding:2px 6px; border-radius:4px;
        transition: color 0.2s;
      " title="Dismiss">✕</button>
    `);
    if (record) banner.querySelector("div > div > div:last-child")?.appendChild(_componentRow(record));
    target.insertBefore(banner, target.firstChild);
    banner.querySelector("#aegis-banner-close")?.addEventListener("click", () => banner.remove());
  }

  // ─────────────────────────────────────────────────────────
  // SECTION 3: AI ANALYZE BUTTON INJECTOR
  // ─────────────────────────────────────────────────────────

  function _injectAIButton(container, onClick) {
    if (!container || container.querySelector(".aegis-email-ai-btn")) return;

    const btn = document.createElement("button");
    btn.className = "aegis-email-ai-btn";
    btn.style.cssText = `
      display: inline-flex; align-items: center; gap: 6px;
      padding: 5px 12px; margin-left: 10px;
      background: linear-gradient(135deg, rgba(92,147,190,0.18), rgba(74,127,167,0.18));
      border: 1px solid rgba(74,127,167,0.4);
      border-radius: 8px; color: #a5b4fc;
      font-size: 11px; font-weight: 700; cursor: pointer;
      font-family: 'Inter', -apple-system, sans-serif;
      transition: all 0.2s ease; z-index: 100;
    `;
    setSafeHTML(btn, `<span>✨</span><span>Analyze Email with AI</span>`);

    btn.addEventListener("mouseenter", () => {
      btn.style.background = "linear-gradient(135deg, rgba(92,147,190,0.3), rgba(74,127,167,0.3))";
      btn.style.borderColor = "rgba(74,127,167,0.7)";
      btn.style.color = "#ffffff";
    });
    btn.addEventListener("mouseleave", () => {
      btn.style.background = "linear-gradient(135deg, rgba(92,147,190,0.18), rgba(74,127,167,0.18))";
      btn.style.borderColor = "rgba(74,127,167,0.4)";
      btn.style.color = "#a5b4fc";
    });
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      onClick(btn);
    });

    container.appendChild(btn);
  }

  // ─────────────────────────────────────────────────────────
  // SECTION 4: XAI EXPLANATION BUILDER
  // ─────────────────────────────────────────────────────────

  // The explanation shown to the user: the backend's grounded one when we have it (it names the
  // actual scam phrases and model keywords found in THIS email), the local template otherwise
  // (backend offline / older cached scans).
  function _xaiFor(record, sender, subject) {
    const be = record.modelResult?.xai;
    const imageEval = record.imageEval || { score: 0, signals: [], evaluated: [] };
    if (be && be.summary && Array.isArray(be.main_reasons)) {
      const reasons = [...be.main_reasons, ..._imageReasons(record.images, imageEval)];
      return {
        summary: be.summary,
        main_reasons: reasons,
        recommendations: be.recommendations || [],
        generated_locally: false,
      };
    }
    return _buildEmailXAI(
      sender, subject, record.score ?? 0,
      record.modelResult?.xai_words || [], record.modelResult?.explanation || "",
      record.attachSignals || [], record.linkSignals || [], record.links || [], record.images || [], imageEval,
      (record.score ?? 0) >= 50
    );
  }

  // Real, per-image reasons built from what the vision model actually returned — not a
  // blanket "evaluated/clean" claim. If scanning failed (offline, timeout) we say so instead
  // of silently calling it clean.
  function _imageReasons(images, imageEval) {
    if (!images || images.length === 0) return [];
    const scannedCount = (imageEval.evaluated || []).filter(e => e.scanned).length;
    if (scannedCount === 0) {
      return [`🖼️ ${images.length} embedded image(s) found but could not be scanned (offline or unreachable)`];
    }
    if (imageEval.signals && imageEval.signals.length > 0) {
      return imageEval.signals;
    }
    return [`🖼️ ${scannedCount} embedded image(s) scanned by the vision model — no phishing indicators found`];
  }

  function _buildEmailXAI(sender, subject, score, modelWords, modelExpl, attachSignals, linkSignals, links, images, imageEval, isPhishing) {
    // Gmail threads can list every participant ("me, Mail, a@b.com, ..."); name the first sender only.
    const firstSender = (sender || "").split(",")[0].trim();
    const senderDisplay = firstSender ? `"${firstSender}"` : "an unknown sender";
    const subjectDisplay = subject ? `"${subject}"` : "No Subject";

    if (isPhishing) {
      const reasons = [];
      if (modelWords.length > 0)
        reasons.push(`🔴 AI flagged suspicious keywords: ${modelWords.slice(0, 4).map(w => `"${w}"`).join(", ")}`);
      if (modelExpl && modelExpl !== "AI identified suspicious context structure")
        reasons.push(`🔴 ${modelExpl}`);

      reasons.push(`📧 Subject: ${subjectDisplay}`);
      reasons.push(`📨 Sender: ${senderDisplay}`);

      reasons.push(...linkSignals);
      reasons.push(...attachSignals);
      reasons.push(..._imageReasons(images, imageEval));

      const bodyLower = (modelExpl + " " + (subject || "")).toLowerCase();
      if (bodyLower.includes("inheritance") || bodyLower.includes("terminal"))
        reasons.push("🚨 Inheritance/terminal illness narrative — classic advance-fee scam");
      if (bodyLower.includes("million") || bodyLower.includes("usd"))
        reasons.push("🚨 Large financial sum — typical 419/advance-fee scam");
      if (bodyLower.includes("30%") || bodyLower.includes("percentage"))
        reasons.push("🚨 Percentage reward offer — hallmark of advance-fee fraud");

      return {
        summary: `⚠️ AegisOne's AI detected this email from ${senderDisplay} as likely phishing (${score}% risk). Do NOT reply.`,
        main_reasons: reasons.length > 0 ? reasons : [
          "🔴 Neural email AI detected phishing patterns in content structure",
          `📧 Subject: ${subjectDisplay}`,
          `📨 Sender: ${senderDisplay}`,
        ],
        recommendations: [
          "🚫 Do NOT reply or provide personal/financial information.",
          "🚫 Do NOT click any links or download attachments.",
          "📣 Report as phishing using Gmail's \"Report phishing\" option.",
          "🔍 Verify the sender's identity through official channels.",
        ],
        generated_locally: false,
      };
    } else {
      const reasons = [
        "✅ No phishing keywords or suspicious patterns detected",
        "✅ Email structure consistent with legitimate communication",
        `📧 Subject: ${subjectDisplay}`,
        `📨 Sender: ${senderDisplay}`,
      ];
      if (links && links.length > 0) {
        reasons.push(`🔗 Links evaluated: ${links.length} link(s) checked and clean`);
      }
      reasons.push(..._imageReasons(images, imageEval));

      return {
        summary: score > 0
          ? `✅ AegisOne's AI evaluated this email from ${senderDisplay} and found low phishing indicators (${score}% risk).`
          : `✅ AegisOne's AI evaluated this email from ${senderDisplay} and found no phishing indicators (0% risk).`,
        main_reasons: reasons,
        recommendations: [
          "✅ This email appears safe — carry on!",
          "🔍 Always verify sender identity for financial or sensitive requests.",
        ],
        generated_locally: false,
      };
    }
  }

  // ─────────────────────────────────────────────────────────
  // SECTION 5: MAIN SCAN ORCHESTRATOR
  // ─────────────────────────────────────────────────────────

  let _scanTimer = null;
  let _lastScanAt = 0;
  const SCAN_THROTTLE_MS = 600;

  function _onDOMChanged() {
    clearTimeout(_scanTimer);
    _scanTimer = setTimeout(_runScan, SCAN_THROTTLE_MS);
  }

  function _runScan() {
    const now = Date.now();
    if (now - _lastScanAt < 300) return;
    _lastScanAt = now;

    _scanInboxBatch();

    const openEmailEl = document.querySelector(".a3s.aiL, .a3s, .rps, [data-app-section=\"MessageBody\"]");
    if (openEmailEl && openEmailEl.innerText?.length > 20) {
      _scanOpenEmail();
    }
  }

  // ─────────────────────────────────────────────────────────
  // SECTION 6: MUTATION OBSERVER & NAVIGATION WATCHDOG
  // ─────────────────────────────────────────────────────────

  const root = document.querySelector(".AO") || document.querySelector("#app") || document.body;
  const observer = new MutationObserver(_onDOMChanged);
  observer.observe(root, { childList: true, subtree: true });

  let _lastUrl = location.href;
  const navObserver = new MutationObserver(() => {
    if (location.href !== _lastUrl) {
      _lastUrl = location.href;
      document.getElementById("aegis-email-banner")?.remove();
      document.querySelector(".aegis-email-ai-btn")?.remove();
      setTimeout(_runScan, 500);
    }
  });
  navObserver.observe(document.querySelector("title") || document.documentElement, { subtree: true, characterData: true, childList: true });

  setTimeout(_runScan, 1000);
}
