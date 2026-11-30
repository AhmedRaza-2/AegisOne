# Competitors and what the industry does (researched 2026-11-23)

For pitches and the viva. Vendor claims are marked as such; prices are list prices found on public pages and should be
re-checked before they go on a slide. PKR figures use about PKR 280 per US dollar.

## 0. The four main competitors (pitch slide 4, re-checked 2026-11-30)
Microsoft Defender for Office 365 is left out on purpose: it comes inside Microsoft 365, so offices do not buy it as a
separate product. Phish Radar (National CERT) is a free public link checker: a partner, not a rival.

| Product | What it is | Price per user a month | Where it beats us | Where we beat it |
|---|---|---|---|---|
| [Check Point Harmony Email & Collaboration](https://assets.applytosupply.digitalmarketplace.service.gov.uk/g-cloud-15/documents/718412/567430595658505-pricing-document-2026-01-19-1728.pdf) (ex-Avanan) | AI e-mail security through the Microsoft 365 / Google API; an MSP favourite | £43–80 a year on UK G-Cloud, Jan 2026 (about PKR 1,280–2,370 a month) | Strong detection (admins on [r/msp](https://www.reddit.com/r/msp/comments/1c78w9n/avanan_vs_proofpoint/)); plugs into the mail server | Training is a paid add-on ([admin guide](https://sc1.checkpoint.com/documents/Harmony_Email_and_Collaboration/Topics-Harmony-Email-Collaboration-Admin-Guide/Security_Awareness_Training.htm)); link checks only for links inside e-mail ([click-time protection](https://sc1.checkpoint.com/documents/Harmony_Email_and_Collaboration/Topics-Harmony-Email-Collaboration-Admin-Guide/Configure-Security-Engines/Click-time-protection.htm)); no WhatsApp; cloud only |
| [IRONSCALES](https://www.capterra.com/p/201112/IRONSCALES/pricing/) | AI e-mail security with phishing simulation and training | $3.89 / 5.49 / 7.29 (PKR 1,090–2,040) | Closest to us on detection plus training; mailbox integration | Cloud only; e-mail only; about 4-5x our price for the plan with training |
| [Proofpoint Essentials](https://ironcovesolutions.com/en-US/technology/proofpoint-essentials) | E-mail security for small business | $3.93 / 5.37 / 8.14 from an authorised reseller, 2026 (PKR 1,100–2,280); the older [2021 list](https://www.proofpoint.com/sites/default/files/data-sheets/pfpt-au-ds-essentials-pricelist-msrp-us.pdf) was $2.75–5.33 | Brand, global threat data, filters before delivery | URL Defense (links in e-mail) is in the Business plan ([packages](https://help.proofpoint.com/Essentials/Additional_Resources/Proofpoint_Essentials___Packages_Overview)); training sold separately; no WhatsApp; cloud only |
| [Push Security](https://pushsecurity.com/pricing) | Browser extension that stops phishing pages and account takeover | $5 a year-billed, $6 monthly (PKR 1,400) | Deep browser identity protection | Blocks fake pages whatever app the link came from ([vendor](https://pushsecurity.com/blog/detecting-and-blocking-phishing-attacks-in-the-browser)), but does not read e-mail or WhatsApp text; tips when it blocks, no training programme; cloud only |

What admins say (r/msp, Avanan vs Proofpoint): "Avanan's phishing detection is significantly better... Avanan does not have
security awareness training, which is where Ironscales has the advantage." Another commenter: IRONSCALES has no
pre-delivery filtering, so it needs a gateway or Exchange Online Protection in front. Reddit could not be read directly
for more threads (the fetch was refused); this quote came through a search result. It is from April 2024: Check Point now sells a training add-on, so the quote is not used on the slide.

Honest answer if asked "why not just buy these?": they are stronger on global threat data and mail-server integration
(we check mail in the browser today; Microsoft 365 and Google connectors are in the seed plan). We win on keeping data in
the office, covering WhatsApp and the browser as well as e-mail, Urdu / Roman Urdu, and a price 3-5x lower in rupees.

## 1. Who offers the same thing

| Group | Products | What they cover | What they do not |
|---|---|---|---|
| Enterprise e-mail security | **Microsoft Defender for Office 365** (often already in the Microsoft 365 licence), Proofpoint, Abnormal Security, Mimecast | E-mail, at scale, with global threat intelligence | SMS / WhatsApp, Roman Urdu, on-premises with data kept in Pakistan, PKR pricing |
| Browser protection | Push Security, Palo Alto Prisma Browser | The phishing page at the moment of the click | Messages, awareness training |
| Awareness training and simulation | KnowBe4 ($1.70-2.65 per seat per month on G2, about PKR 475-740), Hoxhunt (quote only), usecure ($2.79), Wizer ($25 per user per year) | Training, simulated phishing | Detection |
| Consumer scam checkers | Norton Genie, Bitdefender Scamio (inside WhatsApp), Trend Micro ScamCheck, Google Messages scam detection | One person's phone | Offices: no admin console, policy, reports or training |
| Pakistan | **Phish Radar** (National CERT, built with LogIQ Curve and PhishReaper; free public link checker and reporting); Rewterz (awareness training as a service); Ebryx, Trillium (SOC and security services) | A public link check; services | No local product found that combines detection on every channel, Urdu and training |

## 2. How AegisOne is different
- One product for e-mail, SMS / WhatsApp, websites and QR codes, plus awareness training and incident playbooks.
- A Roman Urdu / Urdu model, measured on real Pakistani SMS (Siddiq 2026: 96.3% caught, 2.4% false alarms, cross-fitted).
- Runs on the customer's own server (Docker): messages never leave the organisation, which matters to banks.
- PKR 250-600 per person per month for detection and training together (docs/BUSINESS_MODEL.md).
- Every verdict explains itself ("Why?"), with the network's attributions.
- Scored on the published benchmarks of recent papers (docs/TEST_REPORT.md s16).

Honest weaknesses: no global threat-intelligence network like Microsoft's or Google's; Microsoft's filter is already paid
for in many offices; no independent certification yet; a small team.

Positioning: Phish Radar is a partner and a feed, not a rival (government, free, public). Against Microsoft: the channels
it does not cover (SMS, WhatsApp, Urdu) and data residency.

## 3. What the large companies do, and what we took
| Who | Method | In AegisOne |
|---|---|---|
| Microsoft Defender for Office 365 | Language models read the attacker's intent (gift card, payroll fraud) and block before delivery; they claim 99.99% accuracy and 1M e-mails a day (own figures) | Intent heads in M1 (what the message asks for) drive the explanations |
| Google Chrome, Android Messages | A small on-device model (Gemini Nano) extracts signals such as the page's intent; a separate system decides; only unknown senders are scanned | Planned: a small LLM only for uncertain messages, the classifier still decides |
| Proofpoint; Phishpedia / PhishIntention (USENIX 2021 / 2022, open source) | Reference-based: compare the claimed brand with where the page or link really is | `AIML/message/brand_link.py`: a message that names a bank or service and links elsewhere is raised to WARN (TEST_REPORT s16.6) |
| Abnormal Security | Each person's and sender's normal behaviour; flag changes (Proofpoint calls it noisy - competitor's claim) | Behavioural anomaly detection (robust z-score + Isolation Forest), TEST_REPORT s15.5 |

## 4. Open, trusted ways to check our numbers
| Benchmark | Status |
|---|---|
| PhreshPhish (Dalton et al. 2025/26), 975 sets at real base rates | Done: ties or beats the paper's best model (s16.1) |
| ScamGuardBench v0.2 (look-alike genuine messages) | Done (s8, s16.3) |
| Siddiq 2026 Pakistani SMS | Done (s16.2) |
| Live OpenPhish feed, unseen | Done (s14) |
| Open Hugging Face URL models on the same data | Done (s14) |
| AV-Comparatives anti-phishing protocol: >= 85% of fresh phishing URLs blocked, zero false alarms on banking sites | Next: run the protocol ourselves on fresh URLs plus Pakistani bank sites; certification later (vendors apply) |
| MeAJOR corpus (2025, 135,894 e-mails from several open sources) | Next: independent e-mail check |
| URL-Phish (Mendeley, v2 March 2026) | Next: second URL check |

## Sources
Microsoft: techcommunity.microsoft.com posts "Redefining email security with LLMs" (Ignite 2024), "Language AI for Phish"
(2025), "Defending the inbox against prompt injection" (2026). Google: blog.google "Using AI to stop tech support scams in
Chrome", "New AI-powered scam detection features" (Android); 9to5google.com 2026-10-14 (Messages Enhanced Protection).
Proofpoint vs Abnormal comparison page (proofpoint.com). PhishIntention, USENIX Security 2022; KnowPhish, arXiv 2403.02253.
AV-Comparatives anti-phishing certification 2026 and methodology. MeAJOR, arXiv 2507.17978. PhreshPhish, arXiv 2507.10854.
URL-Phish, data.mendeley.com/datasets/65z9twcx3r. Push Security blog (anti-phishing tools ranking); Palo Alto Networks blog
(browser security). G2 / KnowBe4 pricing pages; ransomleak.com (Hoxhunt vs KnowBe4). KSL test of scam-detection apps;
Malwarebytes scam tools page; Trend Micro ScamCheck page. digitalpakistan.pk (Phish Radar); apprise-cyber.com (Pakistan
security companies); clutch.co (Ebryx); SOCRadar Pakistan threat landscape 2026; Express Tribune 2026-03-12 (18% rise in
phishing attempts).
