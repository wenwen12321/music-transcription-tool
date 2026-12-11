"""Core audio analysis.

Honest v1: tempo/key/chords come from librosa chroma analysis; genre is a
documented heuristic; piano transcription defaults to a chroma/spectral-peak
fallback unless Basic Pitch is installed (see transcribe_piano()).
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass

import librosa
import numpy as np
import pretty_midi
from scipy.signal import find_peaks

SR = 22050
MAX_ANALYZE_SECONDS = 180  # only analyse the first 3 minutes of a song
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Krumhansl-Schmuckler key profiles (major / minor)
KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

# Chord templates: pitch-class sets relative to root
CHORD_TYPES = {
    "": [0, 4, 7],          # major
    "m": [0, 3, 7],         # minor
    "7": [0, 4, 7, 10],     # dominant 7th
    "maj7": [0, 4, 7, 11],
    "m7": [0, 3, 7, 10],
    "sus4": [0, 5, 7],
    "dim": [0, 3, 6],
}


def midi_to_note(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


def freq_to_midi(freq: float) -> int:
    return int(round(69 + 12 * math.log2(freq / 440.0)))


@dataclass
class AnalysisResult:
    genre: dict
    key: str
    key_confidence: float
    bpm: float
    bpm_note: str
    chords: list
    piano_notes: list
    piano_method: str
    duration: float
    truncated: bool


def detect_key(chroma_mean: np.ndarray) -> tuple[str, float]:
    """Correlate mean chroma with Krumhansl-Schmuckler profiles."""
    best, best_corr = ("C 大調", 0.0), -2.0
    for shift in range(12):
        for profile, suffix in ((KS_MAJOR, "大調"), (KS_MINOR, "小調")):
            rotated = np.roll(profile, shift)
            corr = float(np.corrcoef(chroma_mean, rotated)[0, 1])
            if corr > best_corr:
                best_corr = corr
                best = (f"{NOTE_NAMES[shift]} {suffix}", corr)
    # confidence squashed into 0..1 for display; correlation itself is the signal
    confidence = max(0.0, min(1.0, (best_corr + 1) / 2))
    return best[0], round(confidence, 2)


def detect_chords(chroma: np.ndarray, times: np.ndarray) -> list:
    """Per-window chord match against templates, then merge repeats."""
    templates = {}
    for root in range(12):
        for suffix, intervals in CHORD_TYPES.items():
            vec = np.zeros(12)
            for iv in intervals:
                vec[(root + iv) % 12] = 1.0
            templates[(root, suffix)] = vec / np.linalg.norm(vec)
    # 1-second windows (chroma frames are ~0.046s at hop 1024 / 22050)
    hop = max(1, int(round(1.0 / (times[1] - times[0])))) if len(times) > 1 else 20
    raw = []
    for start in range(0, chroma.shape[1], hop):
        window = chroma[:, start:start + hop].mean(axis=1)
        n = np.linalg.norm(window)
        if n == 0:
            continue
        window = window / n
        best, best_sim = ("N", 0.0), -1.0
        for (root, suffix), tmpl in templates.items():
            sim = float(window @ tmpl)
            # penalise chords whose notes are mostly absent
            if sim > best_sim:
                best_sim, best = sim, (f"{NOTE_NAMES[root]}{suffix}", sim)
        if best_sim < 0.35:  # too weak to call a chord
            continue
        raw.append({"start": round(float(times[start]), 2), "chord": best[0]})
    # Smooth: a 1-second flicker between two chords is usually noise, so
    # replace each window's chord by the majority of its 3-window neighbourhood.
    smoothed = []
    for i, item in enumerate(raw):
        neighbourhood = [raw[j]["chord"] for j in (i - 1, i, i + 1)
                         if 0 <= j < len(raw)]
        smoothed.append({**item,
                         "chord": max(set(neighbourhood),
                                      key=neighbourhood.count)})
    raw = smoothed
    # merge consecutive duplicates, add end times
    merged = []
    for item in raw:
        if merged and merged[-1]["chord"] == item["chord"]:
            continue
        merged.append({**item, "end": item["start"] + 1.0})
    for i, item in enumerate(merged):
        item["end"] = round(merged[i + 1]["start"] if i + 1 < len(merged) else float(times[-1]), 2)
    return merged


def estimate_genre(y: np.ndarray, sr: int, bpm: float, chords: list,
                   centroid: float, zcr: float, rms: float) -> dict:
    """Transparent heuristic — NOT a trained classifier. Scores are rules
    over tempo / brightness / dynamics / chord variety, labelled as estimate."""
    n_chords = len({c["chord"] for c in chords})
    scores = {
        "流行": 0.0, "搖滾": 0.0, "電子 / 舞曲": 0.0, "爵士": 0.0,
        "古典": 0.0, "民謠 / 抒情": 0.0, "嘻哈": 0.0, "R&B": 0.0,
    }
    # tempo
    if 115 <= bpm <= 135:
        scores["流行"] += 2; scores["電子 / 舞曲"] += 2; scores["搖滾"] += 1
    if bpm >= 128:
        scores["電子 / 舞曲"] += 2
    if bpm < 90:
        scores["民謠 / 抒情"] += 2; scores["R&B"] += 1; scores["嘻哈"] += 1
    if 90 <= bpm < 115:
        scores["流行"] += 1; scores["搖滾"] += 1; scores["嘻哈"] += 1
    # brightness (spectral centroid)
    if centroid > 3000:
        scores["電子 / 舞曲"] += 2; scores["流行"] += 1
    elif centroid < 1800:
        scores["古典"] += 1; scores["民謠 / 抒情"] += 1; scores["爵士"] += 1
    # dynamics / roughness
    if rms > 0.12:
        scores["搖滾"] += 2; scores["電子 / 舞曲"] += 1
    if zcr > 0.08:
        scores["搖滾"] += 1; scores["嘻哈"] += 1
    # chord variety
    if n_chords >= 6:
        scores["爵士"] += 2; scores["流行"] += 1
    elif n_chords <= 3:
        scores["民謠 / 抒情"] += 1; scores["嘻哈"] += 1; scores["電子 / 舞曲"] += 1
    # solo / acoustic piano-like: dark, quiet, little percussive noise
    if centroid < 1800 and zcr < 0.06 and rms < 0.10:
        scores["古典"] += 3; scores["民謠 / 抒情"] += 1
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    top, top_score = ranked[0]
    second = ranked[1][1]
    total = sum(scores.values()) or 1
    confidence = round(top_score / total, 2) if top_score > 0 else 0.0
    # Tie-break: dark, quiet, solo-piano-like audio tied at the top is
    # most plausibly classical, not a coin flip.
    if top_score > 0 and top_score == second and centroid < 1800:
        tied = [k for k, v in scores.items() if v == top_score]
        if "古典" in tied:
            top = "古典"
    if top_score == 0 or (top_score - second) < 1 and top != "古典":
        return {"label": "不確定", "confidence": confidence,
                "note": "特徵不明顯，啟發式推估無法區分，僅供參考",
                "scores": {k: round(v, 1) for k, v in scores.items() if v > 0}}
    return {"label": top, "confidence": confidence,
            "note": "啟發式估計（速度 / 音色 / 和弦），非 AI 分類模型",
            "scores": {k: round(v, 1) for k, v in scores.items() if v > 0}}


def _fallback_piano_notes(y: np.ndarray, sr: int) -> list:
    """Chroma/spectral-peak fallback. Per 0.25s slice, take the strongest
    spectral peaks in 65-1000 Hz, map to MIDI, keep up to 3 notes.
    Clearly approximate: no source separation, no octave disambiguation."""
    stft = np.abs(librosa.stft(y, n_fft=4096))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=4096)
    times = librosa.frames_to_time(np.arange(stft.shape[1]), sr=sr)
    band = (freqs >= 65) & (freqs <= 1000)
    band_freqs = freqs[band]
    slice_len = 0.25
    notes, prev = [], []
    t = 0.0
    duration = float(len(y) / sr)
    while t < duration:
        idx = (times >= t) & (times < t + slice_len)
        if not idx.any():
            t += slice_len
            continue
        mag = np.log1p(stft[band][:, idx].mean(axis=1))
        peaks, props = find_peaks(mag, distance=4, prominence=0.15)
        if len(peaks) == 0:
            t += slice_len
            continue
        order = peaks[np.argsort(mag[peaks])[::-1]]
        chosen = []
        for p in order:
            midi = freq_to_midi(float(band_freqs[p]))
            if not (48 <= midi <= 84):
                continue
            if any(abs(midi - c) < 2 for c in chosen):  # avoid near-duplicates
                continue
            chosen.append(midi)
            if len(chosen) >= 3:
                break
        chosen = sorted(chosen)
        if chosen != prev:
            for midi in chosen:
                notes.append({
                    "start": round(t, 2), "end": round(min(t + slice_len, duration), 2),
                    "midi": midi, "note": midi_to_note(midi),
                    "velocity": 80,
                })
        prev = chosen
        t += slice_len
    return notes


def transcribe_piano(y: np.ndarray, sr: int) -> tuple[list, str]:
    """No wav file available, so Basic Pitch cannot run: use the fallback.
    The file-based path (transcribe_piano_from_file) is the one that tries
    Basic Pitch when it is installed."""
    return _fallback_piano_notes(y, sr), "chroma-fallback"


def transcribe_piano_from_file(wav_path: str, y: np.ndarray, sr: int) -> tuple[list, str]:
    """If basic-pitch is installed, run it on the wav file; else fallback."""
    try:
        from basic_pitch.inference import predict
        from basic_pitch import ICASSP_2022_MODEL_PATH
        model_output, _, _ = predict(wav_path, ICASSP_2022_MODEL_PATH)
        notes = []
        for start, end, pitch, _amp, _bend in model_output.note_events:
            midi = int(pitch)
            notes.append({
                "start": round(float(start), 2), "end": round(float(end), 2),
                "midi": midi, "note": midi_to_note(midi), "velocity": 80,
            })
        notes.sort(key=lambda n: (n["start"], n["midi"]))
        return notes, "basic-pitch"
    except ImportError:
        return _fallback_piano_notes(y, sr), "chroma-fallback"
    except Exception:
        # Model present but failed (e.g. OOM): fall back rather than crash.
        return _fallback_piano_notes(y, sr), "chroma-fallback"


def notes_to_midi_bytes(notes: list, duration: float) -> bytes:
    pm = pretty_midi.PrettyMIDI()
    inst = pretty_midi.Instrument(program=0, name="Piano")
    for n in notes:
        inst.notes.append(pretty_midi.Note(
            velocity=int(n.get("velocity", 80)),
            pitch=int(n["midi"]),
            start=float(n["start"]),
            end=max(float(n["end"]), float(n["start"]) + 0.05),
        ))
    pm.instruments.append(inst)
    buf = io.BytesIO()
    pm.write(buf)
    return buf.getvalue()


def analyze_audio(y: np.ndarray, sr: int, wav_path: str | None = None) -> AnalysisResult:
    duration_full = float(len(y) / sr)
    truncated = duration_full > MAX_ANALYZE_SECONDS
    if truncated:
        y = y[: int(MAX_ANALYZE_SECONDS * sr)]
    duration = float(len(y) / sr)

    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = round(float(np.atleast_1d(tempo)[0]), 1)
    # Beat trackers often report double tempo on slow, flowing pieces
    # (e.g. 144 instead of 72). Halve once when above 140 BPM.
    bpm_note = ""
    if bpm > 140:
        bpm = round(bpm / 2, 1)
        bpm_note = "原始偵測為兩倍速，已除以 2（慢板曲子常見的倍速誤差）"

    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr)
    key, key_conf = detect_key(chroma.mean(axis=1))
    chords = detect_chords(chroma, times)

    centroid = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr)))
    zcr = float(np.mean(librosa.feature.zero_crossing_rate(y)))
    rms = float(np.mean(librosa.feature.rms(y=y)))
    genre = estimate_genre(y, sr, bpm, chords, centroid, zcr, rms)

    if wav_path:
        piano_notes, method = transcribe_piano_from_file(wav_path, y, sr)
    else:
        piano_notes, method = transcribe_piano(y, sr)

    return AnalysisResult(
        genre=genre, key=key, key_confidence=key_conf,
        bpm=bpm, bpm_note=bpm_note, chords=chords, piano_notes=piano_notes,
        piano_method=method, duration=round(duration_full, 1), truncated=truncated,
    )


def load_audio(path: str) -> tuple[np.ndarray, int]:
    y, sr = librosa.load(path, sr=SR, mono=True)
    return y, sr
