/**
 * AegisOne — Service Worker v2.1
 * ================================
 * Central message router and event orchestrator.
 *
 * v2.1 improvements:
 *  - Per-tab AbortController registry: stale requests cancelled on navigation
 *  - Request deduplication via requestQueue.js
 *  - Multi-level scan pipeline: deep scan only fires if L3 score ≥ WARNING
 *  - Hover scan uses TTL-aware cache (no more always-bypassCache)
 *  - Backend online state updated from health check responses
 *  - No console.log in production (DEBUG_MODE guard)
 */

import { setTokens, clearTokens, refreshNow, isAegisServerUrl, authFetch, getAccessToken } from "../utils/auth.js";
import { MSG, STORE_KEYS, VERDICT, THRESHOLD, EVENT_TYPES, DEBUG_MODE, getApiBaseUrl, setServerUrl, noteDashboardApi } from "../utils/constants.js";
import { isInternalURL, getRootDomain } from "../utils/trusted-domains.js";
import { scanURL, scanPageText, scanImage, scanURLBatch, scanWhatsAppBatch, scanEmail, checkHealth, setBackendOnline, invalidateAuthCache, restoreAnalytics, submitReport } from "./scanner.js";
import { getCachedResult, getTabCache, setTabCache, clearTabCache, clearAllCache } from "./cache.js";
import { initDownloadGuard, handleDownloadDecision } from "./download-guard.js";
import { explainWithAI, generateLocalExplanation } from "./xai.js";
import { getEvents, storeEvent } from "./event-store.js";
import { startSync, flushNow, fetchOrgPolicy, ensureDeviceId } from "./sync.js";
import { enqueue, cancelKey } from "./requestQueue.js";

// Content scripts keep short-lived caches (e-mail verdicts keyed by sender + subject) in session storage, which
// lives in memory and is never written to disk. Session storage is service-worker-only unless opened up here;
// nothing else is stored there.
chrome.storage.session.setAccessLevel?.({ accessLevel: "TRUSTED_AND_UNTRUSTED_CONTEXTS" })?.catch?.(() => {});

// ── Global State ──────────────────────────────────────────
let SHIELD_ENABLED = true;
const _sessionAllowedUrls = new Set();

// Per-tab AbortController registry — cancel stale requests on navigation
const _tabControllers = new Map(); // tabId → { url, controller }

// The scans of a page share one controller. A different page cancels them; the same page never does. The page's own
// details usually arrive before the tab reports "complete", and that event used to cancel them as if they were stale,
// so a page came up "scan could not be completed" with the server fine.
function _signalFor(tabId, url) {
  const cur = _tabControllers.get(tabId);
  if (cur && cur.url === url) return cur.controller.signal;
  if (cur) {
    cur.controller.abort();
    cancelKey(cur.url);
  }
  const controller = new AbortController();
  _tabControllers.set(tabId, { url, controller });
  return controller.signal;
}

// A package downloaded from the dashboard while signed in carries config.json with that user's
// identity and a renewable credential. On first start the extension adopts it and signs itself in -
// nothing to type. Re-downloading as a different user switches the extension to that user.
// Signed in already, or sign in now with the stored credential (from the downloaded package or an earlier session).
// Needed when the package was installed while its server address was unreachable: the one attempt at install time
// failed and nothing tried again, so the employee was asked for a password the package already carried.
let _autoSignInAt = 0;
async function _autoSignIn(force = false) {
  if (await getAccessToken()) return true;
  if (!force && Date.now() - _autoSignInAt < 10_000) return false;   // at most one attempt every 10 s, unless the address just changed
  _autoSignInAt = Date.now();
  const ok = await refreshNow();
  if (ok) invalidateAuthCache();
  return ok;
}

async function initConfigData() {
  try {
    const res = await fetch(chrome.runtime.getURL("config.json"));
    if (!res.ok) return;
    const config = await res.json();
    const stored = await chrome.storage.local.get(["user_email", "server_url"]);
    stored.auth_refresh_token = (await globalThis.AegisSecure.get("auth_refresh_token")).auth_refresh_token;

    const toSet = {};
    const newIdentity = !!config.email && config.email !== stored.user_email;
    if (config.api_base && (newIdentity || !stored.server_url)) toSet.server_url = config.api_base;
    // The server's identity key: lets the extension find this server by itself if its address changes.
    if (config.instance_key?.x) toSet.server_instance_key = config.instance_key;
    if (newIdentity) {
      toSet.user_email = config.email;
      toSet.user_id = config.user_id;
      toSet.organization_id = config.organization_id;
    }
    if (Object.keys(toSet).length > 0) await chrome.storage.local.set(toSet);

    if (config.refresh_token && (newIdentity || !stored.auth_refresh_token)) {
      await clearTokens();
      await setTokens(null, config.refresh_token);
      invalidateAuthCache();
      const ok = await refreshNow();   // turns it into a working access token immediately
      if (DEBUG_MODE) console.log("[AegisOne] Signed in from bundled config:", config.email, ok ? "ok" : "failed");
    }
  } catch (e) {
    // config.json not present or inaccessible
  }
}

// Whenever the server address changes (typed in the popup, the admin's new address, or found automatically after
// a move): forget the old address's state, sign in there, and send what was queued while it was unreachable.
chrome.storage.onChanged.addListener((changes, area) => {
  const c = area === "local" && changes.server_url;
  if (!c || !c.newValue || c.newValue === c.oldValue) return;
  invalidateAuthCache();
  setBackendOnline(true);
  _autoSignIn(true).then(ok => { if (ok) invalidateAuthCache(); }).catch(() => {});
  fetchOrgPolicy().catch(() => {});
  flushNow().catch(() => {});
});

// ── Startup ───────────────────────────────────────────────
chrome.storage.local.get(STORE_KEYS.SHIELD_ENABLED, (d) => {
  SHIELD_ENABLED = d[STORE_KEYS.SHIELD_ENABLED] !== false;
});

initConfigData();

chrome.runtime.onInstalled.addListener(async () => {
  await initConfigData();
  await clearAllCache();
  await initConfigData();   // clearAllCache wipes storage, including what was just set
  await ensureDeviceId();
  await fetchOrgPolicy();
  await restoreAnalytics();
  startSync();
  _setupContextMenu();
});

chrome.runtime.onStartup.addListener(async () => {
  await initConfigData();
  await clearAllCache();
  await fetchOrgPolicy();
  await restoreAnalytics();
  startSync();
});

// ── Download Interception ─────────────────────────────────
initDownloadGuard();

// ── Pop-up Window / Tab Interception ───────────────────────
chrome.tabs.onCreated.addListener(async (tab) => {
  if (!tab.url || isInternalURL(tab.url)) return;
  if (tab.openerTabId || tab.type === "popup") {
    const result = await enqueue(`popup:${tab.url}`, () => scanURL(tab.url));
    if (result && result.score >= THRESHOLD.WARNING * 100) {
      safeNotify({
        title: "🚨 AegisOne: Phishing Pop-up Intercepted!",
        message: `${tab.url.slice(0, 60)}\nRisk: ${result.score}% — ${result.threat_type || "phishing_popup"}`,
        iconUrl: "icons/icon48.png",
        priority: 2,
      });

      storeEvent({
        type: EVENT_TYPES.PHISHING_BLOCKED,
        url: tab.url,
        domain: getRootDomain(tab.url),
        risk_score: result.score,
        verdict: result.verdict,
        threat_type: "phishing_popup",
        action: "warned"
      });
    }
  }
});

// ── Tab Navigation Scan ───────────────────────────────────
chrome.tabs.onUpdated.addListener(async (tabId, changeInfo, tab) => {
  if (changeInfo.status !== "complete" || !tab.url) return;
  if (!SHIELD_ENABLED) return;
  if (isInternalURL(tab.url)) return;

  // Cancel any in-flight scan of the page this tab was on before
  const signal = _signalFor(tabId, tab.url);

  if (_sessionAllowedUrls.has(tab.url)) {
    _updateBadge(tabId, 0);
    return;
  }

  // Check tab cache — avoid re-scanning same URL on reload
  const cached = getTabCache(tabId);
  if (cached?.url === tab.url) {
    _updateBadge(tabId, cached.score);
    return;
  }

  // Set scanning badge
  _setBadge(tabId, "scanning");

  // ── L3: URL AI scan (deduplicated) ─────────────────────
  const result = await enqueue(tab.url, () => scanURL(tab.url, {}, { signal }));

  if (signal.aborted) return; // Tab navigated again — discard result

  // The page's own details may have been judged while this address-only scan ran. That verdict is the better one
  // (the server saw whether the page asks for a password at all), so this one must not paint over it: a portfolio on
  // a .tech domain went amber on its address after the page itself had come back safe.
  const judged = getTabCache(tabId);
  if (judged?.url === tab.url && judged.has_dom_features && judged.score >= 0 && !result?.has_dom_features) {
    _updateBadge(tabId, judged.score);
    if (judged.policy_override !== "allow") {
      chrome.tabs.sendMessage(tabId, { type: "TRIGGER_DEEP_PAGE_SCAN", urlScore: judged.score }).catch(() => { });
    }
    return;
  }

  if (result) {
    setTabCache(tabId, { url: tab.url, ...result });
    _updateBadge(tabId, result.score);

    if (result.score >= THRESHOLD.WARNING * 100) {
      chrome.tabs.sendMessage(tabId, {
        type: MSG.SHOW_WARNING,
        score: result.score,
        verdict: result.verdict,
        threat_type: result.threat_type,
        top_factors: result.top_factors,
        scanId: result.scan_id,
      }).catch(() => { });

      if (result.score >= THRESHOLD.DANGER * 100) {
        safeNotify({
          title: "🚨 AegisOne: Phishing URL Detected!",
          message: `${tab.url.slice(0, 60)}\nRisk: ${result.score}% — ${result.threat_type || "phishing"}`,
          iconUrl: "icons/icon48.png",
          priority: 2,
        });
      }
    }

    // ── L4: Gate deep scan on risk level ─────────────────
    // Only trigger deep scan if L3 score is at WARNING or above,
    // OR if the page has not been scanned with DOM features yet.
    // This prevents wasting resources on clearly safe pages.
    const shouldDeepScan = result.score >= THRESHOLD.WARNING * 100 || !result.has_dom_features;
    if (shouldDeepScan && result.policy_override !== "allow") {
      chrome.tabs.sendMessage(tabId, {
        type: "TRIGGER_DEEP_PAGE_SCAN",
        urlScore: result.score,
      }).catch(() => { });
    }
  } else {
    _setBadge(tabId, "unknown");
  }
});

// Clear tab cache and abort controller when tab closes
chrome.tabs.onRemoved.addListener((tabId) => {
  clearTabCache(tabId);
  _tabControllers.get(tabId)?.controller.abort();
  _tabControllers.delete(tabId);
});

// ── Context Menu ──────────────────────────────────────────
function _setupContextMenu() {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({ id: "aegis-scan-link", title: "🛡️ AegisOne: Scan This Link", contexts: ["link"] });
    chrome.contextMenus.create({ id: "aegis-scan-page", title: "🛡️ AegisOne: Scan This Page", contexts: ["page"] });
    chrome.contextMenus.create({ id: "aegis-scan-image", title: "🛡️ AegisOne: Scan This Image", contexts: ["image"] });
    chrome.contextMenus.create({ id: "aegis-scan-text", title: "🛡️ AegisOne: Scan This Text", contexts: ["selection"] });
  });
}

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const tabId = tab?.id;

  if (info.menuItemId === "aegis-scan-link" && info.linkUrl) {
    const result = await scanURL(info.linkUrl);
    if (tabId) {
      chrome.tabs.sendMessage(tabId, { type: MSG.RIGHT_CLICK_SCAN, url: info.linkUrl, result }).catch(() => { });
    }
  } else if (info.menuItemId === "aegis-scan-page" && tab?.url) {
    if (tabId) {
      chrome.tabs.sendMessage(tabId, { type: "TRIGGER_FULL_SCAN" }).catch(() => { });
    }
  } else if (info.menuItemId === "aegis-scan-image" && info.srcUrl) {
    const result = await scanImage(info.srcUrl);
    if (tabId && result) {
      chrome.tabs.sendMessage(tabId, { type: "IMAGE_SCAN_RESULT", url: info.srcUrl, result }).catch(() => { });
    }
  } else if (info.menuItemId === "aegis-scan-text" && info.selectionText) {
    const textResult = await scanPageText(info.selectionText);
    const score = textResult ? Math.round((textResult.phishing_probability ?? 0) * 100) : 0;
    const verdict = score >= 80 ? "danger" : score >= 50 ? "warning" : score >= 20 ? "low" : "safe";
    const topFactors = (textResult?.top_words || []).slice(0, 3).map(w => ({ label: `Keyword: "${w}"` }));
    if (tabId) {
      chrome.tabs.sendMessage(tabId, {
        type: "TEXT_SCAN_RESULT",
        text: info.selectionText.slice(0, 100),
        result: { score, verdict, top_factors: topFactors, phishing_probability: textResult?.phishing_probability ?? 0 },
      }).catch(() => { });
    }
  }
});

// ── Message Router ────────────────────────────────────────
chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    try {
      // ── Server address typed into the popup (extension pages only, never a web page) ──
      if (msg.type === "SET_SERVER_URL") {
        if (sender.id !== chrome.runtime.id || !sender.url?.startsWith(`chrome-extension://${chrome.runtime.id}/`)) {
          sendResponse({ ok: false, error: "not allowed" });
          return;
        }
        const r = await setServerUrl(msg.url);
        if (r.ok) {
          invalidateAuthCache();
          setBackendOnline(true);   // just verified: the old address's "offline" must not hold back the next page
          // The package's built-in sign-in could not be used while the server was unreachable; now it can, so the
          // employee is signed in here without typing a password.
          await _autoSignIn(true);
          fetchOrgPolicy().catch(() => {});
          flushNow().catch(() => {});
        }
        sendResponse(r);
        return;
      }

      // An AegisOne dashboard page announced its API address (content script). If the saved address is dead and
      // that address proves to be our own server (signed challenge), the extension moves there by itself.
      if (msg.type === "AEGIS_DASHBOARD_SEEN") {
        sendResponse({ ok: sender.tab?.url ? await noteDashboardApi(msg.api, sender.tab.url) : false });
        return;
      }

      // Popup opened and shows no sign-in: try the stored credential first (package sign-in / earlier session).
      if (msg.type === "TRY_AUTO_SIGNIN") {
        if (sender.id !== chrome.runtime.id) { sendResponse({ ok: false }); return; }
        sendResponse({ ok: await _autoSignIn() });
        return;
      }

      if (!SHIELD_ENABLED && !["GET_SHIELD_STATE", "TOGGLE_SHIELD", "CHECK_HEALTH", "GET_EVENTS"].includes(msg.type)) {
        sendResponse({ ok: false, reason: "shield_disabled" });
        return;
      }

      // ── Authenticated request on behalf of a page-side script (telemetry) ──
      // Only the configured AegisOne API may be called, and only from a tab, never with a token
      // the caller supplied.
      if (msg.type === "AEGIS_AUTH_FETCH") {
        const base = await getApiBaseUrl();
        if (!sender.tab || typeof msg.url !== "string" || !msg.url.startsWith(base + "/")) {
          sendResponse({ status: 403, body: "" });
          return;
        }
        const headers = { ...(msg.headers || {}) };
        delete headers.Authorization; delete headers.authorization;
        const res = await authFetch(msg.url, { method: msg.method || "GET", headers, body: msg.body });
        sendResponse({ status: res.status, body: await res.text().catch(() => "") });
        return;
      }

      // ── Auth Sync (always handled, regardless of shield state) ──
      // Defense-in-depth: content/main.js already only sends this from the AegisOne server's
      // own origin, but that's enforced client-side. sender.tab.url is set by Chrome itself
      // from the actual tab the message came from and can't be spoofed by page JS, so it's
      // checked again here - any other code path that ever sends AUTH_UPDATED inherits the
      // same guarantee instead of having to remember to add it.
      if (msg.type === "AUTH_UPDATED") {
        if (!sender.tab?.url || !(await isAegisServerUrl(sender.tab.url))) {
          sendResponse({ ok: false, reason: "untrusted_origin" });
          return;
        }
        invalidateAuthCache();
        if (msg.access_token) await setTokens(msg.access_token, msg.refresh_token);
        if (msg.email) {
          await chrome.storage.local.set({ user_email: msg.email });
          await ensureDeviceId();
          await fetchOrgPolicy();
          flushNow();
        }
        sendResponse({ ok: true });
        return;
      }
      if (msg.type === "AUTH_CLEARED") {
        invalidateAuthCache();
        // An extension installed from a personalised download belongs to that user: signing out
        // of the dashboard in this browser should not strip its protection.
        let bundled = false;
        try {
          const cfg = await (await fetch(chrome.runtime.getURL("config.json"))).json();
          bundled = !!cfg.refresh_token;
        } catch (_) { }
        if (!bundled) {
          await clearTokens();
          await chrome.storage.local.remove(["user_email"]);
        }
        sendResponse({ ok: true });
        return;
      }

      switch (msg.type) {

        // ── Navigation / Page Scan ─────────────────────────
        case MSG.PAGE_FEATURES: {
          const { url, features } = msg;
          const tabId = sender.tab?.id;

          if (_sessionAllowedUrls.has(url)) {
            const safeRes = { score: 0, verdict: VERDICT.SAFE, top_factors: [], threat_type: "none" };
            if (tabId) _updateBadge(tabId, 0);
            sendResponse({ ok: true, result: safeRes });
            break;
          }

          // Cancelled if the tab moves to another page, not when this page finishes loading
          const signal = tabId != null ? _signalFor(tabId, url) : null;

          // own queue key: under the bare URL it was merged into the address-only scan already in flight for the same
          // page, so the page's details were never sent to the server
          const result = await enqueue(`dom:${url}`, () => scanURL(url, features, { signal }));
          if (signal?.aborted) {   // the tab is on another page now: this result is about a page no longer shown
            sendResponse({ ok: false, aborted: true });
            break;
          }
          if (tabId && result) {
            const current = getTabCache(tabId) || {};
            setTabCache(tabId, {
              ...current,
              url,
              ...result,
              text_snippet: features.text_snippet,
              form_count: features.form_count,
              redirect_chain: features.redirect_chain,
              hidden_iframes: features.hidden_iframes,
              external_scripts: features.external_scripts,
              page_title: features.page_title,
            });
            _updateBadge(tabId, result.score);

            chrome.tabs.sendMessage(tabId, {
              type: MSG.SCAN_RESULT,
              score: result.score,
              verdict: result.verdict,
              top_factors: result.top_factors,
              threat_type: result.threat_type,
            }).catch(() => { });
          }

          sendResponse({ ok: true, result });
          break;
        }

        case "ALLOW_URL_SESSION": {
          _sessionAllowedUrls.add(msg.url);
          sendResponse({ ok: true });
          break;
        }

        // ── Risky credential form inside an iframe (reported by content/frame-guard.js) ──
        case "FRAME_RISK": {
          const tabId = sender.tab?.id;
          if (tabId != null && (msg.score || 0) >= THRESHOLD.WARNING * 100 && msg.hasPassword) {
            const current = getTabCache(tabId) || {};
            setTabCache(tabId, { ...current, frame_risk: { url: msg.frameUrl, score: msg.score, at: Date.now() } });
            chrome.tabs.sendMessage(tabId, {
              type: MSG.SHOW_WARNING,
              score: msg.score,
              verdict: msg.score >= THRESHOLD.DANGER * 100 ? "danger" : "warning",
              threat_type: msg.threat_type || "credential_harvesting",
              top_factors: [{ label: `A login form embedded in this page comes from a risky site (${(() => { try { return new URL(msg.frameUrl).hostname; } catch { return "unknown"; } })()})` }, ...(msg.top_factors || [])],
            }, { frameId: 0 }).catch(() => { });
          }
          sendResponse({ ok: true });
          break;
        }

        // ── Hover URL Scan ────────────────────────────────
        case MSG.SCAN_HOVER_URL: {
          // Use cache if fresh (within HOVER_TTL). Only go to API if cache is missing/stale.
          let result = await getCachedResult(msg.url);
          if (result) {
            sendResponse({ ok: true, result: { ...result, from_cache: true } });
            break;
          }
          // Cache miss — fetch fresh (deduplicated)
          result = await enqueue(`hover:${msg.url}`, () => scanURL(msg.url, {}, { bypassCache: false }));
          sendResponse({ ok: true, result });
          break;
        }

        // ── Hover Image Scan ──────────────────────────────
        case MSG.SCAN_HOVER_IMAGE: {
          const result = await scanImage(msg.src);
          sendResponse({ ok: true, result });
          break;
        }

        // ── Embedded Email Images ──────────────────────────
        // Actually runs each extracted image through the vision model instead of just
        // reporting how many were found. Capped at 3 per email to bound latency/cost — a
        // phishing email only needs one bad logo/screenshot to be worth flagging.
        case MSG.SCAN_EMAIL_IMAGES: {
          const urls = (msg.urls || []).slice(0, 3);
          const settled = await Promise.allSettled(urls.map(u => scanImage(u)));
          const evaluated = [];
          let maxScore = 0;
          for (let i = 0; i < settled.length; i++) {
            const r = settled[i].status === "fulfilled" ? settled[i].value : null;
            if (!r) { evaluated.push({ url: urls[i], scanned: false }); continue; }
            const score = r.score ?? Math.round((r.phishing_probability || 0) * 100);
            evaluated.push({ url: urls[i], scanned: true, score, prediction: r.prediction });
            if (score > maxScore) maxScore = score;
          }
          sendResponse({ ok: true, maxScore, evaluated });
          break;
        }

        // ── Search Result Batch Scan ──────────────────────
        case MSG.SEARCH_SCAN: {
          // with the page's address, links to the same site take the page's own verdict instead of being scored (and
          // badged) one by one - portfolio nav links ("About", "Skills") all carried a Risk badge
          const results = await scanURLBatch(msg.urls || [], 5, null, msg.pageUrl || sender.tab?.url || null);
          sendResponse({ ok: true, results });
          break;
        }

        // ── Deep Page Scan (text + links — no images) ─────
        case "DEEP_PAGE_SCAN": {
          const { pageUrl = sender.tab?.url, pageText, allLinks = [] } = msg;
          const tabId = sender.tab?.id;
          const signal = tabId != null && pageUrl ? _signalFor(tabId, pageUrl) : null;

          const [textRes, urlsRes] = await Promise.allSettled([
            pageText ? scanPageText(pageText, signal, pageUrl) : Promise.resolve(null),
            scanURLBatch(allLinks.slice(0, 100), 5, signal, pageUrl),
          ]);

          const textResult = textRes.status === "fulfilled" ? textRes.value : null;
          const urlResults = urlsRes.status === "fulfilled" ? urlsRes.value : [];

          const badUrls = urlResults.filter(u => (u.score || 0) >= THRESHOLD.HIGHLIGHT * 100);
          const worstUrl = badUrls.length > 0 ? Math.max(...badUrls.map(u => u.score || 0)) : 0;
          const textProb = Math.round((textResult?.phishing_probability ?? 0) * 100);
          // Semantic text alone cannot force a hard block. Cap text-only risk at 45 (SUSPICIOUS) unless corroborated by bad URLs.
          const effectiveTextRisk = worstUrl >= 50 ? textProb : Math.min(textProb, 45);
          // Risky LINKS are badged where they are; they do not make the page itself phishing. Using the worst link as
          // the page score blocked google.com/search because one result pointed at a flagged site.
          const composite = effectiveTextRisk;
          const deepReport = {
            composite_risk: composite,
            text_prob: textProb,
            text_result: textResult,
            url_results: urlResults,
            bad_urls: badUrls.map(u => ({ url: u.url, score: u.score, threat_type: u.threat_type })),
            scanned_at: new Date().toISOString(),
          };

          if (tabId) {
            const current = getTabCache(tabId) || {};
            setTabCache(tabId, _mergeDeepScanData({ ...current, deepReport }));

            if (badUrls.length > 0) {
              chrome.tabs.sendMessage(tabId, {
                type: MSG.HIGHLIGHT_THREATS,
                maliciousUrls: badUrls.map(u => u.url),
              }).catch(() => { });
            }

            chrome.tabs.sendMessage(tabId, {
              type: "DEEP_PAGE_RESULT",
              composite,
              textProb,
              textSignals: textResult?.top_words || [],
              badUrls: badUrls.map(u => ({ url: u.url, score: u.score, threat_type: u.threat_type })),
              urlCount: allLinks.length,
            }).catch(() => { });
          }

          sendResponse({ ok: true, composite });
          break;
        }

        // ── Full Page Scan (manual button) ────────────────
        case MSG.FULL_PAGE_SCAN: {
          const { pageUrl, pageText, allLinks = [], allImageSrcs = [], attachLinks = [] } = msg;
          const tabId = sender.tab?.id;
          const signal = tabId != null && pageUrl ? _signalFor(tabId, pageUrl) : null;

          const [textRes, urlsRes] = await Promise.allSettled([
            pageText ? scanPageText(pageText, signal) : Promise.resolve(null),
            scanURLBatch(allLinks.slice(0, 30), 5, signal, pageUrl),
          ]);

          const textResult = textRes.status === "fulfilled" ? textRes.value : null;
          const urlResults = urlsRes.status === "fulfilled" ? urlsRes.value : [];

          // 0-100 like everything else here (it was a 0-1 probability compared against 50).
          const worstUrl = urlResults.reduce((max, u) => Math.max(max, u.score ?? Math.round((u.phishing_probability || 0) * 100)), 0);
          const rawTextProb = Math.round((textResult?.phishing_probability ?? 0) * 100);
          const effectiveTextRisk = worstUrl >= 50 ? rawTextProb : Math.min(rawTextProb, 45);
          // as in DEEP_PAGE_SCAN: links are reported, the page is judged on itself
          const composite = effectiveTextRisk;

          const report = {
            composite_risk: composite,
            text_result: textResult,
            url_results: urlResults,
            scanned_at: new Date().toISOString(),
          };

          if (tabId) {
            const current = getTabCache(tabId) || {};
            setTabCache(tabId, _mergeDeepScanData({ ...current, fullReport: report }));
          }

          sendResponse({ ok: true, report });
          break;
        }

        // ── WhatsApp Web Batch Scan ────────────────────────
        // Scans a batch of WhatsApp message bubbles (text + any URLs they contain) and
        // returns one verdict per message, keyed by the fingerprint the content script
        // tagged each bubble with. Reuses the same scanPageText/scanURL primitives every
        // other scan surface uses - no separate backend endpoint needed.
        case "SCAN_WHATSAPP_BATCH": {
          const items = (msg.payload?.messages || []).slice(0, 15);
          // 1) Preferred: the organisation's server (text model + URL model for every link + QR/OCR for pictures), which
          //    also records the scan for the WhatsApp analytics. Nothing leaves the organisation's own infrastructure.
          const server = await scanWhatsAppBatch(items.map(i => ({
            text: i.text, urls: (i.urls || []).slice(0, 6), sender: i.sender || "", chat_title: i.chat_title,
            fingerprint: i.fingerprint, image_base64: i.image_base64 || "",
          })));
          if (server) {
            sendResponse({
              ok: true,
              results: server.map(r => ({
                fingerprint: r.fingerprint, verdict: r.verdict, risk_score: r.risk_score,
                threat_category: r.threat_category, reason: (r.risk_factors || [])[0] || "",
                reasons: (r.risk_factors || []).slice(0, 6),
              })),
            });
            break;
          }
          // 2) Fallback (server unreachable or not signed in): scan in the browser with the same models, never a fake "safe".
          const results = await Promise.all(items.map(async (item) => {
            const urls = (item.urls || []).slice(0, 6);
            const [urlResults, textResult] = await Promise.all([
              urls.length ? scanURLBatch(urls, 3) : Promise.resolve([]),
              (item.text && item.text.trim().length >= 10) ? scanPageText(item.text).catch(() => null) : Promise.resolve(null),
            ]);

            const urlRisk = urlResults.reduce((max, u) => Math.max(max, u.score ?? Math.round((u.phishing_probability || 0) * 100)), 0);
            const textRisk = Math.round((textResult?.phishing_probability ?? 0) * 100);
            const riskScore = Math.max(urlRisk, textRisk);

            if (riskScore === 0 && urlResults.length === 0 && !textResult) {
              return { fingerprint: item.fingerprint, verdict: "scan_incomplete", risk_score: -1 };
            }

            const verdict = riskScore >= 76 ? "phishing" : riskScore >= 51 ? "suspicious" : "safe";
            return {
              fingerprint: item.fingerprint,
              verdict,
              risk_score: riskScore,
              threat_category: urlRisk >= textRisk ? "malicious_link" : "phishing_text",
            };
          }));
          sendResponse({ ok: true, results });
          break;
        }

        // ── Email Scan ────────────────────────────────────
        case "EMAIL_DATA": {
          const result = await scanEmail(msg.sender, msg.subject, msg.body, null, msg.thread_url || msg.url || "", {
            link_signals: msg.link_signals, attach_signals: msg.attach_signals,
          });
          if (!result) {
            sendResponse({ ok: false, error: "backend_offline", result: null });
          } else {
            const prob = result.phishing_probability ?? 0;
            const score = Math.round(prob * 100);
            const verdict = score >= 80 ? "danger" : score >= 50 ? "warning" : score >= 20 ? "caution" : "safe";

            if (sender.tab?.id) {
              const current = getTabCache(sender.tab.id) || {};
              setTabCache(sender.tab.id, {
                ...current,
                url: msg.subject ? `Email: "${msg.subject}"` : current.url,
                domain: "gmail.com",
                score,
                verdict,
                threat_type: score >= 50 ? "phishing_email" : undefined,
                page_title: msg.subject ? `Email: ${msg.subject}` : current.page_title,
                scanned_at: new Date().toISOString(),
                top_factors: (result.top_words || []).map(w => ({ key: "keyword", label: `Flagged keyword: ${w}`, score })),
                breakdown: {
                  email_classifier: { score, label: "Neural Email Classifier", available: true }
                }
              });

              chrome.tabs.sendMessage(sender.tab.id, {
                type: "UPDATE_EMAIL_WIDGET",
                score,
                verdict,
                subject: msg.subject,
                sender: msg.sender,
              }).catch(() => { });
            }

            sendResponse({ ok: true, result });
          }
          break;
        }

        case "SYNC_EMAIL_TAB_STATE": {
          if (sender.tab?.id) {
            const score = msg.score ?? 0;
            const verdict = score >= 80 ? "danger" : score >= 50 ? "warning" : score >= 20 ? "caution" : "safe";

            const current = getTabCache(sender.tab.id) || {};
            setTabCache(sender.tab.id, {
              ...current,
              url: msg.subject ? `Email: "${msg.subject}"` : current.url,
              domain: "gmail.com",
              score,
              verdict,
              threat_type: score >= 50 ? "phishing_email" : undefined,
              page_title: msg.subject ? `Email: ${msg.subject}` : current.page_title,
              scanned_at: new Date().toISOString(),
              top_factors: (msg.modelResult?.xai_words || []).map(w => ({ key: "keyword", label: `Flagged keyword: ${w}`, score })),
              breakdown: {
                email_classifier: { score, label: "Neural Email Classifier", available: true }
              }
            });

            chrome.tabs.sendMessage(sender.tab.id, {
              type: "UPDATE_EMAIL_WIDGET",
              score,
              verdict: msg.verdict,
              subject: msg.subject,
              sender: msg.sender,
              top_factors: msg.top_factors,
              emailXai: msg.emailXai,
            }).catch(() => { });
          }
          sendResponse({ ok: true });
          break;
        }

        case "POPUP_WINDOW_FLAGGED": {
          if (msg.score >= 50) {
            safeNotify({
              title: "🚨 AegisOne: High-Risk Pop-up Window Flagged!",
              message: `${(msg.url || "").slice(0, 60)}\nRisk: ${msg.score}% — ${msg.verdict || "phishing_popup"}`,
              iconUrl: "icons/icon48.png",
              priority: 2,
            });
            storeEvent({
              type: EVENT_TYPES.PHISHING_BLOCKED,
              url: msg.url || "Pop-up Window",
              domain: getRootDomain(msg.url || ""),
              risk_score: msg.score,
              verdict: msg.verdict || "danger",
              threat_type: "phishing_popup",
              action: "flagged"
            });
          }
          sendResponse({ ok: true });
          break;
        }

        // ── XAI Request ───────────────────────────────────
        case MSG.XAI_REQUEST: {
          const tabId = sender.tab?.id;
          const tabData = _mergeDeepScanData(getTabCache(tabId));
          const url = msg.url || tabData?.url;

          let xaiResult = await explainWithAI(tabData, url, msg.score, msg.top_factors || []);

          if (xaiResult?.error || !xaiResult?.summary) {
            const local = generateLocalExplanation(tabData, msg.score);
            if (local) xaiResult = local;
          }

          sendResponse({ ok: true, xai: xaiResult });
          break;
        }

        // ── Download Decision ─────────────────────────────
        case MSG.DOWNLOAD_DECISION: {
          handleDownloadDecision(msg.downloadId, msg.action);
          sendResponse({ ok: true });
          break;
        }

        // ── Clipboard Scan ────────────────────────────────
        case "SCAN_CLIPBOARD_URL": {
          const result = await scanURL(msg.url);
          if (result && result.score >= 50) {
            safeNotify({
              title: "🚨 AegisOne Clipboard Warning",
              message: `The copied link (${getRootDomain(msg.url)}) is flagged as ${(result.verdict || "risky").toUpperCase()} (${result.score}% risk).`,
              iconUrl: "icons/icon128.png",
              priority: 2
            });
            sendResponse({ ok: true, unsafe: true, result });
          } else {
            sendResponse({ ok: true, unsafe: false });
          }
          break;
        }

        // ── Credential Form Intercept ─────────────────────
        case MSG.FORM_INTERCEPT: {
          const tabData = getTabCache(sender.tab?.id);
          const isRisky = (tabData?.score || 0) >= THRESHOLD.WARNING * 100;

          await storeEvent({
            type: EVENT_TYPES.CREDENTIAL_WARN,
            url: msg.url,
            domain: getRootDomain(msg.url || ""),
            risk_score: tabData?.score || 0,
            verdict: tabData?.verdict || VERDICT.UNKNOWN,
            action: isRisky ? "warned" : "allowed",
          });

          sendResponse({ ok: true, block: isRisky, score: tabData?.score || 0 });
          break;
        }

        // ── Attachment Risk ───────────────────────────────
        case "ATTACHMENT_RISK": {
          const tabId = sender.tab?.id;
          if (!tabId) { sendResponse({ ok: true }); break; }

          const current = getTabCache(tabId) || {};
          const existingScore = current.score || 0;
          const attachScore = msg.score || 0;
          const mergedScore = Math.max(existingScore, attachScore);

          const attachFactors = (msg.signals || []).map(s => ({
            key: "attachment",
            score: attachScore,
            label: s.label,
          }));

          const mergedFactors = [
            ...attachFactors,
            ...(current.top_factors || []),
          ].slice(0, 5);

          setTabCache(tabId, {
            ...current,
            score: mergedScore,
            threat_type: mergedScore >= 70 ? "malware_delivery" : (current.threat_type || "suspicious_activity"),
            top_factors: mergedFactors,
          });

          _updateBadge(tabId, mergedScore);

          chrome.tabs.sendMessage(tabId, {
            type: MSG.SCAN_RESULT,
            score: mergedScore,
            verdict: mergedScore >= 80 ? "danger" : mergedScore >= 50 ? "warning" : "caution",
            top_factors: mergedFactors,
            threat_type: mergedScore >= 70 ? "malware_delivery" : "suspicious_activity",
          }).catch(() => { });

          sendResponse({ ok: true });
          break;
        }

        // ── Threat Report ─────────────────────────────────
        case MSG.REPORT_THREAT: {
          await storeEvent({
            type: EVENT_TYPES.THREAT_REPORT,
            url: msg.url,
            domain: getRootDomain(msg.url || ""),
            risk_score: msg.score || 0,
            verdict: VERDICT.DANGER,
            action: "reported",
            user_note: msg.note || null,
          });
          await flushNow();

          // Also file it as a real report so it becomes an incident a manager/admin can
          // review — with the evidence the employee was shown attached.
          const threatResult = await submitReport({
            reportType: "phishing",
            targetRef: msg.url,
            scanId: msg.scanId,
            riskScore: msg.score,
            predictedClass: msg.threat_type,
            notes: msg.note || "Employee reported this from the AegisOne security report.",
            evidence: msg.evidence,
          });
          sendResponse({ ok: true, reported: !!threatResult });
          break;
        }

        // ── False Positive Report ─────────────────────────
        case MSG.REPORT_FALSE_POSITIVE: {
          const domain = getRootDomain(msg.url || "");
          if (domain) {
            const stored = await chrome.storage.local.get([STORE_KEYS.ALLOWLIST]);
            const currentAllowlist = Array.isArray(stored[STORE_KEYS.ALLOWLIST]) ? stored[STORE_KEYS.ALLOWLIST] : [];
            if (!currentAllowlist.includes(domain)) {
              currentAllowlist.push(domain);
              await chrome.storage.local.set({ [STORE_KEYS.ALLOWLIST]: currentAllowlist });
            }
          }

          await storeEvent({
            type: "false_positive_reported",
            url: msg.url,
            domain: domain,
            risk_score: msg.score || 0,
            verdict: VERDICT.SAFE,
            action: "false_positive",
            user_note: msg.note || "User reported False Positive",
          });

          await flushNow();

          const fpResult = await submitReport({
            reportType: "false_positive",
            targetRef: msg.url,
            scanId: msg.scanId,
            riskScore: msg.score,
            predictedClass: msg.threat_type,
            notes: msg.note || "User reported False Positive from the warning banner.",
            evidence: msg.evidence,
          });

          sendResponse({ ok: true, reported: !!fpResult });
          break;
        }

        // ── Create Incident (escalate a detection for review) ──
        case MSG.CREATE_INCIDENT: {
          await storeEvent({
            type: EVENT_TYPES.THREAT_REPORT,
            url: msg.url,
            domain: getRootDomain(msg.url || ""),
            risk_score: msg.score || 0,
            verdict: VERDICT.DANGER,
            action: "incident_created",
            user_note: msg.note || null,
          });
          await flushNow();

          const incidentResult = await submitReport({
            reportType: "phishing",
            targetRef: msg.url,
            scanId: msg.scanId,
            riskScore: msg.score,
            predictedClass: msg.threat_type,
            notes: msg.note || "Employee created an incident from the warning banner.",
            evidence: msg.evidence,
          });

          sendResponse({ ok: true, reported: !!incidentResult });
          break;
        }

        // ── Get Tab Data (popup) ──────────────────────────
        case MSG.GET_TAB_DATA: {
          const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
          let rawData = getTabCache(tab?.id);
          if (!rawData && tab?.url) {
            rawData = getCachedResult(tab.url);
          }
          if (!rawData && tab?.url && (tab.url.startsWith("http://") || tab.url.startsWith("https://"))) {
            rawData = {
              url: tab.url,
              score: 0,
              verdict: "safe",
              domain: getRootDomain(tab.url),
              scanned_at: new Date().toISOString(),
              top_factors: []
            };
            if (tab?.id) setTabCache(tab.id, rawData);
          }
          const data = _mergeDeepScanData(rawData);
          sendResponse({ data, tabId: tab?.id, url: tab?.url });
          break;
        }

        // ── Get Events (popup) ────────────────────────────
        case MSG.GET_EVENTS: {
          const events = await getEvents({ limit: msg.limit || 20, type: msg.eventType });
          sendResponse({ ok: true, events });
          break;
        }

        // ── Shield Controls ───────────────────────────────
        case MSG.TOGGLE_SHIELD: {
          SHIELD_ENABLED = !SHIELD_ENABLED;
          chrome.storage.local.set({ [STORE_KEYS.SHIELD_ENABLED]: SHIELD_ENABLED });
          sendResponse({ enabled: SHIELD_ENABLED });
          break;
        }

        case MSG.GET_SHIELD_STATE: {
          sendResponse({ enabled: SHIELD_ENABLED });
          break;
        }

        // ── Health Check ──────────────────────────────────
        case MSG.CHECK_HEALTH: {
          const health = await checkHealth();
          // checkHealth() already calls setBackendOnline() internally
          if (health.online) _autoSignIn().catch(() => {});
          sendResponse(health);
          break;
        }

        default:
          sendResponse({ ok: false, reason: "unknown_message_type" });
      }
    } catch (err) {
      if (DEBUG_MODE) console.error("[AegisOne:SW] Message handler error:", err);
      sendResponse({ ok: false, error: err.message });
    }
  })();
  return true; // Keep channel open for async
});

// ── Badge Helpers ─────────────────────────────────────────
function _updateBadge(tabId, score) {
  if (score == null) return _setBadge(tabId, "unknown");
  if (score >= THRESHOLD.DANGER * 100) return _setBadge(tabId, "danger", score);
  if (score >= THRESHOLD.WARNING * 100) return _setBadge(tabId, "warning", score);
  _setBadge(tabId, "safe", score);
}

function _setBadge(tabId, state, score = null) {
  const configs = {
    safe: { text: "✓", color: "#10b981" },
    warning: { text: "⚠", color: "#f59e0b" },
    danger: { text: "⚠", color: "#ef4444" },
    scanning: { text: "...", color: "#4A7FA7" },
    unknown: { text: "?", color: "#64748b" },
  };
  const cfg = configs[state] || configs.unknown;
  try {
    chrome.action.setBadgeText({ tabId, text: cfg.text });
    chrome.action.setBadgeBackgroundColor({ tabId, color: cfg.color });
  } catch (_) { }
}

function _mergeDeepScanData(tabData) {
  if (!tabData) return tabData;

  const deep = tabData.deepReport || tabData.fullReport;
  if (!deep) return tabData;

  const deepScore = Math.round((deep.composite_risk ?? 0) || 0);
  const baseScore = tabData.score ?? 0;
  const mergedScore = Math.max(baseScore, deepScore);

  // A risky link is a reason only when the page itself is already risky; otherwise it is just badged on the page.
  const pageRisky = Math.max(baseScore, deepScore) >= THRESHOLD.WARNING * 100;
  const deepFactors = [
    ...(pageRisky ? (deep.bad_urls || []) : []).slice(0, 2).map(u => ({
      key: "deep_link",
      score: u.score || deepScore,
      label: `Malicious link: ${u.url.slice(0, 40)}…`,
    })),
    ...(deep.text_result?.top_words || []).slice(0, 2).map(word => ({
      key: "deep_text",
      score: deep.text_prob || deepScore,
      label: `Phishing keyword: "${word}"`,
    })),
  ];

  const mergedTopFactors = deepFactors.length > 0
    ? [...deepFactors, ...(tabData.top_factors || [])].slice(0, 5)
    : tabData.top_factors;

  const mergedBreakdown = deepScore > baseScore
    ? {
      ...(tabData.breakdown || {}),
      deep_page: {
        score: deepScore,
        weight: 0,
        label: deepScore >= 80 ? "Deep page scan indicates high risk" : "Deep page scan indicates suspicious activity",
        available: true,
      },
    }
    : tabData.breakdown;

  return {
    ...tabData,
    score: mergedScore,
    verdict: mergedScore >= THRESHOLD.DANGER * 100 ? VERDICT.DANGER : mergedScore >= THRESHOLD.WARNING * 100 ? VERDICT.WARNING : tabData.verdict,
    threat_type: deepScore >= 80 ? "phishing" : (tabData.threat_type || "suspicious_activity"),
    top_factors: mergedTopFactors,
    breakdown: mergedBreakdown,
    deepReport: deep,
  };
}

export function safeNotify({ title, message, iconUrl = "icons/icon48.png", type = "basic", priority = 2 }) {
  try {
    const fullIconUrl = chrome.runtime.getURL(iconUrl || "icons/icon48.png");
    chrome.notifications.create(
      {
        type: type || "basic",
        iconUrl: fullIconUrl,
        title: title || "AegisOne Security Alert",
        message: message || "",
        priority: priority || 2,
      },
      () => {
        if (chrome.runtime.lastError) {
          try {
            chrome.notifications.create({
              type: "basic",
              iconUrl: chrome.runtime.getURL("icons/icon128.png"),
              title: title || "AegisOne Security Alert",
              message: message || "",
              priority: priority || 2,
            }, () => { if (chrome.runtime.lastError) { } });
          } catch (_) { }
        }
      }
    );
  } catch (_) { }
}
