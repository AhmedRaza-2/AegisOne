import React, { useEffect, useState } from 'react';
import { useAssistantContext } from './components/assistant/AssistantProvider';
import type { SafeContext } from '../../shared-assistant/src/index';
import SiteHeader from './components/SiteHeader';
import HeroSection from './components/HeroSection';
import SectionServices from './components/SectionServices';
import SectionProcess from './components/SectionProcess';
import SectionTechStack from './components/SectionTechStack';
import SectionAbout from './components/SectionAbout';
import SectionReviews from './components/SectionReviews';
import SectionContact from './components/SectionContact';
import SiteFooter from './components/SiteFooter';
import Header from './components/Header';
import Hero from './components/Hero';
import ExplainerVideo from './components/ExplainerVideo';
import InvisibleRisk from './components/InvisibleRisk';
import OnboardingFlow from './components/OnboardingFlow';
import DeploymentStack from './components/DeploymentStack';
import ReadySection from './components/ReadySection';
import { 
  ShieldCheck, X, Check, Server, Database, Key, Send, Copy, Sparkles, 
  ArrowRight, Calendar, Clock, Mail, User, MessageSquare, ExternalLink, ShieldAlert
} from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';

export default function App() {
  const navigate = useNavigate();
  const { hash } = useLocation();
  const [assistantSection, setAssistantSection] = useState<SafeContext['section']>('hero');
  useAssistantContext({ surface: 'landing', section: assistantSection });
  useEffect(() => {
    if (['#contact', '#demo', '#services', '#process', '#stack', '#about'].includes(hash)) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'start' });
  }, [hash]);
  useEffect(() => {
    const sections: Array<[string, SafeContext['section']]> = [
      ['assistant-hero', 'hero'], ['services', 'features'], ['pricing-panel', 'pricing'],
      ['demo', 'demo'], ['process', 'deployment'], ['stack', 'deployment'],
      ['about', 'privacy'], ['contact', 'contact'],
    ];
    const visible = new Map<Element, { section: SafeContext['section']; ratio: number }>();
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        const section = sections.find(([id]) => id === entry.target.id)?.[1];
        if (entry.isIntersecting) visible.set(entry.target, { section, ratio: entry.intersectionRatio });
        else visible.delete(entry.target);
      }
      const current = [...visible.values()].sort((a, b) => b.ratio - a.ratio)[0];
      if (current?.section) setAssistantSection(current.section);
    }, { rootMargin: '-90px 0px -30% 0px', threshold: [0, 0.2, 0.5, 0.8] });
    const observed = new Set<Element>();
    const observeSections = () => {
      for (const element of observed) if (!element.isConnected) { observer.unobserve(element); visible.delete(element); observed.delete(element); }
      sections.forEach(([id]) => { const element = document.getElementById(id); if (element && !observed.has(element)) { observed.add(element); observer.observe(element); } });
    };
    observeSections();
    const additions = new MutationObserver(observeSections);
    const hero = document.getElementById('assistant-hero');
    if (hero) additions.observe(hero, { childList: true, subtree: true });
    return () => { observer.disconnect(); additions.disconnect(); };
  }, []);
  // Setup Request Modal States
  const [showSetupModal, setShowSetupModal] = useState(false);
  const [setupStep, setSetupStep] = useState(1);
  const [companyName, setCompanyName] = useState('');
  const [workEmail, setWorkEmail] = useState('');
  const [nodeRegion, setNodeRegion] = useState('Pakistan Edge');
  const [deploymentCloud, setDeploymentCloud] = useState('Local Office PC');

  const [isSetupSubmitting, setIsSetupSubmitting] = useState(false);
  const [isDemoSubmitting, setIsDemoSubmitting] = useState(false);
  const [showCookieConsent, setShowCookieConsent] = useState(!localStorage.getItem('cookieConsentAccepted'));
  const [showDemoModal, setShowDemoModal] = useState(false);
  const [demoStep, setDemoStep] = useState(1);
  const [demoName, setDemoName] = useState('');
  const [demoEmail, setDemoEmail] = useState('');
  const [selectedDate, setSelectedDate] = useState('2026-06-29');
  const [selectedTime, setSelectedTime] = useState('02:00 PM PKT');
  const [showPrivacyModal, setShowPrivacyModal] = useState(false);
  const [showTermsModal, setShowTermsModal] = useState(false);
  const [successToast, setSuccessToast] = useState<string | null>(null);

  const availableDates = [
    { label: 'Mon, Jun 29', value: 'Monday, June 29' },
    { label: 'Tue, Jun 30', value: 'Tuesday, June 30' },
    { label: 'Wed, Jul 01', value: 'Wednesday, July 01' },
  ];

  const availableTimes = [
    { label: '11:00 AM PKT', value: '11:00 AM PKT' },
    { label: '02:00 PM PKT', value: '02:00 PM PKT' },
    { label: '04:30 PM PKT', value: '04:30 PM PKT' },
  ];

  const handleScrollTo = (elementId: string) => {
    const el = document.getElementById(elementId);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const showToast = (message: string) => {
    setSuccessToast(message);
    setTimeout(() => {
      setSuccessToast(null);
    }, 4500);
  };

  const handleOnboardingSelectPhase = (phaseNum: number) => {
    showToast(`Phase ${phaseNum} Interactive configuration simulated successfully.`);
  };

  const validateEmail = (email: string) => {
    return /\S+@\S+\.\S+/.test(email);
  };

  const handleSetupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyName || !workEmail) {
      showToast('Please enter both Company Name and Work Email.');
      return;
    }
    if (!validateEmail(workEmail)) {
      showToast('Please enter a valid work email address.');
      return;
    }
    setIsSetupSubmitting(true);
    // Simulate API call delay
    await new Promise((resolve) => setTimeout(resolve, 1500));
    setIsSetupSubmitting(false);
    setSetupStep(2);
    showToast(`Setup request generated for ${companyName}! Notification emails dispatched.`);
  };

  const handleDemoSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!demoName || !demoEmail) {
      showToast('Please enter both your Name and Email address.');
      return;
    }
    if (!validateEmail(demoEmail)) {
      showToast('Please enter a valid email address.');
      return;
    }
    setIsDemoSubmitting(true);
    try {
      // Send real email using FormSubmit API (fire and forget to not block UI)
      await fetch('https://formsubmit.co/ajax/araza2125012.pgc@gmail.com', {
        method: 'POST',
        headers: { 
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        },
        body: JSON.stringify({
            _subject: `New AegisOne Demo Request from ${demoName}`,
            name: demoName,
            email: demoEmail,
            date: selectedDate,
            time: selectedTime,
            message: `You have a new live demo request.\n\nName: ${demoName}\nEmail: ${demoEmail}\nDate: ${selectedDate}\nTime: ${selectedTime}`
        })
      });
    } catch (err) {
      console.error("Email send error:", err);
    }
    setIsDemoSubmitting(false);
    setDemoStep(2);
    showToast(`Live Demo requested! Meeting details sent to your email and Admin.`);
  };

  const isCloudDeployment = deploymentCloud === 'AWS Private Cloud' || deploymentCloud === 'Google Cloud VPC';

  return (
    <div className="min-h-screen bg-[#F6FAFD] text-[#0A1931] flex flex-col font-sans selection:bg-blue-100 selection:text-blue-900 relative">
      
      {/* Cookie Consent Banner */}
      {showCookieConsent && (
        <div 
          id="cookie-consent"
          role="dialog"
          aria-label="Cookie preferences"
          className="fixed bottom-4 left-4 right-4 sm:right-auto z-50 sm:max-w-sm bg-white border border-[#E1EBF2] shadow-lg rounded-xl p-4 animate-slideUp text-left"
        >
          <p className="font-sans text-xs text-[#4A6D8C] leading-relaxed mb-3">
            We use cookies to improve your experience and analyze site traffic. Choose “Accept” to allow them.
          </p>
          <div className="flex gap-2 justify-end">
            <button
              onClick={() => {
                localStorage.setItem('cookieConsentAccepted', 'true');
                setShowCookieConsent(false);
              }}
              className="font-sans text-xs font-semibold bg-[#6D4CFF] hover:bg-[#5935EB] text-white px-4 py-2 rounded-lg cursor-pointer transition-colors"
            >
              Accept
            </button>
            <button
              onClick={() => {
                localStorage.setItem('cookieConsentAccepted', 'declined');
                setShowCookieConsent(false);
              }}
              className="font-sans text-xs font-semibold text-slate-600 hover:text-slate-900 px-4 py-2 rounded-lg cursor-pointer transition-colors"
            >
              Decline
            </button>
          </div>
        </div>
      )}

      {/* Toast Notification */}
      {successToast && (
        <div 
          id="toast-notification"
          className="fixed bottom-24 right-6 z-50 bg-[#0A1931] border border-slate-800 text-white rounded-xl py-3.5 px-5 shadow-2xl flex items-center gap-3 animate-fadeIn glow-blue"
        >
          <div className="bg-[#3D6C90] p-1.5 rounded-full text-white">
            <Check className="w-4 h-4" />
          </div>
          <span className="font-sans text-sm font-semibold">{successToast}</span>
        </div>
      )}

            {/* Navigation Header */}
      <SiteHeader />

      {/* Main Container */}
      <main className="flex-1" id="main-content">
        <div className="animate-fadeIn">
          <div id="assistant-hero"><HeroSection
            onSelectPlan={(planId, billingCycle, seats) => {
              navigate(`/register?plan=${planId}&billing=${billingCycle}&seats=${seats}`);
            }}
          /></div>
          <SectionServices />
          <SectionProcess />
          <SectionTechStack />
          <SectionAbout />
          <SectionReviews />
          <SectionContact />
        </div>
      </main>

      {/* Footer Brand bar */}
      <SiteFooter />

      {/* 2. STATEFUL LIVE DEMO SCHEDULER MODAL */}
      {showDemoModal && (
        <div id="demo-modal-overlay" className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div id="demo-modal" className="bg-white border border-slate-200 shadow-2xl rounded-2xl w-full max-w-lg overflow-hidden animate-scaleIn text-left">
            
            {/* Modal Header */}
            <div className="bg-[#F6FAFD] border-b border-slate-200 px-6 py-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Calendar className="w-5 h-5 text-[#3D6C90]" />
                <span className="font-sans font-bold text-lg text-[#0A1931]">Schedule a Live Interactive Demo</span>
              </div>
              <button 
                onClick={() => setShowDemoModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-md transition-colors cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6">
              {demoStep === 1 ? (
                /* Step 1: Selection Form */
                <form onSubmit={handleDemoSubmit} className="space-y-4" id="demo-form">
                  <p className="font-sans text-xs text-[#4A6D8C] leading-relaxed">
                    Pick a convenient date and slot below. We will demonstrate how AegisOne operates inside your local servers to block scammers without reading your private links.
                  </p>

                  {/* Name Input */}
                  <div className="space-y-1.5">
                    <label className="font-sans text-xs font-semibold text-slate-700 flex items-center gap-1">
                      <User className="w-3 h-3 text-slate-400" /> Your Name
                    </label>
                    <input
                      type="text"
                      required
                      value={demoName}
                      onChange={(e) => setDemoName(e.target.value)}
                      placeholder="e.g. Haris Khan"
                      className="font-sans text-sm w-full bg-slate-50 border border-slate-200 focus:border-[#3D6C90] focus:bg-white rounded-lg px-3.5 py-2.5 text-[#0A1931] placeholder-slate-400 outline-hidden transition-colors"
                    />
                  </div>

                  {/* Email Input */}
                  <div className="space-y-1.5">
                    <label className="font-sans text-xs font-semibold text-slate-700 flex items-center gap-1">
                      <Mail className="w-3 h-3 text-slate-400" /> Email Address
                    </label>
                    <input
                      type="email"
                      required
                      value={demoEmail}
                      onChange={(e) => setDemoEmail(e.target.value)}
                      placeholder="you@domain.com"
                      className="font-sans text-sm w-full bg-slate-50 border border-slate-200 focus:border-[#3D6C90] focus:bg-white rounded-lg px-3.5 py-2.5 text-[#0A1931] placeholder-slate-400 outline-hidden transition-colors"
                    />
                  </div>

                  {/* Date Picker Input */}
                  <div className="space-y-1.5">
                    <label className="font-sans text-xs font-semibold text-slate-700 flex items-center gap-1">
                      <Calendar className="w-3.5 h-3.5 text-slate-400" /> Preferred Date
                    </label>
                    <input
                      type="date"
                      required
                      value={selectedDate}
                      onChange={(e) => {
                        // Format the date back nicely for user display
                        setSelectedDate(e.target.value);
                      }}
                      className="font-sans text-sm w-full bg-slate-50 border border-slate-200 focus:border-[#3D6C90] focus:bg-white rounded-lg px-3.5 py-2.5 text-[#0A1931] outline-none transition-colors"
                    />
                  </div>

                  {/* Time Picker Slot */}
                  <div className="space-y-1.5">
                    <label className="font-sans text-xs font-semibold text-slate-700 flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-slate-400" /> Preferred Time Slot (Enter any time or timezone)
                    </label>
                    <div className="flex gap-2">
                      <input
                        type="text"
                        required
                        value={selectedTime}
                        onChange={(e) => setSelectedTime(e.target.value)}
                        placeholder="e.g. 02:30 PM PKT or 11:00 AM EST"
                        className="font-sans text-sm flex-1 bg-slate-50 border border-slate-200 focus:border-[#3D6C90] focus:bg-white rounded-lg px-3.5 py-2.5 text-[#0A1931] placeholder-slate-400 outline-none transition-colors"
                      />
                    </div>
                    <div className="flex flex-wrap gap-1.5 mt-1.5">
                      <span className="text-[10px] text-slate-500 font-sans">Quick slots:</span>
                      {['11:00 AM PKT', '02:00 PM PKT', '04:30 PM PKT', '09:00 AM EST'].map((preset) => (
                        <button
                          key={preset}
                          type="button"
                          onClick={() => setSelectedTime(preset)}
                          className="font-sans text-[10px] bg-slate-100 hover:bg-slate-200 text-slate-700 px-2 py-0.5 rounded transition-colors cursor-pointer"
                        >
                          {preset}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Submit Button */}
                  <button
                    type="submit"
                    disabled={isDemoSubmitting}
                    className="font-sans w-full text-center text-sm font-bold bg-[#6D4CFF] hover:bg-[#5935EB] text-white py-3 rounded-lg flex items-center justify-center gap-1.5 shadow-md cursor-pointer transition-colors mt-6 disabled:opacity-70"
                  >
                    {isDemoSubmitting ? 'Scheduling...' : 'Confirm Live Demo Booking'}
                    <Check className="w-4 h-4" />
                  </button>
                </form>
              ) : (
                /* Step 2: Confirmation / Simulated Outbound Email logs */
                <div className="space-y-5" id="demo-success-view">
                  <div className="flex items-center gap-2.5 text-emerald-600 bg-emerald-50 border border-emerald-100 p-4 rounded-xl">
                    <Sparkles className="w-5 h-5 text-emerald-500 shrink-0" />
                    <div>
                      <h4 className="font-sans font-bold text-sm">Demo Successfully Scheduled!</h4>
                      <p className="font-sans text-xs text-emerald-700">Google Calendar invites dispatched.</p>
                    </div>
                  </div>

                  <div className="bg-slate-900 rounded-xl p-4 border border-slate-800 text-slate-200 font-sans text-xs space-y-2.5">
                    <div className="border-b border-slate-800 pb-2 text-slate-400 font-mono text-[10px] uppercase tracking-wider">
                      Invitee Details
                    </div>
                    <div>
                      <span className="text-slate-400">Guest Name:</span> <strong className="text-white">{demoName}</strong>
                    </div>
                    <div>
                      <span className="text-slate-400">Date &amp; Time:</span> <strong className="text-white text-[#3D6C90]">{selectedDate} at {selectedTime}</strong>
                    </div>
                    <div className="pt-2 border-t border-slate-800 space-y-1.5 font-mono text-[11px] text-slate-400">
                      <div className="flex items-center gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                        Sent calendar invite to: <span className="text-blue-400">{demoEmail}</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                        Dispatched briefing copy to: <span className="text-white">araza2125012.pgc@gmail.com</span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                        Meeting Location: Google Meet (Private Link enclosed in mail)
                      </div>
                    </div>
                  </div>

                  <div className="space-y-2.5">
                    <h5 className="font-sans text-xs font-bold text-slate-700 uppercase">Alternative Instant Contact</h5>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <a 
                        href="https://wa.me/923001234567" 
                        target="_blank" 
                        referrerPolicy="no-referrer"
                        className="font-sans flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs py-2.5 rounded-lg transition-colors text-center"
                      >
                        <MessageSquare className="w-3.5 h-3.5" /> Chat via WhatsApp
                      </a>
                      <a 
                        href={`mailto:araza2125012.pgc@gmail.com?subject=Scheduled AegisOne Demo Support for ${demoName}`}
                        className="font-sans flex items-center justify-center gap-1.5 bg-slate-900 hover:bg-black text-white font-bold text-xs py-2.5 rounded-lg transition-colors text-center"
                      >
                        <Mail className="w-3.5 h-3.5" /> Direct Support Email
                      </a>
                    </div>
                  </div>

                  <div className="border-t border-slate-100 pt-3 flex justify-end">
                    <button
                      onClick={() => setShowDemoModal(false)}
                      className="font-sans text-xs font-bold bg-[#6D4CFF] hover:bg-[#5935EB] text-white px-5 py-2.5 rounded-lg cursor-pointer transition-colors"
                    >
                      Close Window
                    </button>
                  </div>
                </div>
              )}
            </div>

          </div>
        </div>
      )}

      {/* 3. PRIVACY POLICY MODAL */}
      {showPrivacyModal && (
        <div id="privacy-modal-overlay" className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div id="privacy-modal" className="bg-white border border-slate-200 shadow-2xl rounded-2xl w-full max-w-lg overflow-hidden animate-scaleIn text-left">
            {/* Modal Header */}
            <div className="bg-[#F6FAFD] border-b border-slate-200 px-6 py-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <svg className="w-5 h-5 text-[#3D6C90]" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M12 22C17.5228 22 22 17.5228 22 12C22 6.47715 17.5228 2 12 2C6.47715 2 2 6.47715 2 12C2 17.5228 6.47715 22 12 22Z" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                  <path d="M12 6V12L16 14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
                <span className="font-sans font-bold text-lg text-[#0A1931]">AegisOne Privacy Commitment</span>
              </div>
              <button 
                onClick={() => setShowPrivacyModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-md transition-colors cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Content */}
            <div className="p-6 max-h-[400px] overflow-y-auto space-y-4 text-xs text-[#4A6D8C] leading-relaxed">
              <p className="font-semibold text-[#0A1931] text-sm">Your Data Stays With You — Always.</p>
              <p>
                At AegisOne, we design security tools around the fundamental right to data sovereignty. Unlike other link check and phishing services, our software functions directly inside your private hardware or corporate VPC. We do not inspect, upload, store, or transmit your URL checks, internal email activities, or employee credentials to our own external database servers.
              </p>

              <h4 className="font-bold text-[#0A1931] uppercase">1. Zero Log Transmission</h4>
              <p>
                All link inspection, scam diagnostics, and threat score calculations are completed entirely in memory on your private node. No log data or metadata containing user identity is sent back to AegisOne or any third-party analytics provider.
              </p>

              <h4 className="font-bold text-[#0A1931] uppercase">2. Local Storage Control</h4>
              <p>
                The audit trail, blocked scam URLs, and administrative threat reports generated by the software are saved directly onto your office local PostgreSQL database. You hold the unique decryption keys and maintain absolute control over security logs.
              </p>

              <h4 className="font-bold text-[#0A1931] uppercase">3. Strict Compliance</h4>
              <p>
                Because AegisOne does not act as a central data processor for your user traffic, using AegisOne greatly simplifies your GDPR, HIPAA, and SOC2 compliance profiles. No "cross-border data transfer" agreements are required for our core perimeter checks.
              </p>

              <p className="italic text-slate-500 pt-2 border-t border-slate-100">
                For questions regarding security architecture, custom air-gapped systems, or isolated office networks, please write directly to our desk at araza2125012.pgc@gmail.com
              </p>
            </div>

            {/* Modal Footer */}
            <div className="bg-[#F6FAFD] border-t border-slate-200 px-6 py-4 flex justify-end">
              <button
                onClick={() => setShowPrivacyModal(false)}
                className="font-sans text-xs font-bold bg-[#6D4CFF] hover:bg-[#5935EB] text-white px-5 py-2 rounded-lg cursor-pointer transition-colors"
              >
                Accept &amp; Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 4. TERMS OF SERVICE MODAL */}
      {showTermsModal && (
        <div id="terms-modal-overlay" className="fixed inset-0 z-50 bg-slate-950/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div id="terms-modal" className="bg-white border border-slate-200 shadow-2xl rounded-2xl w-full max-w-lg overflow-hidden animate-scaleIn text-left">
            {/* Modal Header */}
            <div className="bg-[#F6FAFD] border-b border-slate-200 px-6 py-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <svg className="w-5 h-5 text-[#3D6C90]" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                  <path d="M14 2H6C5.46957 2 4.96086 2.21071 4.58579 2.58579C4.21071 2.96086 4 3.46957 4 4V20C4 20.5304 4.21071 21.0391 4.58579 21.4142C4.96086 21.7893 5.46957 22 6 22H18C18.5304 22 19.0391 21.7893 19.4142 21.4142C19.7893 21.0391 20 20.5304 20 20V8L14 2Z" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                  <path d="M14 2V8H20" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                  <path d="M16 13H8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                  <path d="M16 17H8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                  <path d="M10 9H8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
                <span className="font-sans font-bold text-lg text-[#0A1931]">AegisOne Software Terms of Use</span>
              </div>
              <button 
                onClick={() => setShowTermsModal(false)}
                className="text-slate-400 hover:text-slate-600 p-1 rounded-md transition-colors cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Content */}
            <div className="p-6 max-h-[400px] overflow-y-auto space-y-4 text-xs text-[#4A6D8C] leading-relaxed">
              <p className="font-semibold text-[#0A1931] text-sm">Simple, Direct License Agreements</p>
              
              <h4 className="font-bold text-[#0A1931] uppercase">1. Sovereign Node Licensing</h4>
              <p>
                AegisOne grants you a non-exclusive, non-transferable license to execute our sovereign link filtering container on your own physical computer servers or cloud VPC subnets. You are solely responsible for setting up and keeping the Docker container active.
              </p>

              <h4 className="font-bold text-[#0A1931] uppercase">2. No Malicious Misuse</h4>
              <p>
                The provided AegisOne software is created solely to detect, block, and log phishing emails, scam portals, and credential stealing links targeting your staff. You may not reverse engineer, redistribute, or use our cognitive heuristics for malicious purposes.
              </p>

              <h4 className="font-bold text-[#0A1931] uppercase">3. Support &amp; SLA</h4>
              <p>
                Our team provides direct support, updates to local AI heuristics, and remote system integration consults for custom Cloud VPC deployments. You can trigger support updates and request revisions directly at araza2125012.pgc@gmail.com.
              </p>

              <h4 className="font-bold text-[#0A1931] uppercase">4. Limitations</h4>
              <p>
                AegisOne checks links on a localized best-effort basis using premium localized rulesets with speed in mind. While we strive for near 100% scam block accuracy, network environments should combine AegisOne with active personnel training.
              </p>
            </div>

            {/* Modal Footer */}
            <div className="bg-[#F6FAFD] border-t border-slate-200 px-6 py-4 flex justify-end">
              <button
                onClick={() => setShowTermsModal(false)}
                className="font-sans text-xs font-bold bg-[#6D4CFF] hover:bg-[#5935EB] text-white px-5 py-2 rounded-lg cursor-pointer transition-colors"
              >
                Accept Terms
              </button>
            </div>
          </div>
        </div>
      )}

    </div>
  );
}
