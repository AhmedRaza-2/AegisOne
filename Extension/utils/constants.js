/**
 * AegisOne Extension v2.1 — Shared Constants
 * ============================================
 * Single source of truth for all config values,
 * thresholds, risk weights, and message types.
 */

// ── Debug Mode (set false for production) ────────────────
export const DEBUG_MODE = false;

// ── API Configuration ────────────────────────────────────
// Default API base — change in Extension popup Settings page to your server IP
// e.g. http://192.168.1.100:8000 for a server on your LAN
// The popup allows overriding this via the "Server URL" setting (stored in chrome.storage.local)
export const API_BASE = "http://localhost:8000";

// ── Server address ───────────────────────────────────────
// ONE address, set by people, never guessed:
//   * The admin sets it in the dashboard (Admin -> Settings -> Server Address). Every extension that
//     can still reach the server learns it from GET /discovery and moves to it — after checking the new
//     address really answers, so it never jumps to an address it cannot use. Until then the address is
//     kept as "pending" and the popup shows it.
//   * An extension that cannot reach its server (the laptop moved to another network) shows a box in
//     its popup to type the new address. setServerUrl() checks it and saves it.
// Reachability is checked at most once per HEALTHY_TTL_MS / DOWN_TTL_MS, so callers never wait on a
// dead address more than once in a while.
const PROBE_TIMEOUT_MS = 2000;
const HEALTHY_TTL_MS = 20_000;
const DOWN_TTL_MS = 10_000;

let _live = null;            // { url, at } address that answered
let _down = null;            // { url, at } address that did not
let _checking = null;
const _pendingTried = new Map();   // address -> last time we tried it (at most once a minute)
const _mayTry = (u) => { const t = _pendingTried.get(u) || 0; if (Date.now() - t < 60_000) return false; _pendingTried.set(u, Date.now()); return true; };

const _inExtensionPage = () => typeof location !== "undefined" && location.protocol === "chrome-extension:";

/** "10.0.0.5" -> "http://10.0.0.5:8000"; keeps scheme/port when given. null if not an address. */
export function cleanServerUrl(u) {
  try {
    const s = String(u || "").trim().replace(/\/+$/, "");
    if (!s) return null;
    const x = new URL(s.includes("://") ? s : `http://${s}`);
    if (x.protocol !== "http:" && x.protocol !== "https:") return null;
    if (x.pathname !== "/" || x.search || x.hash || x.username) return null;
    if (!s.includes("://") && !x.port) x.port = "8000";
    return x.origin;
  } catch (_) { return null; }
}

/** What the server at `url` says about itself, or null if nothing (AegisOne) answers there. */
export async function probeServer(url, timeout = PROBE_TIMEOUT_MS) {
  try {
    const res = await fetch(`${url}/discovery`, { signal: AbortSignal.timeout(timeout), cache: "no-store" });
    if (res.ok) {
      const d = await res.json();
      return d && d.service === "aegisone" ? d : null;
    }
    if (res.status === 404) {   // a server from before /discovery existed
      const h = await fetch(`${url}/health`, { signal: AbortSignal.timeout(timeout), cache: "no-store" });
      if (h.ok) {
        const d = await h.json();
        if (d.status === "ok" || d.models) return { service: "aegisone", legacy: true };
      }
    }
  } catch (_) { }
  return null;
}

// ── Finding the server again after its address changed ──
// The server signs a random challenge with its identity key (GET /discovery?nonce=...). The extension knows the
// public half (downloaded package, or learned from the server it was set up with), so it can try other addresses
// and move only to its own server, never to an imposter that a web page or another machine points it at.
const _b64url = (u) => btoa(String.fromCharCode(...u)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const _unb64url = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - s.length % 4) % 4)), c => c.charCodeAt(0));
const _sameKey = (a, b) => !!a && !!b && a.kty === "EC" && a.crv === "P-256" && a.x === b.x && a.y === b.y;

/** Server info if `url` is OUR server (proved with the identity key), else null. */
export async function verifiedProbe(url, timeout = 2500) {
  try {
    const { server_instance_key: known } = await chrome.storage.local.get("server_instance_key");
    if (!known?.x || !known?.y) return null;
    const nonce = _b64url(crypto.getRandomValues(new Uint8Array(24)));
    const res = await fetch(`${url}/discovery?nonce=${nonce}`, { signal: AbortSignal.timeout(timeout), cache: "no-store" });
    if (!res.ok) return null;
    const d = await res.json();
    if (d?.service !== "aegisone" || typeof d.proof !== "string" || !_sameKey(d.instance_key, known)) return null;
    const key = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: known.x, y: known.y },
      { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
    const ok = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, key, _unb64url(d.proof),
      new TextEncoder().encode(`aegisone-discovery|${nonce}`));
    return ok ? d : null;
  } catch (_) {
    return null;
  }
}

async function _moveTo(url, info) {
  await chrome.storage.local.set({ server_url: url, server_pending_url: null });
  await _answered(url, info);
  if (DEBUG_MODE) console.log("[AegisOne] Server found at", url);
}

let _detecting = null;
/** The saved address stopped answering: look for our server at the addresses it could have moved to. */
function _autoDetect(deadUrl) {
  if (_detecting || !_mayTry("auto-detect")) return _detecting;
  _detecting = (async () => {
    const s = await chrome.storage.local.get(["server_instance_key", "server_seen_urls", "server_host_name"]);
    if (!s.server_instance_key) return false;
    const candidates = new Set([
      ...(s.server_seen_urls || []),                       // AegisOne dashboards opened in this browser
      ...(s.server_host_name ? [`http://${s.server_host_name}:8000`, `http://${s.server_host_name}.local:8000`] : []),
      "http://localhost:8000", "http://127.0.0.1:8000",     // this PC is the server
    ].map(cleanServerUrl).filter(u => u && u !== deadUrl));
    const found = await Promise.all([...candidates].map(async u => [u, await verifiedProbe(u)]));
    const hit = found.find(([, info]) => info);
    if (hit) await _moveTo(hit[0], hit[1]);
    return !!hit;
  })().finally(() => { _detecting = null; });
  return _detecting;
}

/** An AegisOne dashboard page told us its API address (content script). Remembered as a place to look; used
 *  right away if the saved address is down. Only an address on the page's own host is accepted. */
export async function noteDashboardApi(apiUrl, pageUrl) {
  const url = cleanServerUrl(apiUrl);
  let pageHost = null;
  try { pageHost = new URL(pageUrl).hostname; } catch (_) { }
  if (!url || !pageHost || new URL(url).hostname !== pageHost) return false;
  const { server_seen_urls = [], server_url } = await chrome.storage.local.get(["server_seen_urls", "server_url"]);
  if (!server_seen_urls.includes(url)) {
    await chrome.storage.local.set({ server_seen_urls: [url, ...server_seen_urls].slice(0, 5) });
  }
  const current = cleanServerUrl(server_url);
  if (url === current || !_mayTry(`seen:${url}`)) return false;
  if (current && await probeServer(current)) return false;      // saved address still works: keep it
  const info = await verifiedProbe(url, 4000);
  if (!info) return false;
  await _moveTo(url, info);
  return true;
}

async function _myOrg() {
  const { organization_id, server_org_id } = await chrome.storage.local.get(["organization_id", "server_org_id"]);
  return organization_id && organization_id !== "org_default" ? organization_id : (server_org_id || null);
}

function _orgOk(info, org) {
  return !info?.org_id || !org || info.org_id === org;
}

/** The server answered at `url`: remember it, and follow the admin's address if it changed. */
async function _answered(url, info) {
  _live = { url, at: Date.now() };
  _down = null;
  const toSet = {};
  if (info?.org_id) toSet.server_org_id = info.org_id;
  if (info?.dashboard_url) toSet.server_dashboard_url = info.dashboard_url;
  // The server this extension was set up with (by hand, from the package or the admin's address): its identity
  // key and PC name are what let the extension find it again after an address change.
  if (info?.instance_key?.x) toSet.server_instance_key = info.instance_key;
  if (info?.host_name) toSet.server_host_name = info.host_name;
  const admin = cleanServerUrl(info?.server_url);
  if (admin && admin !== url) {
    const there = _mayTry(admin) ? await probeServer(admin) : null;
    if (there && _orgOk(there, info.org_id)) {
      toSet.server_url = admin;
      toSet.server_pending_url = null;
      _live = { url: admin, at: Date.now() };
    } else {
      toSet.server_pending_url = admin;   // shown in the popup; used once it can be reached
    }
  } else {
    toSet.server_pending_url = null;
  }
  try { await chrome.storage.local.set(toSet); } catch (_) { }
}

async function _check(url) {
  const info = await probeServer(url);
  if (info && _orgOk(info, await _myOrg())) { await _answered(url, info); return true; }
  _down = { url, at: Date.now() };
  // The admin's new address may already be known (learned before the move): try it once.
  const { server_pending_url } = await chrome.storage.local.get("server_pending_url");
  const pending = cleanServerUrl(server_pending_url);
  if (pending && pending !== url && _mayTry(pending)) {
    const there = await probeServer(pending);
    if (there && _orgOk(there, await _myOrg())) {
      await chrome.storage.local.set({ server_url: pending, server_pending_url: null });
      await _answered(pending, there);
      return true;
    }
  }
  _autoDetect(url);   // in the background: callers are not held up; the next call uses the address it finds
  return false;
}

export async function getApiBaseUrl() {
  let stored = null;
  try { stored = cleanServerUrl((await chrome.storage.local.get("server_url")).server_url); } catch (_) { }
  const url = stored || API_BASE;
  if (!_inExtensionPage()) return url;      // page-side scripts just read it; the service worker keeps it current
  if (_live?.url === url && Date.now() - _live.at < HEALTHY_TTL_MS) return url;
  if (_down?.url === url && Date.now() - _down.at < DOWN_TTL_MS) return url;
  if (!_checking) _checking = _check(url).finally(() => { _checking = null; });
  await _checking;
  return cleanServerUrl((await chrome.storage.local.get("server_url")).server_url) || url;
}

/** The API address if the server answered recently (or answers now), else null. Never slow when offline. */
export async function getReachableApiBaseUrl() {
  const url = await getApiBaseUrl();
  return _live && _live.url === url && Date.now() - _live.at < HEALTHY_TTL_MS ? url : null;
}

/** Set the address by hand (extension popup). Saved only if an AegisOne server of this organisation answers there. */
export async function setServerUrl(raw) {
  const url = cleanServerUrl(raw);
  if (!url) return { ok: false, error: "That is not a valid address. Example: 10.120.140.27 or http://10.120.140.27:8000" };
  const info = await probeServer(url, 4000);
  if (!info) return { ok: false, url, error: `No AegisOne server answered at ${url}. Check the address and that you are on the same network.` };
  if (!_orgOk(info, await _myOrg())) return { ok: false, url, error: `The server at ${url} belongs to another organisation.` };
  await chrome.storage.local.set({ server_url: url, server_pending_url: null });
  await _answered(url, { ...info, server_url: null });   // the person chose this address: no immediate redirect
  return { ok: true, url };
}

export const API_TIMEOUT_MS = 6000;
export const HEALTH_CHECK_INTERVAL_MS = 30_000;
export const EVENT_SYNC_INTERVAL_MS = 30_000;

// ── Sync Backoff Steps (exponential retry intervals in ms) ──
export const SYNC_BACKOFF_STEPS = [30_000, 60_000, 120_000, 300_000];

// ── Risk Thresholds ──────────────────────────────────────
export const THRESHOLD = {
  SAFE: 0.20,  // 0–20%  → safe (green)
  WARNING: 0.50,  // 20–50% → suspicious (amber)
  DANGER: 0.80,  // ≥80%   → phishing detected (red)
  HIGHLIGHT: 0.85,  // Highlight links on page at this threshold
  GOOGLE_BADGE: 0.80, // Show warning badge in search results
};

// ── Risk Engine Weights (must sum to 1.0) ────────────────
export const RISK_WEIGHTS = {
  url_model: 0.25,
  domain_age: 0.15,
  ssl_invalid: 0.10,
  login_form: 0.10,
  text_content: 0.10,
  redirect_chain: 0.10,
  brand_mismatch: 0.10,
  hidden_iframe: 0.05,
  js_behavior: 0.05,
};

// ── Cache Config ─────────────────────────────────────────
export const CACHE = {
  DOMAIN_TTL_MS: 15 * 60 * 1000,  // 15 minutes
  DOMAIN_MAX_SIZE: 500,
  TAB_MAX_SIZE: 50,
  HOVER_TTL_MS: 5 * 60 * 1000,   // 5 minutes — reuse cached result within this window
};

// ── Event Types (stored in local DB) ─────────────────────
export const EVENT_TYPES = {
  WEBSITE_THREAT: "website_threat",
  DOWNLOAD_BLOCKED: "download_blocked",
  DOWNLOAD_ALLOWED: "download_allowed",
  CREDENTIAL_WARN: "credential_warning",
  THREAT_REPORT: "threat_report",
  XAI_SESSION: "xai_session",
};

// ── Message Types (content ↔ background) ─────────────────
export const MSG = {
  // Navigation
  NAVIGATE_SCAN: "NAVIGATE_SCAN",
  PAGE_FEATURES: "PAGE_FEATURES",
  SCAN_RESULT: "SCAN_RESULT",

  // Link hover
  SCAN_HOVER_URL: "SCAN_HOVER_URL",
  SCAN_HOVER_IMAGE: "SCAN_HOVER_IMAGE",
  HOVER_RESULT: "HOVER_RESULT",
  SCAN_EMAIL_IMAGES: "SCAN_EMAIL_IMAGES",

  // Search
  SEARCH_SCAN: "SEARCH_SCAN",
  SEARCH_RESULTS: "SEARCH_RESULTS",

  // Form / credential
  FORM_INTERCEPT: "FORM_INTERCEPT",
  FORM_DECISION: "FORM_DECISION",

  // XAI
  XAI_REQUEST: "XAI_REQUEST",
  XAI_RESULT: "XAI_RESULT",

  // Downloads
  DOWNLOAD_DECISION: "DOWNLOAD_DECISION",
  PROMPT_DOWNLOAD: "PROMPT_DOWNLOAD_DECISION",

  // Right-click
  RIGHT_CLICK_SCAN: "RIGHT_CLICK_SCAN",

  // Control
  GET_TAB_DATA: "GET_TAB_DATA",
  GET_SHIELD_STATE: "GET_SHIELD_STATE",
  TOGGLE_SHIELD: "TOGGLE_SHIELD",
  CHECK_HEALTH: "CHECK_HEALTH",
  GET_EVENTS: "GET_EVENTS",
  REPORT_THREAT: "REPORT_THREAT",
  REPORT_FALSE_POSITIVE: "REPORT_FALSE_POSITIVE",
  CREATE_INCIDENT: "CREATE_INCIDENT",
  FULL_PAGE_SCAN: "FULL_PAGE_SCAN",

  // Push to content
  HIGHLIGHT_THREATS: "HIGHLIGHT_THREATS",
  SHOW_WARNING: "SHOW_WARNING",
};

// ── Verdict Labels ───────────────────────────────────────
export const VERDICT = {
  SAFE: "safe",
  WARNING: "warning",
  DANGER: "danger",
  UNKNOWN: "unknown",
  SCANNING: "scanning",
};

// ── Threat Types ─────────────────────────────────────────
export const THREAT_TYPE = {
  CREDENTIAL_HARVESTING: "credential_harvesting",
  MALWARE_DELIVERY: "malware_delivery",
  BRAND_IMPERSONATION: "brand_impersonation",
  SOCIAL_ENGINEERING: "social_engineering",
  PHISHING: "phishing",
  MALICIOUS_DOWNLOAD: "malicious_download",
};

// ── Storage Keys ─────────────────────────────────────────
export const STORE_KEYS = {
  SHIELD_ENABLED: "shield_enabled",
  EVENTS: "security_events",
  ORG_POLICY: "org_policy",
  DEVICE_ID: "device_id",
  ALLOWLIST: "custom_allowlist",
  BLOCKLIST: "custom_blocklist",
  WARNINGLIST: "custom_warninglist",
  RISK_THRESHOLDS: "risk_thresholds",
  LAST_SYNC: "last_sync_timestamp",
};

