"""Step 3c: Copyright-free procedural cinematic background score & SFX generator.

Synthesizes atmospheric documentary music & subtle transition whooshes using numpy + wave
so Instagram Reels have ZERO copyright claims and ZERO licensing cost.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100


def _write_wav(path: Path, samples: np.ndarray) -> Path:
    clipped = np.clip(samples, -0.98, 0.98)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return path


def generate_background_score(
    out_path: Path,
    duration_sec: float,
    transition_times: list[float] | None = None,
) -> Path:
    """Create a moody D-minor history/news documentary score with subtle pulse & whooshes."""
    total_samples = int(max(3.0, duration_sec) * SAMPLE_RATE)
    t = np.linspace(0.0, duration_sec, total_samples, endpoint=False, dtype=np.float32)

    # 1) Warm low D-minor cinematic drone chord (D2, A2, F3, C4)
    chord_freqs = [73.42, 110.00, 174.61, 261.63]
    weights = [0.40, 0.28, 0.16, 0.10]
    drone = np.zeros_like(t)
    for idx, (freq, w) in enumerate(zip(chord_freqs, weights)):
        lfo = 1.0 + 0.0025 * np.sin(2.0 * np.pi * (0.11 + idx * 0.05) * t)
        slow_swell = 0.72 + 0.28 * np.sin(2.0 * np.pi * (0.06 + idx * 0.025) * t + idx)
        drone += w * slow_swell * np.sin(2.0 * np.pi * freq * lfo * t)

    # 2) Subtle slow tension chord shift every 8 seconds (Bb1 / C2 / D2)
    bass_cycle = np.where((t % 16.0) < 8.0, 73.42, np.where((t % 16.0) < 12.0, 58.27, 65.41))
    phase = 2.0 * np.pi * np.cumsum(bass_cycle) / SAMPLE_RATE
    bass = 0.25 * np.sin(phase)

    # 3) Soft documentary heartbeat tick (120 BPM half-time = 1 beat/sec)
    tick_phase = t % 1.0
    tick_env = np.exp(-tick_phase * 28.0) * (tick_phase < 0.2)
    tick = 0.14 * tick_env * np.sin(2.0 * np.pi * 88.0 * tick_phase)

    # 4) Subtle crisp high clock tick on off-beats (adds news urgency)
    rng = np.random.default_rng(42)
    hat_phase = (t + 0.5) % 1.0
    hat_env = np.exp(-hat_phase * 70.0) * (hat_phase < 0.08)
    hat = 0.03 * hat_env * rng.standard_normal(total_samples).astype(np.float32)

    mix = 0.55 * (drone + bass + tick + hat)

    # 5) Opening bass impact hit (hook grabber)
    hit_len = min(total_samples, int(1.1 * SAMPLE_RATE))
    ht = np.linspace(0.0, hit_len / SAMPLE_RATE, hit_len, dtype=np.float32)
    hit_freq = 120.0 * np.exp(-ht * 3.8) + 38.0
    hit_phase = 2.0 * np.pi * np.cumsum(hit_freq) / SAMPLE_RATE
    hit = 0.45 * np.exp(-ht * 4.2) * np.sin(hit_phase)
    mix[:hit_len] += hit

    # 6) Subtle soft whoosh SFX on every scene cut
    if transition_times:
        whoosh_len = int(0.32 * SAMPLE_RATE)
        wt = np.linspace(-1.0, 1.0, whoosh_len, dtype=np.float32)
        env = np.exp(-(wt * wt) * 4.2)
        raw_noise = rng.standard_normal(whoosh_len).astype(np.float32)
        # Simple low-pass smoothing for silky airy whoosh
        kernel = np.ones(18, dtype=np.float32) / 18.0
        smooth_noise = np.convolve(raw_noise, kernel, mode="same") * env * 0.28
        for ts in transition_times:
            center = int(ts * SAMPLE_RATE)
            s0 = max(0, center - whoosh_len // 2)
            s1 = min(total_samples, s0 + whoosh_len)
            seg_len = s1 - s0
            if seg_len > 0:
                mix[s0:s1] += smooth_noise[:seg_len]

    # Fade in (0.6s) and fade out (1.4s)
    fi = min(total_samples, int(0.6 * SAMPLE_RATE))
    fo = min(total_samples, int(1.4 * SAMPLE_RATE))
    mix[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    mix[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)

    return _write_wav(out_path, mix)
