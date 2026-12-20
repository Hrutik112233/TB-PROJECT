"""Synthetic audio helpers. These are test fixtures only, not clinical data."""

import io

import numpy as np
import soundfile as sf


def wav_bytes(x: np.ndarray, sr: int = 16000) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, x.astype(np.float32), sr, format="WAV", subtype="PCM_16")
    return buf.getvalue()


def cough_like(seconds: float = 6.0, sr: int = 16000, n_bursts: int = 3, seed: int = 0) -> np.ndarray:
    """Low-level background noise with short tone bursts standing in for coughs."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.001, int(seconds * sr)).astype(np.float32)
    t = np.arange(int(0.4 * sr)) / sr
    burst = (0.3 * np.sin(2 * np.pi * 300 * t) * np.hanning(len(t))).astype(np.float32)
    slots = np.linspace(0.5, seconds - 1.0, n_bursts)
    for s in slots:
        start = int(s * sr)
        x[start: start + len(burst)] += burst
    return x
