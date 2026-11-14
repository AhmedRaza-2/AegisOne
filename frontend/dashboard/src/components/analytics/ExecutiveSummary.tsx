"use client";
import { useEffect, useState } from "react";
import { TrendingDown, TrendingUp, Minus, ShieldCheck } from "lucide-react";
import { getApiBaseUrl } from "@/lib/api";
import { visibleInterval } from "@/lib/visible-interval";

type Period = {
  links_checked: number; dangerous_pages_blocked: number; warnings_shown: number; people_protected: number;
  credential_entries_stopped: number; credential_entries_after_warning: number; suspicious_emails: number;
  incidents_opened: number; incidents_resolved: number; median_hours_to_resolve: number | null;
  exercise_messages: number; exercise_click_rate: number | null; exercise_report_rate: number | null;
  top_department: string | null; top_threats: { type: string; count: number }[];
};
type Summary = { days: number; current: Period; previous: Period; change: Record<string, number | null> };

const n = (v: number) => v.toLocaleString();

function Delta({ v, goodWhenDown = true }: { v: number | null | undefined; goodWhenDown?: boolean }) {
  if (v == null) return <span className="text-[10px] text-surface-400">no earlier data</span>;
  const up = v > 0.001, down = v < -0.001;
  const good = (down && goodWhenDown) || (up && !goodWhenDown);
  const Icon = up ? TrendingUp : down ? TrendingDown : Minus;
  return (
    <span className={`inline-flex items-center gap-0.5 text-[10px] font-semibold ${up || down ? (good ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400") : "text-surface-400"}`}>
      <Icon className="w-3 h-3" aria-hidden="true" /> {Math.abs(Math.round(v * 100))}% vs previous
    </span>
  );
}

/** The week in plain words for owners and managers: what was checked, what was stopped, how people did. */
export default function ExecutiveSummary() {
  const [s, setS] = useState<Summary | null>(null);
  const [err, setErr] = useState("");

  const load = async () => {
    try {
      const token = localStorage.getItem("aegis_access_token") || localStorage.getItem("aegis_token") || "";
      const r = await fetch(`${getApiBaseUrl()}/admin/executive-summary?days=7`, { headers: { Authorization: `Bearer ${token}` } });
      if (!r.ok) throw new Error(`Server returned ${r.status}`);
      setS(await r.json()); setErr("");
    } catch (e: any) { setErr(e?.message || "Could not load the summary."); }
  };
  useEffect(() => { load(); const t = visibleInterval(load, 60000); return () => clearInterval(t); }, []);

  if (err) return null;            // the detailed cards below still show everything
  if (!s) return <section className="stat-card h-[132px] animate-pulse" aria-label="Loading weekly summary" />;
  const c = s.current;
  const quiet = c.links_checked === 0;

  return (
    <section className="stat-card" aria-labelledby="exec-heading">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div className="min-w-0">
          <h2 id="exec-heading" className="text-sm font-bold text-surface-900 dark:text-white flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-brand-600 dark:text-brand-400" aria-hidden="true" /> This week at a glance
          </h2>
          <p className="text-[13px] text-surface-700 dark:text-surface-200 mt-1.5 max-w-3xl leading-relaxed">
            {quiet ? "No browsing has been recorded in the last 7 days yet. Once the extension is installed on staff browsers, this summary fills in on its own." : (
              <>
                AegisOne checked <b>{n(c.links_checked)}</b> links and pages for <b>{n(c.people_protected)}</b> people, blocked{" "}
                <b>{n(c.dangerous_pages_blocked)}</b> dangerous {c.dangerous_pages_blocked === 1 ? "page" : "pages"} and warned{" "}
                <b>{n(c.warnings_shown)}</b> times.
                {c.credential_entries_stopped > 0 && <> It stopped <b>{n(c.credential_entries_stopped)}</b> password {c.credential_entries_stopped === 1 ? "entry" : "entries"} on flagged pages.</>}
                {c.top_department && <> Most targeted: <b>{c.top_department}</b>.</>}
              </>
            )}
          </p>
        </div>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-4">
        {[
          ["Dangerous pages blocked", n(c.dangerous_pages_blocked), <Delta key="b" v={s.change.dangerous_pages_blocked} />],
          ["Suspicious e-mails", n(c.suspicious_emails), <Delta key="e" v={s.change.suspicious_emails} />],
          ["Incidents opened / resolved", `${n(c.incidents_opened)} / ${n(c.incidents_resolved)}`,
            <span key="i" className="text-[10px] text-surface-400">{c.median_hours_to_resolve != null ? `median ${c.median_hours_to_resolve} h to resolve` : "none resolved yet"}</span>],
          ["Exercise click rate", c.exercise_click_rate == null ? "—" : `${Math.round(c.exercise_click_rate * 100)}%`,
            <span key="x" className="text-[10px] text-surface-400">{c.exercise_report_rate == null ? "no exercise this week" : `${Math.round(c.exercise_report_rate * 100)}% reported it`}</span>],
        ].map(([label, value, sub]: any) => (
          <div key={label} className="rounded-xl border border-surface-200 dark:border-white/[0.06] px-3 py-2.5">
            <p className="text-[10px] uppercase tracking-wider text-surface-500 font-semibold">{label}</p>
            <p className="text-lg font-bold text-surface-900 dark:text-white tabular-nums">{value}</p>
            {sub}
          </div>
        ))}
      </div>
    </section>
  );
}
