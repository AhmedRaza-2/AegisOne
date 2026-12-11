/**
 * AegisOne — Core Scanner v2.1
 * ==============================
 * Orchestrates all scanning operations.
 * This is the single entry point for all API calls.
 *
 * v2.1 improvements:
 *  - AbortController signal support (cancel stale in-flight requests)
 *  - _validateScanResponse() guard — never trusts raw API data
 *  - Offline detection: returns cached result instead of timing out
 *  - Hover scan uses TTL-based cache (not always-bypass)
 *  - Graceful degradation: falls back to cache on API failure
 */

import { API_BASE, getApiBaseUrl, API_TIMEOUT_MS, THRESHOLD, VERDICT, EVENT_TYPES, DEBUG_MODE } from "../utils/constants.js";
import { isInternalURL, isDangerousFileURL, getRootDomain } from "../utils/trusted-domains.js";
import { getCachedResult, setCachedResult } from "./cache.js";
import { computeRisk } from "./risk-engine.js";
import { storeEvent } from "./event-store.js";
import { authFetch, isAegisServerUrl, refreshNow } from "../utils/auth.js";

let _policyCache = null;
let _policyCacheAt = 0;
const POLICY_TTL_MS = 60_000;

// ── Auth State Cache ──────────────────────────────────────
// Avoids reading chrome.storage on every single API call.
// Refreshed every 5 minutes or on explicit login/logout events.
let _cachedUserEmail = null;
let _authCheckedAt = 0;
const AUTH_CACHE_TTL_MS = 300_000; // 5 minutes

export async function getAuthenticatedEmail() {
  if (_cachedUserEmail !== null && Date.now() - _authCheckedAt < AUTH_CACHE_TTL_MS) {
    return _cachedUserEmail;
  }
  const { user_email } = await chrome.storage.local.get("user_email");
  if (user_email) {
    _cachedUserEmail = user_email;
    _authCheckedAt = Date.now();
    return _cachedUserEmail;
  }

  // Fallback: Check if config.json is bundled in extension package
  try {
    const configUrl = chrome.runtime.getURL("config.json");
    const res = await fetch(configUrl);
    if (res.ok) {
      const config = await res.json();
      const toSet = {};
      if (config.email) {
        toSet.user_email = config.email;
        toSet.user_id = config.user_id;
        toSet.organization_id = config.organization_id;
      }
      if (config.api_base) {
        const { server_url } = await chrome.storage.local.get("server_url");
        if (!server_url) toSet.server_url = config.api_base;   // never undo an address found later
      }
      
      if (Object.keys(toSet).length > 0) {
        await chrome.storage.local.set(toSet);
        if (toSet.user_email) {
          _cachedUserEmail = config.email;
          _authCheckedAt = Date.now();
          return _cachedUserEmail;
        }
      }
    }
  } catch (_) {}

  _cachedUserEmail = "admin@aegisone.local";
  _authCheckedAt = Date.now();
  return _cachedUserEmail;
}

export function invalidateAuthCache() {
  _cachedUserEmail = null;
  _authCheckedAt = 0;
}

// ── Backend Availability ──────────────────────────────────
let _backendOnline = true;
let _backendCheckedAt = 0;

export function setBackendOnline(online) {
  _backendOnline = online;
  _backendCheckedAt = Date.now();
  if (DEBUG_MODE) console.log("[AegisOne:Scanner] Backend status:", online ? "online" : "offline");
}

// An "offline" verdict is only trusted for a short while; after that the next scan simply tries again. It used to
// stick until the 5-minute heartbeat, so one failed request made every page show "API offline".
const OFFLINE_HOLD_MS = 15_000;

export function isBackendOnline() {
  return _backendOnline || (Date.now() - _backendCheckedAt > OFFLINE_HOLD_MS);
}

// A failed request is not proof the server is down (a slow scan, a dropped packet): ask /health before saying so.
let _confirming = null;
function _confirmReachable() {
  if (!_confirming) _confirming = checkHealth().finally(() => { _confirming = null; });
  return _confirming;
}

// ── API Helper ────────────────────────────────────────────
/**
 * @param {string} endpoint
 * @param {FormData|object} body
 * @param {boolean} isFormData
 * @param {AbortSignal} [signal] - optional per-request cancellation signal
 */
async function callAPI(endpoint, body, isFormData = false, signal = null, timeoutMs = API_TIMEOUT_MS) {
  try {
    const timeoutSignal = AbortSignal.timeout(timeoutMs);
    const combinedSignal = signal
      ? AbortSignal.any([signal, timeoutSignal])
      : timeoutSignal;

    const opts = {
      method: "POST",
      signal: combinedSignal,
      headers: {}
    };

    const scanId = `scan_${crypto.randomUUID?.() || Date.now()}`;
    if (isFormData && body instanceof FormData) {
      if (!body.has("scan_id")) body.append("scan_id", scanId);
      opts.body = body;
    } else {
      opts.headers["Content-Type"] = "application/json";
      const payload = typeof body === "object" && body !== null ? { scan_id: scanId, ...body } : { scan_id: scanId };
      opts.body = JSON.stringify(payload);
    }

    const baseUrl = await getApiBaseUrl();
    const res = await authFetch(`${baseUrl}${endpoint}`, opts);
    if (res.status === 401 || res.status === 403) {
      // Reachable, but this action needs a signed-in, approved account. Not an outage.
      invalidateAuthCache();
      if (DEBUG_MODE) console.warn(`[AegisOne:Scanner] ${res.status} on ${endpoint} (sign in to the dashboard)`);
      return null;
    }
    if (res.status === 429) {
      // Only scans WITHOUT a sign-in are rate-limited (120/min per PC). If the package carried a sign-in, use it now:
      // signed-in scans have no limit. Before, this 429 flipped the extension to "API offline".
      setBackendOnline(true);
      refreshNow().then(ok => { if (ok) invalidateAuthCache(); }).catch(() => {});
      return null;
    }
    if (!res.ok) {
      // The server answered, so it is online; only this request failed (e.g. one image it could not read).
      // Marking it offline here is what made pages show "API offline" while the server was fine.
      setBackendOnline(true);
      if (DEBUG_MODE) console.warn(`[AegisOne:Scanner] ${res.status} on ${endpoint}`);
      return null;
    }
    const data = await res.json();
    setBackendOnline(true);
    return data;
  } catch (e) {
    // AbortError from navigation = normal. A timeout or a network error: confirm with /health before going offline.
    if (e.name === "AbortError") return null;
    if (e.name === "TimeoutError" || e.name === "TypeError" || e.message?.includes("fetch")) {
      _confirmReachable();
    }
    if (DEBUG_MODE) console.warn(`[AegisOne:Scanner] API call failed (${endpoint}):`, e.message);
    return null;
  }
}

// ── Response Validator ────────────────────────────────────
/**
 * Validates raw API response from /analyze/url.
 * Returns null if the response is malformed/unexpected.
 */
function _validateScanResponse(data) {
  if (!data || typeof data !== "object") return null;
  const prob = data.phishing_probability;
  if (prob !== null && prob !== undefined) {
    if (typeof prob !== "number" || prob < 0 || prob > 1) return null;
  }
  return data;
}

/**
 * Scan a URL for phishing risk.
 * Cache-first: returns cached result if fresh.
 * Falls back to cached result if API is down.
 *
 * @param {string} url
 * @param {object} [pageFeatures] - optional DOM features from content script
 * @param {object} [opts]
 * @param {boolean} [opts.bypassCache] - force fresh scan (only if cache is stale)
 * @param {AbortSignal} [opts.signal]  - optional cancellation signal
 * @returns {Promise<ScanResult|null>}
 */
export async function scanURL(url, pageFeatures = {}, { bypassCache = false, signal = null, bypassPolicy = false } = {}) {
  if (!url) return null;
  if (url.startsWith("chrome:") || url.startsWith("chrome-extension:") || url.startsWith("about:") || url.startsWith("data:")) {
    return _skippedResult(url);
  }
  if (await isAegisServerUrl(url)) {
    return { ..._skippedResult(url), domain: getRootDomain(url), reason: "aegisone_server" };
  }

  const domain = getRootDomain(url);
  const hasDOMFeatures = Object.keys(pageFeatures).length > 0;

  // 1. LAYER 1: Check LRU Cache First. If this URL was ALREADY scanned & verified while online, retain its valid result!
  if (!bypassCache) {
    const cached = await getCachedResult(url);
    if (cached && !cached.skipped && cached.verdict !== "offline" && cached.score !== -1) {
      const cachedHasBrand = Boolean(cached.breakdown?.brand_mismatch?.available);
      const newHasBrand = Boolean(pageFeatures.brand_impersonation);
      if ((!hasDOMFeatures || cached.has_dom_features) && (!newHasBrand || cachedHasBrand)) {
        return { ...cached, from_cache: true };
      }
    }
  }

  // 2. LAYER 2: If item is UN-SCANNED and Backend API is Offline, return incomplete state. No fake safe scores for unscanned items!
  if (!isBackendOnline()) {
    return {
      url,
      domain: domain,
      score: -1,
      verdict: "scan_incomplete",
      error: "api_failure",
      message: "Security scan could not be completed",
      top_factors: [{ label: "⚠️ Security scan could not be completed" }],
      threat_type: "scan_incomplete",
      raw_url_model: null,
      has_dom_features: hasDOMFeatures,
      from_cache: false,
      scanned_at: new Date().toISOString()
    };
  }

  const policy = await _getPolicySnapshot();
  const isTestFixture = url.includes("brand_impersonation.html") || url.includes("phishing.html") || bypassPolicy;

  if (!isTestFixture) {
    if (_matchesAny(domain, policy.allowlist)) return _policySafeResult(url, "policy_allowlist");
    if (_matchesAny(domain, policy.blocklist)) return _policyBlockedResult(url, "policy_blocklist");
  }
  const warningMatch = _matchesAny(domain, policy.warninglist);

  // ── L3: URL AI Model ────────────────────────────────────
  // Reuse the URL model prediction from cache if it exists, to avoid redundant network calls
  let cached = await getCachedResult(url);
  // An address-only result is not reused once the page's own details are here: the server judges the page with them
  // (a page that asks for no password is not blocked on its address alone), and that second call never happened.
  let urlModel = (!hasDOMFeatures || cached?.has_dom_features) ? cached?.raw_url_model : null;
  if (!urlModel) {
    const isLocal = (domain === "localhost" || domain === "127.0.0.1" || domain.endsWith(".local")) && !isTestFixture;
    if (isLocal) {
      urlModel = { phishing_probability: 0.01, category: "safe", prediction: "safe" };
    } else {
      const form = new FormData();
      form.append("url", url);
      form.append("scan_type", "website");
      if (pageFeatures.form_actions && pageFeatures.form_actions.length > 0) {
        form.append("form_actions", JSON.stringify(pageFeatures.form_actions));
      }
      if (hasDOMFeatures) {
        form.append("dom_signals", JSON.stringify(pageFeatures));
      }
      const raw = await callAPI("/analyze/url", form, true, signal);
      urlModel = _validateScanResponse(raw);
    }
  }

  if (!urlModel) {
    return {
      url,
      domain: getRootDomain(url),
      score: -1,
      verdict: "scan_incomplete",
      error: "api_failure",
      message: "Security scan could not be completed",
      top_factors: [{ label: "⚠️ Security scan could not be completed" }],
      threat_type: "scan_incomplete",
      raw_url_model: null,
      has_dom_features: hasDOMFeatures,
      from_cache: false,
      scanned_at: new Date().toISOString()
    };
  }

  // Map the new backend contextual result to the legacy result structure
  const result = {
    url,
    domain: getRootDomain(url),
    score: urlModel.final_risk || 0,
    scan_id: urlModel.scan_id || null,
    verdict: urlModel.decision === "BLOCK" ? VERDICT.DANGER : (urlModel.decision === "SUSPICIOUS" ? VERDICT.WARNING : VERDICT.SAFE),
    breakdown: urlModel.evidence_summary || {},
    // the server's plain sentences first (what the link is, what is wrong with it), then the engine's signal names
    top_factors: [
      ...(urlModel.plain_reasons || []).map(s => ({ label: s })),
      ...(urlModel.top_reasons || []).map(r => ({ label: `⚠️ ${r.signal.replace(/_/g, " ")}` })),
    ].slice(0, 5),
    threat_type: urlModel.evidence_summary?.semantic === "HIGH" ? "phishing" : "benign",
    raw_url_model: urlModel,
    has_dom_features: hasDOMFeatures,
    from_cache: false,
    scanned_at: new Date().toISOString(),
    context: {
      known_domain: false
    }
  };

  if (warningMatch && result.score < (policy.risk_thresholds?.warning || THRESHOLD.WARNING * 100)) {
    result.score = Math.round(policy.risk_thresholds?.warning || THRESHOLD.WARNING * 100);
    result.verdict = VERDICT.WARNING;
    result.policy_override = "warn";
    result.policy_reason = "Matched organization warninglist";
  }

  // ── Cache result ────────────────────────────────────────
  await setCachedResult(url, result);

  // ── Store event only if risky ────────────────────────────
  if (result.score >= (policy.risk_thresholds?.warning || THRESHOLD.WARNING * 100)) {
    await storeEvent({
      type: EVENT_TYPES.WEBSITE_THREAT,
      url,
      domain: result.domain,
      risk_score: result.score,
      verdict: result.verdict,
      threat_type: result.threat_type,
      features: result.breakdown,
      action: "warned",
    });
  }

  return result;
}

/**
 * Scan page text content.
 * @param {string} text - page body text (first 3000 chars)
 * @param {AbortSignal} [signal]
 * @returns {Promise<object|null>}
 */
export async function scanPageText(text, signal = null, pageUrl = null) {
  if (!text || text.trim().length < 30) return null;
  if (pageUrl && (await isAegisServerUrl(pageUrl))) return null;
  const form = new FormData();
  form.append("text", text.slice(0, 3000));
  if (pageUrl && /^https?:\/\//i.test(pageUrl)) form.append("source_url", pageUrl);
  return callAPI("/analyze/text", form, true, signal);
}

/**
 * Scan an image URL by downloading it and posting to /analyze/image.
 * @param {string} imageUrl
 * @param {AbortSignal} [signal]
 * @returns {Promise<object|null>}
 */
/**
 * WhatsApp Web messages, scanned on the organisation's server (text model + URL model + QR/OCR for pictures) so the
 * result is also recorded in the WhatsApp analytics. Returns the server's results array, or null (offline / not signed in)
 * so the caller can fall back to scanning in the browser.
 */
export async function scanWhatsAppBatch(messages) {
  // A batch is up to 15 messages, each through the text and link models (and link tracing when flagged): the 6 s
  // single-scan timeout cut busy batches off, the browser fallback then gave no reasons and the server was marked
  // offline. 25 s for a batch.
  const data = await callAPI("/scan/whatsapp/batch", { messages: (messages || []).slice(0, 20) }, false, null, 25000);
  return data && Array.isArray(data.results) ? data.results : null;
}

export async function scanImage(imageUrl, signal = null) {
  if (!imageUrl) return null;
  try {
    const res = await fetch(imageUrl, { signal: signal || AbortSignal.timeout(API_TIMEOUT_MS) });
    if (!res.ok) return null;
    const blob = await res.blob();
    const form = new FormData();
    form.append("file", blob, "image.png");
    if (/^https?:\/\//i.test(imageUrl)) form.append("source_url", imageUrl);
    const result = await callAPI("/analyze/image", form, true, signal);
    if (result && result.scan_id) {
      // Cached by the image's own URL so "Explain AI" / "Report" on this image find the
      // exact scan (and its stored evidence) instead of falling back to the host page's.
      await setCachedResult(imageUrl, {
        url: imageUrl,
        domain: getRootDomain(imageUrl),
        score: result.score ?? Math.round((result.phishing_probability || 0) * 100),
        scan_id: result.scan_id,
        scan_type: "image",
        verdict: result.prediction === "phishing" ? VERDICT.DANGER : VERDICT.SAFE,
        threat_type: result.prediction === "phishing" ? "image_phishing" : "benign",
        top_factors: (result.findings || []).slice(0, 4).map(f => ({ label: f })),
        scanned_at: new Date().toISOString(),
      });
    }
    return result;
  } catch (err) {
    if (DEBUG_MODE) console.warn("[AegisOne:Scanner] Image scan failed:", err.message);
    return null;
  }
}

export async function scanURLBatch(urls, batchSize = 5, signal = null, pageUrl = null) {
  const policy = await _getPolicySnapshot();
  const pageDomain = pageUrl ? getRootDomain(pageUrl) : null;
  const filtered = [];
  const preResolved = [];
  for (const url of urls) {
    if (!url || isInternalURL(url)) continue;
    if (await isAegisServerUrl(url)) continue;
    const domain = getRootDomain(url);
    if (_matchesAny(domain, policy.allowlist)) {
      preResolved.push(_policySafeResult(url, "policy_allowlist"));
      continue;
    }
    if (_matchesAny(domain, policy.blocklist)) {
      preResolved.push(_policyBlockedResult(url, "policy_blocklist"));
      continue;
    }
    // Same-root-domain links (e.g. app.asana.com on asana.com) are safe first-party links
    if ((pageDomain && domain === pageDomain)) {
      preResolved.push(_safeTrustedResult(url));
      continue;
    }
    filtered.push(url);
  }
  const results = [];

  for (let i = 0; i < filtered.length; i += batchSize) {
    // Abort mid-batch if signal fires
    if (signal?.aborted) break;

    const batch = filtered.slice(i, i + batchSize);
    const settled = await Promise.allSettled(
      batch.map(async (url) => {
        const domain = getRootDomain(url);
        const cached = await getCachedResult(url);
        if (cached) {
          const cachedResult = { url, ...cached, from_cache: true };
          if (_matchesAny(domain, policy.warninglist) && (cachedResult.score ?? 0) < THRESHOLD.WARNING * 100) {
            cachedResult.score = Math.round(THRESHOLD.WARNING * 100);
            cachedResult.verdict = VERDICT.WARNING;
            cachedResult.policy_override = "warn";
            cachedResult.policy_reason = "Matched organization warninglist";
          }
          return cachedResult;
        }

        const form = new FormData();
        form.append("url", url);
        const raw = await callAPI("/analyze/url", form, true, signal);
        const r = _validateScanResponse(raw);
        if (!r) return null;

        const risk = computeRisk({
          url_model: r.phishing_probability ?? null,
          threat_type: r.category || r.prediction || null,
          top_words: r.top_words || [],
          known_domain: false
        }, policy.risk_thresholds);

        const result = {
          url,
          domain,
          score: risk.score,
          verdict: risk.verdict,
          threat_type: risk.threat_type,
          raw_url_model: r,
          from_cache: false,
          scanned_at: new Date().toISOString(),
          context: {
            known_domain: risk.context?.known_domain || false
          }
        };

        if (_matchesAny(domain, policy.warninglist) && result.score < (policy.risk_thresholds?.warning || THRESHOLD.WARNING * 100)) {
          result.score = Math.round(policy.risk_thresholds?.warning || THRESHOLD.WARNING * 100);
          result.verdict = VERDICT.WARNING;
          result.policy_override = "warn";
          result.policy_reason = "Matched organization warninglist";
        }

        await setCachedResult(url, result);
        return result;
      })
    );
    settled.forEach(s => { if (s.status === "fulfilled" && s.value) results.push(s.value); });
  }

  return [...preResolved, ...results];
}

/**
 * Scan a download URL before allowing the file to land on disk.
 */
// File types the attachment processor does NOT support — skip heavy content scan
const _SKIP_CONTENT_SCAN = new Set([
  "png", "jpg", "jpeg", "gif", "svg", "webp", "ico", "bmp", "tiff", "avif",
  "mp4", "mp3", "wav", "flac", "ogg", "webm", "avi", "mov", "mkv",
  "woff", "woff2", "ttf", "otf", "eot",
]);

export async function scanDownload(url, filename, signal = null) {
  if (!url) return { risk_score: 0, verdict: VERDICT.UNKNOWN };
  if (await isAegisServerUrl(url)) {
    return { url, filename, risk_score: 0, verdict: VERDICT.SAFE, policy_override: "aegisone_server", signals: [] };
  }
  const policy = await _getPolicySnapshot();
  const domain = getRootDomain(url);
  if (_matchesAny(domain, policy.allowlist)) {
    return { url, filename, risk_score: 0, verdict: VERDICT.SAFE, policy_override: "allow", signals: [] };
  }
  if (_matchesAny(domain, policy.blocklist)) {
    return { url, filename, risk_score: 100, verdict: VERDICT.DANGER, policy_override: "block", signals: ["Matched organization blocklist"] };
  }

  const form = new FormData();
  form.append("url", url);
  const urlResultRaw = await callAPI("/analyze/url", form, true, signal);
  const urlResult = _validateScanResponse(urlResultRaw);
  const urlRisk = urlResult?.phishing_probability ?? 0;

  let contentResult = null;
  const ext = (filename.split(".").pop() || "").toLowerCase();
  if (!_SKIP_CONTENT_SCAN.has(ext)) {
    const contentForm = new FormData();
    contentForm.append("url", url);
    const contentRaw = await callAPI("/analyze/download_url", contentForm, true, signal);
    contentResult = _validateScanResponse(contentRaw);
  }

  const finalRisk = Math.max(urlRisk, contentResult?.phishing_probability ?? 0, contentResult?.heuristic_risk ?? 0);
  const score = Math.round(finalRisk * 100);
  const verdict = score >= 50 ? VERDICT.DANGER : score >= 20 ? VERDICT.WARNING : VERDICT.SAFE;

  const result = {
    url, filename, risk_score: score, verdict,
    url_result: urlResult,
    content_result: contentResult,
    signals: contentResult?.phishing_signals || [],
    macros_found: contentResult?.macros_found || false,
    file_type: contentResult?.file_type || null,
    heuristic_risk: contentResult?.heuristic_risk ?? null,
    vba_analysis: contentResult?.vba_analysis ?? null,
  };

  if (score >= 50) {
    await storeEvent({
      type: EVENT_TYPES.DOWNLOAD_BLOCKED,
      url,
      domain: getRootDomain(url),
      risk_score: score,
      verdict,
      threat_type: "malicious_download",
      action: "blocked",
    });
  }

  return result;
}

/**
 * Scan an email for phishing.
 */
export async function scanEmail(sender, subject, body, signal = null, threadUrl = "", extra = {}) {
  const form = new FormData();
  if (extra.link_signals?.length) form.append("link_signals", JSON.stringify(extra.link_signals));
  if (extra.attach_signals?.length) form.append("attach_signals", JSON.stringify(extra.attach_signals));
  form.append("sender", sender || "");
  form.append("subject", subject || "");
  form.append("body", body || "");
  if (threadUrl) form.append("thread_url", threadUrl);
  return callAPI("/analyze/email", form, true, signal);
}

/**
 * Request an XAI explanation from the LLM service.
 * Only called when user explicitly clicks "Explain with AI".
 */
export async function requestXAI(evidence) {
  return callAPI("/xai/explain", evidence, false);
}

/**
 * Submit an employee report (false positive or create-incident) to /reports.
 * Reuses callAPI() so auth (X-User-Email) and error/offline handling stay consistent
 * with every other backend call instead of a one-off raw fetch().
 */
export async function submitReport({ reportType, targetRef, targetType, scanId, riskScore, predictedClass, notes, evidence }) {
  return callAPI("/reports", {
    report_type: reportType,
    target_type: targetType || "url",
    target_ref: targetRef,
    scan_id: scanId || undefined,
    risk_score: typeof riskScore === "number" ? riskScore : undefined,
    predicted_class: predictedClass || undefined,
    user_notes: notes || undefined,
    // What the employee was shown (findings, summary, page they were on) travels with the
    // report; the server adds its own snapshot of the stored scan on top of this.
    evidence: evidence || undefined,
  }, false);
}

/**
 * Check backend health and update online status.
 */
export async function checkHealth() {
  try {
    const baseUrl = await getApiBaseUrl();
    const res = await fetch(`${baseUrl}/health`, {
      signal: AbortSignal.timeout(3000),
    });
    const data = await res.json();
    setBackendOnline(true);
    return { online: true, url: baseUrl, data };
  } catch {
    setBackendOnline(false);
    return { online: false };
  }
}

/**
 * Fetch persistent cumulative analytics counters from server DB and sync to local storage.
 */
export async function restoreAnalytics() {
  try {
    const baseUrl = await getApiBaseUrl();
    const headers = {};
    const { user_email } = await chrome.storage.local.get("user_email");
    if (user_email) headers["X-User-Email"] = user_email;

    const res = await fetch(`${baseUrl}/extension/analytics/restore`, {
      headers,
      signal: AbortSignal.timeout(4000),
    });
    if (res.ok) {
      const data = await res.json();
      if (data.status === "success" && data.counts) {
        await chrome.storage.local.set({ restored_analytics: data.counts });
        if (DEBUG_MODE) console.log("[AegisOne] Restored analytics from backend DB:", data.counts);
      }
    }
  } catch (e) {
    if (DEBUG_MODE) console.warn("[AegisOne] Analytics restore skipped:", e);
  }
}

// ── Internal helpers ──────────────────────────────────────
function _skippedResult(url) {
  return { url, score: 0, verdict: VERDICT.SAFE, skipped: true, reason: "internal_url" };
}

function _safeTrustedResult(url) {
  return { url, domain: getRootDomain(url), score: 0, verdict: VERDICT.SAFE, skipped: true, reason: "trusted_domain" };
}

function _policySafeResult(url, reason = "policy_allowlist") {
  return { url, domain: getRootDomain(url), score: 0, verdict: VERDICT.SAFE, skipped: true, reason, policy_override: "allow" };
}

function _policyBlockedResult(url, reason = "policy_blocklist") {
  return { url, domain: getRootDomain(url), score: 100, verdict: VERDICT.DANGER, skipped: true, reason, policy_override: "block" };
}

function _matchesAny(domain, list = []) {
  if (!domain || !Array.isArray(list)) return false;
  return list.some(item => {
    const value = String(item || "").trim().toLowerCase();
    if (!value) return false;
    return domain === value || domain.endsWith(`.${value}`);
  });
}

async function _getPolicySnapshot() {
  const now = Date.now();
  if (_policyCache && now - _policyCacheAt < POLICY_TTL_MS) return _policyCache;
  try {
    const stored = await chrome.storage.local.get(["custom_allowlist", "custom_blocklist", "custom_warninglist", "risk_thresholds"]);
    _policyCache = {
      allowlist: Array.isArray(stored.custom_allowlist) ? stored.custom_allowlist : [],
      blocklist: Array.isArray(stored.custom_blocklist) ? stored.custom_blocklist : [],
      warninglist: Array.isArray(stored.custom_warninglist) ? stored.custom_warninglist : [],
      risk_thresholds: stored.risk_thresholds || null,
    };
    _policyCacheAt = now;
  } catch {
    _policyCache = { allowlist: [], blocklist: [], warninglist: [], risk_thresholds: null };
    _policyCacheAt = now;
  }
  return _policyCache;
}
