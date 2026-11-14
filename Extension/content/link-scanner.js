/**
 * AegisOne — Content Script: Link Scanner & Hover Preview
 * =========================================================
 * 1. Link Hover Preview — shows risk tooltip when hovering a link
 *    - Cache-first (no API delay for cached URLs)
 *    - Debounced (250ms hover before triggering)
 *
 * 2. Navigation Intercept — blocks clicks on risky links
 *
 * 3. Malicious Link Highlighting — marks dangerous links with a badge
 */

import { MSG, THRESHOLD, API_BASE, getApiBaseUrl } from "../../utils/constants.js";
import { isInternalURL, getRootDomain } from "../../utils/trusted-domains.js";
import { authFetch } from "../../utils/auth.js";
import { collectLinks, isInViewport } from "./dom-walk.js";
import { setSafeHTML, esc } from "../utils/safe-html.js";

const _badged = new WeakSet();

// Hover preview state
let _hoverTimeout = null;
let _tooltipEl = null;
let _scanVisibleTimeout = null;
let _hoverToken = 0;

// ── Exported entry point ───────────────────────────────
export function initLinkScanner() {
  _ensureTooltipEl();
  _ensureLinkStyles();

  // Badge visible links immediately (from cache if available)
  _scanVisibleLinks();

  // Attach hover and click listeners
  document.addEventListener("mouseover", _onHover);
  document.addEventListener("mouseout", _onOut);
  document.addEventListener("focusin", _onHover);
  document.addEventListener("focusout", _onOut);
  document.addEventListener("click", _onLinkClick, { capture: true });

  // Watch for new links (SPAs, infinite scroll, links whose href is rewritten after load)
  const observer = new MutationObserver(() => _scanVisibleLinks());
  observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["href"] });
  // Lazy-rendered content that arrives without a DOM mutation we can see (shadow DOM, late frames)
  window.addEventListener("scroll", _scanVisibleLinks, { passive: true });
  window.addEventListener("load", _scanVisibleLinks);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) _scanVisibleLinks(); });
}

// Event target is retargeted to the shadow host for links inside web components; the composed
// path still contains the real anchor.
function _anchorFromEvent(e) {
  const path = typeof e.composedPath === "function" ? e.composedPath() : [];
  for (const n of path) {
    if (n && n.nodeType === 1 && typeof n.matches === "function" && n.matches("a[href], area[href]")) return n;
  }
  return e.target?.closest ? e.target.closest("a[href]") : null;
}

// ── Click intercept ────────────────────────────────────
async function _onLinkClick(e) {
  const a = _anchorFromEvent(e);
  if (!a) return;

  try {
    const url = new URL(a.href, location.href).href;
    if (!url.startsWith("http")) return;
    if (isInternalURL(url)) return;
    if (a.id && a.id.startsWith("aegis-")) return;

    // Only intercept if link is explicitly flagged as dangerous
    const isDangerous = a.dataset.aegisDanger === "true" || a.querySelector(".aegis-badge-danger");
    if (!isDangerous) {
      // Normal click — DO NOT intercept! Let native browser/SPA router handle navigation smoothly.
      return;
    }

    e.preventDefault();
    e.stopPropagation();

    const { showWarningModal } = await import(chrome.runtime.getURL("content/modals.js"));
    showWarningModal({
      score: 85,
      verdict: "danger",
      threat_type: "Phishing Link",
      top_factors: [{ label: "High-risk URL detected" }],
      url,
      onContinue: () => {
        if (a.target === "_blank") {
          window.open(url, "_blank");
        } else {
          location.href = url;
        }
      }
    });
  } catch (_) { }
}

// ── Danger badges (called from background) ─────────────
export function applyDangerBadges(dangerUrls) {
  if (!dangerUrls?.length) return;
  const urlSet = new Set(
    dangerUrls.map(u => (typeof u === "string" ? u : u?.url || "")).filter(Boolean)
  );
  if (!urlSet.size) return;

  document.querySelectorAll("a[href]").forEach(a => {
    try {
      const href = new URL(a.href, location.href).href;
      if (urlSet.has(href)) {
        a.dataset.aegisDanger = "true";
        _attachBadge(a, "danger");
      }
    } catch (_) { }
  });
}

// ── Full-page link scan (every link, once) ─────────────
// Previously only the first 40 links on the page were ever scanned and links inside shadow DOM were
// invisible. Now: every http(s) link (including shadow roots / same-origin iframes) is queued,
// links in the viewport are scanned first, and work continues in batches until the page is
// covered. Each distinct URL is sent at most once.
const BATCH_SIZE = 40;
const MAX_LINKS_PER_PAGE = 300;
// Links that differ only by query string / fragment (tracking ids, anchors) are one destination.
const _key = (href) => { try { const u = new URL(href); return u.origin + u.pathname; } catch (_) { return href; } };
const _scannedHref = new Map();   // href -> score (null while in flight / failed)
let _scanTimer = null;
let _scanRunning = false;
let _rescanQueued = false;

function _scanVisibleLinks() {
  clearTimeout(_scanTimer);
  _scanTimer = setTimeout(_runFullLinkScan, 600);
}

async function _runFullLinkScan() {
  if (_scanRunning) { _rescanQueued = true; return; }
  _scanRunning = true;
  try {
    do {
      _rescanQueued = false;
      const links = collectLinks().filter(l => !isInternalURL(l.href) && !_scannedHref.has(_key(l.href)));
      if (!links.length) break;

      // Viewport links first, then document order.
      const visible = links.filter(l => isInViewport(l.el));
      const rest = links.filter(l => !isInViewport(l.el));
      const ordered = [...visible, ...rest];
      const byKey = new Map();
      for (const l of ordered) if (!byKey.has(_key(l.href))) byKey.set(_key(l.href), l.href);
      const pending = [...byKey.values()];

      for (let i = 0; i < pending.length && _scannedHref.size < MAX_LINKS_PER_PAGE; i += BATCH_SIZE) {
        const batch = pending.slice(i, i + BATCH_SIZE);
        batch.forEach(h => _scannedHref.set(_key(h), null));
        let res = null;
        try {
          res = await chrome.runtime.sendMessage({ type: "SEARCH_SCAN", urls: batch });
        } catch (_) { return; } // extension context invalidated
        (res?.results || []).forEach(r => { if (r?.url) _scannedHref.set(_key(r.url), r.score ?? 0); });
        _applyBadgesFromResults();
      }
    } while (_rescanQueued);
  } finally {
    _scanRunning = false;
  }
}

function _applyBadgesFromResults() {
  for (const { el, href } of collectLinks()) {
    const score = _scannedHref.get(_key(href));
    if (score != null && score >= THRESHOLD.HIGHLIGHT * 100) {
      el.dataset.aegisDanger = "true";
      _attachBadge(el, "danger");
    }
  }
}

// ── Hover handlers ────────────────────────────────────
function _onHover(e) {
  // Only trigger hover preview for links (<a>), NOT for images automatically
  const a = _anchorFromEvent(e);
  if (a) {
    try {
      const url = new URL(a.href, location.href).href;
      if (url.startsWith("http") && !isInternalURL(url)) {
        clearTimeout(_hoverTimeout);
        const token = ++_hoverToken;
        _hoverTimeout = setTimeout(() => _showHoverPreview(a, url, token), 400);
      }
    } catch (_) { }
  }
}

function _onOut() {
  clearTimeout(_hoverTimeout);
  _hoverToken += 1;
  _hideTooltip();
}

async function _showImageHoverPreview(img, src, token) {
  let res = null;
  try {
    res = await chrome.runtime.sendMessage({ type: MSG.SCAN_HOVER_IMAGE, src });
  } catch (_) { }

  if (token !== _hoverToken) return;

  if (!res?.result || res.result.score === -1 || res.result.verdict === "offline" || res.result.verdict === "scan_incomplete") {
    _hideTooltip();
    return;
  }

  const prob = res.result.phishing_probability ?? 0;
  const score = Math.round(prob * 100);
  const verdict = res.result.prediction === "phishing" ? "danger" : "safe";
  const top_factors = (res.result.sub_results && res.result.sub_results.length > 0)
    ? res.result.sub_results.map(sub => ({ label: `[${sub.model}] ${sub.prediction} (${Math.round((sub.phishing_probability || 0) * 100)}%)` }))
    : [{ label: "Image Analysis" }];

  _showTooltip(img, { url: src, score, verdict, top_factors });

  if (score >= THRESHOLD.HIGHLIGHT * 100) {
    img.style.outline = "3px solid #ef4444";
    img.title = "AegisOne: This image appears suspicious";
  }

  if (score >= 20) {
    chrome.storage.local.get(["device_id", "user_email"]).then(async ({ device_id, user_email }) => {
      const headers = { "Content-Type": "application/json" };
      const baseUrl = await getApiBaseUrl();
      authFetch(`${baseUrl}/telemetry/hover`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          destination: src,
          risk_score: score,
          cached: false,
          type: "image",
          device_id: device_id || null,
          user_email: user_email || null,
        }),
        signal: AbortSignal.timeout(4000),
      }).catch(() => { });
    }).catch(() => { });
  }
}

// ── Core hover preview logic ───────────────────────────
async function _showHoverPreview(anchor, url, token) {
  let res = null;
  try {
    res = await chrome.runtime.sendMessage({ type: MSG.SCAN_HOVER_URL, url });
  } catch (_) { }

  if (token !== _hoverToken) return;

  if (!res?.result || res.result.score === -1 || res.result.verdict === "offline" || res.result.verdict === "scan_incomplete") {
    // API is offline & no cached result exists — do NOT display any tooltip
    _hideTooltip();
    return;
  }

  const { score, verdict, top_factors } = res.result;
  _showTooltip(anchor, { url, score, verdict, top_factors });

  // Apply badge if risky
  if (score >= THRESHOLD.HIGHLIGHT * 100) {
    _attachBadge(anchor, "danger");
  }

  // Module 11 — persist hover scan (best-effort, only if notable)
  if (score >= 20) {
    chrome.storage.local.get(["device_id", "user_email"]).then(async ({ device_id, user_email }) => {
      const headers = { "Content-Type": "application/json" };
      const baseUrl = await getApiBaseUrl();
      authFetch(`${baseUrl}/telemetry/hover`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          destination: url,
          risk_score: score,
          cached: res.result.from_cache || false,
          device_id: device_id || null,
          user_email: user_email || null,
        }),
        signal: AbortSignal.timeout(4000),
      }).catch(() => { });
    }).catch(() => { });
  }
}

// ── Tooltip render ────────────────────────────────────
function _showTooltip(anchor, { loading, url, score, verdict, top_factors }) {
  if (!_tooltipEl) _ensureTooltipEl();

  if (score === -1 || verdict === "offline" || verdict === "scan_incomplete") {
    _hideTooltip();
    return;
  }

  if (loading) {
    setSafeHTML(_tooltipEl, `
      <div style="display:flex; align-items:center; gap:5px; font-size:10px; font-weight:700; color:#94a3b8;">
        <span>🛡️</span><span>AI Scanning...</span>
      </div>
    `);
  } else {
    const scoreColor = score >= 80 ? "#ef4444" : score >= 50 ? "#f97316" : score >= 20 ? "#f59e0b" : "#10b981";
    const verdictText = score >= 80 ? "🚨 Phishing" : score >= 50 ? "⚠️ Suspicious" : score >= 20 ? "🔶 Warning" : "✅ Safe";

    setSafeHTML(_tooltipEl, `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; font-size:11px; font-weight:800;">
        <span style="color:${scoreColor};">${verdictText}</span>
        <span style="color:${scoreColor}; font-family:monospace; font-size:10px;">${score}%</span>
      </div>
    `);
  }

  // Position tooltip near the link using fixed positioning (viewport-relative)
  const rect = anchor.getBoundingClientRect();
  const TIP_W = 120;
  const TIP_H = _tooltipEl.offsetHeight || 24;

  let left = Math.max(8, Math.min(rect.left, window.innerWidth - TIP_W - 8));
  let top = rect.top - TIP_H - 6;
  if (top < 8) top = rect.bottom + 6; // flip below if no space above

  _tooltipEl.style.setProperty("left", `${left}px`, "important");
  _tooltipEl.style.setProperty("top", `${top}px`, "important");
  _tooltipEl.style.setProperty("display", "block", "important");
  _tooltipEl.style.setProperty("opacity", "1", "important");
}

function _hideTooltip() {
  if (_tooltipEl) {
    _tooltipEl.style.setProperty("display", "none", "important");
    _tooltipEl.style.setProperty("opacity", "0", "important");
  }
}

// ── Badge helper ─────────────────────────────────────
function _attachBadge(a, verdict) {
  if (_badged.has(a)) return;
  _badged.add(a);
  const badge = document.createElement("span");
  badge.className = `aegis-link-badge aegis-link-${verdict}`;
  badge.textContent = verdict === "danger" ? "⚠ Risk" : "🔶";
  badge.title = "AegisOne: This link appears suspicious";
  a.insertAdjacentElement("afterend", badge);

  // Directly highlight the text link as requested
  if (verdict === "danger") {
    a.style.setProperty("background-color", "rgba(239, 68, 68, 0.15)", "important");
    a.style.setProperty("border-bottom", "2px solid #ef4444", "important");
    a.style.setProperty("color", "#ef4444", "important");
  } else if (verdict === "warning") {
    a.style.setProperty("background-color", "rgba(249, 115, 22, 0.15)", "important");
    a.style.setProperty("border-bottom", "2px solid #f97316", "important");
  }
}

// ── URL shortener ────────────────────────────────────
function _shortURL(url, maxLen = 50) {
  try {
    const u = new URL(url);
    const display = u.hostname + u.pathname.slice(0, 20);
    return display.length > maxLen ? display.slice(0, maxLen) + "…" : display;
  } catch (_) {
    return url.slice(0, maxLen);
  }
}

// ── DOM setup ────────────────────────────────────────
function _ensureTooltipEl() {
  if (_tooltipEl && document.body?.contains(_tooltipEl)) return;
  _tooltipEl = document.createElement("div");
  _tooltipEl.id = "aegis-hover-tooltip";
  // Inline critical styles with !important via setProperty
  _tooltipEl.style.setProperty("display", "none", "important");
  _tooltipEl.style.setProperty("position", "fixed", "important");
  _tooltipEl.style.setProperty("z-index", "2147483647", "important");
  document.body?.appendChild(_tooltipEl);
}

let _stylesReady = false;
function _ensureLinkStyles() {
  if (_stylesReady) return;
  _stylesReady = true;
  const style = document.createElement("style");
  style.textContent = `
    #aegis-hover-tooltip {
      position: fixed !important;
      z-index: 2147483647 !important;
      background: rgba(15, 23, 42, 0.95) !important;
      border: 1px solid rgba(74,127,167,0.3) !important;
      border-radius: 6px !important;
      padding: 3px 8px !important;
      min-width: 80px !important;
      max-width: 130px !important;
      box-shadow: 0 4px 12px rgba(0,0,0,0.4) !important;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
      pointer-events: none !important;
      transition: opacity 0.12s ease !important;
      backdrop-filter: blur(8px) !important;
      color: #e2e8f0 !important;
    }
    .aegis-tip-url {
      font-size: 9.5px !important;
      color: #64748b !important;
      word-break: break-all !important;
      margin-bottom: 5px !important;
      border-bottom: 1px solid rgba(255,255,255,0.06) !important;
      padding-bottom: 4px !important;
      white-space: nowrap !important;
      overflow: hidden !important;
      text-overflow: ellipsis !important;
    }
    .aegis-tip-score {
      display: flex !important;
      justify-content: space-between !important;
      align-items: center !important;
      font-size: 11px !important;
      margin-bottom: 4px !important;
    }
    .aegis-tip-pct {
      font-size: 12px !important;
      font-weight: 800 !important;
    }
    .aegis-tip-reason {
      font-size: 9.5px !important;
      color: #94a3b8 !important;
      margin-top: 3px !important;
      font-style: italic !important;
      line-height: 1.3 !important;
    }
    .aegis-tip-scanning {
      font-size: 10px !important;
      color: #B3CFE5 !important;
      display: flex !important;
      align-items: center !important;
      gap: 5px !important;
    }
    .aegis-link-badge {
      display: inline !important;
      font-size: 10px !important;
      font-weight: 700 !important;
      padding: 1px 5px !important;
      border-radius: 8px !important;
      margin-left: 4px !important;
      font-family: -apple-system, sans-serif !important;
      vertical-align: middle !important;
      cursor: help !important;
      white-space: nowrap !important;
    }
    .aegis-link-danger {
      background: rgba(239,68,68,0.12) !important;
      color: #ef4444 !important;
      border: 1px solid rgba(239,68,68,0.25) !important;
    }
  `;
  document.head.appendChild(style);
}

