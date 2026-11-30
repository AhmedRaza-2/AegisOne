# AegisOne business model (Pakistan, Nov 2026)

How AegisOne earns money, what a Pakistani office pays, and why the numbers hold. The prices in the product
(`frontend/landing/src/config/pricingConfig.ts`), the assistant, the docs page and the pitch deck all use this model.

## 1. In one line

Offices pay **per person, per month, in rupees**, only for the people they protect. Every organization starts
with a **free 2-month pilot**. Because AegisOne runs on the customer's own server, each extra person costs us
very little, so most of every rupee is margin.

## 2. Price list

| Plan | Who it is for | Billed yearly | Billed monthly | One-time setup |
|---|---|---|---|---|
| **Starter** | 10–50 people, sets up alone | PKR 250 / person / month | PKR 300 | None (self-setup through the portal) |
| **Business** (most chosen) | 10+ people, wants training and department views | PKR 400 / person / month | PKR 480 | Guided onboarding: PKR 1,500 per person, minimum PKR 50,000 |
| **Enterprise** | 100+ people, air-gapped (banks, defence, aerospace) | from PKR 600 / person / month | yearly only | On-site setup from PKR 5 lakh, quoted |

What each plan includes:

- **Starter:** links, web pages, e-mails, messages and QR codes checked in real time; browser extension for every
  employee; admin dashboard, reports and incident log; English, Urdu and Roman Urdu message checks; runs on the
  customer's server; e-mail support next working day.
- **Business:** everything in Starter, plus phishing drills and short training courses, department manager dashboards
  and an executive summary, behaviour alerts, models that learn from the admin's decisions, SIEM export and webhooks,
  and phone/WhatsApp support in business hours.
- **Enterprise:** everything in Business, plus running with no internet (updates arrive as Docker images loaded
  offline, with the models inside), on-site installation and
  hardening, audit-ready reports and a named engineer.

Every feature listed exists in the product today (`api/routers/awareness.py`, `manager_incidents.py`, `executive.py`,
`behavior.py`, `integrations_admin.py`, `model_updates.py`; models ship inside the Docker images). Plans are commercial packages; the licence enforces the
**seat limit**, not feature gates.

### Rules

- **A seat is one active AegisOne account.** The number of people chosen at registration becomes the licence's seat
  limit (`allowed_users`, enforced by `api/services/license.py`). Add people any time; reduce at the next renewal.
- **Minimum 10 seats.** Below that, our support time costs more than the licence earns.
- **Pilot first.** Two months free, nothing charged. Onboarding is billed only when the paid licence starts.
- **Monthly costs 20% more than yearly.** Yearly gives us predictable cash; monthly helps a small office's cash flow.
- **Invoiced in PKR**, paid by bank transfer or cheque. No dollar card needed.
- **Taxes:** prices exclude sales tax on services (provincial, added where it applies); corporate customers may deduct
  withholding tax under FBR rules. Both are handled on the invoice, not in the list price.
- **Schools and registered non-profits:** 20% off.
- **Renewal:** the yearly price may rise with inflation at renewal, capped at 10%, announced 60 days ahead.

## 3. What real offices pay

| Example | Plan | Per month | Per year | One-time |
|---|---|---|---|---|
| 15-person accounting firm | Starter, yearly | PKR 3,750 | PKR 45,000 | none |
| 40-person software house | Business, yearly | PKR 16,000 | PKR 1.9 lakh | PKR 60,000 |
| 40-person software house | Business, monthly | PKR 19,200 | PKR 2.3 lakh | PKR 60,000 |
| 120-person manufacturer | Business, yearly | PKR 48,000 | PKR 5.8 lakh | PKR 1.8 lakh |
| 300-person bank region, offline | Enterprise | from PKR 1.8 lakh | from PKR 21.6 lakh | from PKR 5 lakh |

**Affordability check:** PKR 250–400 a month is under 1% of a typical office salary and about the price of one cup of
chai a week per person. One successful phishing attack (a fake invoice, a stolen bank login) usually costs far more
than a year of AegisOne for the whole office.

## 4. Why it works in Pakistan

1. **Rupees, not dollars.** Global tools bill in USD by card. Many SMEs cannot pay that way easily, and the price moves
   with the exchange rate. AegisOne is invoiced in PKR.
2. **Cheaper than the alternatives**, per user per month (public estimates, Nov 2026, USD 1 = PKR 280):

   | Product | Per user / month |
   |---|---|
   | Microsoft Defender for Office 365 | PKR 560–1,400 |
   | Proofpoint Essentials | PKR 840–2,240 |
   | KnowBe4 (training only) | PKR 480–1,050 |
   | **AegisOne** | **PKR 250–600**, every channel plus training |

3. **Data stays in the office.** The core runs on the customer's server, which matters to banks, defence and
   aerospace suppliers and anyone under SBP or PTA rules.
4. **Local language.** Message checks cover Urdu and Roman Urdu as well as English, where most SMS and WhatsApp fraud in
   Pakistan is written.
5. **Pay per person.** A 12-person office pays for 12 people, not for a 100-seat bundle.

## 5. Unit economics

- **Average revenue per seat:** about PKR 350 a month (PKR 4,200 a year), a mix of Starter, Business and Enterprise.
- **Cost to serve:** about PKR 400 per seat **a year** (support time, updates, model retraining, licence portal). The
  customer hosts the server and the AI runs on ordinary CPUs, so there are no cloud bills per scan.
- **Gross margin:** about 90%.
- **Customer's hardware:** one ordinary server handles about 730 employees (measured: `docs/TEST_REPORT.md` s15.6), so
  most SMEs reuse a machine they already have.
- **Onboarding** pays for our team's install and the first awareness session; it is not where profit comes from.

## 6. Three-year plan (lean, same numbers as the pitch deck)

| | Year 1 (2027) | Year 2 (2028) | Year 3 (2029) |
|---|---|---|---|
| Customers at year end | 5 | 15 | 35 |
| Protected staff at year end (avg 80 per customer) | 400 | 1,200 | 2,800 |
| Revenue (licences + setup) | PKR 10 lakh | PKR 37 lakh | PKR 91 lakh |
| Costs | PKR 12 lakh | PKR 36 lakh | PKR 60 lakh |
| Net result | −PKR 2 lakh | +PKR 1 lakh (break-even) | +PKR 31 lakh |
| Licence run-rate at year end | | | PKR 1.2 crore a year |

Where the costs go (PKR lakh):

| | 2027 | 2028 | 2029 |
|---|---|---|---|
| 3 founders' stipends (25k / 60k / 80k each a month) | 9.0 | 21.6 | 28.8 |
| Hired staff (support / sales, ~1 lakh a month; 1st from Apr 2028, 2nd from Jul 2029) | 0 | 9.0 | 18.0 |
| Servers, tools and model retraining | 1.0 | 2.0 | 4.5 |
| Company, legal and accounts | 0.8 | 1.2 | 2.5 |
| Pilots, sales and events | 1.0 | 1.8 | 4.5 |
| Other | 0.2 | 0.4 | 1.7 |
| **Total** | **12** | **36** | **60** |

About 80% of the cost is people. There is no cloud bill per scan because AegisOne runs on the customer's own server, and
no office rent is assumed (NICAT incubation space or remote work).
Assumptions: customers join evenly through each year, pay after the 2-month free pilot, average PKR 350 per seat a
month and about PKR 75,000 setup on signing. Year 1 is a small loss, year 2 roughly pays for itself, year 3 is clearly
profitable. Cash is lowest at about −PKR 6 lakh in June 2028; from April 2029 licences alone cover every month (about 18
paying companies). The **PKR 10 lakh seed** covers the low point with a buffer: about 60% founders' stipends in year 1,
20% pilots and sales, 20% servers, legal and compliance.

How we become profitable: every seat brings about PKR 4,200 a year and costs about PKR 400 to serve, so each new
customer adds almost pure margin once the small team is paid for. About 18 paying companies cover the monthly bill;
everything after that is profit.

## 7. How we sell

- **Pilots inside NASTP** first: real offices, real feedback, first references.
- **Associations and chambers:** P@SHA, local chambers of commerce, SME events.
- **Resellers and managed-security providers (planned):** they install and support; we give them a margin of about 20%
  on the licence.
- **Land and expand:** start with one department, grow to the whole office once the dashboard shows blocked attacks.

## 8. Risks and how we handle them

| Risk | What we do |
|---|---|
| SMEs are price-sensitive | Starter at PKR 250, monthly option, 2-month free pilot |
| Customers leave after a year | Yearly licence, training and drills that build a habit, reports managers use |
| Inflation raises our costs | Costs are mostly salaries in PKR; renewal can rise with inflation (capped at 10%) |
| A big vendor cuts prices | We compete on rupee billing, on-premises data, Urdu/Roman Urdu and one tool for every channel |
| Customer has no spare server | One ordinary machine is enough for ~730 staff; Enterprise includes on-site setup |

## 9. Not built yet (be honest if asked)

- Online payment: invoices and bank transfer only today; plans are not stored at registration (the vendor sets the
  plan on approval, `organizations.plan`).
- Feature gating by plan: the licence enforces seats, not features.
- The reseller programme is planned, not signed.
- Competitor prices are third-party estimates; vendors quote privately.
