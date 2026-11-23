"use client";
import { useEffect, useState } from "react";
import { Trophy } from "lucide-react";
import { getApiBaseUrl } from "@/lib/api";

type PPModel = { name: string; ours?: boolean; ap: number[]; ap_err?: number[]; p_at_r90: number[] };
type Benchmarks = {
  available: boolean;
  updated?: string;
  phreshphish?: { title: string; source: string; note: string; base_rates: string[]; n_benchmarks: number[]; models: PPModel[] };
  rewrite?: { title: string; source: string; note: string;
              rows: { name: string; ours?: boolean; clean: number; rewritten: number; approximate?: boolean }[] };
  roman_urdu?: { title: string; source: string; note: string;
                 rows: { name: string; ours?: boolean; auc: number; caught: number; flagged: number }[] };
};

const pct = (v: number) => `${(v * 100).toFixed(1)}%`;

function headers(): Record<string, string> {
  const token = localStorage.getItem("aegis_access_token") || localStorage.getItem("aegis_token") || "";
  return { Authorization: `Bearer ${token}` };
}

function Source({ text }: { text: string }) {
  return <p className="text-[11px] text-surface-500">Source: {text}</p>;
}

/** AegisOne scored on public benchmarks, next to the numbers published papers report on the same benchmark. */
export function BenchmarksPanel() {
  const [b, setB] = useState<Benchmarks | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    (async () => {
      try {
        const r = await fetch(`${getApiBaseUrl()}/admin/models/benchmarks`, { headers: headers() });
        if (!r.ok) throw new Error(`Server returned ${r.status}`);
        setB(await r.json());
      } catch (e: any) {
        setErr(e?.message || "Could not load the benchmarks.");
      }
    })();
  }, []);

  if (err) return <section className="stat-card"><p className="text-sm text-red-600">{err}</p></section>;
  if (!b || !b.available) return null;
  const pp = b.phreshphish;

  return (
    <section className="stat-card space-y-6" aria-labelledby="benchmarks-heading">
      <div className="flex items-start gap-3">
        <div className="w-9 h-9 rounded-xl bg-accent-50 dark:bg-accent-900/30 text-accent-600 flex items-center justify-center shrink-0">
          <Trophy className="w-4 h-4" aria-hidden="true" />
        </div>
        <div>
          <h2 id="benchmarks-heading" className="text-base font-bold text-surface-900 dark:text-white">Public benchmarks</h2>
          <p className="text-xs text-surface-500">
            AegisOne on the same public test sets that recent research papers use, next to the numbers those papers publish.
            {b.updated ? ` Updated ${b.updated}.` : ""}
          </p>
        </div>
      </div>

      {pp && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-surface-900 dark:text-white">{pp.title}</h3>
          <p className="text-[11px] text-surface-600 dark:text-surface-300">{pp.note}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <caption className="sr-only">Mean average precision by phishing base rate</caption>
              <thead>
                <tr className="text-left text-surface-500 border-b border-surface-200 dark:border-white/[0.06]">
                  <th scope="col" className="py-1.5 pr-3 font-semibold">Model (average precision)</th>
                  {pp.base_rates.map((r, i) => (
                    <th key={r} scope="col" className="pr-3 font-semibold whitespace-nowrap">
                      {r} <span className="font-normal text-surface-400">({pp.n_benchmarks[i]})</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-100 dark:divide-white/[0.04]">
                {pp.models.map((m) => (
                  <tr key={m.name} className={m.ours ? "bg-accent-50/60 dark:bg-accent-900/20 font-semibold" : ""}>
                    <th scope="row" className="py-1.5 pr-3 text-left font-medium text-surface-900 dark:text-white">{m.name}</th>
                    {m.ap.map((v, i) => <td key={i} className="pr-3">{v.toFixed(3)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Source text={pp.source} />
        </div>
      )}

      {b.rewrite && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-surface-900 dark:text-white">{b.rewrite.title}</h3>
          <p className="text-[11px] text-surface-600 dark:text-surface-300">{b.rewrite.note}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <caption className="sr-only">Scams caught before and after AI rewriting</caption>
              <thead>
                <tr className="text-left text-surface-500 border-b border-surface-200 dark:border-white/[0.06]">
                  <th scope="col" className="py-1.5 pr-3 font-semibold">Model</th>
                  <th scope="col" className="pr-3 font-semibold">Caught as written</th>
                  <th scope="col" className="pr-3 font-semibold">Caught after rewriting</th>
                  <th scope="col" className="font-semibold">Drop</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-100 dark:divide-white/[0.04]">
                {b.rewrite.rows.map((r) => (
                  <tr key={r.name} className={r.ours ? "bg-accent-50/60 dark:bg-accent-900/20 font-semibold" : ""}>
                    <th scope="row" className="py-1.5 pr-3 text-left font-medium text-surface-900 dark:text-white">{r.name}</th>
                    <td className="pr-3">{r.approximate ? "~" : ""}{pct(r.clean)}</td>
                    <td className="pr-3">{r.approximate ? "~" : ""}{pct(r.rewritten)}</td>
                    <td>{r.approximate ? "~" : ""}{((r.clean - r.rewritten) * 100).toFixed(1)} pts</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Source text={b.rewrite.source} />
        </div>
      )}

      {b.roman_urdu && b.roman_urdu.rows.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-surface-900 dark:text-white">{b.roman_urdu.title}</h3>
          <p className="text-[11px] text-surface-600 dark:text-surface-300">{b.roman_urdu.note}</p>
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <caption className="sr-only">Real Pakistani Roman Urdu SMS</caption>
              <thead>
                <tr className="text-left text-surface-500 border-b border-surface-200 dark:border-white/[0.06]">
                  <th scope="col" className="py-1.5 pr-3 font-semibold">Model</th>
                  <th scope="col" className="pr-3 font-semibold">AUC</th>
                  <th scope="col" className="pr-3 font-semibold">Scams caught</th>
                  <th scope="col" className="font-semibold">Genuine wrongly flagged</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-surface-100 dark:divide-white/[0.04]">
                {b.roman_urdu.rows.map((r) => (
                  <tr key={r.name} className={r.ours ? "bg-accent-50/60 dark:bg-accent-900/20 font-semibold" : ""}>
                    <th scope="row" className="py-1.5 pr-3 text-left font-medium text-surface-900 dark:text-white">{r.name}</th>
                    <td className="pr-3">{r.auc.toFixed(3)}</td><td className="pr-3">{pct(r.caught)}</td><td>{pct(r.flagged)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Source text={b.roman_urdu.source} />
        </div>
      )}
    </section>
  );
}
