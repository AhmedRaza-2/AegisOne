import React, { useState, useEffect } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import {
  Copy, CheckCircle2, LogOut,
  AlertCircle, Loader2, ArrowRight, X, ChevronRight, Download, ArrowDown,
  Server, Terminal, Globe, Info
} from 'lucide-react';
import { getPortalAccess, logoutOrganization } from '../lib/org-service';
import { supabaseConfiguration, type Organization } from '../lib/supabase';

const DASHBOARD_URL = `http://${window.location.hostname}:3002/login`;

// ─── Copy Button Helper ────────────────────────────────────────────────────
function CopyButton({ value, label }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const copy = () => {
    navigator.clipboard.writeText(value);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };
  return (
    <button
      onClick={copy}
      className={`flex items-center gap-1.5 text-[10px] uppercase font-bold px-3 py-1.5 rounded-lg transition-all ${copied
          ? 'bg-emerald-500 text-white border border-emerald-600 shadow-md'
          : 'bg-white/10 text-slate-300 hover:bg-white/20 hover:text-white border border-white/10 backdrop-blur-sm'
        }`}
    >
      {copied ? <CheckCircle2 className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
      {copied ? 'Copied' : (label ?? 'Copy')}
    </button>
  );
}

// ─── Server Readiness Polling ──────────────────────────────────────────────
// Docker reporting "Up" only means the containers started; the API still needs
// to init its DB and load models. We poll the API's /ready endpoint instead of
// guessing with a fixed timer.
type Readiness = 'checking' | 'ready' | 'slow' | 'timeout' | 'unknown';

const READY_POLL_MS = 3000;
const READY_SLOW_AFTER_MS = 120_000;
const READY_TIMEOUT_MS = 300_000;

function cleanHost(raw: string): string {
  let host = raw.trim() || 'localhost';
  host = host.replace(/^https?:\/\//, '');
  host = host.split('/')[0];
  return host.split(':')[0];
}

function useServerReadiness(serverHost: string) {
  const [state, setState] = useState<Readiness>('checking');
  const [attempt, setAttempt] = useState(0);
  const host = cleanHost(serverHost);

  useEffect(() => {
    // An https page (Vercel) cannot fetch http://<remote-ip> (mixed content),
    // so readiness can only be detected for localhost. Otherwise don't block the user.
    const isLocal = host === 'localhost' || host === '127.0.0.1';
    if (window.location.protocol === 'https:' && !isLocal) {
      setState('unknown');
      return;
    }

    setState('checking');
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const startedAt = Date.now();

    const poll = async () => {
      try {
        const res = await fetch(`http://${host}:8000/ready`, {
          cache: 'no-store',
          signal: AbortSignal.timeout(4000),
        });
        if (cancelled) return;
        if (res.ok) { setState('ready'); return; }
      } catch {
        // API not reachable yet — still starting
      }
      if (cancelled) return;
      const elapsed = Date.now() - startedAt;
      if (elapsed >= READY_TIMEOUT_MS) { setState('timeout'); return; }
      setState(elapsed >= READY_SLOW_AFTER_MS ? 'slow' : 'checking');
      timer = setTimeout(poll, READY_POLL_MS);
    };

    poll();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [host, attempt]);

  return { state, retry: () => setAttempt(a => a + 1) };
}

// ─── Main Component ────────────────────────────────────────────────────────
export default function PortalPage() {
  const navigate = useNavigate();
  const [org, setOrg] = useState<Organization | null>(null);
  const [loading, setLoading] = useState(true);
  const [osTab, setOsTab] = useState<'linux' | 'windows'>('linux');
  const [serverHost, setServerHost] = useState('localhost');
  const [emailConfirmed, setEmailConfirmed] = useState(false);
  const [problem, setProblem] = useState<'no_org' | 'error' | null>(null);
  const { state: readiness, retry: retryReadiness } = useServerReadiness(serverHost);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
    // Remove password copies left by older versions of the website.
    try { window.sessionStorage.removeItem('tempAdminPassword'); } catch { /* Storage may be unavailable. */ }

    (async () => {
      // Detect Supabase email confirmation redirect (hash contains access_token)
      const hash = window.location.hash;
      if (hash && hash.includes('access_token')) {
        // Supabase SDK automatically exchanges this hash for a session
        // Give it a moment to process, then clean the URL
        await new Promise(r => setTimeout(r, 300));
        window.history.replaceState(null, '', window.location.pathname);
        setEmailConfirmed(true);
        // Hide the confirmed banner after 4 seconds
        setTimeout(() => setEmailConfirmed(false), 4000);
      }

      const access = await getPortalAccess();
      if (access.state === 'signed_out') { navigate('/login'); return; }
      if (access.state === 'ok') setOrg(access.org);
      else setProblem(access.state);
      setLoading(false);
    })();
  }, [navigate]);

  const handleLogout = async () => {
    await logoutOrganization();
    navigate('/login');
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[#F6FAFD] flex flex-col items-center justify-center gap-4">
        {emailConfirmed && (
          <div className="flex items-center gap-2 bg-emerald-50 border border-emerald-200 text-emerald-700 text-sm font-semibold px-5 py-3 rounded-xl shadow-sm animate-pulse">
            <CheckCircle2 className="w-5 h-5" />
            Email confirmed! Loading your portal...
          </div>
        )}
        <Loader2 className="w-8 h-8 text-[#4A7FA7] animate-spin" />
      </div>
    );
  }

  if (!org) {
    return (
      <div className="min-h-screen bg-[#F6FAFD] flex items-center justify-center px-4">
        <div className="max-w-md w-full bg-white border border-[#E1EBF2] rounded-2xl shadow-sm p-8 text-center space-y-4">
          <AlertCircle className="w-8 h-8 text-amber-500 mx-auto" />
          <h1 className="text-lg font-bold text-[#0A1931]">
            {problem === 'no_org' ? 'Your registration is incomplete' : "We couldn't load your portal"}
          </h1>
          <p className="text-sm text-[#4A6D8C]">
            {problem === 'no_org'
              ? 'You are signed in, but no organization is attached to this account yet. Please register again, or contact support.'
              : 'This looks like a temporary connection problem. You are still signed in - please try again.'}
          </p>
          <div className="flex gap-3 justify-center pt-2">
            {problem !== 'no_org' && (
              <button onClick={() => window.location.reload()} className="px-4 py-2 rounded-xl bg-[#3D6C90] text-white text-sm font-semibold hover:bg-[#2E5580]">
                Try again
              </button>
            )}
            <button onClick={handleLogout} className="px-4 py-2 rounded-xl border border-[#E1EBF2] text-sm font-semibold text-[#4A6D8C] hover:bg-[#F6FAFD]">
              Sign out
            </button>
          </div>
        </div>
      </div>
    );
  }

  const statusColor = org.status === 'active'
    ? 'text-emerald-700 bg-emerald-100 border-emerald-200'
    : org.status === 'pending'
      ? 'text-amber-700 bg-amber-100 border-amber-200'
      : 'text-red-700 bg-red-100 border-red-200';

  const isApproved = org.status === 'active';

  // Customers sign in to their own dashboard; portal passwords never cross into setup links.
  const launchUrl = `http://${cleanHost(serverHost)}:3002/dashboard/admin/setup?fromLanding=true&orgName=${encodeURIComponent(org.name || '')}&industry=${encodeURIComponent(org.industry || '')}&adminEmail=${encodeURIComponent(org.admin_email || '')}&adminName=${encodeURIComponent(org.admin_name || org.contact_person || 'Administrator')}&serverHost=${encodeURIComponent(cleanHost(serverHost))}`;

  // Do not use Vercel/public domain as the SERVER_HOST.
  // The server's own network address is detected on the machine that runs the command.
  // The values are written to a .env file next to docker-compose.yml (not just exported to the
  // current shell), so a later `docker compose up` / restart from any terminal keeps the same
  // organization and licence instead of silently falling back to an empty one.
  const registryUrl = supabaseConfiguration.configured ? supabaseConfiguration.url : '';
  const registryKey = supabaseConfiguration.configured ? supabaseConfiguration.anonKey : '';
  const composeUrl = 'https://raw.githubusercontent.com/AhmedRaza-2/AegisOne/main/docker-compose.prod.yml';

  // Linux/macOS
  const linuxCommand = [
    `mkdir -p AegisOne && cd AegisOne`,
    `curl -sSL ${composeUrl} -o docker-compose.yml`,
    `NEW=$([ -f .env ] && echo 0 || echo 1)`,
    `{ grep -E '^(DB_PASSWORD|AEGIS_JWT_SECRET|AEGIS_LICENSE_ENFORCE|ACME_EMAIL|AEGIS_TAG)=' .env 2>/dev/null || true; } > .env.keep`,
    // a fresh install gets its own random database password (an existing install keeps the one its database was created with)
    `{ [ "$NEW" = 0 ] || echo "DB_PASSWORD=$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \\n')" >> .env.keep; }`,
    `{ echo "SERVER_HOST=$(hostname -I | awk '{print $1}')"; echo "ORG_ID=${org.org_id}"; echo "LICENSE_KEY=${org.license_key}"; echo "DEPLOYMENT_TOKEN=${org.deployment_token}"; echo "ADMIN_EMAIL=${org.admin_email}"; echo "AEGIS_REGISTRY_URL=${registryUrl}"; echo "AEGIS_REGISTRY_KEY=${registryKey}"; cat .env.keep; } > .env`,
    `rm -f .env.keep`,
    `docker compose pull && docker compose up -d --force-recreate`,
  ].join(' && ');

  // Windows PowerShell
  const windowsCommand = [
    `mkdir AegisOne -ErrorAction SilentlyContinue`,
    `Set-Location AegisOne`,
    `Invoke-WebRequest -Uri "${composeUrl}" -OutFile "docker-compose.yml"`,
    `$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -ExpandProperty IPAddress -First 1)`,
    `$keep = @(); if (Test-Path .env) { $keep = @(Get-Content .env | Where-Object { $_ -match '^(DB_PASSWORD|AEGIS_JWT_SECRET|AEGIS_LICENSE_ENFORCE|ACME_EMAIL|AEGIS_TAG)=' }) } else { $keep = @("DB_PASSWORD=$([guid]::NewGuid().ToString('N'))") }`,
    `@("SERVER_HOST=$ip","ORG_ID=${org.org_id}","LICENSE_KEY=${org.license_key}","DEPLOYMENT_TOKEN=${org.deployment_token}","ADMIN_EMAIL=${org.admin_email}","AEGIS_REGISTRY_URL=${registryUrl}","AEGIS_REGISTRY_KEY=${registryKey}") + $keep | Set-Content -Encoding ascii .env`,
    `docker compose pull`,
    `docker compose up -d --force-recreate`,
  ].join('; ');

  const activeCommand = osTab === 'linux' ? linuxCommand : windowsCommand;

  return (
    <div className="min-h-screen bg-[#F6FAFD] text-[#0A1931] flex flex-col font-sans selection:bg-blue-100 selection:text-blue-900">
      {/* Decorative bg */}
      <div className="fixed inset-0 pointer-events-none">
        <div className="absolute top-0 left-1/4 w-[500px] h-[500px] bg-[#4A7FA7]/5 rounded-full blur-[120px]" />
        <div className="absolute bottom-0 right-1/4 w-[400px] h-[400px] bg-cyan-600/5 rounded-full blur-[120px]" />
      </div>

      {/* Nav — identical style to main Header */}
      <header className="sticky top-0 z-50 bg-[#F6FAFD]/90 backdrop-blur-md border-b border-[#E1EBF2] px-6 py-4 transition-all duration-300">
        <div className="max-w-7xl mx-auto flex items-center justify-between">

          {/* Logo — same as Header.tsx */}
          <div
            className="flex items-center gap-2.5 cursor-pointer group"
            onClick={() => navigate('/')}
          >
            <img src="/logo.png" alt="AegisOne" className="h-7 w-auto shrink-0 transition-transform duration-200 group-hover:scale-105" />
            <span className="font-sans font-bold text-lg text-[#0A1931] tracking-tight">AegisOne</span>
          </div>

          {/* Right side — email + sign out */}
          <div className="flex items-center gap-5">
            <span className="hidden sm:block text-sm font-medium text-[#4A6D8C]">{org.admin_email}</span>
            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 text-sm font-semibold text-[#4A6D8C] hover:text-red-500 transition-colors px-3 py-1.5 rounded-lg hover:bg-red-50 border border-transparent hover:border-red-100"
            >
              <LogOut className="w-4 h-4" /> Sign Out
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <div className="max-w-5xl mx-auto w-full px-4 py-16 relative z-10 flex flex-col gap-12">

        {/* Header */}
        <div className="text-center space-y-4 mb-4">
          <span className={`inline-flex items-center text-[10px] font-bold px-3 py-1 rounded-full border uppercase tracking-wider mb-2 ${statusColor}`}>
            {org.status === 'active' && <CheckCircle2 className="w-3 h-3 mr-1" />}
            {org.status === 'pending' && <AlertCircle className="w-3 h-3 mr-1" />}
            {org.status === 'suspended' && <X className="w-3 h-3 mr-1" />}
            Status: {org.status}
          </span>
          <h1 className="text-4xl md:text-5xl font-bold text-[#0A1931] tracking-tight">Welcome to AegisOne, {org.name}</h1>
          <p className="text-base text-slate-500 max-w-2xl mx-auto leading-relaxed">
            Your deployment credentials have been securely generated and bound to your account.
            Run the command below on your own machine to start your private AegisOne services.
          </p>
        </div>

        {!isApproved ? (
          <div className="bg-white border border-slate-200 shadow-xl rounded-2xl p-12 text-center space-y-5 max-w-2xl mx-auto w-full mt-8">
            {org.status === 'pending' ? (
              <>
                <div className="w-20 h-20 rounded-full bg-amber-50 border border-amber-200 flex items-center justify-center mx-auto mb-4">
                  <AlertCircle className="w-10 h-10 text-amber-500" />
                </div>
                <h2 className="text-2xl font-bold text-[#0A1931]">Your request is under review</h2>
                <p className="text-[#4A6D8C] max-w-md mx-auto text-base leading-relaxed">
                  Your registration has been successfully published. Our team is currently reviewing your enterprise application.
                  Once approved, your deployment command will unlock here automatically.
                </p>
              </>
            ) : (
              <>
                <div className="w-20 h-20 rounded-full bg-red-50 border border-red-200 flex items-center justify-center mx-auto mb-4">
                  <X className="w-10 h-10 text-red-500" />
                </div>
                <h2 className="text-2xl font-bold text-[#0A1931]">Application Declined</h2>
                <p className="text-[#4A6D8C] max-w-md mx-auto text-base leading-relaxed">
                  Unfortunately, we are unable to approve your organization at this time.
                </p>
              </>
            )}
          </div>
        ) : (
          <div className="animate-fadeIn max-w-4xl mx-auto w-full relative">
            
            {/* Vertical Connecting Line */}
            <div className="absolute left-[23px] top-6 bottom-10 w-[2px] bg-slate-300 hidden md:block z-0" />

            <div className="space-y-6 relative z-10">

              {/* Step 1: Install Docker */}
              <div className="flex flex-col md:flex-row gap-5 items-start">
                {/* Step Circle Badge */}
                <div className="shrink-0 hidden md:flex items-center justify-center w-12 h-12 rounded-full bg-[#0A1931] text-white font-bold text-lg border-4 border-[#F6FAFD] shadow-sm z-10">
                  1
                </div>

                {/* Card Body */}
                <div className="flex-1 w-full bg-white border border-slate-200/90 rounded-xl p-5 md:p-6 shadow-sm hover:shadow-md transition-shadow">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-3">
                      <span className="md:hidden inline-flex items-center justify-center w-7 h-7 rounded-full bg-[#0A1931] text-white font-bold text-xs">
                        1
                      </span>
                      <h3 className="text-xl font-bold text-[#0A1931]">Install Docker Engine</h3>
                    </div>
                    <span className="inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700 border border-slate-200">
                      <Server className="w-3 h-3 mr-1 text-slate-500" /> Target Server Host
                    </span>
                  </div>

                  <p className="text-sm text-slate-600 mb-4 leading-relaxed">
                    Docker runs your private AegisOne backend, setup engine, and security services on your server.
                    Verify Docker is installed and running on the target server machine before continuing.
                  </p>

                  <div className="bg-slate-50 border border-slate-200/80 rounded-lg p-3 flex flex-col sm:flex-row items-center justify-between gap-3">
                    <div className="text-xs text-slate-600">
                      <span className="font-semibold text-slate-800">Prerequisite:</span> Docker Desktop or Docker Engine.
                    </div>
                    <a
                      href="https://docs.docker.com/get-docker/"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="shrink-0 inline-flex items-center gap-1.5 text-xs font-bold text-white bg-[#3D6C90] hover:bg-[#2E5580] px-4 py-2 rounded-lg transition-colors shadow-sm"
                    >
                      <Download className="w-3.5 h-3.5" /> Download Docker
                    </a>
                  </div>
                </div>
              </div>

              {/* Step 2: Run Command */}
              <div className="flex flex-col md:flex-row gap-5 items-start">
                {/* Step Circle Badge */}
                <div className="shrink-0 hidden md:flex items-center justify-center w-12 h-12 rounded-full bg-[#1E3A8A] text-white font-bold text-lg border-4 border-[#F6FAFD] shadow-sm z-10">
                  2
                </div>

                {/* Card Body */}
                <div className="flex-1 w-full bg-white border border-slate-200/90 rounded-xl p-5 md:p-6 shadow-sm hover:shadow-md transition-shadow">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-3">
                      <span className="md:hidden inline-flex items-center justify-center w-7 h-7 rounded-full bg-[#1E3A8A] text-white font-bold text-xs">
                        2
                      </span>
                      <h3 className="text-xl font-bold text-[#0A1931]">Run Deployment Script</h3>
                    </div>
                    <span className="inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200">
                      <Terminal className="w-3 h-3 mr-1 text-blue-600" /> Server Terminal
                    </span>
                  </div>

                  <p className="text-sm text-slate-600 mb-3 leading-relaxed">
                    Copy the script below and paste it inside the terminal prompt <strong className="text-slate-800">on your server machine</strong> where Docker is running.
                  </p>

                  {/* Execution Location Callout */}
                  <div className="mb-4 bg-slate-50 border border-slate-200 rounded-lg px-3.5 py-2.5 text-xs text-slate-700 flex items-center gap-2">
                    <Info className="w-4 h-4 text-blue-600 shrink-0" />
                    <span>
                      <strong>Terminal Host Location:</strong> Open SSH / Terminal on your server machine, then run the command below.
                    </span>
                  </div>

                  {/* Terminal Block */}
                  <div className="bg-[#0B172A] rounded-lg shadow-md overflow-hidden border border-slate-800 text-left">
                    <div className="bg-[#1E293B]/90 border-b border-slate-700 px-3.5 py-2 flex items-center justify-between">
                      <div className="flex items-center gap-2 shrink-0">
                        <div className="hidden sm:flex gap-1.5 mr-2">
                          <div className="w-2.5 h-2.5 rounded-full bg-red-500/80" />
                          <div className="w-2.5 h-2.5 rounded-full bg-amber-500/80" />
                          <div className="w-2.5 h-2.5 rounded-full bg-emerald-500/80" />
                        </div>
                        <button
                          onClick={() => setOsTab('linux')}
                          className={`text-xs font-medium px-2.5 py-1 rounded transition-colors ${osTab === 'linux' ? 'bg-[#334155] text-white font-semibold' : 'text-slate-400 hover:text-slate-200'}`}
                        >
                          Linux / macOS (Bash)
                        </button>
                        <button
                          onClick={() => setOsTab('windows')}
                          className={`text-xs font-medium px-2.5 py-1 rounded transition-colors ${osTab === 'windows' ? 'bg-[#334155] text-white font-semibold' : 'text-slate-400 hover:text-slate-200'}`}
                        >
                          Windows (PowerShell)
                        </button>
                      </div>
                      <div className="pl-3 border-l border-slate-700">
                        <CopyButton value={activeCommand} label="Copy Script" />
                      </div>
                    </div>

                    <div className="p-3.5 md:p-4 overflow-x-auto custom-scrollbar">
                      <pre className="text-emerald-400 font-mono text-xs sm:text-sm leading-relaxed whitespace-pre-wrap break-all font-bold">
                        {activeCommand}
                      </pre>
                    </div>
                  </div>

                </div>
              </div>

              {/* Step 3: Access Dashboard */}
              <div className="flex flex-col md:flex-row gap-5 items-start">
                {/* Step Circle Badge */}
                <div className="shrink-0 hidden md:flex items-center justify-center w-12 h-12 rounded-full bg-emerald-600 text-white font-bold text-lg border-4 border-[#F6FAFD] shadow-sm z-10">
                  3
                </div>

                {/* Card Body */}
                <div className="flex-1 w-full bg-white border border-slate-200/90 rounded-xl p-5 md:p-6 shadow-sm hover:shadow-md transition-shadow">
                  <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-3">
                      <span className="md:hidden inline-flex items-center justify-center w-7 h-7 rounded-full bg-emerald-600 text-white font-bold text-xs">
                        3
                      </span>
                      <h3 className="text-xl font-bold text-[#0A1931]">Launch Setup Engine</h3>
                    </div>
                    <span className="inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                      <Globe className="w-3 h-3 mr-1 text-emerald-600" /> Web Browser
                    </span>
                  </div>

                  <p className="text-sm text-slate-600 mb-4 leading-relaxed">
                    AegisOne services are starting on your server (setup engine on <strong className="text-slate-800">port 3002</strong>). Running containers are not the same as a ready system, so we automatically detect when it is safe to continue.
                  </p>

                  {/* Server Host IP Config Box */}
                  <div className="bg-slate-50 p-4 rounded-lg border border-slate-200 mb-5">
                    <label className="block text-xs font-bold uppercase tracking-wider text-slate-700 mb-1.5 text-left">
                      Server Host IP or Domain
                    </label>
                    <input 
                      type="text" 
                      value={serverHost}
                      onChange={(e) => setServerHost(e.target.value)}
                      className="w-full px-3.5 py-2 bg-white border border-slate-300 rounded-lg text-sm text-[#0A1931] focus:ring-2 focus:ring-blue-500 focus:border-blue-500 focus:outline-none font-mono"
                      placeholder="e.g. 192.168.1.50 or localhost"
                    />
                    <p className="text-xs text-slate-500 mt-2 text-left">
                      If your server is running on a remote machine or VM on your network, enter its IP address above. Otherwise, leave it as <code className="bg-slate-200 px-1 py-0.5 rounded text-slate-800">localhost</code>.
                    </p>
                  </div>

                  {/* Readiness Status */}
                  {readiness !== 'unknown' && (
                    <div className={`mb-4 rounded-lg border p-3.5 text-left text-sm ${
                      readiness === 'ready'
                        ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                        : readiness === 'timeout'
                          ? 'bg-red-50 border-red-200 text-red-800'
                          : 'bg-blue-50 border-blue-200 text-blue-800'
                    }`}>
                      {readiness === 'ready' && (
                        <div className="flex items-center gap-2 font-semibold">
                          <CheckCircle2 className="w-4 h-4" /> AegisOne is ready. You can start the setup engine.
                        </div>
                      )}
                      {(readiness === 'checking' || readiness === 'slow') && (
                        <div>
                          <div className="flex items-center gap-2 font-semibold">
                            <Loader2 className="w-4 h-4 animate-spin" /> AegisOne is starting up...
                          </div>
                          <p className="text-xs mt-1 opacity-90">
                            {readiness === 'slow'
                              ? 'Startup is taking longer than expected. First-time startup can take a few minutes while the database and AI models initialize.'
                              : 'Your containers are running, but some services are still initializing. This usually takes 30-90 seconds.'}
                          </p>
                        </div>
                      )}
                      {readiness === 'timeout' && (
                        <div>
                          <div className="flex items-center gap-2 font-semibold">
                            <AlertCircle className="w-4 h-4" /> Unable to confirm server readiness.
                          </div>
                          <p className="text-xs mt-1 opacity-90">
                            Check that the server address above is correct and run <code className="bg-white/70 px-1 rounded">docker compose logs api</code> on your server.
                          </p>
                          <button
                            type="button"
                            onClick={retryReadiness}
                            className="mt-2 text-xs font-bold underline underline-offset-2"
                          >
                            Retry
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                  {readiness === 'unknown' && (
                    <p className="mb-4 text-xs text-slate-500 text-left">
                      Readiness cannot be auto-detected for a remote server from this page. Wait until <code className="bg-slate-100 px-1 rounded">docker compose ps</code> shows all services healthy, then continue.
                    </p>
                  )}

                  {/* Launch Action Area */}
                  <div className="flex flex-col-reverse sm:flex-row sm:items-center sm:justify-end gap-3 pt-2 border-t border-slate-100">
                    {(readiness === 'checking' || readiness === 'slow' || readiness === 'timeout') && (
                      <a
                        href={launchUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs text-slate-500 hover:text-slate-700 underline underline-offset-2 text-center"
                      >
                        Open anyway
                      </a>
                    )}
                    {readiness === 'checking' || readiness === 'slow' ? (
                      <button
                        type="button"
                        disabled
                        className="w-full sm:w-auto inline-flex items-center justify-center gap-2 bg-slate-300 text-slate-600 font-bold px-7 py-3 rounded-xl text-sm cursor-not-allowed"
                      >
                        <Loader2 className="w-4 h-4 animate-spin" /> Preparing AegisOne...
                      </button>
                    ) : readiness === 'timeout' ? null : (
                      <a
                        href={launchUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="w-full sm:w-auto inline-flex items-center justify-center gap-2 bg-[#0A1931] hover:bg-[#1E293B] text-white font-bold px-7 py-3 rounded-xl text-sm transition-all shadow-sm hover:shadow-md"
                      >
                        Start Setup Engine Now <ChevronRight className="w-4 h-4" />
                      </a>
                    )}
                  </div>

                </div>
              </div>

            </div>
          </div>
        )}

      </div>
    </div>
  );
}
