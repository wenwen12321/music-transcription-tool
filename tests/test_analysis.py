"""Tests: run full analysis on the synthetic C-Am-F-G sample (120 BPM)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import analyze  # noqa: E402
from scripts.generate_sample import main as generate_sample  # noqa: E402


def test_sample_analysis(tmp_path):
    wav = generate_sample()
    y, sr = analyze.load_audio(wav)
    result = analyze.analyze_audio(y, sr, wav_path=wav)

    assert result.key == "C 大調", f"expected C major, got {result.key}"
    # BPM: beat tracker on a chord-per-2s synthetic signal should be ~120
    # (allow a factor-of-2 octave error, common in beat tracking)
    assert result.bpm in (60, 120) or 100 <= result.bpm <= 140, f"bpm={result.bpm}"
    found = {c["chord"] for c in result.chords}
    assert {"C", "Am", "F", "G"} & found, f"chords found: {found}"
    assert len(result.piano_notes) > 0
    assert result.piano_method == "chroma-fallback"
    midi = analyze.notes_to_midi_bytes(result.piano_notes, result.duration)
    assert midi[:4] == b"MThd", "MIDI header missing"


def test_genre_is_estimate():
    g = analyze.estimate_genre(
        y=__import__("numpy").zeros(22050), sr=22050, bpm=120,
        chords=[{"chord": "C"}], centroid=2000, zcr=0.05, rms=0.05)
    assert "label" in g and "confidence" in g and "note" in g
