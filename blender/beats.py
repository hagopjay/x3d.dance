"""Find the beat in a song: tempo, phase and the beat times (numpy only, so it runs inside Blender).

    python3 blender/beats.py music/song.wav          # prints tempo, first beat, confidence

Spectral flux onsets at 100 Hz; tempo from the onset envelope's autocorrelation (70-180 BPM, a mild preference near
110 so half and double tempo lose to the felt one); phase by the grid that collects the most onset strength. The
x3d.dance lab's AudioWorklet listener is the other instrument for the same song (docs/FINDINGS.md).
"""
from __future__ import annotations

import json
import math
import sys
import wave

import numpy as np

HOP_S = 0.01
WINDOW = 2048


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        rate, n, ch, width = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    data = np.frombuffer(raw, dtype={1: np.int8, 2: np.int16, 4: np.int32}[width]).astype(np.float32)
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data / (np.abs(data).max() or 1.0), rate


def onset_envelope(samples, rate):
    hop, size = int(rate * 0.01), WINDOW
    frames = 1 + max(0, (len(samples) - size) // hop)
    window = np.hanning(size).astype(np.float32)
    spec = np.empty((frames, size // 2 + 1), dtype=np.float32)
    for i in range(frames):
        chunk = samples[i * hop:i * hop + size]
        if len(chunk) < size:
            chunk = np.pad(chunk, (0, size - len(chunk)))
        spec[i] = np.abs(np.fft.rfft(chunk * window))
    logspec = np.log1p(100.0 * spec)
    flux = np.maximum(np.diff(logspec, axis=0), 0.0).sum(axis=1)
    flux = np.concatenate([[0.0], flux])
    flux -= np.convolve(flux, np.ones(31) / 31, mode="same")           # remove the slow loudness swell
    return np.maximum(flux, 0.0)


def tempo(env, lo=70.0, hi=180.0, prefer=110.0):
    env = env - env.mean()
    ac = np.correlate(env, env, mode="full")[len(env) - 1:]
    best, best_score = None, -1.0
    for bpm in np.arange(lo, hi, 0.05):
        lag = 60.0 / bpm / HOP_S
        i = int(lag)
        frac = lag - i
        if i + 1 >= len(ac):
            continue
        value = ac[i] * (1 - frac) + ac[i + 1] * frac
        # a beat that also lines up at two and four beats is a real beat
        for k in (2, 4):
            j = lag * k
            if int(j) + 1 < len(ac):
                value += 0.5 * (ac[int(j)] * (1 - (j - int(j))) + ac[int(j) + 1] * (j - int(j)))
        weight = math.exp(-0.5 * (math.log2(bpm / prefer) / 0.9) ** 2)
        if value * weight > best_score:
            best, best_score = float(bpm), value * weight
    return best


def phase(env, bpm):
    period = 60.0 / bpm / HOP_S
    scores = []
    for offset in np.arange(0, period, 0.25):
        idx = (offset + period * np.arange(int(len(env) / period))).astype(int)
        idx = idx[idx < len(env)]
        scores.append((env[idx].sum(), offset))
    strength, offset = max(scores)
    mean = np.mean([s for s, _ in scores]) or 1.0
    return offset * HOP_S, float(strength / mean)


def refine(env, bpm, span=1.5):
    """Tempo and phase together: the grid (bpm within +-span, any offset) that lands on the most onset strength.
    Autocorrelation alone leans low; fitting the grid itself does not."""
    best = (-1.0, bpm, 0.0)
    for b in np.arange(bpm - span, bpm + span, 0.02):
        period = 60.0 / b / HOP_S
        n = int(len(env) / period)
        grid = period * np.arange(n)
        for offset in np.arange(0, period, 0.5):
            idx = (offset + grid).astype(int)
            idx = idx[idx < len(env)]
            s = env[idx].sum()
            if s > best[0]:
                best = (s, float(b), offset * HOP_S)
    return best[1], best[2]


def regress(env, bpm, first_frames):
    """Beat times by least squares: the onset peak nearest each grid beat (parabolic sub-frame position, only peaks
    clearly above the envelope's median), then the line t = a + b k through them. Returns (bpm, first frame, n)."""
    period = 60.0 / bpm / HOP_S
    floor = np.median(env) + 2 * env.std() * 0.25
    ks, ts = [], []
    for k in range(int((len(env) - first_frames) / period) + 1):
        c = first_frames + k * period
        lo, hi = int(max(0, c - period * 0.3)), int(min(len(env) - 1, c + period * 0.3))
        if hi - lo < 3:
            continue
        i = lo + int(np.argmax(env[lo:hi]))
        if env[i] < floor or i in (0, len(env) - 1):
            continue
        a, b, c2 = env[i - 1], env[i], env[i + 1]
        den = a - 2 * b + c2
        ks.append(k)
        ts.append(i + (0.5 * (a - c2) / den if den != 0 else 0.0))
    if len(ks) < 8:
        return bpm, first_frames, len(ks)
    slope, intercept = np.polyfit(np.array(ks, float), np.array(ts, float), 1)
    return 60.0 / (slope * HOP_S), intercept, len(ks)


# Calibrated on synthetic click tracks (92.5 to 140 BPM): where the flux peak sits relative to the click onset.
# Above this the beat is real: 16 white and pink noise tracks gave 1.88 to 2.89, Dancing Queen 5.58, click tracks 15-19.
CONFIDENT = 4.0
LATENCY_S = -0.028      # measured: mean -28.1 ms on the five tracks of tests/test_beats.py, spread 4.2 ms


def analyse(path):
    global HOP_S
    samples, rate = read_wav(path)
    HOP_S = int(rate * 0.01) / rate        # the hop is a whole number of samples: 220 at 22.05 kHz is 9.977 ms, not 10
    env = onset_envelope(samples, rate)
    bpm = tempo(env)
    bpm, _ = refine(env, bpm)
    first, confidence = phase(env, bpm)
    bpm, first_frame, used = regress(env, bpm, first / HOP_S)
    first = first_frame * HOP_S + WINDOW / 2 / rate - LATENCY_S   # a frame is stamped at its window's start
    first %= 60.0 / bpm
    duration = len(samples) / rate
    beats = [round(float(first + k * 60.0 / bpm), 4) for k in range(int((duration - first) * bpm / 60.0) + 1)]
    return {"file": str(path).split("/")[-1], "seconds": round(duration, 2), "bpm": round(float(bpm), 2),
            "first_beat_s": round(float(first), 3), "phase_confidence": round(confidence, 2),
            "confident": bool(confidence >= CONFIDENT), "beats_fitted": used,
            "beats": beats}


if __name__ == "__main__":
    result = analyse(sys.argv[1])
    print(json.dumps({k: v for k, v in result.items() if k != "beats"}), f"{len(result['beats'])} beats")
