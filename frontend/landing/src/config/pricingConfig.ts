/**
 * AegisOne pricing — one source of truth for the landing page, registration, docs and the assistant.
 *
 * Model (see docs/BUSINESS_MODEL.md):
 *  - Priced per protected person (seat) per month, in Pakistani rupees.
 *  - Every active AegisOne account is one seat; the licence's seat limit (`allowed_users`) is the
 *    number of seats chosen at registration, so an office pays only for the people it protects.
 *  - Yearly billing is the base price; paying month to month costs 20% more.
 *  - Every organisation starts with a free 2-month pilot. Nothing is charged during the pilot.
 */

export type PlanId = 'starter' | 'business' | 'enterprise';
export type BillingCycle = 'monthly' | 'annual';

export const CURRENCY = 'PKR';
/** Smallest billable team: below this, support costs more than the licence earns. */
export const MIN_SEATS = 10;
/** Largest number accepted on the self-service form; bigger teams talk to us. */
export const MAX_SELF_SERVICE_SEATS = 5000;
/** Month-to-month costs this much more than paying yearly. */
export const MONTHLY_PREMIUM = 0.2;
export const PILOT_MONTHS = 2;

export interface PricingPlan {
  id: PlanId;
  name: string;
  tagline: string;
  /** Rupees per person per month when billed yearly (the headline price). */
  annualRate: number;
  /** Rupees per person per month when billed month to month (null: yearly only). */
  monthlyRate: number | null;
  /** True when the rate is a starting point and the final price is quoted. */
  fromPrice?: boolean;
  minSeats: number;
  maxSeats: number | null;
  seatRangeLabel: string;
  onboarding: {
    label: string;
    /** One-time rupees per person, charged when the paid licence starts (never during the pilot). */
    perSeat: number;
    minimum: number;
  };
  support: string;
  popular?: boolean;
  badge?: string;
  features: string[];
  ctaText: string;
}

export const PRICING_PLANS: PricingPlan[] = [
  {
    id: 'starter',
    name: 'Starter',
    tagline: 'Small offices that want every channel protected and can set up themselves.',
    annualRate: 250,
    monthlyRate: 300,
    minSeats: MIN_SEATS,
    maxSeats: 50,
    seatRangeLabel: '10 – 50 people',
    onboarding: { label: 'Self-setup through the portal, free', perSeat: 0, minimum: 0 },
    support: 'E-mail support, next working day',
    features: [
      'Links, web pages, e-mails, messages and QR codes checked in real time',
      'Browser extension for every employee',
      'Admin dashboard, reports and incident log',
      'English, Urdu and Roman Urdu message checks',
      'Runs on your own server: no staff data leaves the office',
    ],
    ctaText: 'Start with Starter',
  },
  {
    id: 'business',
    name: 'Business',
    tagline: 'Growing companies that also want to train staff and see risk by department.',
    annualRate: 400,
    monthlyRate: 480,
    minSeats: MIN_SEATS,
    maxSeats: null,
    seatRangeLabel: '10+ people',
    onboarding: { label: 'Guided onboarding and a live awareness session', perSeat: 1500, minimum: 50000 },
    support: 'Phone and WhatsApp support in business hours',
    popular: true,
    badge: 'Most chosen',
    features: [
      'Everything in Starter',
      'Phishing drills and short training courses',
      'Department manager dashboards and executive summary',
      'Behaviour alerts and models that learn from your admin’s decisions',
      'SIEM export and webhooks',
    ],
    ctaText: 'Choose Business',
  },
  {
    id: 'enterprise',
    name: 'Enterprise',
    tagline: 'Banks, defence and aerospace suppliers that need an air-gapped install.',
    annualRate: 600,
    monthlyRate: null,
    fromPrice: true,
    minSeats: 100,
    maxSeats: null,
    seatRangeLabel: '100+ people',
    onboarding: { label: 'On-site installation and security review', perSeat: 0, minimum: 500000 },
    support: 'Named engineer and agreed response times',
    badge: 'Air-gapped',
    features: [
      'Everything in Business',
      'Works with no internet: updates delivered as images you load offline',
      'On-site installation and hardening',
      'Audit-ready reports for your compliance team',
      'Yearly licence, priced on a quote',
    ],
    ctaText: 'Talk to us',
  },
];

const LEGACY_IDS: Record<string, PlanId> = { growth: 'business' };

function normaliseId(planId?: string | null): string {
  const id = (planId || '').toLowerCase().trim();
  return LEGACY_IDS[id] || id;
}

/** Plan by id, falling back to Business (the plan most offices choose). */
export function getPlanById(planId?: string | null): PricingPlan {
  return PRICING_PLANS.find((p) => p.id === normaliseId(planId)) || PRICING_PLANS[1];
}

export function isValidPlan(planId?: string | null): boolean {
  return PRICING_PLANS.some((p) => p.id === normaliseId(planId));
}

export function clampSeats(seats: number): number {
  if (!Number.isFinite(seats)) return MIN_SEATS;
  return Math.min(MAX_SELF_SERVICE_SEATS, Math.max(MIN_SEATS, Math.round(seats)));
}

/** Whether a plan can be bought for this many people. */
export function planFitsSeats(plan: PricingPlan, seats: number): boolean {
  return seats >= plan.minSeats && (plan.maxSeats === null || seats <= plan.maxSeats);
}

/** The cheapest plan that fits a team size (Starter up to 50 people, Business above). */
export function suggestPlan(seats: number): PricingPlan {
  return PRICING_PLANS.find((p) => p.id !== 'enterprise' && planFitsSeats(p, seats)) || PRICING_PLANS[1];
}

export interface Quote {
  plan: PricingPlan;
  seats: number;
  billing: BillingCycle;
  /** Rupees per person per month for the chosen billing cycle. */
  perSeatMonthly: number;
  /** What one month costs for the whole team. */
  monthlyTotal: number;
  /** What a year costs for the whole team. */
  yearlyTotal: number;
  /** One-time onboarding fee, charged when the paid licence starts. */
  onboardingFee: number;
  /** True when the plan does not offer this billing cycle and yearly was used instead. */
  billingAdjusted: boolean;
}

export function quote(planOrId: PricingPlan | PlanId, seatsIn: number, billing: BillingCycle): Quote {
  const plan = typeof planOrId === 'string' ? getPlanById(planOrId) : planOrId;
  const seats = clampSeats(seatsIn);
  const useMonthly = billing === 'monthly' && plan.monthlyRate !== null;
  const perSeatMonthly = useMonthly ? (plan.monthlyRate as number) : plan.annualRate;
  const monthlyTotal = perSeatMonthly * seats;
  const onboardingFee = Math.max(plan.onboarding.minimum, plan.onboarding.perSeat * seats);
  return {
    plan,
    seats,
    billing: useMonthly ? 'monthly' : 'annual',
    perSeatMonthly,
    monthlyTotal,
    yearlyTotal: monthlyTotal * 12,
    onboardingFee,
    billingAdjusted: billing === 'monthly' && !useMonthly,
  };
}

/** "PKR 12,500" — whole rupees, Pakistani digit grouping is not used so figures read the same everywhere. */
export function pkr(value: number): string {
  return `PKR ${Math.round(value).toLocaleString('en-US')}`;
}

/** Short form for large sums: "PKR 4.8 lakh", "PKR 1.2 crore". */
export function pkrShort(value: number): string {
  if (value >= 1e7) return `PKR ${(value / 1e7).toFixed(value % 1e7 === 0 ? 0 : 1)} crore`;
  if (value >= 1e5) return `PKR ${(value / 1e5).toFixed(value % 1e5 === 0 ? 0 : 1)} lakh`;
  return pkr(value);
}

/** Tier label for an organisation of a given size (used by the vendor's registry view). */
export function tierForSeats(seats: number): string {
  return suggestPlan(seats).name;
}
