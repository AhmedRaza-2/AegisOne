/**
 * End-to-end encrypted chat (browser side)
 * =========================================
 * One ECDH P-256 key pair per USER, the same on every browser and address (localhost, a LAN IP,
 * a domain, plain HTTP or HTTPS):
 * - At sign-in the browser creates the key pair (first time) or restores it. The private key is
 *   stored on the server only as a backup encrypted here with a key derived from the user's
 *   password (PBKDF2-SHA256 -> AES-256-GCM); the server never sees it in readable form.
 * - Signing in anywhere else decrypts that backup with the password, so all of a user's browsers
 *   hold the same key and the whole history stays readable.
 * - Two people derive the same AES-256-GCM message key from (my private, their public) via ECDH;
 *   the key is the shared point's x coordinate. The server stores only "e2e1:<iv>.<ciphertext>".
 * - The maths runs in plain JavaScript (@noble), loaded on demand, so it works even where the
 *   browser hides WebCrypto (any http:// address other than localhost). WebCrypto is used for the
 *   slow password step when it exists, which gives the same result faster.
 * - Changing the password re-encrypts the backup (rewrapChatKey). After a password reset the old
 *   backup needs the previous password; otherwise the user can start fresh with a new key.
 */
import { useSyncExternalStore } from "react";
import { getApiBaseUrl } from "@/lib/api";

const PREFIX = "e2e1:";
const DB = "aegis_e2e";
const STORE = "keys";
const LEGACY_KEY_ID = "chat-ecdh-p256-v1";   // per-browser keys from older dashboards
const PBKDF2_ITERATIONS = 210_000;
const enc = new TextEncoder();
const dec = new TextDecoder();

export const LOCKED_TEXT = "🔒 Encrypted with an older chat key, so it can't be shown";
export const UNLOCK_TEXT = "🔒 Unlock secure chat below to read this message";

export const isEncrypted = (content: string) => typeof content === "string" && content.startsWith(PREFIX);

// ─── Status (read by the chat UI) ────────────────────────────────────────────
/** loading: checking · ready: can send and read · needs-password: enter password once in this browser
 *  needs-old-password: the backup was made with a previous password · offline: server unreachable */
export type ChatKeyStatus = "loading" | "ready" | "needs-password" | "needs-old-password" | "offline";
export type UnlockResult = "ready" | "wrong-password" | "old-password" | "too-many" | "offline";

let status: ChatKeyStatus = "loading";
const listeners = new Set<() => void>();
function setStatus(next: ChatKeyStatus) {
  if (next === status) return;
  status = next;
  listeners.forEach(l => l());
}
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
export const useChatKeyStatus = () => useSyncExternalStore(subscribe, () => status, () => "loading" as ChatKeyStatus);

// ─── Crypto helpers ──────────────────────────────────────────────────────────
let libPromise: ReturnType<typeof loadLib> | null = null;
function loadLib() {
  return Promise.all([
    import("@noble/curves/nist.js"), import("@noble/ciphers/aes.js"),
    import("@noble/hashes/pbkdf2.js"), import("@noble/hashes/sha2.js"),
  ]).then(([curves, aes, kdf, sha]) => ({ p256: curves.p256, gcm: aes.gcm, pbkdf2Async: kdf.pbkdf2Async, sha256: sha.sha256 }));
}
const lib = () => (libPromise ??= loadLib().catch(e => { libPromise = null; throw e; }));

const b64 = (u: Uint8Array) => {
  let s = "";
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode(...u.subarray(i, i + 0x8000));
  return btoa(s);
};
const unb64 = (s: string) => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const b64url = (u: Uint8Array) => b64(u).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unb64url = (s: string) => unb64(s.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (s.length % 4)) % 4));
const random = (n: number) => crypto.getRandomValues(new Uint8Array(n));

/** Public key as the canonical JWK string the server stores, so the two can be compared as text. */
async function publicJwkOf(d: Uint8Array): Promise<string> {
  const { p256 } = await lib();
  const pub = p256.getPublicKey(d, false); // 0x04 || x || y
  return JSON.stringify({ kty: "EC", crv: "P-256", x: b64url(pub.slice(1, 33)), y: b64url(pub.slice(33, 65)) });
}

async function passwordKey(password: string, salt: Uint8Array, iterations: number): Promise<Uint8Array> {
  if (typeof crypto !== "undefined" && crypto.subtle) {
    const base = await crypto.subtle.importKey("raw", enc.encode(password), "PBKDF2", false, ["deriveBits"]);
    return new Uint8Array(await crypto.subtle.deriveBits(
      { name: "PBKDF2", hash: "SHA-256", salt: new Uint8Array(salt), iterations }, base, 256));
  }
  const { pbkdf2Async, sha256 } = await lib();
  return pbkdf2Async(sha256, enc.encode(password), salt, { c: iterations, dkLen: 32 });
}

async function wrap(d: Uint8Array, password: string): Promise<string> {
  const { gcm } = await lib();
  const salt = random(16), iv = random(12);
  const ct = gcm(await passwordKey(password, salt, PBKDF2_ITERATIONS), iv).encrypt(d);
  return JSON.stringify({ v: 1, it: PBKDF2_ITERATIONS, s: b64(salt), iv: b64(iv), ct: b64(ct) });
}

/** Throws if the password does not open the backup. */
async function unwrap(backup: string, password: string): Promise<Uint8Array> {
  const { gcm } = await lib();
  const b = JSON.parse(backup);
  return gcm(await passwordKey(password, unb64(b.s), b.it), unb64(b.iv)).decrypt(unb64(b.ct));
}

// ─── Local copy (IndexedDB, one entry per user) ──────────────────────────────
interface LocalKey { d: Uint8Array; pub: string }

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function idb<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(req.result);
      tx.onerror = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

const localId = (userId: number) => `chat-p256:${userId}`;
const readLocal = (userId: number) => idb<LocalKey | undefined>("readonly", s => s.get(localId(userId))).catch(() => undefined);
const saveLocal = (userId: number, k: LocalKey) => idb("readwrite", s => s.put(k, localId(userId))).catch(() => undefined);
const deleteLocal = (id: string) => idb("readwrite", s => s.delete(id)).catch(() => undefined);

// ─── Server ──────────────────────────────────────────────────────────────────
interface ServerKey { user_id: number; public_key: string | null; backup: string | null }

function authHeaders(): Record<string, string> {
  const t = localStorage.getItem("aegis_access_token") || localStorage.getItem("aegis_token");
  return { Authorization: `Bearer ${t || ""}`, "Content-Type": "application/json" };
}

async function fetchMine(): Promise<ServerKey> {
  const r = await fetch(`${getApiBaseUrl()}/communication/keys/me`, { headers: authHeaders() });
  if (!r.ok) throw new Error(`keys/me ${r.status}`);
  return r.json();
}

async function upload(pub: string, backup: string, password: string): Promise<"ok" | "wrong-password" | "too-many" | "offline"> {
  try {
    const r = await fetch(`${getApiBaseUrl()}/communication/keys`, {
      method: "PUT", headers: authHeaders(), body: JSON.stringify({ public_key: pub, backup, password }),
    });
    if (r.ok) return "ok";
    return r.status === 403 ? "wrong-password" : r.status === 429 ? "too-many" : "offline";
  } catch {
    return "offline";
  }
}

// ─── Key lifecycle ───────────────────────────────────────────────────────────
let mine: { userId: number; d: Uint8Array; pub: string } | null = null;
let epoch = 0;   // bumped whenever the key in memory changes, so a slower prepareChat() can't undo it
// The password just used to sign in, kept in memory only while the backup still needs the PREVIOUS password:
// once the user unlocks with that one, the backup is re-encrypted with this one, so the next sign-in just works.
let signInPassword: string | null = null;
/** True while the password typed at sign-in is known here (the previous-password box then needs only that one). */
export const knowsCurrentPassword = () => !!signInPassword;
// Remembered for the tab, so a reload right after signing in still shows the previous-password box.
const oldFlag = (userId: number) => `aegis_chat_old_password:${userId}`;
const flagOld = (userId: number, on: boolean) => {
  try { if (on) sessionStorage.setItem(oldFlag(userId), "1"); else sessionStorage.removeItem(oldFlag(userId)); } catch { /* private mode */ }
};
const isFlaggedOld = (userId: number) => { try { return sessionStorage.getItem(oldFlag(userId)) === "1"; } catch { return false; } };
const ciphers = new Map<string, Uint8Array>();   // `${my pub}|${their pub}` -> AES key

function adopt(userId: number, d: Uint8Array, pub: string) {
  epoch++;
  flagOld(userId, false);
  mine = { userId, d, pub };
  ciphers.clear();
  setStatus("ready");
}

let preparing: Promise<void> | null = null;

/** Loads this user's key in this browser if it's already here; otherwise asks for the password
 *  (status needs-password). Safe to call on every page load. */
export function prepareChat(): Promise<void> {
  preparing ??= (async () => {
    const started = epoch;
    try {
      const server = await fetchMine();
      if (started !== epoch) return;
      deleteLocal(LEGACY_KEY_ID);
      if (mine && mine.userId === server.user_id && mine.pub === server.public_key) { setStatus("ready"); return; }
      const local = await readLocal(server.user_id);
      if (started !== epoch) return;
      if (local && server.public_key && local.pub === server.public_key) { adopt(server.user_id, local.d, local.pub); return; }
      if (local) await deleteLocal(localId(server.user_id));   // replaced on another device ("start fresh")
      mine = null;
      setStatus(isFlaggedOld(server.user_id) ? "needs-old-password" : "needs-password");
    } catch {
      if (!mine && started === epoch) setStatus("offline");
    } finally {
      preparing = null;
    }
  })();
  return preparing;
}

async function createKey(userId: number, password: string): Promise<UnlockResult> {
  epoch++;   // a prepareChat() already running must not mistake the new, not yet uploaded key for a stale one
  const { p256 } = await lib();
  const d = p256.utils.randomSecretKey();
  const pub = await publicJwkOf(d);
  // Kept in this browser first: if the page closes right after the upload, the server never holds a key that
  // no browser has. (A copy whose upload failed doesn't match the server's key and is dropped by prepareChat.)
  await saveLocal(userId, { d, pub });
  const res = await upload(pub, await wrap(d, password), password);
  if (res !== "ok") return res;
  adopt(userId, d, pub);
  return "ready";
}

/** Opens (or, the first time, creates) this user's chat key with their password.
 *  `passwordIsCurrent`: the caller has just verified it (sign-in), so no server check is needed. */
export async function unlockChat(password: string, passwordIsCurrent = false): Promise<UnlockResult> {
  try {
    const server = await fetchMine();
    if (!server.backup) return await createKey(server.user_id, password);
    let d: Uint8Array | null = null;
    try { d = await unwrap(server.backup, password); } catch { /* not this password */ }
    if (d) {
      const pub = await publicJwkOf(d);
      await saveLocal(server.user_id, { d, pub });
      adopt(server.user_id, d, pub);
      if (signInPassword && signInPassword !== password) {
        const current = signInPassword;
        signInPassword = null;
        await upload(pub, await wrap(d, current), current);
      }
      return "ready";
    }
    let current = passwordIsCurrent;
    if (!current) {
      const r = await fetch(`${getApiBaseUrl()}/communication/keys/verify-password`, {
        method: "POST", headers: authHeaders(), body: JSON.stringify({ password }),
      });
      if (r.status === 429) return "too-many";
      if (!r.ok) return "offline";
      current = !!(await r.json()).valid;
    }
    if (!current) return "wrong-password";
    signInPassword = password;
    flagOld(server.user_id, true);
    setStatus("needs-old-password");   // the backup predates a password change or reset
    return "old-password";
  } catch {
    return "offline";
  }
}

export type PreviousUnlockResult = UnlockResult | "wrong-current";

/** After a password reset: opens the backup with the PREVIOUS password and re-encrypts it with the current one
 *  (typed here, or remembered from this sign-in), so later sign-ins need only the current password. */
export async function unlockWithPreviousPassword(previous: string, current?: string): Promise<PreviousUnlockResult> {
  try {
    const server = await fetchMine();
    if (!server.backup) return "offline";
    let d: Uint8Array;
    try { d = await unwrap(server.backup, previous); } catch { return "wrong-password"; }
    const pub = await publicJwkOf(d);
    const now = current || signInPassword;
    if (now) {
      const r = await upload(pub, await wrap(d, now), now);
      if (r === "wrong-password") return "wrong-current";
      if (r !== "ok") return r;
    }
    signInPassword = null;
    await saveLocal(server.user_id, { d, pub });
    adopt(server.user_id, d, pub);
    return "ready";
  } catch {
    return "offline";
  }
}

/** Replaces the user's key with a new one (after a password reset, when the previous password is
 *  unknown). Messages encrypted for the old key stay unreadable. */
export async function startFreshChat(currentPassword?: string): Promise<UnlockResult> {
  const password = currentPassword || signInPassword;
  if (!password) return "wrong-password";
  try {
    const server = await fetchMine();
    const r = await createKey(server.user_id, password);
    if (r === "ready") signInPassword = null;
    return r;
  } catch {
    return "offline";
  }
}

/** Call after a successful password change, so the backup opens with the new password. */
export async function rewrapChatKey(oldPassword: string, newPassword: string): Promise<void> {
  try {
    const server = await fetchMine();
    let d = mine && mine.userId === server.user_id ? mine.d : null;
    if (!d && server.backup) d = await unwrap(server.backup, oldPassword).catch(() => null);
    if (!d) {
      if (!server.backup) await createKey(server.user_id, newPassword);
      return;
    }
    await upload(await publicJwkOf(d), await wrap(d, newPassword), newPassword);
  } catch { /* the next sign-in offers the previous-password prompt */ }
}

/** Call on sign-out: removes the private key from this browser (the password restores it). */
export async function forgetLocalChatKey(): Promise<void> {
  const userId = mine?.userId;
  epoch++;
  mine = null;
  signInPassword = null;
  ciphers.clear();
  setStatus("loading");
  if (userId !== undefined) await deleteLocal(localId(userId));
}

// ─── Messages ────────────────────────────────────────────────────────────────
async function messageKey(theirPublic: string): Promise<Uint8Array> {
  if (!mine) throw new Error("secure chat is locked");
  const id = `${mine.pub}|${theirPublic}`;
  const cached = ciphers.get(id);
  if (cached) return cached;
  const { p256 } = await lib();
  const jwk = JSON.parse(theirPublic) as JsonWebKey;
  const point = new Uint8Array(65);
  point[0] = 4;
  point.set(unb64url(jwk.x || ""), 1);
  point.set(unb64url(jwk.y || ""), 33);
  const key = p256.getSharedSecret(mine.d, point, true).slice(1);   // x coordinate
  ciphers.set(id, key);
  return key;
}

/** Encrypts `text` for the contact whose published key is `theirPublic`. Throws if chat is locked. */
export async function encryptFor(theirPublic: string, text: string): Promise<string> {
  const { gcm } = await lib();
  const key = await messageKey(theirPublic);
  const iv = random(12);
  return `${PREFIX}${b64(iv)}.${b64(gcm(key, iv).encrypt(enc.encode(text)))}`;
}

/** Decrypts a stored message exchanged with the contact whose key is `theirPublic`. */
export async function decryptWith(theirPublic: string | null | undefined, content: string): Promise<string> {
  if (!isEncrypted(content)) return content;
  if (!mine) return UNLOCK_TEXT;
  if (!theirPublic) return LOCKED_TEXT;
  try {
    const { gcm } = await lib();
    const [iv, ct] = content.slice(PREFIX.length).split(".");
    return dec.decode(gcm(await messageKey(theirPublic), unb64(iv)).decrypt(unb64(ct)));
  } catch {
    return LOCKED_TEXT;
  }
}

/** Decrypts a whole thread in place of its message bodies. */
export async function decryptThread<T extends { content: string }>(theirPublic: string | null | undefined, msgs: T[]): Promise<T[]> {
  return Promise.all(msgs.map(async m => (isEncrypted(m.content) ? { ...m, content: await decryptWith(theirPublic, m.content) } : m)));
}
