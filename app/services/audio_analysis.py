from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

CHORD_RE = re.compile(r"(?<![A-Za-z])([A-G](?:#|b)?(?:m|min|maj|7|m7|sus2|sus4|add9)?)(?![A-Za-z])")


def chords_from_lyrics(lyrics: str) -> list[str]:
    found: list[str] = []
    for chord in CHORD_RE.findall(lyrics or ""):
        if chord not in found:
            found.append(chord)
    return found


def analyze_audio(
    path: Path,
    lyrics: str = "",
    progress_callback: Callable[[int], None] | None = None,
) -> dict:
    result = {
        "duration_seconds": 0.0,
        "sample_rate": None,
        "bpm": None,
        "key": None,
        "pitch_confidence": None,
        "chords_from_lyrics": chords_from_lyrics(lyrics),
        "engine": "metadata-only",
    }
    try:
        import librosa
        import numpy as np

        sr = 11025
        if progress_callback:
            progress_callback(16)

        # Decode the source file only once. Reopening an MP3/M4A for every
        # analysis window caused long stalls on small cloud instances.
        with tempfile.TemporaryDirectory(prefix="melodymate-") as temp_dir:
            decoded = Path(temp_dir) / "decoded.wav"
            subprocess.run(
                [
                    "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-y", "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr),
                    "-c:a", "pcm_s16le", str(decoded),
                ],
                capture_output=True,
                text=True,
                timeout=180,
                check=True,
            )
            y, _ = librosa.load(decoded, sr=sr, mono=True)
        
        if len(y) == 0:
            raise ValueError("The uploaded audio contains no readable sound.")

        duration = len(y) / sr
        total = min(duration, 420.0)
        y = y[: int(total * sr)]
        result["duration_seconds"] = round(total, 3)
        result["sample_rate"] = sr

        window_seconds = 20
        starts = list(range(0, max(int(total) - window_seconds + 1, 1), window_seconds))
        if not starts:
            starts = [0]

        profiles = []
        bpm_values = []
        for index, start in enumerate(starts):
            segment = y[int(start * sr):int(min(start + window_seconds, total) * sr)]
            if len(segment) >= sr * 2:
                chroma = librosa.feature.chroma_stft(
                    y=segment, sr=sr, n_fft=2048, hop_length=1024
                )
                profiles.append(chroma.mean(axis=1))

                if len(bpm_values) < 3 and (
                    index == 0 or start >= total * 0.45
                ):
                    tempo, _ = librosa.beat.beat_track(y=segment, sr=sr)
                    bpm_values.append(
                        float(tempo[0] if hasattr(tempo, "__len__") else tempo)
                    )

            if progress_callback:
                progress_callback(16 + int(19 * (index + 1) / len(starts)))

        if profiles:
            profile = np.mean(np.stack(profiles), axis=0)
            names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
            major = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
            scores = [
                sum(profile[p] * major[(p - root) % 12] for p in range(12))
                for root in range(12)
            ]
            root = max(range(12), key=lambda i: scores[i])
            result["key"] = names[root]
            result["pitch_confidence"] = round(
                float(max(profile) / (sum(profile) + 1e-9)), 3
            )

        if bpm_values:
            result["bpm"] = round(float(np.median(bpm_values)), 1)

        result["engine"] = "ffmpeg-single-decode-librosa-windowed-chroma"
    except Exception as exc:
        result["warning"] = f"Audio analysis unavailable: {exc}"

    return result
