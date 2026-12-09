"use client";
import { useEffect, useState } from "react";
import { Globe, CheckCircle2, XCircle, Loader2, Info } from "lucide-react";
import { getApiBaseUrl } from "@/lib/api";

type Reach = "idle" | "checking" | "ok" | "fail";

/** Same rules as the server (api/services/server_address.py): bare IP/host -> http://host:8000. */
function normalise(raw: string): string | null {
  const t = (raw || "").trim().replace(/\/+$/, "");
  if (!t) return null;
  const hadScheme = t.includes("://");
  try {
    const u = new URL(hadScheme ? t : "http://" + t);
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    if (u.pathname !== "/" || u.search || u.hash || u.username) return null;
    const port = u.port || (u.protocol === "http:" ? "8000" : hadScheme ? "" : "8443");
    return `${u.protocol}//${u.hostname}${port ? ":" + port : ""}`;
  } catch {
    return null;
  }
}

function dashboardFor(api: string): string {
  try {
    const u = new URL(api);
    if (u.protocol === "https:") return `https://${u.hostname}${u.port && u.port !== "8443" && u.port !== "443" ? ":" + u.port : ""}`;
    return `http://${u.hostname}:${!u.port || u.port === "8000" ? "3002" : u.port}`;
  } catch {
    return "";
  }
}

export default function ServerAddressPanel({ notify }: { notify: (m: string, t: "success" | "error") => void }) {
  const [value, setValue] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [reach, setReach] = useState<Reach>("idle");
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);

  const headers = () => {
    const token = localStorage.getItem("aegis_access_token") || localStorage.getItem("aegis_token");
    return { Authorization: `Bearer ${token || ""}`, "Content-Type": "application/json" };
  };

  const thisBrowser = typeof window !== "undefined" ? getApiBaseUrl() : "";
  const thisIsLocal = /\/\/(localhost|127\.0\.0\.1|\[::1\])(:|$)/.test(thisBrowser);
  const n = normalise(value);

  useEffect(() => {
    fetch(`${getApiBaseUrl()}/admin/server-address`, { headers: headers() })
      .then((r) => r.json())
      .then((d) => {
        if (d && !d.detail) {
          setSaved(d.server_url || null);
          setValue(d.server_url || (thisIsLocal ? "" : thisBrowser));
          setUpdatedAt(d.updated_at || null);
        }
        setLoaded(true);
      })
      .catch(() => setLoaded(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Check from this browser whether the AegisOne server answers at the typed address
  useEffect(() => {
    if (!n) { setReach("idle"); return; }
    setReach("checking");
    const ctrl = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const res = await fetch(`${n}/discovery`, { signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(3000)]), cache: "no-store" });
        const d = await res.json();
        setReach(res.ok && d?.service === "aegisone" ? "ok" : "fail");
      } catch {
        if (!ctrl.signal.aborted) setReach("fail");
      }
    }, 400);
    return () => { clearTimeout(timer); ctrl.abort(); };
  }, [n]);

  const save = async () => {
    if (!n) { notify("Enter a valid IP address, e.g. 10.120.140.27", "error"); return; }
    setSaving(true);
    try {
      const res = await fetch(`${getApiBaseUrl()}/admin/server-address`, {
        method: "PUT",
        headers: headers(),
        body: JSON.stringify({ server_url: value }),
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) { notify(typeof d.detail === "string" ? d.detail : "Could not save", "error"); return; }
      setSaved(d.server_url);
      setValue(d.server_url);
      setUpdatedAt(d.updated_at || null);
      notify(`Server address set to ${d.server_url}`, "success");
    } catch {
      notify("Network error", "error");
    } finally {
      setSaving(false);
    }
  };

  const inputCls = "w-full px-3.5 py-2.5 bg-surface-50 dark:bg-surface-950 border border-surface-200 dark:border-white/[0.08] rounded-xl text-sm font-mono text-surface-900 dark:text-white focus:outline-none focus:border-brand-500";
  const changed = n && n !== saved;

  return (
    <div className="space-y-5">
      <div>
        <h3 className="text-sm font-semibold text-surface-900 dark:text-white pb-2 border-b border-surface-100 dark:border-white/[0.06] flex items-center gap-2">
          <Globe className="w-4 h-4 text-brand-500" /> Server Address
        </h3>
        <p className="text-xs text-surface-500 mt-2">
          The IP address of this AegisOne server on the network you are on now. When you move the server to another
          network (home, university, office), enter its new IP here once and save.
        </p>
      </div>

      {!loaded ? (
        <div className="flex items-center gap-2 text-xs text-surface-500"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</div>
      ) : (
        <>
          <div>
            <label className="block text-xs font-medium text-surface-500 mb-1">Server IP address</label>
            <input value={value} onChange={(e) => setValue(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") save(); }}
              placeholder="e.g. 10.120.140.27" className={inputCls} aria-label="Server IP address" />
            <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <span className="text-surface-400 font-mono">
                {n ? <>API {n} · dashboard {dashboardFor(n)}</> : value ? "Not a valid address" : ""}
              </span>
              <span>
                {reach === "checking" && <span className="inline-flex items-center gap-1 text-surface-500"><Loader2 className="w-3 h-3 animate-spin" /> checking</span>}
                {reach === "ok" && <span className="inline-flex items-center gap-1 text-emerald-600"><CheckCircle2 className="w-3 h-3" /> server answers at this address</span>}
                {reach === "fail" && <span className="inline-flex items-center gap-1 text-amber-600"><XCircle className="w-3 h-3" /> no answer from this browser</span>}
              </span>
            </div>
            {!thisIsLocal && thisBrowser && n !== thisBrowser && (
              <button type="button" onClick={() => setValue(thisBrowser)} className="mt-2 text-[11px] text-brand-600 dark:text-brand-400 hover:underline">
                Use the address you opened this page with ({thisBrowser})
              </button>
            )}
          </div>

          <div className="p-3 bg-brand-50 dark:bg-brand-900/10 border border-brand-100 dark:border-brand-800/20 rounded-xl flex items-start gap-2">
            <Info className="w-4 h-4 text-brand-600 dark:text-brand-400 shrink-0 mt-0.5" />
            <div className="text-[11px] text-surface-600 dark:text-surface-400 space-y-1">
              <p><b>Saving updates:</b> links in emails and alerts, the extension package employees download, and every extension that can still reach this server (they switch within a minute).</p>
              <p><b>Extensions that can't reach the old address</b> (the server already moved) show a box in their popup asking for the new IP. Tell employees the address shown above; they type it once.</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button type="button" onClick={save} disabled={saving || !changed} className="px-4 py-2 bg-accent-600 hover:bg-accent-700 shadow-sm shadow-accent-600/25 text-white text-xs font-medium rounded-xl transition-colors disabled:opacity-50">
              {saving ? "Saving..." : "Save Server Address"}
            </button>
            <span className="text-[11px] text-surface-400">
              {saved ? <>Current: <span className="font-mono">{saved}</span>{updatedAt ? ` · saved ${new Date(updatedAt).toLocaleString()}` : ""}</> : "Not set yet"}
            </span>
          </div>
        </>
      )}
    </div>
  );
}
