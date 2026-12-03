"use client";
import { useAuth } from "@/lib/auth-context";
import { motion } from "framer-motion";
import { Download, File, Activity, AlertTriangle, ShieldCheck } from "lucide-react";
import { useState, useEffect } from "react";

const fadeUp = { hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0 } };
const stagger = { show: { transition: { staggerChildren: 0.05 } } };

function parseLocalDate(dateStr: string) {
  if (!dateStr) return new Date();
  if (!dateStr.endsWith("Z") && !dateStr.includes("+")) { dateStr += "Z"; }
  return new Date(dateStr);
}

export default function DownloadsPage() {
  const { user } = useAuth();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (user?.email) {
      fetch(`http://localhost:9000/user/downloads?email=${encodeURIComponent(user.email)}`)
        .then(res => res.json())
        .then(res => { setData(res); setLoading(false); })
        .catch(err => { console.error(err); setLoading(false); });
    }
  }, [user]);

  if (!user) return null;
  if (loading) return <div className="flex items-center justify-center h-96"><Activity className="w-8 h-8 text-brand-500 animate-spin" /></div>;

  const downloads = data?.downloads || [];

  return (
    <motion.div variants={stagger} initial="hidden" animate="show" className="space-y-6">
      <motion.div variants={fadeUp}>
        <h1 className="text-2xl font-bold flex items-center gap-2 text-surface-900 dark:text-white">
          <Download className="w-6 h-6 text-brand-650 dark:text-brand-400" /> Download Protection
        </h1>
        <p className="text-sm text-surface-500 dark:text-surface-400 mt-1">Real-time deep scanning of every file downloaded to your device.</p>
      </motion.div>

      <motion.div variants={fadeUp} className="stat-card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[800px]">
            <thead>
              <tr className="border-b border-surface-200 dark:border-white/[0.05] text-[10px] uppercase text-surface-500 font-semibold tracking-wider bg-surface-50/50 dark:bg-white/[0.01]">
                <th className="pb-3 pt-3 pl-4">Filename</th>
                <th className="pb-3 pt-3">Size</th>
                <th className="pb-3 pt-3">File Type</th>
                <th className="pb-3 pt-3">Risk Assessment</th>
                <th className="pb-3 pt-3 text-right pr-4">Decision</th>
              </tr>
            </thead>
            <tbody className="text-sm divide-y divide-surface-200/50 dark:divide-white/[0.02]">
              {downloads.map((dl: any) => (
                <tr key={dl.id} className="hover:bg-surface-50 dark:hover:bg-white/[0.01] transition-colors">
                  <td className="py-4 pl-4">
                    <div className="flex items-center gap-3">
                      <div className={`p-2 rounded-lg ${dl.decision === 'Blocked' ? 'bg-red-500/10 text-red-500' : 'bg-emerald-500/10 text-emerald-500'}`}>
                        <File className="w-4 h-4" />
                      </div>
                      <div className="flex flex-col">
                         <span className="font-semibold text-surface-900 dark:text-surface-200">{dl.filename}</span>
                         <span className="text-[10px] text-surface-500 mt-0.5">{parseLocalDate(dl.timestamp).toLocaleString()}</span>
                      </div>
                    </div>
                  </td>
                  <td className="py-4 text-xs font-medium text-surface-600 dark:text-surface-400">{dl.size}</td>
                  <td className="py-4 text-xs font-medium text-surface-600 dark:text-surface-400">{dl.type}</td>
                  <td className="py-4">
                    <span className={`inline-flex items-center gap-1.5 text-xs font-bold ${dl.risk.includes('High') ? 'text-red-500' : dl.risk.includes('Medium') ? 'text-amber-500' : 'text-emerald-500'}`}>
                      {dl.risk.includes('High') ? <AlertTriangle className="w-3.5 h-3.5" /> : <ShieldCheck className="w-3.5 h-3.5" />}
                      {dl.risk}
                    </span>
                  </td>
                  <td className="py-4 text-right pr-4">
                    <span className={`text-[10px] font-bold uppercase px-2.5 py-1 rounded-md ${
                      dl.decision === 'Blocked' ? 'bg-red-500/10 text-red-500' : 
                      dl.decision === 'Warned' ? 'bg-amber-500/10 text-amber-500' : 
                      'bg-emerald-500/10 text-emerald-500'
                    }`}>
                      {dl.decision}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </motion.div>
    </motion.div>
  );
}
