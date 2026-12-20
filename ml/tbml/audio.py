"""Audio pipeline: decode, denoise, quality checks, cough segmentation, features."""

import io
from dataclasses import dataclass, field
from math import gcd

import numpy as np
import soundfile as sf
from scipy.fft import dct
from scipy.signal import istft, resample_poly, stft


class AudioDecodeError(ValueError):
    """Raised when bytes cannot be decoded as supported audio."""


@dataclass
class Segment:
    start_s: float
    end_s: float


@dataclass
class QualityResult:
    duration_s: float
    silence_ratio: float
    clipping_ratio: float
    noise_floor_db: float
    segments: list[Segment] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.reasons

    def as_dict(self) -> dict:
        return {
            "duration_s": round(self.duration_s, 2),
            "silence_ratio": round(self.silence_ratio, 3),
            "clipping_ratio": round(self.clipping_ratio, 4),
            "noise_floor_db": round(self.noise_floor_db, 1),
            "segments_detected": len(self.segments),
            "passed": self.passed,
            "reasons": self.reasons,
        }


def decode_audio(data: bytes, target_sr: int) -> np.ndarray:
    """Decode WAV/FLAC/OGG/MP3 bytes to mono float32 at `target_sr`."""
    try:
        samples, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    except Exception as exc:  # soundfile raises several error types
        raise AudioDecodeError("unsupported or corrupt audio") from exc
    if samples.size == 0:
        raise AudioDecodeError("audio contains no samples")
    mono = samples.mean(axis=1)
    if sr != target_sr:
        g = gcd(sr, target_sr)
        mono = resample_poly(mono, target_sr // g, sr // g).astype(np.float32)
    return mono


def frame_levels_db(x: np.ndarray, sr: int, frame_ms: int, hop_ms: int) -> tuple[np.ndarray, int]:
    """Per-frame RMS level in dBFS. Returns (levels, hop in samples)."""
    frame = int(sr * frame_ms / 1000)
    hop = int(sr * hop_ms / 1000)
    if len(x) < frame:
        x = np.pad(x, (0, frame - len(x)))
    n_frames = 1 + (len(x) - frame) // hop
    idx = np.arange(frame)[None, :] + hop * np.arange(n_frames)[:, None]
    rms = np.sqrt(np.mean(x[idx] ** 2, axis=1) + 1e-12)
    return 20 * np.log10(rms), hop


def denoise(x: np.ndarray, sr: int, cfg: dict) -> np.ndarray:
    """Spectral gating: subtract a noise profile estimated from the quietest frames."""
    n_fft = cfg["n_fft"]
    noverlap = n_fft // 2
    _, _, z = stft(x, fs=sr, nperseg=n_fft, noverlap=noverlap)
    mag = np.abs(z)
    frame_energy = mag.sum(axis=0)
    k = max(1, int(mag.shape[1] * cfg["noise_frames_percentile"] / 100))
    quiet = np.argsort(frame_energy)[:k]
    noise = mag[:, quiet].mean(axis=1, keepdims=True)
    gain = np.clip((mag - cfg["alpha"] * noise) / np.maximum(mag, 1e-10), cfg["gain_floor"], 1.0)
    _, y = istft(z * gain, fs=sr, nperseg=n_fft, noverlap=noverlap)
    y = y[: len(x)]
    if len(y) < len(x):
        y = np.pad(y, (0, len(x) - len(y)))
    return y.astype(np.float32)


def segment_coughs(levels_db: np.ndarray, hop_s: float, cfg: dict) -> list[Segment]:
    """Find cough-like bursts: frames well above the estimated noise floor, merged and length-filtered."""
    floor = np.percentile(levels_db, 10)
    active = levels_db > floor + cfg["snr_db"]
    padded = np.concatenate([[0], active.astype(np.int8), [0]])
    edges = np.diff(padded)
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)

    gap_frames = round(cfg["merge_gap_ms"] / 1000 / hop_s)
    merged: list[list[int]] = []
    for s, e in zip(starts, ends):
        if merged and s - merged[-1][1] <= gap_frames:
            merged[-1][1] = e
        else:
            merged.append([s, e])

    min_frames = cfg["min_segment_ms"] / 1000 / hop_s
    max_frames = cfg["max_segment_ms"] / 1000 / hop_s
    return [
        Segment(start_s=s * hop_s, end_s=e * hop_s)
        for s, e in merged
        if min_frames <= (e - s) <= max_frames
    ]


def check_quality(x: np.ndarray, sr: int, cfg: dict) -> QualityResult:
    """Quality checks on the raw (not denoised) signal (FR-6)."""
    q, a = cfg["quality"], cfg["audio"]
    levels, hop = frame_levels_db(x, sr, a["frame_ms"], a["hop_ms"])
    duration = len(x) / sr
    silence_ratio = float(np.mean(levels < q["silence_db"]))
    clipping_ratio = float(np.mean(np.abs(x) >= q["clip_level"]))
    noise_floor = float(np.percentile(levels, q["noise_floor_percentile"]))

    # Coughs are sparse, so most frames are background. Silence means near-absent signal,
    # not "no cough". Segments are detected on the denoised signal (see analyse_recording).
    result = QualityResult(
        duration_s=duration,
        silence_ratio=silence_ratio,
        clipping_ratio=clipping_ratio,
        noise_floor_db=noise_floor,
    )
    if duration < q["min_total_s"]:
        result.reasons.append("TOO_SHORT")
    if silence_ratio > q["max_silence_ratio"]:
        result.reasons.append("MOSTLY_SILENT")
    if clipping_ratio > q["max_clip_ratio"]:
        result.reasons.append("CLIPPED")
    if noise_floor > q["max_noise_floor_db"]:
        result.reasons.append("TOO_NOISY")
    return result


@dataclass
class RecordingAnalysis:
    quality: QualityResult
    segments: list[Segment]
    features: np.ndarray | None  # per-segment features, shape (n_segments, n_features)


def mel_filterbank(sr: int, n_fft: int, n_mels: int) -> np.ndarray:
    def hz_to_mel(f):
        return 2595 * np.log10(1 + f / 700)

    def mel_to_hz(m):
        return 700 * (10 ** (m / 2595) - 1)

    points = mel_to_hz(np.linspace(hz_to_mel(0), hz_to_mel(sr / 2), n_mels + 2))
    bins = np.floor((n_fft + 1) * points / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(n_mels):
        left, centre, right = bins[i], bins[i + 1], bins[i + 2]
        for j in range(left, centre):
            fb[i, j] = (j - left) / max(centre - left, 1)
        for j in range(centre, right):
            fb[i, j] = (right - j) / max(right - centre, 1)
    return fb


def segment_features(x: np.ndarray, sr: int, cfg: dict, fb: np.ndarray) -> np.ndarray:
    """MFCC mean/std plus log-Mel mean for one cough segment (90 values with defaults)."""
    n_fft = cfg["denoise"]["n_fft"]
    _, _, z = stft(x, fs=sr, nperseg=n_fft, noverlap=n_fft // 2)
    power = np.abs(z) ** 2
    logmel = np.log(fb @ power + 1e-10)
    mfcc = dct(logmel, type=2, axis=0, norm="ortho")[: cfg["features"]["n_mfcc"]]
    return np.concatenate([mfcc.mean(axis=1), mfcc.std(axis=1), logmel.mean(axis=1)])


def analyse_recording(data: bytes, cfg: dict) -> RecordingAnalysis:
    """Full per-recording analysis: decode, quality, denoise, segment, features."""
    sr = cfg["audio"]["target_sample_rate_hz"]
    raw = decode_audio(data, sr)
    quality = check_quality(raw, sr, cfg)

    clean = denoise(raw, sr, cfg["denoise"])
    levels, hop = frame_levels_db(clean, sr, cfg["audio"]["frame_ms"], cfg["audio"]["hop_ms"])
    segments = segment_coughs(levels, hop / sr, cfg["segmentation"])
    quality.segments = segments
    if not segments:
        quality.reasons.append("NO_COUGH_DETECTED")

    if not segments:
        return RecordingAnalysis(quality=quality, segments=[], features=None)

    fb = mel_filterbank(sr, cfg["denoise"]["n_fft"], cfg["features"]["n_mels"])
    rows = []
    for seg in segments:
        chunk = clean[int(seg.start_s * sr): int(seg.end_s * sr)]
        rows.append(segment_features(chunk, sr, cfg, fb))
    return RecordingAnalysis(quality=quality, segments=segments, features=np.vstack(rows))


def pool_segments(features: np.ndarray) -> np.ndarray:
    """Encounter-level audio vector: mean and std across all segments of all recordings."""
    return np.concatenate([features.mean(axis=0), features.std(axis=0)])
