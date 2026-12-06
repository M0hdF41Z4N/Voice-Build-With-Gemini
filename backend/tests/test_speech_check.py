"""scripts/speech_check.py: noise is mixed at the asked SNR, and clean runs carry the request in silence."""
import importlib.util
import math
import struct
from pathlib import Path

spec = importlib.util.spec_from_file_location("speech_check", Path(__file__).parents[2] / "scripts" / "speech_check.py")
sc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sc)


def tone(seconds: float, hz: float, amp: int) -> bytes:
    n = int(seconds * sc.RATE)
    return struct.pack(f"<{n}h", *(int(amp * math.sin(2 * math.pi * hz * i / sc.RATE)) for i in range(n)))


def test_noise_mixed_at_snr(monkeypatch):
    speech, bed = tone(2, 440, 8_000), tone(sc.NOISE_S, 97, 3_000)
    monkeypatch.setattr(sc, "noise", lambda setting: bed)
    lead = int(sc.LEAD_S * sc.RATE) * 2
    audio = sc.stream_audio(speech, "branch", 10, seed=3)
    assert len(audio) == lead + len(speech) + sc.REPLY_TIMEOUT_S * sc.RATE * 2
    noise_rms = sc.audioop.rms(audio[:lead], 2)
    assert abs(20 * math.log10(sc.audioop.rms(speech, 2) / noise_rms) - 10) < 0.5

    clean = sc.stream_audio(speech, None, None, seed=3)
    assert clean[lead:lead + len(speech)] == speech and not any(clean[:lead]) and not any(clean[lead + len(speech):])
