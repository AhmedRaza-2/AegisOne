/**
 * AegisOne — Extension authentication
 * ====================================
 * The extension identifies itself to the backend with the SAME signed token the user got when
 * they signed in to the AegisOne dashboard (handed over by the dashboard page's content-script
 * bridge). It no longer sends an email address as if that were proof of identity.
 *
 *   - Not signed in  -> requests go out without a token; scanning still works, but results are
 *                       anonymous (not attributed to anyone).
 *   - Signed in      -> `Authorization: Bearer <access token>`; on 401 the access token is
 *                       renewed once with the refresh token and the request retried.
 */
import { getApiBaseUrl } from "./constants.js";
import "./secure-store.js";   // defines globalThis.AegisSecure (AES-GCM storage)

const secure = globalThis.AegisSecure;

const ACCESS = "auth_access_token";
const REFRESH = "auth_refresh_token";

export async function setTokens(access, refresh) {
  const toSet = {};
  if (access) toSet[ACCESS] = access;
  if (refresh) toSet[REFRESH] = refresh;
  if (Object.keys(toSet).length) await secure.set(toSet);
}

export async function clearTokens() {
  await chrome.storage.local.remove([ACCESS, REFRESH]);
}

export async function getAccessToken() {
  const s = await secure.get(ACCESS);
  return s[ACCESS] || null;
}

let _refreshing = null;   // { base, promise }: one renewal at a time PER SERVER ADDRESS

async function _refresh() {
  const base = await getApiBaseUrl();
  // A renewal still waiting on the previous (dead) address must not stand in for one at the new address.
  if (_refreshing && _refreshing.base === base) return _refreshing.promise;
  const promise = (async () => {
    try {
      const s = await secure.get(REFRESH);
      if (!s[REFRESH]) return false;
      const res = await fetch(`${base}/auth/refresh`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ refresh_token: s[REFRESH] }),
        signal: AbortSignal.timeout(8000),
      });
      if (!res.ok) {
        if (res.status === 401 || res.status === 403) await clearTokens();
        return false;
      }
      const data = await res.json();
      await setTokens(data.access_token, data.refresh_token);
      return true;
    } catch (_) {
      return false;
    } finally {
      setTimeout(() => { if (_refreshing?.promise === promise) _refreshing = null; }, 0);
    }
  })();
  _refreshing = { base, promise };
  return promise;
}

/** Exchange the stored refresh token for a fresh access token right now. */
export async function refreshNow() {
  return _refresh();
}

function _expiryMs(token) {
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.exp === "number" ? payload.exp * 1000 : null;
  } catch (_) { return null; }
}

/**
 * fetch() that attaches the signed-in user's token.
 *  - The access token is renewed BEFORE it expires (a service worker has no timers, so this is
 *    checked on every call), so scans never silently lose their user.
 *  - A 401 renews once and retries.
 *  - If the credential has been revoked (account disabled / password changed / 30 days idle) the
 *    request is repeated without it, so protection keeps working anonymously instead of failing.
 *  - A server that is merely unreachable never clears the stored credential.
 */
export async function authFetch(url, opts = {}) {
  // Page-side scripts run in the web page's origin: they cannot reach the extension's encrypted
  // token store, so the service worker makes the call on their behalf.
  if (typeof location !== "undefined" && location.protocol !== "chrome-extension:") {
    try {
      const r = await chrome.runtime.sendMessage({
        type: "AEGIS_AUTH_FETCH",
        url,
        method: opts.method || "GET",
        headers: opts.headers instanceof Headers ? Object.fromEntries(opts.headers.entries()) : (opts.headers || {}),
        body: typeof opts.body === "string" ? opts.body : undefined,
      });
      return new Response(r?.body ?? "", { status: r?.status || 503 });
    } catch (_) {
      return new Response("", { status: 503 });
    }
  }
  const store = await secure.get([ACCESS, REFRESH]);
  const hasRefresh = !!store[REFRESH];
  const exp = store[ACCESS] ? _expiryMs(store[ACCESS]) : null;
  if (hasRefresh && (!store[ACCESS] || (exp !== null && exp - Date.now() < 60_000))) {
    await _refresh();
  }

  const withToken = async () => {
    const headers = new Headers(opts.headers || {});
    const token = await getAccessToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return { ...opts, headers };
  };

  const sent = await withToken();
  let res = await fetch(url, sent);
  if (res.status === 401 && hasRefresh) {
    if (await _refresh()) res = await fetch(url, await withToken());
    else if (!(await getAccessToken())) res = await fetch(url, await withToken());   // revoked -> anonymous
  } else if (res.status === 401 && sent.headers.has("Authorization")) {
    // The server refused our session and there is no refresh token to renew it (for example the password was reset
    // by an admin). Keeping the dead token would show "signed in" for ever while every call fails: drop it, so the
    // popup asks the employee to sign in again.
    await clearTokens();
  }
  return res;
}

// ── The AegisOne server itself is never scanned ─────────────────────────────────────
// The dashboard (:3002), landing (:3001/:3000) and API (:8000) live on the server's own address
// (often a bare LAN IP over http, which looks "risky" to a URL model). Scanning them only adds
// noise and inflates every user's scan counts, so they are skipped.
const OWN_PORTS = new Set(["3000", "3001", "3002", "8000"]);

export async function isAegisServerUrl(url) {
  try {
    const u = new URL(url);
    if (!/^https?:$/.test(u.protocol)) return false;
    // The current address and the one the admin has just moved it to
    const st = await chrome.storage.local.get(["server_url", "server_pending_url"]);
    for (const addr of [st.server_url, st.server_pending_url]) {
      if (!addr) continue;
      try {
        const s = new URL(addr);
        if (u.hostname === s.hostname && (OWN_PORTS.has(u.port) || u.port === s.port || (!u.port && s.protocol === "https:"))) return true;
      } catch (_) { }
    }
    return false;
  } catch (_) { return false; }
}
