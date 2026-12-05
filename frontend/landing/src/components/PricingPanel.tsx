import React, { useId, useMemo, useState } from 'react';
import { motion, AnimatePresence } from 'motion/react';
import { X, Check, Shield, ArrowRight, Users, Zap, Gift } from 'lucide-react';
import {
  PRICING_PLANS,
  PricingPlan,
  BillingCycle,
  MIN_SEATS,
  MAX_SELF_SERVICE_SEATS,
  PILOT_MONTHS,
  clampSeats,
  planFitsSeats,
  quote,
  pkr,
  pkrShort,
} from '../config/pricingConfig';

interface PricingPanelProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectPlan: (planId: string, billingCycle: BillingCycle, seats: number) => void;
}

const SLIDER_MAX = 1000;

export default function PricingPanel({ isOpen, onClose, onSelectPlan }: PricingPanelProps) {
  const [billingCycle, setBillingCycle] = useState<BillingCycle>('annual');
  const [seatsText, setSeatsText] = useState('40');
  const seatsId = useId();

  const seats = clampSeats(parseInt(seatsText, 10));
  const quotes = useMemo(
    () => PRICING_PLANS.map((p) => quote(p, seats, billingCycle)),
    [seats, billingCycle]
  );

  if (!isOpen) return null;

  return (
    <AnimatePresence>
      <motion.div
        id="pricing-panel"
        initial={{ height: 0, opacity: 0, y: -10 }}
        animate={{ height: 'auto', opacity: 1, y: 0 }}
        exit={{ height: 0, opacity: 0, y: -10 }}
        transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
        className="w-full max-w-7xl mx-auto my-6 overflow-hidden text-left"
      >
        <div className="relative bg-white/95 border border-[#E1EBF2] rounded-3xl p-5 sm:p-10 shadow-[0_20px_50px_-15px_rgba(10,94,214,0.12)] backdrop-blur-sm">
          {/* Header */}
          <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 mb-6 border-b border-[#E1EBF2] pb-6">
            <div className="flex items-center gap-3">
              <div className="w-12 h-12 rounded-2xl bg-blue-50 border border-blue-200/80 flex items-center justify-center text-[#3D6C90] shadow-xs">
                <Shield className="w-6 h-6" aria-hidden="true" />
              </div>
              <div>
                <h2 className="text-xl sm:text-2xl font-bold text-[#0A1931] tracking-tight mb-0">
                  Pay only for the people you protect
                </h2>
                <p className="text-xs sm:text-sm text-slate-600 mt-0.5">
                  Priced per person, per month, in Pakistani rupees. Start with a free {PILOT_MONTHS}-month pilot.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-3 w-full sm:w-auto justify-between sm:justify-end">
              <div role="group" aria-label="Billing cycle" className="bg-[#F0F5FA] p-1 rounded-xl flex items-center gap-1 border border-[#E1EBF2]">
                {(['annual', 'monthly'] as BillingCycle[]).map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={billingCycle === c}
                    onClick={() => setBillingCycle(c)}
                    className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3D6C90] ${billingCycle === c
                      ? 'bg-[#0A1931] text-white shadow-xs'
                      : 'text-slate-600 hover:text-slate-900'
                      }`}
                  >
                    {c === 'annual' ? 'Yearly' : 'Monthly'}
                    {c === 'annual' && (
                      <span className="px-1.5 py-0.5 rounded-full text-[9px] bg-emerald-400 text-slate-950 font-bold tracking-wide">
                        BEST PRICE
                      </span>
                    )}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={onClose}
                className="w-9 h-9 rounded-full bg-slate-100 hover:bg-slate-200 text-slate-500 hover:text-slate-800 flex items-center justify-center transition-colors border border-slate-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3D6C90]"
                aria-label="Close pricing"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>
          </div>

          {/* Team size */}
          <div className="mb-8 rounded-2xl bg-[#F6FAFD] border border-[#E1EBF2] p-4 sm:p-5 flex flex-col md:flex-row md:items-center gap-4">
            <label htmlFor={seatsId} className="flex items-center gap-2 text-sm font-semibold text-[#0A1931] shrink-0">
              <Users className="w-4 h-4 text-[#3D6C90]" aria-hidden="true" />
              How many people will you protect?
            </label>
            <input
              type="range"
              min={MIN_SEATS}
              max={SLIDER_MAX}
              step={5}
              value={Math.min(seats, SLIDER_MAX)}
              onChange={(e) => setSeatsText(e.target.value)}
              aria-label="Number of people"
              className="flex-1 accent-[#3D6C90] min-w-0"
            />
            <div className="flex items-center gap-2 shrink-0">
              <input
                id={seatsId}
                type="number"
                inputMode="numeric"
                min={MIN_SEATS}
                max={MAX_SELF_SERVICE_SEATS}
                value={seatsText}
                onChange={(e) => setSeatsText(e.target.value)}
                onBlur={() => setSeatsText(String(seats))}
                className="w-24 rounded-lg border border-[#C7DAE8] bg-white px-3 py-2 text-sm font-bold text-[#0A1931] tabular-nums focus-visible:outline-2 focus-visible:outline-[#3D6C90]"
              />
              <span className="text-xs text-slate-600">people</span>
            </div>
          </div>

          {/* Plans */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            {quotes.map((q) => {
              const plan: PricingPlan = q.plan;
              const isPopular = plan.popular;
              const fits = planFitsSeats(plan, seats);
              const isEnterprise = plan.id === 'enterprise';

              return (
                <div
                  key={plan.id}
                  className={`relative rounded-2xl p-6 transition-shadow duration-300 flex flex-col justify-between ${isPopular
                    ? 'bg-gradient-to-b from-blue-50/70 via-white to-blue-50/40 border-2 border-[#3D6C90] shadow-lg shadow-blue-500/10'
                    : 'bg-white border border-[#E1EBF2] shadow-xs hover:border-[#3D6C90]/40 hover:shadow-md'
                    }`}
                >
                  {plan.badge && (
                    <div className="absolute -top-3 left-6">
                      <span className={`px-3 py-0.5 rounded-full text-[10px] font-extrabold tracking-wider uppercase shadow-xs ${isPopular ? 'bg-[#3D6C90] text-white' : 'bg-slate-800 text-slate-100'}`}>
                        {plan.badge}
                      </span>
                    </div>
                  )}

                  <div>
                    <div className="mt-1 mb-4">
                      <h3 className="text-lg font-bold text-[#0A1931]">{plan.name}</h3>
                      <p className="text-xs text-slate-600 mt-1">{plan.tagline}</p>
                    </div>

                    <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-semibold bg-[#F0F5FA] text-[#3D6C90] border border-[#E1EBF2] mb-5">
                      <Users className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>{plan.seatRangeLabel}</span>
                    </div>

                    {/* Per-person price */}
                    <div className="mb-2">
                      <div className="flex items-baseline gap-1.5 flex-wrap">
                        {plan.fromPrice && <span className="text-xs text-slate-600 font-medium">from</span>}
                        <span className="text-3xl font-extrabold text-[#0A1931] tracking-tight tabular-nums">
                          {pkr(q.perSeatMonthly)}
                        </span>
                        <span className="text-xs text-slate-600 font-medium">per person / month</span>
                      </div>
                      <p className="text-[11px] text-slate-500 mt-1">
                        {q.billingAdjusted
                          ? 'Yearly licence only'
                          : q.billing === 'annual'
                            ? `Billed yearly${plan.monthlyRate ? ` · ${pkr(plan.monthlyRate)} if paid monthly` : ''}`
                            : `Billed monthly · ${pkr(plan.annualRate)} if paid yearly`}
                      </p>
                    </div>

                    {/* Team total */}
                    <div className="mb-6 rounded-xl bg-[#F6FAFD] border border-[#E1EBF2] px-3.5 py-3 text-xs">
                      {fits ? (
                        <>
                          <p className="text-slate-600">
                            For <strong className="text-[#0A1931] tabular-nums">{seats}</strong> people:{' '}
                            <strong className="text-[#0A1931] tabular-nums">{plan.fromPrice ? 'from ' : ''}{pkr(q.monthlyTotal)}</strong> a month
                          </p>
                          <p className="text-slate-500 mt-1 tabular-nums">
                            {plan.fromPrice ? 'from ' : ''}{pkrShort(q.yearlyTotal)} a year
                            {q.onboardingFee > 0 ? ` · one-time ${isEnterprise ? 'setup from ' : 'onboarding '}${pkrShort(q.onboardingFee)}` : ' · no setup fee'}
                          </p>
                        </>
                      ) : (
                        <p className="text-slate-600">
                          {plan.maxSeats !== null && seats > plan.maxSeats
                            ? `Starter covers up to ${plan.maxSeats} people. Business fits a team of ${seats}.`
                            : `Enterprise starts at ${plan.minSeats} people.`}
                        </p>
                      )}
                    </div>

                    <ul className="space-y-2.5 border-t border-[#E1EBF2] pt-5">
                      {plan.features.map((feature) => (
                        <li key={feature} className="flex items-start gap-2.5 text-xs">
                          <Check className="w-4 h-4 shrink-0 mt-0.5 text-[#3D6C90]" aria-hidden="true" />
                          <span className="text-slate-700 font-medium">{feature}</span>
                        </li>
                      ))}
                      <li className="flex items-start gap-2.5 text-xs">
                        <Check className="w-4 h-4 shrink-0 mt-0.5 text-[#3D6C90]" aria-hidden="true" />
                        <span className="text-slate-700 font-medium">{plan.support}</span>
                      </li>
                    </ul>
                  </div>

                  <div className="mt-8 pt-4">
                    <button
                      type="button"
                      disabled={!fits && !isEnterprise}
                      onClick={() => onSelectPlan(plan.id, q.billing, seats)}
                      className={`w-full py-2.5 px-4 rounded-xl font-semibold text-xs transition-colors flex items-center justify-center gap-2 group cursor-pointer disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3D6C90] ${isPopular
                        ? 'bg-[#3D6C90] hover:bg-[#2E5580] text-white shadow-md shadow-[#3D6C90]/25'
                        : 'bg-[#0A1931] hover:bg-slate-800 text-white'
                        }`}
                    >
                      <span>{plan.ctaText}</span>
                      <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          {/* How billing works */}
          <div className="mt-6 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="p-4 rounded-2xl bg-[#F0F5FA] border border-[#E1EBF2] flex items-start gap-3">
              <div className="w-8 h-8 rounded-lg bg-[#3D6C90]/10 text-[#3D6C90] flex items-center justify-center shrink-0">
                <Gift className="w-4 h-4" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs font-bold text-[#0A1931]">Free {PILOT_MONTHS}-month pilot, then pay per person</p>
                <p className="text-[11px] text-slate-600 mt-0.5">
                  Nothing is charged during the pilot. Every active AegisOne account is one seat: add people any time, and reduce seats at your next renewal.
                </p>
              </div>
            </div>
            <div className="p-4 rounded-2xl bg-[#F0F5FA] border border-[#E1EBF2] flex items-start gap-3">
              <div className="w-8 h-8 rounded-lg bg-[#3D6C90]/10 text-[#3D6C90] flex items-center justify-center shrink-0">
                <Zap className="w-4 h-4" aria-hidden="true" />
              </div>
              <div>
                <p className="text-xs font-bold text-[#0A1931]">Invoiced in rupees</p>
                <p className="text-[11px] text-slate-600 mt-0.5">
                  Pay by bank transfer or cheque. Prices exclude sales tax on services where it applies. Schools and registered non-profits get 20% off.
                </p>
              </div>
            </div>
          </div>
        </div>
      </motion.div>
    </AnimatePresence>
  );
}
