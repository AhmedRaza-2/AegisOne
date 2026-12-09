/**
 * AegisOne - Download Guard
 * ==========================
 * Intercepts all downloads, cancels immediately,
 * scans, then re-downloads only if safe or user approves.
 */

import "../utils/secure-store.js";
import { VERDICT, EVENT_TYPES, getReachableApiBaseUrl } from "../utils/constants.js";
import { isInternalURL } from "../utils/trusted-domains.js";
import { scanDownload } from "./scanner.js";
import { storeEvent } from "./event-store.js";

const _pending = new Map();     // downloadId -> { url, filename, scanResult }
const _bypassOnce = new Map();  // url -> expiresAt

// Persisted record of already-processed downloads (URL|filename -> timestamp).
// Survives service-worker restarts so downloads are never re-scanned
// after a browser restart.
const _processed = new Map();
const PROCESSED_STORAGE_KEY = "processed_downloads";
const PROCESSED_MAX = 500;
const PROCESSED_TTL_MS = 7 * 24 * 60 * 60 * 1000;

export function initDownloadGuard() {
  // download addresses are browsing history: the list is stored AES-GCM encrypted (utils/secure-store.js)
  globalThis.AegisSecure.get(PROCESSED_STORAGE_KEY).then((data) => {
    const saved = data[PROCESSED_STORAGE_KEY] || {};
    const now = Date.now();
    for (const [key, ts] of Object.entries(saved)) {
      if (now - ts < PROCESSED_TTL_MS) {
        _processed.set(key, ts);
      }
    }

    // ── BUG FIX: Pre-seed _processed with ALL downloads currently
    // known to Chrome (recent history + in-shelf items).
    //
    // Problem: The Manifest V3 service worker is NOT persistent. Chrome
    // terminates it after ~30s of inactivity and restarts it on demand.
    // On every restart, _processed starts empty. Chrome replays onCreated
    // for downloads still on the download shelf (in-progress or recent),
    // which pass the _isProcessed() check and get re-intercepted.
    //
    // Fix: Query chrome.downloads.search() before registering the listener.
    // This gives us every URL Chrome already knows about, so we mark them
    // all as processed. Legitimate NEW downloads will have IDs not in this
    // pre-existing set, so they will still be intercepted correctly.
    chrome.downloads.search({}, (existingDownloads) => {
      const now2 = Date.now();
      for (const dl of existingDownloads || []) {
        const url = dl.finalUrl || dl.url || "";
        if (url && !_processed.has(url)) {
          _processed.set(url, now2);
        }
      }
      _persistProcessed();

      // Register AFTER both storage AND existing-download pre-seed are done.
      chrome.downloads.onCreated.addListener(_onDownloadCreated);
    });
  });
}

// ── Persisted processed-download helpers ──────────────────────
// Keyed by URL only (not URL+filename) because re-downloads may
// get a different filename suffix from Chrome.
function _isProcessed(url) {
  const ts = _processed.get(url);
  if (!ts) return false;
  if (Date.now() - ts > PROCESSED_TTL_MS) {
    _processed.delete(url);
    _persistProcessed();
    return false;
  }
  return true;
}

function _markProcessed(url) {
  _processed.set(url, Date.now());
  if (_processed.size > PROCESSED_MAX) {
    const first = _processed.entries().next().value;
    if (first) _processed.delete(first[0]);
  }
  _persistProcessed();
}

function _persistProcessed() {
  const obj = {};
  _processed.forEach((ts, key) => { obj[key] = ts; });
  globalThis.AegisSecure.set({ [PROCESSED_STORAGE_KEY]: obj }).catch(() => {});
}

async function _onDownloadCreated(item) {
  try {
    const url = item.finalUrl || item.url || "";
    if (!url.startsWith("http") && !url.startsWith("file") && !url.startsWith("blob:")) return;
    if (isInternalURL(url)) return;

    // Short-term bypass: re-download initiated by this extension
    if (_consumeBypass(url)) {
      return;
    }

    // Long-term persistence: already scanned in a previous session
    const filename = item.filename || url.split("/").pop() || "unknown_file";
    if (_isProcessed(url)) {
      console.log(`[AegisOne:DownloadGuard] Already processed, letting through: ${filename}`);
      return;
    }

    // Files a page builds itself (blob:/data: — WhatsApp Web, Gmail attachments, generated exports)
    // exist only inside that page and vanish moments later, so they can never be cancelled and
    // fetched again: hold them in place instead. Same when the server cannot be reached right now —
    // a scan would only time out — so the user's download is never lost to an unreachable server.
    if (url.startsWith("blob:") || url.startsWith("data:") || url.startsWith("file")) {
      return _holdInPlace(item, url, "page");
    }
    if (!(await getReachableApiBaseUrl())) {
      return _holdInPlace(item, url, "offline");
    }

    console.log(`[AegisOne:DownloadGuard] Intercepting: ${filename}`);

    // Hold the download and learn the name Chrome settled on (covers <a download="x.pdf">
    // and Content-Disposition) BEFORE cancelling — otherwise the re-download is named from
    // the URL and the user's file comes back renamed.
    const keepName = await _resolveOriginalName(item);
    _cancelDownload(item.id);

    _pending.set(item.id, { url, filename, keepName, scanResult: null });
    const scanResult = await scanDownload(url, filename);
    _pending.set(item.id, { url, filename, keepName, scanResult });

    if (scanResult.verdict === VERDICT.DANGER || scanResult.verdict === VERDICT.WARNING) {
      await _promptUser(item.id, filename, scanResult);
    } else {
      _markProcessed(url);
      _allowOnce(url);
      _reDownload(item.id, url, keepName);
      console.log(`[AegisOne:DownloadGuard] Safe file re-downloading: ${filename}`);
    }
  } catch (err) {
    console.error("[AegisOne:DownloadGuard] Error:", err);
    const fallbackUrl = item.finalUrl || item.url;
    if (fallbackUrl && /^(blob:|data:|file)/.test(fallbackUrl)) {
      // Never cancelled: just make sure it is not left paused.
      chrome.downloads.resume(item.id, () => chrome.runtime.lastError);
    } else if (fallbackUrl) {
      _markProcessed(fallbackUrl);
      _allowOnce(fallbackUrl);
      chrome.downloads.download({ url: fallbackUrl }, () => chrome.runtime.lastError);
    }
  }
}

export function handleDownloadDecision(downloadId, action) {
  const pending = _pending.get(downloadId);
  _pending.delete(downloadId);

  if (pending?.held) {
    // Download was paused in place (never cancelled): resume or remove it.
    _markProcessed(pending.url);
    if (action === "allow") {
      chrome.downloads.resume(downloadId, () => chrome.runtime.lastError);
      console.log(`[AegisOne:DownloadGuard] User allowed held download: ${pending.filename}`);
    } else {
      _discardHeld(downloadId);
      console.log(`[AegisOne:DownloadGuard] User blocked held download: ${pending.filename}`);
    }
    return;
  }

  if (action === "allow" && pending?.url) {
    _markProcessed(pending.url);
    _allowOnce(pending.url);
    _reDownload(downloadId, pending.url, pending.keepName);
    console.log(`[AegisOne:DownloadGuard] User allowed download: ${pending.filename}`);
  } else if (pending?.url) {
    _markProcessed(pending.url);
    console.log(`[AegisOne:DownloadGuard] User blocked download: ${pending.filename}`);
  }
}

// ── Hold in place (no cancel / re-download) ───────────────────
// Extensions that run code or carry macros when opened. Everything else (documents, images,
// media, archives of those) goes straight through when no server scan is possible.
const RISKY_EXT = new Set([
  "exe", "msi", "msix", "scr", "com", "pif", "bat", "cmd", "ps1", "psm1", "vbs", "vbe", "js", "jse",
  "wsf", "wsh", "hta", "jar", "lnk", "reg", "cpl", "dll", "iso", "img", "vhd", "vhdx", "apk", "dmg",
  "pkg", "app", "sh", "docm", "dotm", "xlsm", "xltm", "xlam", "pptm", "potm", "ppam", "one",
]);
const LURE_WORDS = ["invoice", "payment", "receipt", "urgent", "statement", "salary", "refund", "password", "verify", "account"];

function _localVerdict(name) {
  const lower = (name || "").toLowerCase();
  const parts = lower.split(".");
  const ext = parts.length > 1 ? parts.pop() : "";
  const signals = [];
  let score = 0;
  if (RISKY_EXT.has(ext)) { score += 55; signals.push(`File type .${ext} can run code when opened`); }
  if (parts.length > 1 && /^(pdf|docx?|xlsx?|pptx?|jpe?g|png|txt)$/.test(parts[parts.length - 1]) && RISKY_EXT.has(ext)) {
    score += 30; signals.push("Double extension disguises the real file type");
  }
  if (score && LURE_WORDS.some(w => lower.includes(w))) { score += 10; signals.push("Lure word in the file name"); }
  score = Math.min(score, 100);
  return { score, signals, verdict: score >= 50 ? VERDICT.DANGER : score >= 20 ? VERDICT.WARNING : VERDICT.SAFE };
}

function _pageOf(url) {
  try { return url.startsWith("blob:") ? new URL(url.slice(5)).origin : (url.startsWith("data:") ? "data" : new URL(url).origin); }
  catch (_) { return ""; }
}

async function _holdInPlace(item, url, why) {
  const name = (await _resolveOriginalName(item)) || _baseName(item.filename) || "download";
  const local = _localVerdict(name);
  if (local.verdict === VERDICT.SAFE) {
    _markProcessed(url);
    chrome.downloads.resume(item.id, () => chrome.runtime.lastError);   // undo the pause (no-op if none)
    console.log(`[AegisOne:DownloadGuard] ${why === "offline" ? "Server unreachable" : "In-page file"}, low-risk type, allowed: ${name}`);
    return;
  }
  try { chrome.downloads.pause(item.id, () => chrome.runtime.lastError); } catch (_) {}
  const signals = [
    ...local.signals,
    why === "offline"
      ? "The AegisOne server could not be reached, so the file was checked on this device only."
      : `Created by the page itself (${_pageOf(url) || "unknown page"}), so only the name and type could be checked.`,
  ];
  const scanResult = { url, filename: name, risk_score: local.score, verdict: local.verdict, signals, file_type: name.split(".").pop() };
  _pending.set(item.id, { url, filename: name, keepName: name, scanResult, held: true });
  storeEvent({
    type: EVENT_TYPES.DOWNLOAD_BLOCKED, url: _pageOf(url) || url.slice(0, 120), domain: _pageOf(url),
    risk_score: local.score, verdict: local.verdict, threat_type: "malicious_download", action: "held",
  }).catch?.(() => {});
  await _promptUser(item.id, name, scanResult);
}

function _discardHeld(id) {
  chrome.downloads.search({ id }, (items) => {
    const it = items && items[0];
    if (it && it.state === "complete") {
      chrome.downloads.removeFile(id, () => { chrome.runtime.lastError; chrome.downloads.erase({ id }, () => chrome.runtime.lastError); });
    } else {
      chrome.downloads.cancel(id, () => { chrome.runtime.lastError; chrome.downloads.erase({ id }, () => chrome.runtime.lastError); });
    }
  });
}

function _cancelDownload(id) {
  try {
    chrome.downloads.cancel(id, () => chrome.runtime.lastError);
    chrome.downloads.erase({ id }, () => chrome.runtime.lastError);
  } catch (_) {}
}

function _baseName(path) {
  const name = String(path || "").split("\\").join("/").split("/").pop() || "";
  // Must be a plain relative file name for chrome.downloads.download()
  const bad = [...name].some(c => c.charCodeAt(0) < 32 || '<>:"|?*'.includes(c));
  return name && name !== "." && name !== ".." && !bad ? name : "";
}

async function _resolveOriginalName(item) {
  let name = _baseName(item.filename);
  if (name) return name;
  try { chrome.downloads.pause(item.id, () => chrome.runtime.lastError); } catch (_) {}
  for (let i = 0; i < 8 && !name; i++) {
    await new Promise(r => setTimeout(r, 75));
    const [cur] = await new Promise(res => chrome.downloads.search({ id: item.id }, res));
    name = _baseName(cur?.filename);
  }
  return name;
}

function _reDownload(id, url, keepName) {
  const opts = { url };
  if (keepName) { opts.filename = keepName; opts.conflictAction = "uniquify"; }
  chrome.downloads.download(opts, () => {
    if (chrome.runtime.lastError) {
      console.warn("[AegisOne:DownloadGuard] Re-download failed:", chrome.runtime.lastError.message);
    }
    _pending.delete(id);
  });
}

function _allowOnce(url, ttlMs = 45000) {
  _bypassOnce.set(url, Date.now() + ttlMs);
}

function _consumeBypass(url) {
  const expiresAt = _bypassOnce.get(url);
  if (!expiresAt) return false;
  if (Date.now() > expiresAt) {
    _bypassOnce.delete(url);
    return false;
  }
  _bypassOnce.delete(url);
  return true;
}

async function _promptUser(downloadId, filename, scanResult) {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const signals = [
    scanResult.vba_analysis ? "Macro / document analysis found suspicious behavior." : null,
    scanResult.file_type ? `Attachment type: ${scanResult.file_type}` : null,
    scanResult.heuristic_risk != null ? `Heuristic risk: ${Math.round(scanResult.heuristic_risk * 100)}%` : null,
    ...(scanResult.signals || []),
  ].filter(Boolean).slice(0, 5);

  if (tab?.id) {
    chrome.tabs.sendMessage(tab.id, {
      type: "PROMPT_DOWNLOAD_DECISION",
      downloadId,
      filename,
      risk_score: scanResult.risk_score,
      verdict: scanResult.verdict,
      url: scanResult.url,
      signals,
      file_type: scanResult.file_type,
      heuristic_risk: scanResult.heuristic_risk,
      vba_analysis: scanResult.vba_analysis,
    }).catch(() => {
      // No AegisOne prompt on this tab. A held download stays paused: Chrome's download list
      // shows it with Resume / Cancel, and the notification below says why.
      _pending.delete(downloadId);
    });

    safeNotify({
      title: "⚠️ AegisOne: Risky File Intercepted",
      message: `${filename} is under deep attachment analysis.`,
      iconUrl: "icons/icon48.png",
      priority: 2,
    });
  } else {
    _markProcessed(scanResult.url);
    if (_pending.get(downloadId)?.held) _discardHeld(downloadId);
    _pending.delete(downloadId);
    safeNotify({
      title: "🚨 AegisOne: Download Blocked",
      message: `Auto-blocked ${filename} (${scanResult.risk_score}% risk, no active tab)`,
      iconUrl: "icons/icon48.png",
      priority: 2,
    });
  }
}

function safeNotify({ title, message, iconUrl = "icons/icon48.png", type = "basic", priority = 2 }) {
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
      () => { if (chrome.runtime.lastError) {} }
    );
  } catch (_) {}
}
