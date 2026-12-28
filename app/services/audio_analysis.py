from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Callable

CHORD_RE = re.compile(r"(?<![A-Za-z])([A-G](?:#|b)?(?:m|min|maj|7|m7|sus2|sus4|add9)?)(?![A-Za-z])")


def chords_from_lyrics(lyrics: str) -> list[str]:
    found: list[str] = []
    for chord in CHORD_RE.findall(lyrics or ""):
        if chord not in found:
            found.append(chord)
    return found


def _estimate_key(chroma):
    import numpy as np

    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    scores = []
    for root in range(12):
        rotated = np.roll(chroma, -root)
        scores.append((float(np.corrcoef(rotated, major)[0, 1]), names[root]))
        scores.append((float(np.corrcoef(rotated, minor)[0, 1]), names[root] + "m"))
    best = max(scores, key=lambda item: item[0])
    return best[1], round(max(0.0, best[0]), 3)


def analyze_audio(
    path: Path,
    lyrics: str = "",
    progress_callback: Callable[[int], None] | None = None,
) -> dict:
    result = {
        "duration_seconds": 0.0,
        "sample_rate": 11025,
        "bpm": None,
        "key": None,
        "pitch_confidence": None,
        "chords_from_lyrics": chords_from_lyrics(lyrics),
        "engine": "ffmpeg-numpy-lightweight",
    }

    def report(value: int) -> None:
        if progress_callback:
            progress_callback(value)

    try:
        import numpy as np

        sr = 11025
        report(16)
        # Decode once to compact mono PCM. Avoid librosa's heavy import and
        # repeated decoder calls on small Render instances.
        decoded = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-threads", "1", "-i", str(path), "-t", "420", "-vn",
                "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            check=True,
        )
        report(20)
        y = np.frombuffer(decoded.stdout, dtype="<i2").astype(np.float32) / 32768.0
        if y.size < sr:
            raise ValueError("Audio is empty or shorter than one second.")

        duration = y.size / sr
        result["duration_seconds"] = round(duration, 2)
        window_size = 20 * sr
        hop_size = 2048
        n_fft = 4096
        chroma_total = np.zeros(12, dtype=np.float64)
        windows = max(1, int(np.ceil(y.size / window_size)))
        hann = np.hanning(n_fft).astype(np.float32)
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
        valid = (freqs >= 55.0) & (freqs <= 2000.0)
        midi = np.rint(69.0 + 12.0 * np.log2(np.maximum(freqs[valid], 1e-6) / 440.0)).astype(int)
        pitch_classes = midi % 12

        for index in range(windows):
            segment = y[index * window_size:(index + 1) * window_size]
            if segment.size < n_fft:
                report(20 + int(14 * (index + 1) / windows))
                continue
            frames = np.lib.stride_tricks.sliding_window_view(segment, n_fft)[::hop_size]
            if frames.shape[0] > 600:
                frames = frames[::int(np.ceil(frames.shape[0] / 600))]
            spectra = np.abs(np.fft.rfft(frames * hann, axis=1))[:, valid]
            energy = np.mean(spectra, axis=0)
            for pitch in range(12):
                chroma_total[pitch] += float(energy[pitch_classes == pitch].sum())
            report(20 + int(14 * (index + 1) / windows))

        if chroma_total.sum() > 0:
            key, confidence = _estimate_key(chroma_total / (chroma_total.sum() + 1e-9))
            result["key"] = key
            result["pitch_confidence"] = confidence

        # Lightweight beat estimate from quarter-second RMS changes.
        frame = int(sr * 0.25)
        usable = y[: (y.size // frame) * frame].reshape(-1, frame)
        if usable.shape[0] >= 12:
            rms = np.sqrt(np.mean(usable * usable, axis=1))
            onset = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
            onset = onset - onset.mean()
            corr = np.correlate(onset, onset, mode="full")[len(onset) - 1:]
            min_lag = max(1, int(60.0 / (180.0 * 0.25)))
            max_lag = min(len(corr) - 1, int(60.0 / (60.0 * 0.25)))
            if max_lag > min_lag:
                lag = min_lag + int(np.argmax(corr[min_lag:max_lag + 1]))
                result["bpm"] = round(60.0 / (lag * 0.25), 1)

        report(35)
    except subprocess.TimeoutExpired:
        result["warning"] = "Audio decoding took too long (120 seconds). Try a shorter MP3 or WAV file."
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace")[-500:] if exc.stderr else "Unknown FFmpeg error"
        result["warning"] = f"Audio decoding failed: {detail}"
    except Exception as exc:
        result["warning"] = f"Audio analysis unavailable: {type(exc).__name__}: {exc}"

    return result
