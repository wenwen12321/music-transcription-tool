"""Generate a synthetic test sample: C - Am - F - G at 120 BPM.

Each chord lasts 2 seconds (4 beats at 120 BPM), 2 bars = 16 seconds.
Piano-like tone: fundamental + harmonics with exponential decay, plus a
simple bass root note. This is a synthetic signal, not a real song.
"""
import os

import numpy as np
from scipy.io import wavfile

SR = 22050
CHORDS = {
    "C": [60, 64, 67],
    "Am": [57, 60, 64],
    "F": [53, 57, 60],
    "G": [55, 59, 62],
}
BPM = 120
CHORD_SECONDS = 2.0  # one chord per 2s


def midi_freq(midi: int) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def tone(freq: float, dur: float, sr: int = SR) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    env = np.exp(-2.5 * t)
    sig = (np.sin(2 * np.pi * freq * t)
           + 0.4 * np.sin(2 * np.pi * freq * 2 * t)
           + 0.15 * np.sin(2 * np.pi * freq * 3 * t))
    return sig * env


def main() -> str:
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "sample", "sample.wav")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    audio = np.zeros(int(16 * SR))
    seq = ["C", "Am", "F", "G"] * 2
    for i, name in enumerate(seq):
        start = int(i * CHORD_SECONDS * SR)
        for midi in CHORDS[name]:
            sig = tone(midi_freq(midi), CHORD_SECONDS)
            audio[start:start + len(sig)] += 0.25 * sig
        # bass root, one octave down
        root = CHORDS[name][0] - 12
        sig = tone(midi_freq(root), CHORD_SECONDS)
        audio[start:start + len(sig)] += 0.3 * sig
    # Soft beat click every 0.5s (120 BPM) so the beat tracker has onsets:
    # sustained chords alone have no beats to track.
    rng = np.random.default_rng(0)
    click = (rng.standard_normal(int(0.05 * SR))
             * np.exp(-np.arange(int(0.05 * SR)) / (0.01 * SR)))
    for b in range(32):
        start = int(b * 0.5 * SR)
        audio[start:start + len(click)] += 0.15 * click
    audio = audio / np.max(np.abs(audio)) * 0.8
    wavfile.write(out, SR, (audio * 32767).astype(np.int16))
    print(f"wrote {out} ({len(audio) / SR:.0f}s, 120 BPM, C-Am-F-G)")
    return out


if __name__ == "__main__":
    main()
