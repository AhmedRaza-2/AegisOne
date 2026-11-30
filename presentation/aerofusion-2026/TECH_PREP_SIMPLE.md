# AegisOne: technical prep in simple words (models and deep learning)

Written for the team that will present and answer questions. Each topic has two parts:
- **Samjho** (Hinglish): so you really understand it.
- **Bolo** (English): a short line you can say on stage.

Numbers come from `docs/TEST_REPORT.md`, `docs/MODEL_CARDS.md` and `docs/VIVA_MODELS.md`. Where something is weak, it is marked **(weak)**: say it before the judge finds it.

---

## 0. The 30-second technical story

**Samjho:** Hamare paas do tarah ka input hai: link (chhoti, structured string) aur message (zabaan). Is liye do alag AI models hain, lekin dono ka design same hai: ek chhota pre-trained "padhne wala" (transformer), jise hum ne phishing par train kiya. Dono company ke apne server par CPU par chalte hain.

**Bolo:** "AegisOne uses two small deep-learning models: one reads links and login pages, one reads messages. Both are fine-tuned transformers, run on an ordinary CPU, and never send data outside the company."

---

## 1. Basic words, ek ek kar ke

| Word | Samjho (aasan) | Bolo |
|---|---|---|
| **Neural network** | Ek student jo hazaron misaalein dekh kar seekhta hai ke phishing kaisa lagta hai. Andar "knobs" (parameters) hote hain jo seekhne se set hote hain. | "A model that learns patterns from examples." |
| **Parameters (33 million)** | Un knobs ki tadaad. 33M matlab 33 million. Hamare models chhote hain (67 MB), isliye CPU par chalte hain. | "33 million parameters, 67 MB." |
| **Embedding** | Lafzon ko numbers mein badalna, taake "account blocked" aur "account suspended" numbers mein bhi paas paas hon. | "Turns words into numbers that capture meaning." |
| **Transformer** | Wo padhne wala jo poora jumla ek saath dekhta hai aur samajhta hai konsa lafz kis se juda hai. | "A reader that looks at the whole sentence at once." |
| **Character CNN** | Dusra padhne wala jo lafz nahi, **harf** dekhta hai chhoti khidki mein. Is liye `paypa1` (L ki jagah 1) pakad leta hai. | "A second reader that looks at letters, so it catches misspellings and tricks." |
| **Fine-tuning** | Pehle se parha hua model lo (jo English samajhta hai) aur use phishing ki misaalon par aage train karo. Sab se sasta aur behtar tareeqa. | "We start from a pre-trained model and train it further on phishing." |
| **Training / epoch** | Training = seekhna. Epoch = poore data par ek chakkar. Hamne 2–3 chakkar lagaye. | "Trained for 2 to 3 passes over the data on two GPUs." |
| **Score (0 to 1)** | Model ka jawab: "kitna imkaan hai ke ye phishing hai". 0.96 = 96% risk. | "Each model outputs a risk score." |
| **Threshold** | Wo lakeer jahan score warn ya block ban jata hai. Links: warn 0.35, block 0.60. Messages: warn 0.51, block 0.76. | "Warn and block lines are fitted so only about 1 in 100 normal items is flagged." |
| **False alarm** | Asli safe cheez ko phishing keh dena. Isse log tang aate hain, isliye hum isi par thresholds set karte hain. | "We tune for few false alarms." |
| **Quantisation (int8)** | Numbers ko chhota kar dena taake CPU par tez chale. | "Shrunk to run fast on a CPU." |
| **Calibration** | Score ko sachchai se milana, taake "90%" ka matlab waqai 90% ho. | "Scores are calibrated, so 90% means about 90%." |

---

## 2. Ek link ka safar (isi misaal ko slide 9 par bhi dikhaya hai)

Link: `hbl-corp-verify.info/login`

1. **Safai:** link ko saaf hissoun mein todta hai: domain, subdomain, path. Dikhne mein milte jultey harf (jaise Cyrillic "а") normal harf bana deta hai.
2. **Brand check (rules):** kya ye HBL, JazzCash jaisi kisi bank ya wallet ki naqal hai? ("hbl" + "verify" jaisa lure word.) Asli popular sites par ye match nahi karta.
3. **Link model (deep learning):**
   - Transformer (gte-small) lafzon ka matlab samajhta hai (`corp`, `verify`, `login`).
   - Character CNN harf ka pattern dekhta hai.
   - Dono ek chhoti MLP layer mein mil kar score dete hain (misaal: 0.93).
4. **Reputation:** agar domain top-100k popular sites mein hai (jaise google.com), score cap hota hai. Lekin hosting platforms (blogspot, sites.google.com) par cap nahi lagta, kyunke scammers wahan page bana lete hain.
5. **Page model (agar login form hai):** wahi network, lekin input = link + page ka ~600 harf ka summary (title, form fields, form ka target, shuru ka text). Agar page PIN/password maangta hai to score barhta hai (misaal: 0.94).
6. **Fusion (milana):** link score aur page score ka mean, phir rules (brand match, caps). Natija **risk 96**.
7. **Faisla:** 35 se neeche safe, 35–60 warn, 60 se upar **block**. Saath mein wajah: "fake domain", "asks for PIN".

**Bolo:** "The address model reads the link by meaning and by letters. The page model checks whether the page asks for a password. Rules check brand impersonation. We combine them into one risk score; above 60 we block, and we explain why."

**Ye numbers slide par "illustrative" hain** (0.93, 0.94). Asli cheez: thresholds 0.35/0.60 aur pipeline.

## 3. Ek message ka safar

Message: "Your account will be closed. Confirm your PIN now."

1. **Input banta hai:** channel (SMS/email/chat) + bhejne wala kaun + link context + subject + body. Training aur serving mein ek hi code ye input banata hai, isliye dono mein farq nahi.
2. **Message model (M1):** transformer (bge-small-en, 33M) + **54 structural signals** (link hai?, sender aur domain match karte hain?, urgency?, raqam?) → MLP. Saath mein 9 "intent heads": ye message **kya maang raha hai** (password, payment, code, raaz, inaam, file...).
3. **Score:** 0.91 → 0.76 se upar → **block**.
4. **Safe-pattern check:** asli bank alerts jo sirf batate hain (kuch maangte nahi) flag nahi hote. Is se bank alerts par false alarm 41% se 0% hua.
5. **"Why?" (word explainer):** har lafz ko hata kar dekhte hain score kitna girta hai (occlusion, LIME/SHAP wala usool). Jin lafzon ke hatane se sab se zyada farq pare wo "wajah" hain (PIN, closed, now).

**Bolo:** "The message model understands what the message asks for, such as a PIN or payment. We also show which words pushed the score up, so the decision is not a black box."

---

## 4. Data aur training (judge zaroor poochhega)

| Cheez | Link model | Message model |
|---|---|---|
| Data | PhreshPhish (asli phishing + safe links, Jul 2024–Dec 2025) + 209,000 asli aam web links (allenai/c4) + attack mutations (typosquat, homoglyph, TLD swap) | 103,391 messages: 7 public e-mail datasets, SMS datasets, phishing sources, LLM ke likhe modern misaalein (phishing aur asli dono) |
| Training | Kaggle 2×T4 GPU, ~40 minute, 2 epoch | Kaggle 2×T4, 3 epoch |
| Size/speed | CPU par, int8 | 33M param, 67 MB |

**Teen cheezein jo is ko "honest" banati hain** (ye zaroor bolna):
1. **Temporal split:** test data training se **baad ka** hai. Ye "yaad karna" nahi, "agle mahine kaam karega?" naapta hai.
2. **Accuracy nahi, "1% false alarm par kitne pakde":** agar 1% traffic phishing ho aur model hamesha "safe" kahe to 99% accurate hai magar bekaar. Is liye hum recall at fixed false-alarm dete hain.
3. **Held-out family:** ek poora attack family (TLD swap) training se bahar rakh kar alag test kiya: 92.6%.

**Bolo:** "We test on data newer than anything the model trained on, and we report how many scams we catch while keeping false alarms at 1%, not plain accuracy."

---

## 5. Numbers cheat sheet (abhi ke, final system)

| Number | Matlab | Kahan se |
|---|---|---|
| **93.3%** | 168,060 naye links par, 1% false alarm par 93.3% phishing pakde | TEST_REPORT s1 / model card |
| **80.6%** | wahi test, 0.1% false alarm par | model card |
| **90% blocked, 94% blocked ya warned** | 599 bilkul naye OpenPhish links (Nov 2026, training mein nahi) | TEST_REPORT s15.1 |
| **4 in 1,000** | aam normal websites jo ghalat block hui (0.4%) | s15.1 |
| **93.5% / 1.4%** | login pages par link + page model dono ke saath | model card |
| **96.5% / 9.1%** | ScamGuardBench (mushkil benchmark, jaan boojh kar asli jaisi nazar aane wali safe messages): scams pakde / safe ghalat flag **(weak: 5% ka target poora nahi)** | VIVA_MODELS s2 |
| **92% / 0.5%** | 1,100 asli SMS (UCI): scams pakde / safe ghalat flag | VIVA_MODELS s2 |
| **0.604 / 0.700 / 0.849 / 0.888 AP** | PhreshPhish paper ke apne 975 benchmark sets (0.05% / 0.1% / 0.5% / 1% phishing) par hamara link model, sirf URL dekh kar. Paper ka sab se behtar model (GTE-large, URL + HTML) 0.605 / 0.688 / 0.835 / 0.876; Gemini 2.5 Pro 0.100 / 0.178 / 0.484 / 0.625 | TEST_REPORT s16.1 |
| **96.3% / 2.4%** | 1,000 Pakistani Roman Urdu SMS (Siddiq 2026, training mein kabhi nahi): scams pakde / safe ghalat flag (category-disjoint cross-fitting) | TEST_REPORT s16.2 |
| **16 ms (link), 23 ms (message)** | CPU par median, 12-CPU machine par naapa | TEST_REPORT s15.6 |
| **~730 employees/server** | ek aam server par kitne staff handle | s15.6 |

**Speed ka sach:** deck mein "0.02 s / 16 ms" hai, wo 12-CPU machine ka median hai. Pehle test mein 53 ms (khali machine) aur ~190 ms (machine masroof) aya tha. Agar poochhe to teeno bol do: "16 ms warm, ~50 ms normal, up to ~190 ms when busy." Sab "200 ms se kam" hain.

---

## 6. Kya NAHI bolna (galtiyan jo logon se hoti hain)

- **LoRA, LSTM, BiLSTM, distillation: NAHI use hue.** Purani Zindigi deck aur purani notes mein "DistilBERT+LoRA+BiLSTM" aur "5 engines" likha tha. Wo purana design hai. Ab: **full fine-tuning** of gte-small (links) aur bge-small (messages). Ye mat milao.
- **"Hum ne DeepSeek/GPT khud chala kar compare kiya":** nahi kiya. Do cheezein sach hain: (1) free open-source link detectors hum ne khud chalaye (hamara 91.7% vs unka best 52.3%, 1% false alarm par); (2) PhreshPhish paper ne Gemini 2.5 Pro aur GTE-large ko apne benchmark par chalaya, aur **hum ne usi benchmark ke saare 975 sets par apna model chalaya** (s16.1). Gemini ke numbers paper ke hain, hamare nahi.
- **"Google Safe Browsing se behtar":** slide se hata diya hai. Agar poochhe: "hamne 303 naye links par dekha, Google ne kam pakde, lekin Google ka false alarm 0.05% hai aur hamara 0.9%." Lead time ya zero-day advantage **naapa nahi**.
- **"100% safe":** kabhi nahi. Hamesha "1% false alarm par 93% pakde."
- **Accuracy lafz** ki jagah "caught at 1% false alarms".
- **"AI sab explain karta hai":** explanation do tareeqon se hai: evidence (brand, domain age, intent) aur word-level "Why?". Ye gradient-based deep explainability nahi, perturbation (lafz hata kar dekhna) hai.

---

## 7. Kamzoriyan: pehle khud bolo (**weak**)

1. **Compromised popular site:** agar asli popular site hack ho jaye to reputation cap phishing chhupa sakta hai. (Isi liye hosting platforms par cap nahi.)
2. **Sirf image wale pages:** jahan text hi na ho.
3. **Data Dec 2025 tak:** naye attacks ke liye hafta-war refresh chahiye.
4. **31 of 303 fresh links miss hue** (head-to-head test).
5. **Message ki mushkil benchmark par 9.1% false alarm** (target 5%). Bank alerts ka masla "independent channel" rule se theek hua, lekin benchmark ka overall number abhi 9.1% likha hai.
6. **Zero-day lead time naapa nahi.**

**Bolo:** "Our biggest weaknesses are compromised legitimate sites, image-only pages, and look-alike genuine messages. We measure and publish those honestly, and the system improves through admin-verified feedback."

---

## 8. Ghalti se seekhna (Module 8.11), aasan version

1. Employee kehta hai "ye ghalat tha" ya "ye miss hua" → incident.
2. Manager dekhta hai, **admin verify karta hai**.
3. Sirf verified aur redact kiye hue samples training mein jate hain.
4. Link side: chhote "heads" server par hi fine-tune hote hain. Message side: v2 head dobara fit hota hai.
5. **Gate:** naya version tab live hota hai jab purane reference sets par ye gira nahi (AUC, recall, false alarms). Ye zehreeli ya bekaar updates ko rok deta hai.
6. Company chahe to sirf ~1 MB ka head package (data nahi) vendor ko share kare.

**Bolo:** "The AI learns from verified mistakes on the company's own server, and a new version goes live only if it does not get worse on reference tests."

Saaf rahein: ye poore network ki retraining nahi, chhote heads ki hai. Poori network ki retraining vendor ka GPU kaam hai.

---

## 9. Seedhe sawal aur chhote jawab

1. **Do model kyun?** Link chhoti structured string hai, message zabaan hai. Design same (chhota transformer), training alag.
2. **Transformer kyun, CNN kyun?** Transformer matlab samajhta hai, CNN harf-ki-chaal pakadta hai. Dono mila kar behtar (sub-word + character view).
3. **LLM (GPT) kyun nahi?** Normal traffic par false alarm zyada, dheere aur mehnge, data bahar jata hai, aur prompt-injection ka khatra. Chhota fine-tuned model CPU par company ke andar chalta hai.
4. **Overfitting kaise roka?** Test data training se naya; ek poora attack family aur ek poora data source alag rakha; thresholds alag pool par.
5. **93.3% accuracy hai?** Nahi. 1% false alarm par pakde gaye phishing ka hissa.
6. **Data synthetic hai?** Links: asli (PhreshPhish, c4). Messages: asli public data **plus** LLM ke likhe mushkil misaalein; hum asli data ke test alag report karte hain.
7. **Model ghalat ho to?** User report → admin verify → head retrain gate ke peeche.
8. **User data bahar jata hai?** Nahi. Extension apne company server ko link, ~600 harf ka page summary aur message bhejta hai. Manager/admin ko personal info chhupa kar dikhti hai.
9. **Kitna tez?** 16–23 ms (warm), ~190 ms tak machine masroof ho to.
10. **Sab se badi kamzori?** Section 7 (compromised sites, look-alike genuine messages).
11. **Aap ne khud kya banaya?** Training pipeline, data cleaning, fusion rules, brand engine, attribution, retraining gate, aur poora product. Base encoders (gte-small, bge-small) open-source hain; hum ne unhe fine-tune kiya.
12. **Hard-coded kya hai?** Brand list, hosting list, Tranco top-100k, fusion caps, thresholds (data par fit karke file mein fix).
13. **Roman Urdu?** (Deck mein nahi hai, lekin poochhe to) haan, alag model hai. 1,000 Pakistani SMS (training mein kabhi nahi) par round 2: **96.3% scams pakde, 2.4% safe ghalat flag** (pehle 79% / 3.9%, same tareeqa). "Account hack" wale scams 26% se 97%. Kamzori: asli e-challan SMS (payment link ke saath) abhi bhi flag hote hain. English model aur Roman Urdu model alag hain, ek filter faisla karta hai kaun parhe.
15. **Research papers se behtar ho?** Link side par haan, paper ke apne benchmark par: PhreshPhish (Feb 2026) ke 975 sets par hamara 33M-parameter model sirf URL dekh kar paper ke best model (GTE-large, URL + HTML, ~10x bara) ke barabar hai sab se mushkil base rate par, aur baqi sab par aage; Gemini 2.5 Pro se 0.05% par 6 guna behtar. Message side par aisa koi public benchmark nahi jis par papers ne numbers diye hon, isliye hum seedha "behtar" nahi kehte; hum apni kamzori (AI rewriting: 98.9% se 80%) khud naap kar dikhate hain. Humne usay train se theek karne ki koshish ki (round 5) lekin genuine e-mail par false alarm barh gaye, to pehle se tay kiye gaye gate ne reject kiya; uski jagah bank/link-mismatch rule lagaya.
14. **Image model?** Sab se kamzor hissa (test AUC 0.88), alag hai aur deck ka hissa nahi.

---

## 10. Live demo par kya dikhayein (technical)

1. Dashboard mein **Scan** par ek phishing link paste karo → risk 96, BLOCK, wajah. Phir ek normal link (google.com) → SAFE. (Links ki list pehle di ja chuki hai.)
2. Message paste karo ("HBL account blocked, verify PIN...") → "Why?" dikhao: PIN/closed/now.
3. Admin ka **AI Models** page: models ka status aur open-source second opinion.
4. Incident → admin verify → "AI learns".

**Dhyan:** demo mein pehle dashboard ka login page extension ke saath na kholein (purana bug: extension use phishing samajh sakti hai), aur "Add User" ka button na dabayein (purana bug: departments reset ho sakte hain). Ye pichle recording ke dauran mile the.

---

## 11. Ahmed ke bolne ke liye (slide 6 aur 9, ~1 minute har ek)

**Slide 6 "Inside the AI":** "A message arrives on the left. Four checks run on the company's own server: the link, the page, the message, and any image. Each gives a score; we combine them into one risk of 96 out of 100, which is above our block line, so the page is blocked and we show why in plain words."

**Slide 9 "How the models decide":** "Take this link. The address model reads it by meaning and by letters: 0.93. The page model sees it asks for a PIN: 0.94. A brand check sees it pretends to be HBL. We combine them: 0.96. Above 0.60 we block. For a message, the model reads what it asks for, here a PIN and urgency: 0.91. Above 0.76 we block, and we show which words caused it. The numbers on the slide are illustrative, the models and thresholds are real."
