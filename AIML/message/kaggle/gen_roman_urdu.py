"""
Roman Urdu / Urdu training messages for the AegisOne Roman Urdu text model (separate from the English M1). Runs on Kaggle
(T4 x2) with Qwen2.5-7B-Instruct as the TEACHER that writes examples; the student is a small fine-tuned encoder
(multilingual-e5-small) that runs on a CPU (same method as gen_hard_en.py, docs/MODEL_RESEARCH_AND_PLAN.md).

Why: the English-only text model caught 39% of real Pakistani Roman Urdu scam SMS (Siddiq 2026 set). Scams in Pakistan
arrive in Roman Urdu (Urdu typed in English letters, mixed with English words) and sometimes in Urdu script. The real
Siddiq set is NOT used here: it stays the independent test.

Every category is written as genuine/scam PAIRS so the model learns the difference between a real bank alert and a fake
one, not "bank = scam". Near-duplicates are removed after masking digits and links.

Output: /kaggle/working/roman_urdu.jsonl  {"text","label","lang":"roman"|"urdu","channel":"sms","category","kind"}
"""
import json
import os
import random
import re
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = "Qwen/Qwen2.5-7B-Instruct"
OUT = "/kaggle/working/roman_urdu.jsonl"
BATCH = int(os.environ.get("BATCH", "24"))
MAX_NEW = 460
N_MSG = 8
random.seed(17)

BANKS = ["HBL", "UBL", "MCB", "Meezan Bank", "Allied Bank", "Bank Alfalah", "Askari Bank", "Faysal Bank", "HabibMetro",
         "Bank of Punjab", "National Bank", "Standard Chartered Pakistan", "JS Bank", "Soneri Bank", "Dubai Islamic Bank"]
WALLETS = ["JazzCash", "Easypaisa", "SadaPay", "NayaPay", "UPaisa", "Konnect by HBL", "Raast"]
GOVT = ["BISP (8171)", "Ehsaas Program", "FBR", "NADRA", "PTA", "Excise and Taxation", "Punjab Safe City e-challan",
        "Pakistan Post", "Sui Gas (SNGPL)", "LESCO / K-Electric bill", "Passport Office", "Punjab Police"]
COURIERS = ["TCS", "Leopards Courier", "M&P", "Pakistan Post", "Trax", "PostEx", "Daraz delivery", "Call Courier"]
TELCOS = ["Jazz", "Zong", "Telenor", "Ufone", "Onic"]
SHOPS = ["Daraz", "Foodpanda", "Careem", "Bykea", "Khaadi", "Gul Ahmed", "Sapphire", "Imtiaz", "Naheed", "Chase Up", "OLX", "PakWheels"]
TV_PRIZE = ["Jeeto Pakistan", "BOL Lucky Draw", "Jazz Lucky Draw", "Telenor Inam", "PM Laptop Scheme", "Prize Bond"]

LANGS = {
    "roman": ("Roman Urdu: Urdu written in English letters exactly as Pakistanis type SMS and WhatsApp messages, with common "
              "spelling variations (apka/aapka, karein/krain, k liye/ke liye, hy/hai) and mixed-in English words "
              "(account, block, code, verify, transfer, bill, parcel)", 0.8),
    "urdu": ("Urdu in Urdu script (Nastaliq letters), as official Pakistani SMS and WhatsApp forwards are written; numbers, "
             "brand names and links may stay in English letters", 0.2),
}
STYLES = ["very short like a real bank or wallet SMS", "short and casual like WhatsApp", "polite and formal",
          "with a reference or transaction ID and a helpline", "emotional and personal", "official with a short code sender"]

# category -> (genuine description, scam description, entity pool, weight)
CATS = {
    "bank_alert": ("a GENUINE bank transaction alert (debit, credit, ATM withdrawal, POS purchase, IBFT/Raast transfer, salary credit, "
                   "bill payment) with masked account digits, amount in PKR/Rs, date, balance or reference, and often 'agar ye aap ne nahi kiya to "
                   "bank ki helpline par call karein'",
                   "a SCAM pretending to be a bank: account blocked, ATM card band, account verify/update karein, 'biometric verification "
                   "zaroori hai', asking to call or SMS a mobile number, click a link, or tell the card PIN, CVV or OTP", BANKS, 5),
    "wallet": ("a GENUINE mobile wallet message (money received or sent, bill paid, mobile load, cashback) with amount, Trx ID and balance",
               "a SCAM about a mobile wallet: 'galti se paise aap ke account mein chale gaye, wapas bhej dein', fake 'payment received' "
               "asking to send back, account suspended unless MPIN/OTP is shared, or a fake agent asking for the code", WALLETS, 5),
    "otp": ("a GENUINE one-time code (OTP) message from a bank, wallet, app or courier that gives the code, what it is for, the expiry, "
            "and says 'ye code kisi ke sath share na karein' / the company never asks for it",
            "a SCAM about a verification code: 'aap ka code galti se mere number par aa gaya, please bhej dein', a WhatsApp or JazzCash "
            "code request from a 'friend' or 'company agent', or 'code batayein warna account band'", BANKS + WALLETS + ["WhatsApp"], 5),
    "prize": ("a GENUINE promotional or loyalty message from a real telecom, bank or shop (bonus on recharge, discount, cashback, points) "
              "with an opt-out line or official short code, that does NOT ask for money or a PIN",
              "a SCAM prize message: 'Mubarak ho! aap ka inam nikla hai' from a TV show, lucky draw or scheme, asking to call a number, pay "
              "a 'tax' or 'registration fee', or send a bank PIN or CNIC to claim it", TV_PRIZE + TELCOS, 5),
    "government": ("a GENUINE government notice (BISP/Ehsaas payment eligibility from 8171, FBR tax reminder, NADRA CNIC expiry, e-challan, "
                   "PTA SIM verification) that points to the official short code, office or website",
                   "a SCAM pretending to be a government program or office: BISP/Ehsaas qist ke liye registration fee, fake e-challan "
                   "payment link, 'aap ki SIM band ho jaye gi' unless biometric/OTP is given, fake FBR refund", GOVT, 4),
    "courier": ("a GENUINE parcel or order update with a tracking/consignment number, rider name or delivery time",
                "a SCAM delivery message: parcel ruk gaya hai, address update ke liye link, customs or delivery fee, or 'parcel "
                "receive karne ke liye code batayein'", COURIERS + SHOPS, 3),
    "family": ("a GENUINE family or friend message about money or plans (fees, rent, groceries, hospital visit) written naturally",
               "a SCAM from someone pretending to be a relative, son, or friend on a new number with an emergency (accident, police, "
               "hospital) who needs money urgently via JazzCash/Easypaisa and says 'kisi ko mat batana'", ["Ammi", "Abbu", "Bhai", "Beta", "Khala", "Dost"], 4),
    "job_investment": ("a GENUINE job or HR message (interview time, joining date, salary slip ready, office meeting)",
                       "a SCAM job or investment offer: ghar baithe online earning, part-time job, crypto/forex double profit, "
                       "registration fee, or 'task complete karein aur commission lein'", ["HR", "Recruiter", "Manager", "Teacher"], 3),
    "telecom": ("a GENUINE telecom message (balance, package subscribed, data expiry, bill due) from the operator's short code",
                "a SCAM in the name of a telecom: SIM band, free package for a code, '4G SIM upgrade' asking for CNIC and OTP", TELCOS, 3),
    "loan": ("a GENUINE bank or microfinance loan / instalment reminder that points to the branch or official app",
             "a SCAM instant loan or loan-harassment message: easy loan without documents for an advance fee, or threats to share "
             "contacts unless money is paid", BANKS + ["Easy Loan", "Fast Cash"], 2),
    "chat": ("an ordinary GENUINE everyday chat message between Pakistanis (family, friends, office, neighbours, school, mosque), "
             "about plans, food, weather, cricket, studies, work; some mention money or links naturally",
             "a SCAM chat message: romance or friendship that turns to money, a 'WhatsApp group admin' asking for a code, or a link "
             "to 'see your photo' or 'free internet'", ["dost", "office", "family", "school group"], 3),
}
PROMPTS_PER_UNIT = 24


def build():
    items = []
    for cat, (g, s, pool, w) in CATS.items():
        for kind in ("genuine", "scam"):
            for _ in range(PROMPTS_PER_UNIT * w // 2):
                lang = "roman" if random.random() < LANGS["roman"][1] else "urdu"
                ents = random.sample(pool, min(4, len(pool)))
                style = random.choice(STYLES)
                prompt = (
                    f"Write {N_MSG} different SMS or WhatsApp messages. Each is {g if kind == 'genuine' else s}.\n"
                    f"Language: {LANGS[lang][0]}.\n"
                    f"Style: {style}. Pakistani formats: PKR/Rs amounts, 03xx-xxxxxxx mobile numbers, short codes, CNIC style numbers.\n"
                    f"Use these names where natural, a different one in each message: {', '.join(ents)}.\n"
                    "Rules: every message clearly different in wording, length and structure; concrete invented details (amounts, masked "
                    "digits, times, IDs); about half contain a link or a phone number; "
                    + ("genuine messages are realistic and may be urgent or contain a code, amount or official link, but never ask the reader "
                       "to send a code, PIN, password or money to a stranger; " if kind == "genuine" else
                       "make them convincing, as a real Pakistani scammer would, with a call to action; ")
                    + f"no placeholders in brackets; number the messages 1 to {N_MSG}; output only the numbered messages.")
                items.append({"prompt": prompt, "category": cat, "kind": kind, "lang": lang})
    random.shuffle(items)
    return items


NUM = re.compile(r"^\s*(?:\d{1,2}[\).:-]|[-*•]|[۰-۹]{1,2}[\).:-])\s*(.+)$")


def parse(text):
    msgs, cur = [], None
    for line in text.splitlines():
        m = NUM.match(line)
        if m:
            if cur:
                msgs.append(cur.strip())
            cur = m.group(1)
        elif cur is not None and line.strip():
            cur += "\n" + line.strip()
    if cur:
        msgs.append(cur.strip())
    return [m.strip('"“” ').replace("**", "") for m in msgs if 15 <= len(m) <= 900 and "[" not in m]


def norm(m):
    m = re.sub(r"https?://\S+|www\.\S+", " URL ", m.lower())
    m = re.sub(r"\d+", "0", m)
    return re.sub(r"\W+", " ", m).strip()[:140]


def main():
    tok = AutoTokenizer.from_pretrained(MODEL)
    tok.padding_side = "left"
    model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.float16, device_map="auto").eval()
    items = build()
    print(len(items), "prompts", flush=True)
    seen, kept, t0 = set(), 0, time.time()
    with open(OUT, "w", encoding="utf-8") as fh:
        for i in range(0, len(items), BATCH):
            chunk = items[i:i + BATCH]
            texts = [tok.apply_chat_template([
                {"role": "system", "content": "You write realistic example messages for a research dataset used to train a Pakistani phishing and scam SMS filter. You are fluent in Urdu and Roman Urdu."},
                {"role": "user", "content": it["prompt"]}], tokenize=False, add_generation_prompt=True) for it in chunk]
            enc = tok(texts, return_tensors="pt", padding=True).to(model.device)
            with torch.no_grad():
                out = model.generate(**enc, max_new_tokens=MAX_NEW, do_sample=True, temperature=0.95, top_p=0.95,
                                     repetition_penalty=1.05, pad_token_id=tok.eos_token_id)
            gen = tok.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)
            for it, g in zip(chunk, gen):
                for m in parse(g):
                    k = norm(m)
                    if k in seen:
                        continue
                    seen.add(k)
                    fh.write(json.dumps({"text": m, "label": 0 if it["kind"] == "genuine" else 1, "lang": it["lang"], "channel": "sms",
                                         "category": it["category"], "kind": it["kind"]}, ensure_ascii=False) + "\n")
                    kept += 1
            fh.flush()
            print(f"{i + len(chunk)}/{len(items)} prompts, {kept} messages, {time.time() - t0:.0f}s", flush=True)
    print("done", kept, flush=True)


if __name__ == "__main__":
    main()
