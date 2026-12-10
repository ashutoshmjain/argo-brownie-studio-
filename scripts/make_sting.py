"""Generate the Brownie Studio instrumental sting deterministically.

A 5.5-second warm major-add9 arpeggio with a soft pad, synthesized from
sine harmonics - no samples, no vocals, no external assets. The sting is
baked into chapter audio before Mosaic/Manim so the graphics cover it.
"""

from __future__ import annotations

import math
import struct
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 24000
DURATION = 5.5

# C major add9 arpeggio over a low C/G foundation.
NOTES = [
    # (start_s, freq_hz, gain, decay_tau_s)
    (0.00, 130.81, 0.30, 2.2),   # C3 bass
    (0.00, 261.63, 0.22, 2.6),   # C4
    (0.35, 329.63, 0.22, 2.4),   # E4
    (0.70, 392.00, 0.22, 2.2),   # G4
    (1.05, 493.88, 0.18, 2.0),   # B4
    (1.40, 587.33, 0.18, 1.9),   # D5
    (1.75, 783.99, 0.10, 1.6),   # G5 shimmer
]
HARMONICS = [(1, 1.0), (2, 0.35), (3, 0.12), (4, 0.04)]


def render() -> bytes:
    frames = int(SAMPLE_RATE * DURATION)
    samples = [0.0] * frames
    for start, freq, gain, tau in NOTES:
        offset = int(start * SAMPLE_RATE)
        for i in range(offset, frames):
            t = (i - offset) / SAMPLE_RATE
            attack = min(1.0, t / 0.01)
            envelope = attack * math.exp(-t / tau)
            value = sum(
                amp * math.sin(2 * math.pi * freq * mult * t)
                for mult, amp in HARMONICS
            )
            samples[i] += gain * envelope * value
    # Gentle overall fade-out over the last second.
    fade_start = int((DURATION - 1.0) * SAMPLE_RATE)
    for i in range(fade_start, frames):
        samples[i] *= (frames - i) / (frames - fade_start)
    peak = max(abs(s) for s in samples) or 1.0
    scale = 0.5 / peak  # peak at about -6 dBFS
    return b"".join(
        struct.pack("<h", int(max(-1.0, min(1.0, s * scale)) * 32767))
        for s in samples
    )


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("assets/sting-instrumental.wav")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(render())
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
