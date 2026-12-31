from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable

import numpy as np

CHORD_RE = re.compile(r"(?<![A-Za-z])([A-G](?:#|b)?(?:m|min|maj|7|m7|sus2|sus4|add9)?)(?![A-Za-z])")
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def chords_from_lyrics(lyrics: str) -> list[str]:
    found: list[str] = []
    for chord in CHORD_RE.findall(lyrics or ""):
        if chord not in found:
            found.append(chord)
    return found


def _estimate_key(chroma: np.ndarray) -> tuple[str | None, float]:
    major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    scores: list[tuple[float, str]] = []
    for root in range(12):
        rotated = np.roll(chroma, -root)
        for profile, suffix in ((major, ""), (minor, "m")):
            corr = float(np.corrcoef(rotated, profile)[0, 1])
            if np.isfinite(corr):
                scores.append((corr, NOTE_NAMES[root] + suffix))
    if not scores:
        return None, 0.0
    score, key = max(scores, key=lambda item: item[0])
    return key, round(max(0.0, score), 3)


def _estimate_chord(chroma: np.ndarray) -> tuple[str, float]:
    """Estimate a bar-level chord from its pitch-class energy, not a fixed loop."""
    total = float(chroma.sum())
    if total <= 1e-8:
        return "N", 0.0
    profile = chroma / total
    ranked: list[tuple[float, str]] = []
    for root in range(12):
        for intervals, suffix in (((0, 4, 7), ""), ((0, 3, 7), "m")):
            score = float(sum(profile[(root + interval) % 12] for interval in intervals))
            ranked.append((score, NOTE_NAMES[root] + suffix))
    ranked.sort(reverse=True)
    best, chord = ranked[0]
    confidence = (best - ranked[1][0]) / max(best, 1e-8)
    return chord, round(float(confidence), 3)


def _tempo_from_rms(y: np.ndarray, sr: int) -> float | None:
    # 50 ms energy frames retain enough timing resolution for faster songs.
    frame = int(sr * 0.05)
    usable = y[: (y.size // frame) * frame]
    if usable.size < frame * 40:
        return None
    blocks = usable.reshape(-1, frame)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    novelty = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    novelty -= novelty.mean()
    if np.std(novelty) < 1e-6:
        return None
    # Autocorrelation over plausible quarter-note intervals (60–180 BPM).
    corr = np.correlate(novelty, novelty, mode="full")[len(novelty) - 1:]
    lo = max(1, int(round(60.0 / (180.0 * 0.05))))
    hi = min(len(corr) - 1, int(round(60.0 / (60.0 * 0.05))))
    if hi <= lo:
        return None
    lag = lo + int(np.argmax(corr[lo:hi + 1]))
    bpm = 60.0 / (lag * 0.05)
    # Half/double-time ambiguity is real; retain the measured beat estimate.
    return round(float(bpm), 1)


def analyze_audio(
    path: Path,
    lyrics: str = "",
    progress_callback: Callable[[int], None] | None = None,
) -> dict:
    result = {
        "duration_seconds": 0.0,
        "sample_rate": 22050,
        "bpm": None,
        "key": None,
        "pitch_confidence": None,
        "chords_from_lyrics": chords_from_lyrics(lyrics),
        "chord_by_bar": [],
        "chord_confidence_by_bar": [],
        "engine": "numpy-bar-chroma-v2",
    }

    def report(value: int) -> None:
        if progress_callback:
            progress_callback(value)

    try:
        sr = 22050
        report(16)
        decoded = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-threads", "1", "-i", str(path), "-t", "420", "-vn",
                "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=150,
            check=True,
        )
        y = np.frombuffer(decoded.stdout, dtype="<i2").astype(np.float32) / 32768.0
        if y.size < sr:
            raise ValueError("Audio is empty or shorter than one second.")
        duration = y.size / sr
        result["duration_seconds"] = round(duration, 2)
        report(20)

        bpm = _tempo_from_rms(y, sr)
        result["bpm"] = bpm
        # Use 4/4 bars based on measured tempo; use 80 BPM only as a fallback.
        bar_seconds = 240.0 / (bpm or 80.0)
        result["bar_seconds"] = round(bar_seconds, 4)

        # Compute pitch-class energy in short overlapping windows, then pool it
        # into musical bars. This allows the chord estimate to change with the song.
        n_fft = 4096
        hop = 1024
        hann = np.hanning(n_fft).astype(np.float32)
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
        valid = (freqs >= 65.0) & (freqs <= 1800.0)
        midi = np.rint(69.0 + 12.0 * np.log2(np.maximum(freqs[valid], 1e-6) / 440.0)).astype(int)
        pitch_classes = midi % 12
        frame_count = 1 + max(0, (y.size - n_fft) // hop)
        chroma_frames = np.zeros((frame_count, 12), dtype=np.float32)
        # Bound memory/CPU on the Render free instance.
        for start_index in range(frame_count):
            start = start_index * hop
            frame = y[start:start + n_fft]
            if frame.size < n_fft:
                break
            spectrum = np.abs(np.fft.rfft(frame * hann))[valid]
            for pitch in range(12):
                chroma_frames[start_index, pitch] = float(spectrum[pitch_classes == pitch].sum())
            if start_index % 500 == 0:
                report(min(33, 20 + int(13 * start_index / max(1, frame_count))))

        global_chroma = chroma_frames.sum(axis=0)
        if global_chroma.sum() > 0:
            key, confidence = _estimate_key(global_chroma / global_chroma.sum())
            result["key"] = key
            result["pitch_confidence"] = confidence

        frame_seconds = hop / sr
        bars = max(1, int(np.ceil(duration / bar_seconds)))
        chord_by_bar: list[str] = []
        confidence_by_bar: list[float] = []
        for bar_index in range(bars):
            left = int((bar_index * bar_seconds) / frame_seconds)
            right = max(left + 1, int(((bar_index + 1) * bar_seconds) / frame_seconds))
            segment = chroma_frames[left:min(right, frame_count)]
            if segment.size == 0:
                chord, confidence = "N", 0.0
            else:
                chord, confidence = _estimate_chord(segment.sum(axis=0))
            chord_by_bar.append(chord)
            confidence_by_bar.append(confidence)

        result["chord_by_bar"] = chord_by_bar
        result["chord_confidence_by_bar"] = confidence_by_bar
        report(35)
    except subprocess.TimeoutExpired:
        result["warning"] = "Audio decoding took too long (150 seconds). Try a shorter MP3 or WAV file."
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace")[-500:] if exc.stderr else "Unknown FFmpeg error"
        result["warning"] = f"Audio decoding failed: {detail}"
    except Exception as exc:
        result["warning"] = f"Audio analysis unavailable: {type(exc).__name__}: {exc}"

    return result
