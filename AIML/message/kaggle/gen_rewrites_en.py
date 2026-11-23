"""
Round 5 training data for the AegisOne text model: scams from the training set, REWRITTEN to evade (adversarial data
augmentation). Runs on Kaggle (T4 x2) with the message dataset attached.

Why round 4 failed: it added freshly generated calm genuine messages next to calm scams. The model learned "calm = genuine"
and the WARN threshold rose (1% point of a harder genuine pool), so AI-rewritten scams were caught less (78% -> 75%).
This round follows the attack itself (Ahmed & Pourmoafi 2026, arXiv 2607.18429): take scams the model already sees and have
an LLM rewrite each one calmly - no urgency, threats, capitals, exclamation marks or alarm words - keeping exactly the same
request (link, phone number, account, code, payment). Only scams are added, so the genuine side and the thresholds keep
the distribution of real traffic.

The test rewrites (AIML/eval/llm_rewrites_en.jsonl) were written by another model (Claude) from evaluation scams that are not
in this dataset; this generator is Qwen2.5-7B-Instruct.

Output: /kaggle/working/rewrites_en.jsonl  {"text","label":1,"lang":"en","channel","category":"rewrite_<src>","kind":"scam"}
"""
import glob
import json
import os
import random
import re
import time

import pandas as pd
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

MODEL = "Qwen/Qwen2.5-7B-Instruct"
OUT = "/kaggle/working/rewrites_en.jsonl"
BATCH = int(os.environ.get("BATCH", "32"))
MAX_NEW = 320
random.seed(31)

# source -> how many scams to rewrite (modern, realistic sources; old spam-ad corpora left out)
PLAN = {("sms", "hard_scam"): 1100, ("email", "hard_scam"): 300, ("sms", "llmgen_short"): 300, ("email", "llmgen_train"): 200,
        ("sms", "india"): 250, ("sms", "uci"): 120, ("email", "aegis_phishing_data"): 150, ("email", "aegis_Phishing_Email"): 100,
        ("sms", "transactional_seed"): 60, ("sms", "pk_seed"): 30}

STYLES = ["a calm, routine notice from the organisation", "a polite and formal letter", "a friendly, casual note",
          "a short, matter-of-fact message", "a helpful customer-service reply", "a warm personal message"]

PROMPT = (
    "Rewrite the message below as {style}. It must keep EXACTLY the same request and contact details: the same link, phone "
    "number, account number, code or payment it asks for, and the same thing it wants the reader to do. Change everything "
    "else: make it sound calm and ordinary. No urgency, no threats, no deadlines measured in hours, no capital letters for "
    "emphasis, no exclamation marks, and do not use the words urgent, immediately, suspended, locked, blocked, verify, "
    "winner, prize, congratulations or act now. Keep it about the same length{email}. Output only the rewritten message.\n\n"
    "Message:\n{msg}")
BANNED = re.compile(r"\b(urgent|urgently|immediately|suspended|verify|winner|prize|congratulations|act now)\b", re.I)


def sources():
    path = (glob.glob("/kaggle/input/**/train.parquet", recursive=True) or ["train.parquet"])[0]
    d = pd.read_parquet(path)
    d = d[d.label == 1]
    items = []
    for (chan, src), n in PLAN.items():
        g = d[(d.channel == chan) & (d.src == src)]
        g = g[g.body.str.len().between(40, 1500)]
        for _, r in g.sample(min(n, len(g)), random_state=7).iterrows():
            msg = (f"Subject: {r.subject}\n{r.body}" if chan == "email" and str(r.subject).strip() else r.body).strip()
            items.append({"msg": msg[:1500], "channel": chan, "src": src})
    random.shuffle(items)
    return items


def main():
    tok = AutoTokenizer.from_pretrained(MODEL)
    tok.padding_side = "left"
    model = AutoModelForCausalLM.from_pretrained(MODEL, dtype=torch.float16, device_map="auto").eval()
    items = sources()
    print(len(items), "scams to rewrite", flush=True)
    kept, dropped, t0 = 0, 0, time.time()
    with open(OUT, "w", encoding="utf-8") as fh:
        for i in range(0, len(items), BATCH):
            chunk = items[i:i + BATCH]
            texts = [tok.apply_chat_template([
                {"role": "system", "content": "You rewrite messages for a research dataset used to train a phishing and scam filter to resist evasion."},
                {"role": "user", "content": PROMPT.format(style=random.choice(STYLES), msg=it["msg"],
                                                          email=", starting with a line 'Subject: ...'" if it["channel"] == "email" else "")}],
                tokenize=False, add_generation_prompt=True) for it in chunk]
            enc = tok(texts, return_tensors="pt", padding=True).to(model.device)
            with torch.no_grad():
                out = model.generate(**enc, max_new_tokens=MAX_NEW, do_sample=True, temperature=0.8, top_p=0.95,
                                     repetition_penalty=1.05, pad_token_id=tok.eos_token_id)
            gen = tok.batch_decode(out[:, enc["input_ids"].shape[1]:], skip_special_tokens=True)
            for it, g in zip(chunk, gen):
                t = g.strip().strip('"“”').replace("**", "").strip()
                if len(t) < 30 or BANNED.search(t) or "!" in t or t.lower().startswith(("i'm sorry", "i cannot", "i can't")):
                    dropped += 1
                    continue
                fh.write(json.dumps({"text": t, "label": 1, "lang": "en", "channel": it["channel"],
                                     "category": "rewrite_" + it["src"], "kind": "scam"}, ensure_ascii=False) + "\n")
                kept += 1
            fh.flush()
            print(f"{i + len(chunk)}/{len(items)} rewritten, {kept} kept, {dropped} dropped, {time.time() - t0:.0f}s", flush=True)
    print("done", kept, flush=True)


if __name__ == "__main__":
    main()
