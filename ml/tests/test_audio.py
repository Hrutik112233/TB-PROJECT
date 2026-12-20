import numpy as np
import pytest

from helpers import cough_like, wav_bytes
from tbml import audio
from tbml.config import load_config

CFG = load_config()
SR = CFG["audio"]["target_sample_rate_hz"]


def test_clean_cough_recording_passes_and_finds_segments():
    analysis = audio.analyse_recording(wav_bytes(cough_like(n_bursts=3)), CFG)
    assert analysis.quality.passed, analysis.quality.reasons
    assert len(analysis.segments) >= 2
    assert analysis.features is not None
    assert analysis.features.shape[1] == 2 * CFG["features"]["n_mfcc"] + CFG["features"]["n_mels"]


def test_silence_is_flagged():
    analysis = audio.analyse_recording(wav_bytes(np.zeros(6 * SR, dtype=np.float32)), CFG)
    assert "MOSTLY_SILENT" in analysis.quality.reasons
    assert "NO_COUGH_DETECTED" in analysis.quality.reasons
    assert analysis.features is None


def test_too_short_is_flagged():
    analysis = audio.analyse_recording(wav_bytes(cough_like(seconds=1.5)), CFG)
    assert "TOO_SHORT" in analysis.quality.reasons


def test_clipping_is_flagged():
    square = np.sign(np.sin(2 * np.pi * 200 * np.arange(6 * SR) / SR)).astype(np.float32)
    analysis = audio.analyse_recording(wav_bytes(square), CFG)
    assert "CLIPPED" in analysis.quality.reasons


def test_loud_constant_noise_is_flagged_as_noisy():
    rng = np.random.default_rng(1)
    loud = (0.5 * rng.standard_normal(6 * SR)).clip(-0.95, 0.95).astype(np.float32)
    analysis = audio.analyse_recording(wav_bytes(loud), CFG)
    assert "TOO_NOISY" in analysis.quality.reasons


def test_corrupt_bytes_raise_decode_error():
    with pytest.raises(audio.AudioDecodeError):
        audio.analyse_recording(b"not audio at all", CFG)


def test_resampling_preserves_duration():
    x44 = cough_like(seconds=4.0, sr=44100)
    decoded = audio.decode_audio(wav_bytes(x44, sr=44100), SR)
    assert abs(len(decoded) / SR - 4.0) < 0.01


def test_segments_respect_min_and_max_length():
    levels = np.full(1000, -60.0)
    levels[100:105] = -10.0  # 50 ms burst: shorter than min_segment_ms
    levels[300:500] = -10.0  # 2 s burst: longer than max_segment_ms
    levels[700:730] = -10.0  # 300 ms burst: kept
    segs = audio.segment_coughs(levels, 0.01, CFG["segmentation"])
    assert len(segs) == 1
    assert abs(segs[0].start_s - 7.0) < 1e-6
