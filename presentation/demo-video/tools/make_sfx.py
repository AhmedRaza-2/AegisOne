"""Synthesise every sound effect and the music bed for the demo video (no downloads, no licences).

Output: remotion/public/sfx/*.wav  (44.1 kHz, 16-bit stereo)
Run:    python make_sfx.py
"""
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, sosfilt

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "remotion" / "public" / "sfx"
OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)


# ───────────────────────── helpers ─────────────────────────
def t_(sec):
    return np.arange(int(sec * SR)) / SR


def ex(sec, tau):
    return np.exp(-t_(sec) / tau)


def lp(x, fc, order=2):
    return sosfilt(butter(order, fc, "low", fs=SR, output="sos"), x)


def hp(x, fc, order=2):
    return sosfilt(butter(order, fc, "high", fs=SR, output="sos"), x)


def bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, hi], "band", fs=SR, output="sos"), x)


def stereo(x):
    return np.stack([x, x], axis=1) if x.ndim == 1 else x


def pad_to(x, n):
    return np.pad(x, (0, max(0, n - len(x))))[:n]


def reverb(x, sec=1.4, wet=0.25, tone=5000):
    n = int(sec * SR)
    ir = rng.standard_normal((n, 2)) * np.exp(-np.arange(n) / (0.28 * SR))[:, None]
    ir = lp(ir.T, tone).T
    xs = stereo(x)
    wetsig = np.stack([fftconvolve(xs[:, c], ir[:, c])[: len(xs) + n] for c in range(2)], axis=1)
    out = np.zeros_like(wetsig)
    out[: len(xs)] += xs
    wetsig /= max(1e-9, np.abs(wetsig).max())
    out += wetsig * wet * max(1e-9, np.abs(xs).max())
    return out


def fade_out(x, sec=0.02):
    n = int(sec * SR)
    x = x.copy()
    x[-n:] *= np.linspace(1, 0, n)[:, None] if x.ndim == 2 else np.linspace(1, 0, n)
    return x


def save(name, x, peak=0.9):
    x = stereo(x)
    x = x - x.mean(axis=0)
    m = np.abs(x).max()
    if m > 0:
        x = x / m * peak
    wavfile.write(OUT / f"{name}.wav", SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    print(f"  {name}.wav  {len(x) / SR:.2f}s")


def sweep_noise(sec, f0, f1, q_lo=0.6, env=None, seed=0):
    """Band-passed noise whose centre frequency glides f0 -> f1 (the classic 'whoosh')."""
    r = np.random.default_rng(seed)
    n = int(sec * SR)
    out = np.zeros((n, 2))
    blk = 256
    for c in range(2):
        noise = r.standard_normal(n)
        zi = None
        for i in range(0, n, blk):
            k = i / n
            fc = f0 * (f1 / f0) ** k
            lo, hi = fc / (1 + q_lo), min(fc * (1 + q_lo), SR / 2 - 100)
            sos = butter(2, [lo, hi], "band", fs=SR, output="sos")
            if zi is None:
                zi = np.zeros((sos.shape[0], 2))
            seg, zi = sosfilt(sos, noise[i : i + blk], zi=zi)
            out[i : i + blk, c] = seg
    k = np.linspace(0, 1, n)
    e = env(k) if env else np.sin(np.pi * k) ** 2
    pan = np.linspace(-0.5, 0.5, n)
    out[:, 0] *= e * (1 - 0.5 * pan)
    out[:, 1] *= e * (1 + 0.5 * pan)
    return out


def bell(freqs, taus, amps, sec):
    t = t_(sec)
    x = np.zeros_like(t)
    for f, tau, a in zip(freqs, taus, amps):
        x += a * np.sin(2 * np.pi * f * t) * np.exp(-t / tau)
    x *= np.minimum(1, t / 0.002)
    return x


# ───────────────────────── effects ─────────────────────────
def click():
    t = t_(0.14)
    tick = hp(rng.standard_normal(len(t)), 2500) * np.exp(-t / 0.0025) * 0.7
    body = np.sin(2 * np.pi * 1250 * t) * np.exp(-t / 0.011) * 0.45 + np.sin(2 * np.pi * 2500 * t) * np.exp(-t / 0.006) * 0.2
    thock = np.sin(2 * np.pi * 170 * t) * np.exp(-t / 0.02) * 0.55
    return tick + body + thock


def key(seed):
    r = np.random.default_rng(seed)
    t = t_(0.09)
    f = r.uniform(140, 230)
    n = bp(r.standard_normal(len(t)), 1800, 6500) * np.exp(-t / 0.0035)
    body = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.014)
    return n * 0.8 + body * 0.7


def typing_loop(sec=2.0):
    """Natural-sounding burst of key strokes, loopable (silence at both ends)."""
    n = int(sec * SR)
    out = np.zeros((n, 2))
    keys = [key(s) for s in range(6)]
    pos = 0.04
    while pos < sec - 0.12:
        k = keys[int(rng.integers(0, len(keys)))] * rng.uniform(0.55, 1.0)
        i = int(pos * SR)
        pan = rng.uniform(-0.25, 0.25)
        seg = k[: n - i]
        out[i : i + len(seg), 0] += seg * (1 - pan)
        out[i : i + len(seg), 1] += seg * (1 + pan)
        pos += rng.uniform(0.04, 0.085) + (0.14 if rng.random() < 0.08 else 0)
    return out


def pop():
    t = t_(0.18)
    f = 520 + 380 * (1 - np.exp(-t / 0.02))
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) * np.minimum(1, t / 0.003) * np.exp(-t / 0.05) + 0.25 * np.sin(2 * ph) * np.exp(-t / 0.03)
    return x


def blip():
    t = t_(0.12)
    return np.sin(2 * np.pi * 1500 * t) * np.exp(-t / 0.025) * np.minimum(1, t / 0.002) + 0.3 * np.sin(2 * np.pi * 3000 * t) * np.exp(-t / 0.012)


def ding():
    return bell([1568, 2349, 3136, 784], [0.42, 0.26, 0.14, 0.5], [1, 0.45, 0.2, 0.3], 1.2)


def chime_up():
    sec = 1.3
    x = np.zeros(int(sec * SR))
    for i, f in enumerate([1046.5, 1318.5, 1568.0, 2093.0]):
        b = bell([f, f * 2.0, f * 3.0], [0.4, 0.2, 0.1], [1, 0.35, 0.12], 1.0)
        s = int(i * 0.075 * SR)
        x[s : s + len(b)] += b[: len(x) - s]
    return reverb(x, 0.9, 0.2)


def alert():
    """Urgent two-tone warning with a low thump: 'something bad was caught'."""
    sec = 0.95
    t = t_(sec)
    x = np.zeros_like(t)
    for start, f in [(0.0, 880), (0.2, 660), (0.4, 880), (0.6, 660)]:
        i = int(start * SR)
        tt = t_(0.18)
        tone = (np.sign(np.sin(2 * np.pi * f * tt)) * 0.5 + np.sin(2 * np.pi * f * tt) * 0.5) * np.exp(-tt / 0.1) * np.minimum(1, tt / 0.004)
        x[i : i + len(tone)] += lp(tone, 3200)
    thump = np.sin(2 * np.pi * (60 + 90 * np.exp(-t / 0.05)) * t) * np.exp(-t / 0.18)
    return reverb(x * 0.7 + thump * 0.9, 0.7, 0.15)


def impact():
    sec = 2.2
    t = t_(sec)
    f = 42 + 80 * np.exp(-t / 0.06)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.55)
    hit = lp(rng.standard_normal(len(t)), 5000) * np.exp(-t / 0.09) * 0.8
    shimmer = hp(rng.standard_normal(len(t)), 5000) * np.exp(-t / 0.5) * 0.12
    return reverb(boom + hit + shimmer, 1.6, 0.35)


def riser(sec=1.2):
    x = sweep_noise(sec, 180, 7500, q_lo=0.8, env=lambda k: k ** 2.2, seed=3)
    t = t_(sec)
    tone = np.sin(2 * np.pi * np.cumsum(180 + 1500 * (t / sec) ** 2) / SR) * (t / sec) ** 2.5 * 0.25
    return x * 1.0 + stereo(tone)


def thud():
    t = t_(0.6)
    f = 52 + 70 * np.exp(-t / 0.04)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.16)
    crack = lp(rng.standard_normal(len(t)), 3500) * np.exp(-t / 0.02) * 0.7
    return body + crack


def shimmer():
    """Soft sparkle used when the logo resolves."""
    sec = 1.6
    x = np.zeros(int(sec * SR))
    for i, f in enumerate([2093, 2637, 3136, 3951, 4186]):
        b = bell([f], [0.3], [1], 0.9) * 0.5
        s = int((i * 0.05) * SR)
        x[s : s + len(b)] += b[: len(x) - s]
    return reverb(x, 1.2, 0.35)


# ───────────────────────── music ─────────────────────────
def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def saw_pad(freq, sec, voices=3):
    t = t_(sec)
    x = np.zeros_like(t)
    for d in np.linspace(-7, 7, voices):
        f = freq * 2 ** (d / 1200)
        for k in range(1, 9):
            x += np.sin(2 * np.pi * f * k * t + rng.uniform(0, 6.28)) / k
    return x / voices


def music(total=50.1, bpm=100):
    beat = 60 / bpm
    n = int(total * SR)
    L = np.zeros((n, 2))
    kick_env = np.ones(n)
    drop = 1.13  # the "AegisOne stops it" beat in the hook
    bars = [(60, 67, 64), (55, 62, 59), (57, 64, 60), (53, 60, 57)]  # C, G, Am, F chord roots (low), 5ths, 3rds
    chord_notes = [(48, 52, 55), (43, 47, 50), (45, 48, 52), (41, 45, 48)]  # pad voicings (C, G, Am, F)
    bar = 4 * beat

    # kick (4 on the floor, soft) + off-beat hats; recorded into kick_env for sidechain ducking
    kicks = []
    t0 = drop
    k = 0
    while t0 < total - 2.4:
        kicks.append(t0)
        t0 += beat
        k += 1
    kt = t_(0.32)
    kick = np.sin(2 * np.pi * np.cumsum(45 + 110 * np.exp(-kt / 0.035)) / SR) * np.exp(-kt / 0.11)
    hat = hp(rng.standard_normal(int(0.09 * SR)), 7500) * np.exp(-t_(0.09) / 0.018)
    for kt0 in kicks:
        i = int(kt0 * SR)
        L[i : i + len(kick)] += (kick * 0.55)[: n - i, None]
        duck = 1 - 0.55 * np.exp(-np.arange(int(0.35 * SR)) / (0.1 * SR))
        kick_env[i : i + len(duck)] = np.minimum(kick_env[i : i + len(duck)], duck[: n - i])
        h = int((kt0 + beat / 2) * SR)
        if h + len(hat) < n:
            L[h : h + len(hat)] += (hat * 0.12)[:, None]

    mel = np.zeros((n, 2))
    # pad: one chord per bar
    bar_i = 0
    t0 = drop
    while t0 < total - 1.5:
        notes = chord_notes[bar_i % 4]
        sec = bar + 0.5
        pad = sum(saw_pad(midi(m), sec) for m in notes) + sum(saw_pad(midi(m + 12), sec, 2) for m in notes[:2]) * 0.6
        pad = lp(pad, 1800 + 800 * np.sin(bar_i)) * np.minimum(1, t_(sec) / 0.35) * np.minimum(1, (sec - t_(sec)) / 0.5)
        i = int(t0 * SR)
        mel[i : i + len(pad), 0] += pad[: n - i] * 0.075
        mel[i : i + len(pad), 1] += np.roll(pad, 50)[: n - i] * 0.075
        # bass: root on beat 1 and the "and" of beat 2
        root = notes[0] - 12
        for off in (0, 2.5):
            tt = t_(0.55)
            b = np.sin(2 * np.pi * midi(root) * tt) * np.exp(-tt / 0.28) + 0.25 * np.sin(2 * np.pi * midi(root) * 2 * tt) * np.exp(-tt / 0.15)
            j = int((t0 + off * beat) * SR)
            if j + len(b) < n:
                mel[j : j + len(b)] += (b * 0.34)[:, None]
        # pluck arp, 8th notes
        arp = [notes[1] + 12, notes[2] + 12, notes[1] + 24, notes[2] + 12]
        for s in range(8):
            m = arp[s % 4] + (12 if s % 8 == 7 else 0)
            tt = t_(0.34)
            p = (np.sin(2 * np.pi * midi(m) * tt) + 0.4 * np.sin(2 * np.pi * midi(m) * 2 * tt) * np.exp(-tt / 0.08)) * np.exp(-tt / 0.13) * np.minimum(1, tt / 0.002)
            j = int((t0 + s * beat / 2) * SR)
            if j + len(p) < n:
                pan = -0.3 if s % 2 == 0 else 0.3
                mel[j : j + len(p), 0] += p * 0.09 * (1 - pan)
                mel[j : j + len(p), 1] += p * 0.09 * (1 + pan)
        t0 += bar
        bar_i += 1

    # echo on the plucks/pads, then sidechain duck
    echo = np.zeros_like(mel)
    d = int(beat * 0.75 * SR)
    echo[d:] += mel[:-d] * 0.28
    mel = (mel + echo) * kick_env[:, None]
    L += mel

    # intro tension: dark low pad + riser into the drop
    i0 = int(drop * SR)
    tt = t_(drop + 0.1)
    drone = (np.sin(2 * np.pi * midi(36) * tt) + 0.5 * np.sin(2 * np.pi * midi(43) * tt)) * np.minimum(1, tt / 0.4) * 0.25
    L[: len(drone)] += drone[:, None]
    rs = riser(drop)
    L[: len(rs)] += rs[:, None].reshape(len(rs), 2) * 0.55 if rs.ndim == 1 else rs * 0.55
    # closing: last chord rings out, everything fades
    end = int((total - 2.4) * SR)
    fin = 1.0
    L[end:] *= np.linspace(1, 0.0, n - end)[:, None] ** 1.5
    fadein = np.minimum(1, t_(total) / 0.4)
    L *= fadein[:, None]
    L = reverb(L, 1.8, 0.14)[:n]
    L = np.tanh(L * 1.4) / np.tanh(1.4)
    return L


if __name__ == "__main__":
    print("writing", OUT)
    save("click", click(), 0.9)
    for i in range(3):
        save(f"key{i}", key(i), 0.8)
    save("typing", typing_loop(2.0), 0.85)
    save("whoosh_in", sweep_noise(0.9, 220, 4200, env=lambda k: np.sin(np.pi * k ** 0.8) ** 2, seed=1), 0.9)
    save("whoosh_out", sweep_noise(0.9, 4200, 220, env=lambda k: np.sin(np.pi * k ** 1.3) ** 2, seed=2), 0.9)
    save("pop", pop(), 0.8)
    save("blip", blip(), 0.8)
    save("ding", ding(), 0.8)
    save("chime", chime_up(), 0.85)
    save("alert", alert(), 0.9)
    save("impact", impact(), 0.95)
    save("riser", riser(1.2), 0.85)
    save("thud", thud(), 0.9)
    save("shimmer", shimmer(), 0.8)
    m = music()
    save("music", m, 0.7)
