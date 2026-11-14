"use client";
import { Sparkles, Cloud, ShieldCheck, AlertTriangle, Activity, Image as ImageIcon, FileText, Link2, Lightbulb, Loader2 } from "lucide-react";
import { useState, useRef } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { API_BASE } from "@/lib/api";

// Product thresholds (docs/VIVA_MODELS.md): links WARN 35 / BLOCK 60, messages WARN 51 / BLOCK 76.
const BANDS: Record<string, [number, number]> = { URL: [0.35, 0.60], Text: [0.51, 0.76], Image: [0.35, 0.60], Document: [0.35, 0.60] };
type Verdict = "safe" | "suspicious" | "dangerous";
const VERDICT_STYLE: Record<Verdict, { label: string; box: string; icon: string; text: string }> = {
  safe: { label: "Safe", box: "bg-emerald-500/5 border-emerald-500/20", icon: "bg-emerald-500/10 text-emerald-600", text: "text-emerald-600 dark:text-emerald-400" },
  suspicious: { label: "Suspicious", box: "bg-amber-500/5 border-amber-500/25", icon: "bg-amber-500/10 text-amber-600", text: "text-amber-600 dark:text-amber-400" },
  dangerous: { label: "Dangerous", box: "bg-red-500/5 border-red-500/20", icon: "bg-red-500/10 text-red-600", text: "text-red-600 dark:text-red-400" },
};
type Unit = { text: string; part?: string; weight: number; share: number };
type Attribution = { method: string; model: string; network_probability: number; toward_phishing: Unit[]; toward_safe: Unit[]; note?: string };

function riskOf(data: any): number {
  if (typeof data?.phishing_probability === "number") return data.phishing_probability;
  if (typeof data?.risk_score === "number") return data.risk_score > 1 ? data.risk_score / 100 : data.risk_score;
  return 0;
}
function verdictOf(type: string, data: any): Verdict {
  const [warn, block] = BANDS[type] || BANDS.URL;
  const p = riskOf(data);
  return p >= block ? "dangerous" : p >= warn ? "suspicious" : "safe";
}

export function IntelligentScanner() {
  const [input, setInput] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const [results, setResults] = useState<any[]>([]);
  const [why, setWhy] = useState<Record<number, Attribution | "loading" | string>>({});
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setFile(e.dataTransfer.files[0]);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0]);
    }
  };

  const extractUrls = (text: string) => {
    const urlRegex = /(https?:\/\/[^\s]+)/g;
    return text.match(urlRegex) || [];
  };

  const analyzeUrl = async (urlToScan: string) => {
    const formData = new FormData();
    formData.append("url", urlToScan);
    const res = await fetch(`${API_BASE}/analyze/url`, { method: "POST", body: formData });
    const data = await res.json();
    return { type: 'URL', input: urlToScan, full: urlToScan, data };
  };

  const analyzeText = async (textToScan: string) => {
    const formData = new FormData();
    formData.append("text", textToScan);
    const res = await fetch(`${API_BASE}/analyze/text`, { method: "POST", body: formData });
    const data = await res.json();
    return { type: 'Text', input: textToScan.length > 60 ? textToScan.substring(0, 60) + '…' : textToScan, full: textToScan, data };
  };

  const analyzeFileOrImage = async (fileToScan: File) => {
    const formData = new FormData();
    formData.append("file", fileToScan);
    
    const isImage = fileToScan.type.startsWith('image/');
    const endpoint = isImage ? '/analyze/image' : '/analyze/document';
    
    const res = await fetch(`${API_BASE}${endpoint}`, { method: "POST", body: formData });
    const data = await res.json();
    return { type: isImage ? 'Image' : 'Document', input: fileToScan.name, data };
  };

  const handleScan = async () => {
    if (!input.trim() && !file) return;
    
    setLoading(true);
    setResults([]);
    setWhy({});
    
    try {
      const scanPromises: Promise<any>[] = [];
      
      if (file) {
        scanPromises.push(analyzeFileOrImage(file));
      }
      
      if (input.trim()) {
        const urls = extractUrls(input);
        const textWithoutUrls = input.replace(/(https?:\/\/[^\s]+)/g, '').trim();
        
        urls.forEach(url => scanPromises.push(analyzeUrl(url)));
        
        if (textWithoutUrls.length > 10) {
          scanPromises.push(analyzeText(textWithoutUrls));
        }
      }
      
      const newResults = await Promise.all(scanPromises);
      setResults(newResults);
    } catch (err) {
      console.error(err);
    }
    setLoading(false);
  };

  const explain = async (idx: number, res: any) => {
    setWhy(w => ({ ...w, [idx]: "loading" }));
    try {
      const r = await fetch(`${API_BASE}/xai/attribution`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ kind: res.type === "URL" ? "url" : "text", content: res.full }),
      });
      if (!r.ok) throw new Error(r.status === 401 ? "Sign in to see the explanation." : `Server returned ${r.status}`);
      const data: Attribution = await r.json();
      setWhy(w => ({ ...w, [idx]: data }));
    } catch (e: any) {
      setWhy(w => ({ ...w, [idx]: e?.message || "Could not explain this result." }));
    }
  };

  return (
    <div className="p-6 md:p-8 rounded-3xl bg-white dark:bg-[#0F2038] border border-surface-200 dark:border-white/[0.04] shadow-xl w-full">
      <div className="flex flex-col md:flex-row items-center justify-between gap-4 mb-8">
        <div>
          <h2 className="text-2xl font-bold text-surface-900 dark:text-white flex items-center gap-2">
            <Sparkles className="w-6 h-6 text-[#5C93BE]" /> Intelligent Scanner
          </h2>
          <p className="text-sm text-surface-500 mt-1">Paste text, URLs, or drop files. AegisOne will auto-detect and route them.</p>
        </div>
        
        <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-surface-500 bg-surface-100 dark:bg-white/[0.04] rounded-lg px-3 py-1.5">
          <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" /> Scanned on your own server. Nothing is sent to the internet.
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <div className="space-y-4 flex flex-col">
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Paste suspicious text or URLs here..."
            className="w-full h-40 bg-surface-50 dark:bg-[#071426] border border-surface-200 dark:border-white/[0.1] rounded-2xl p-4 text-sm focus:outline-none focus:border-[#5C93BE]/50 text-surface-900 dark:text-white resize-none"
          />
        </div>

        <div 
          onDragOver={handleDragOver}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          className="w-full h-40 bg-surface-50 dark:bg-[#071426] border-2 border-dashed border-surface-200 dark:border-white/[0.1] rounded-2xl flex flex-col items-center justify-center cursor-pointer hover:border-[#5C93BE]/50 hover:bg-[#5C93BE]/5 transition-all text-center p-4"
        >
          <input type="file" ref={fileInputRef} onChange={handleFileChange} className="hidden" />
          {file ? (
            <>
              {file.type.startsWith('image/') ? <ImageIcon className="w-8 h-8 text-[#5C93BE] mb-2" /> : <FileText className="w-8 h-8 text-[#5C93BE] mb-2" />}
              <span className="text-sm font-bold text-surface-900 dark:text-white truncate max-w-[200px]">{file.name}</span>
              <span className="text-xs text-surface-500 mt-1">{(file.size / 1024 / 1024).toFixed(2)} MB</span>
            </>
          ) : (
            <>
              <Cloud className="w-8 h-8 text-surface-400 mb-2" />
              <span className="text-sm font-bold text-surface-700 dark:text-surface-300">Drag & Drop Image or Document</span>
              <span className="text-xs text-surface-500 mt-1">Or click to browse files</span>
            </>
          )}
        </div>
      </div>

      <div className="mt-6">
        <button
          onClick={handleScan}
          disabled={loading || (!input.trim() && !file)}
          className="w-full py-4 bg-accent-600 hover:bg-accent-700 disabled:opacity-50 text-white rounded-2xl font-bold text-sm transition-colors duration-200 flex items-center justify-center gap-2 shadow-lg shadow-accent-600/25 disabled:shadow-none"
        >
          {loading ? <Activity className="w-5 h-5 animate-spin" /> : 'Run Intelligent Scan'}
        </button>
      </div>

      <AnimatePresence>
        {results.length > 0 && (
          <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} className="mt-8 space-y-4">
            <h3 className="text-sm font-bold text-surface-500 uppercase tracking-wider mb-4 border-b border-surface-200 dark:border-white/[0.04] pb-2">Analysis Results</h3>
            {results.map((res, idx) => {
              const v = verdictOf(res.type, res.data);
              const st = VERDICT_STYLE[v];
              const prob = riskOf(res.data);
              const reasons: string[] = (res.data?.xai_words || res.data?.reasons || []).filter((x: any) => typeof x === "string").slice(0, 4);
              const w = why[idx];
              const shown: Unit[] = w && typeof w === "object" ? (v === "safe" ? w.toward_safe : w.toward_phishing) : [];
              return (
                <div key={idx} className={`p-4 rounded-xl border ${st.box}`}>
                  <div className="flex items-center justify-between gap-4">
                    <div className="flex items-center gap-4 min-w-0">
                      <div className={`w-10 h-10 shrink-0 rounded-lg flex items-center justify-center ${st.icon}`}>
                        {res.type === 'URL' ? <Link2 className="w-5 h-5" /> : res.type === 'Text' ? <FileText className="w-5 h-5" /> : <ImageIcon className="w-5 h-5" />}
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs text-surface-500 font-bold mb-0.5">{res.type} scan{res.data?.language === "ur" ? " · Roman Urdu / Urdu model" : ""}</div>
                        <div className="text-sm font-medium text-surface-900 dark:text-white truncate">{res.input}</div>
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <div className={`text-sm font-bold flex items-center justify-end gap-1.5 ${st.text}`}>
                        {v === "safe" ? <ShieldCheck className="w-4 h-4" /> : <AlertTriangle className="w-4 h-4" />}
                        {st.label}
                      </div>
                      <div className="text-xs text-surface-500 mt-1">Risk score <span className="font-bold tabular-nums">{Math.round(prob * 100)}</span>/100</div>
                    </div>
                  </div>
                  {(res.data?.explanation || reasons.length > 0) && (
                    <p className="mt-3 text-xs text-surface-600 dark:text-surface-300">
                      {reasons.length > 0 ? reasons.join(" · ") : res.data.explanation}
                    </p>
                  )}
                  {(res.type === "URL" || res.type === "Text") && res.full && (
                    <div className="mt-3">
                      {!w && (
                        <button onClick={() => explain(idx, res)} className="inline-flex items-center gap-1.5 text-xs font-semibold text-brand-700 dark:text-brand-300 hover:underline">
                          <Lightbulb className="w-3.5 h-3.5" aria-hidden="true" /> Why? Show what the AI model reacted to
                        </button>
                      )}
                      {w === "loading" && (
                        <span className="inline-flex items-center gap-1.5 text-xs text-surface-500">
                          <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" /> Re-scoring the input with each part removed…
                        </span>
                      )}
                      {typeof w === "string" && w !== "loading" && <span className="text-xs text-red-600" role="alert">{w}</span>}
                      {w && typeof w === "object" && (
                        <div className="rounded-lg bg-white/60 dark:bg-white/[0.03] border border-surface-200 dark:border-white/[0.06] p-3 space-y-2">
                          <p className="text-[11px] font-semibold text-surface-700 dark:text-surface-200">
                            {shown.length === 0
                              ? "No single part changed the AI model's view much: it judged the input as a whole."
                              : v === "safe" ? "Parts that made the AI model see it as safe" : "Parts that pushed the AI model toward phishing"}
                          </p>
                          <div className="flex flex-wrap gap-1.5">
                            {shown.map((u, i) => (
                              <span key={i} title={`log-odds ${u.weight > 0 ? "+" : ""}${u.weight}`}
                                className={`px-2 py-0.5 rounded-md text-[11px] font-medium border ${v === "safe"
                                  ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                                  : "bg-red-500/10 border-red-500/20 text-red-700 dark:text-red-300"}`}>
                                {u.part ? <span className="opacity-70">{u.part}: </span> : null}
                                {u.text.length > 40 ? u.text.slice(0, 40) + "…" : u.text}
                                {v !== "safe" && u.share > 0 ? <span className="ml-1 tabular-nums opacity-70">{Math.round(u.share * 100)}%</span> : null}
                              </span>
                            ))}
                          </div>
                          <p className="text-[10px] text-surface-500">Method: {w.method}. {w.note || ""}</p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
