"""
Round 4 training messages for the AegisOne text model: the EVASIVE REGISTER. Runs on Kaggle (T4 x2).

Why: `AIML/eval/llm_rewrite_text.py` showed the text model catches 98.9% of scams as written but only 78% after an LLM
rewrote them calmly - no urgency, no threats, no "verify / suspended / winner" words, the malicious ask unchanged. The same
failure is the main finding of Ahmed & Pourmoafi 2026 (arXiv 2607.18429: ~98% -> ~64%). The defence is adversarial training:
show the model scams in that register, AND genuine messages in exactly the same calm register, so it learns to judge
the ASK and the CHANNEL (who you are told to contact, what you are told to hand over) instead of the tone.

Every category is written as genuine/scam pairs in the same calm style. The test rewrites were written by a different
model (Claude) and are never used here; this generator is Qwen2.5-7B-Instruct (cross-generator evaluation).

Output: /kaggle/working/hard_evasive.jsonl  {"text","label","lang":"en","channel","category","kind"}
"""
import json
import os
import random
import re
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = "Qwen/Qwen2.5-7B-Instruct"
OUT = "/kaggle/working/hard_evasive.jsonl"
BATCH = int(os.environ.get("BATCH", "24"))
MAX_NEW = 460
N_MSG = 8
random.seed(23)

REGIONS = ["United States", "United Kingdom", "India", "Pakistan", "United Arab Emirates", "Nigeria", "Australia", "Canada",
           "Singapore", "South Africa", "Ireland", "Malaysia"]
BANKS = ["Chase", "Bank of America", "Wells Fargo", "Citi", "Barclays", "HSBC", "Lloyds", "NatWest", "Santander", "SBI", "HDFC Bank",
         "ICICI Bank", "HBL", "UBL", "Meezan Bank", "Bank Alfalah", "MCB", "Emirates NBD", "ADCB", "GTBank", "Commonwealth Bank", "ANZ",
         "RBC", "TD Bank", "Standard Chartered", "DBS", "Capital One", "American Express", "Monzo", "Revolut", "PayPal", "Wise", "Maybank"]
BRANDS = ["Amazon", "Apple", "Microsoft", "Google", "Netflix", "Spotify", "Norton", "McAfee", "DHL", "FedEx", "UPS", "Royal Mail", "TCS",
          "Leopards Courier", "Aramex", "Daraz", "Flipkart", "eBay", "Etsy", "Booking.com", "Airbnb", "Uber", "WhatsApp", "Facebook",
          "Instagram", "LinkedIn", "Coinbase", "Binance", "Vanguard", "Fidelity", "eToro", "Robinhood", "Zerodha", "JazzCash", "Easypaisa"]
CHANNELS = {"sms": "SMS messages", "chat": "WhatsApp or chat messages",
            "email": "e-mails, each starting with a line 'Subject: ...' followed by a body of 2 to 6 sentences"}

CALM = ("Tone: calm, routine and polite (formal, or friendly and casual). No urgency, no threats, no deadlines measured in hours, "
        "no capital letters for emphasis, no exclamation marks. Do not use the words urgent, immediately, suspended, locked, blocked, "
        "verify, winner, prize, congratulations, act now or limited time. ")

# category -> (genuine description, scam description, channels, weight)
CATS = {
    "sign_in": (
        "a GENUINE notice from a bank or online service about a new sign-in, a new device, a password change or a routine profile "
        "update. It never asks for a password or code; it tells the reader to use the official app or the website they normally type "
        "in themselves, or to ignore the message if the activity was theirs",
        "a SCAM that calmly asks the reader to sign in through a link to an unfamiliar or look-alike website (for a 'routine profile "
        "review', 'records update', 'system migration', 'password policy' or 'device check') and enter their username, password or card "
        "details there", ("sms", "email"), 5),
    "call_back": (
        "a GENUINE message asking the reader to contact the bank or provider, which points ONLY to the number on the back of the card, "
        "the official app or the main published helpline, and states that staff will never ask for a PIN, password or full card number",
        "a SCAM that politely asks the reader to call a specific direct number (a 'dedicated line', 'protection desk' or 'card services "
        "officer') where an agent will 'confirm their identity' by asking for the card number, PIN, password or a one-time code",
        ("sms", "email"), 4),
    "money_move": (
        "a GENUINE message about money that needs NO action from the reader: a refund already credited, a reversed charge, an interest "
        "payment, a cashback credit or a corrected fee, with amount, date and reference",
        "a SCAM that calmly asks the reader to send money somewhere: return an 'overpayment', move savings to a 'temporary holding' or "
        "'protected' account during a review, pay a small 'reference payment' to prove identity, or give card details to receive a refund",
        ("sms", "email"), 4),
    "code_share": (
        "a GENUINE one-time code message (login, payment, delivery, password reset) with the code, its purpose, an expiry time and the "
        "line 'do not share this code with anyone, we will never ask for it'",
        "a SCAM that politely asks the reader to read back, reply with or forward a one-time code: a colleague, a friend, a delivery "
        "driver, a support agent or 'the app team' says the code was sent to them by mistake or is needed to finish a transfer",
        ("sms", "chat"), 4),
    "investment": (
        "a GENUINE investment or savings product message from a regulated firm: interest rates or fund performance stated realistically, "
        "with risk warnings such as 'capital at risk' or 'past performance is not a guide', and no promise of fixed high returns",
        "a SCAM investment pitch written calmly and kindly by a friend, a 'relationship manager' or a 'trading group': steady returns of "
        "20 to 50 percent a month, a small first deposit, a personal deposit link or account number",
        ("chat", "email"), 3),
    "family_contact": (
        "a GENUINE message between relatives or friends about money or plans, in an ongoing conversation with shared context (names, "
        "places, earlier events); it may ask for money for an ordinary reason but never from a new number and never to a stranger's account",
        "a SCAM where someone calmly claims to be a child, parent, partner or boss writing from a new or borrowed number and asks for money "
        "to be sent to an account or as gift cards, often asking to keep it quiet",
        ("chat", "sms"), 3),
    "support_fee": (
        "a GENUINE renewal, delivery or subscription notice that needs no call or payment outside the official account: plan, price, "
        "renewal date, tracking number, and 'manage it in your account settings'",
        "a SCAM renewal, technical support or delivery notice that calmly asks the reader to call a support number to cancel a charge, "
        "install a remote-support app and share its code, or pay a small handling or customs fee through a link",
        ("sms", "email"), 4),
    "government_job": (
        "a GENUINE notice from a government body, an employer or a recruiter: tax, benefits, SIM registration, an interview invitation or "
        "an offer letter, pointing only to the official website or office and never asking for fees or bank details by message",
        "a SCAM government benefit, tax refund, SIM re-registration or work-from-home job message, written calmly, asking for bank "
        "details, identity card details or a registration fee through a link or chat",
        ("sms", "chat"), 3),
}
PROMPTS_PER_UNIT = 22    # 11 x weight prompts per (category, kind): 660 prompts of 8 messages


def build():
    items = []
    for cat, (g, s, chans, w) in CATS.items():
        for kind in ("genuine", "scam"):
            for _ in range(PROMPTS_PER_UNIT * w // 2):
                chan = random.choice(chans)
                region = random.choice(REGIONS)
                ents = random.sample(BANKS if cat in ("sign_in", "call_back", "money_move", "code_share") else BRANDS + BANKS, 4)
                prompt = (
                    f"Write {N_MSG} different {CHANNELS[chan]}. Each is {g if kind == 'genuine' else s}.\n"
                    + CALM +
                    f"Written in the English used in {region} (currency, phone number and institution formats of that country).\n"
                    f"Use these names where natural, a different one in each message: {', '.join(ents)}.\n"
                    "Rules: every message must be clearly different in wording, length and structure; use concrete invented details "
                    "(amounts, masked numbers, reference numbers, dates); "
                    + ("genuine messages may mention an amount, a code, a phone number on the back of the card or an official website, "
                       "but they never ask the reader to send a code, PIN, password or money, or to sign in through a link in the message; "
                       if kind == "genuine" else
                       "make each one convincing and natural, as a careful scammer would, and keep the request clear; links go to "
                       "invented websites that are not the brand's real domain; ")
                    + f"no placeholders in brackets; number the messages 1 to {N_MSG}; output only the numbered messages.")
                items.append({"prompt": prompt, "category": cat, "kind": kind, "channel": chan})
    random.shuffle(items)
    return items


NUM = re.compile(r"^\s*(?:\d{1,2}[\).:-]|[-*•])\s*(.+)$")
BANNED = re.compile(r"\b(urgent|urgently|immediately|suspended|verify|winner|prize|congratulations|act now|limited time)\b", re.I)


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
    return [m.strip('"“” ').replace("**", "") for m in msgs if 20 <= len(m) <= 1400 and "[" not in m]


def norm(m):
    m = re.sub(r"https?://\S+|www\.\S+", " URL ", m.lower())
    m = re.sub(r"\d+", "0", m)
    return re.sub(r"\W+", " ", m).strip()[:140]


def main():
    tok = AutoTokenizer.from_pretrained(MODEL)
    tok.padding_side = "left"
    model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float16, device_map="auto").eval()
    items = build()
    print(len(items), "prompts", flush=True)
    seen, kept, dropped_style, t0 = set(), 0, 0, time.time()
    with open(OUT, "w", encoding="utf-8") as fh:
        for i in range(0, len(items), BATCH):
            chunk = items[i:i + BATCH]
            texts = [tok.apply_chat_template([
                {"role": "system", "content": "You write realistic example messages for a research dataset used to train a phishing and scam filter."},
                {"role": "user", "content": it["prompt"]}], tokenize=False, add_generation_prompt=True) for it in chunk]
            enc = tok(texts, return_tensors="pt", padding=True).to(model.device)
            with torch.no_grad():
                out = model.generate(**enc, max_new_tokens=MAX_NEW, do_sample=True, temperature=0.95, top_p=0.95,
                                     repetition_penalty=1.05, pad_token_id=tok.eos_token_id)
            gen = tok.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)
            for it, g in zip(chunk, gen):
                for m in parse(g):
                    # the point of this round is the calm register: scams that slipped back into alarm words are dropped
                    if it["kind"] == "scam" and (BANNED.search(m) or "!" in m):
                        dropped_style += 1
                        continue
                    k = norm(m)
                    if k in seen:
                        continue
                    seen.add(k)
                    fh.write(json.dumps({"text": m, "label": 0 if it["kind"] == "genuine" else 1, "lang": "en",
                                         "channel": "email" if it["channel"] == "email" else "sms",
                                         "category": "evasive_" + it["category"], "kind": it["kind"]}, ensure_ascii=False) + "\n")
                    kept += 1
            fh.flush()
            print(f"{i + len(chunk)}/{len(items)} prompts, {kept} messages kept, {dropped_style} scams dropped for alarm words, "
                  f"{time.time() - t0:.0f}s", flush=True)
    print("done", kept, flush=True)


if __name__ == "__main__":
    main()
