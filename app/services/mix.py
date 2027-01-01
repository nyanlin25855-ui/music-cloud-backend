from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

from ..config import settings


def inspect_audio(path: Path) -> dict:
    """Decode a small mono preview and report measurable audio levels."""
    decoded = subprocess.run(
        [
            settings.ffmpeg_bin, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-i", str(path), "-vn", "-ac", "1", "-ar", "11025",
            "-f", "f32le", "pipe:1",
        ],
        check=True, capture_output=True, timeout=90,
    )
    samples = np.frombuffer(decoded.stdout, dtype="<f4")
    if samples.size == 0:
        raise RuntimeError(f"Audio output is empty: {path.name}")
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))
    peak = float(np.max(np.abs(samples)))
    duration = samples.size / 11025
    db = lambda value: round(20.0 * np.log10(max(value, 1e-9)), 1)
    return {
        "duration_seconds": round(duration, 2),
        "rms_dbfs": db(rms),
        "peak_dbfs": db(peak),
        "file_bytes": path.stat().st_size,
    }


def mix_vocal_and_instrument(
    vocal: Path,
    instrument_wav: Path,
    output: Path,
    instrument_gain: float = 0.40,
) -> Path:
    """Mix original vocal and backing with headroom; prevent limiter makeup gain."""
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.suffix.lower() == ".mp3":
        codec = ["-codec:a", "libmp3lame", "-b:a", "192k"]
    else:
        codec = ["-codec:a", "pcm_s16le", "-ar", "44100"]
    gain = max(0.0, min(1.0, float(instrument_gain)))
    cmd = [
        settings.ffmpeg_bin, "-nostdin", "-y",
        "-i", str(vocal), "-i", str(instrument_wav),
        "-filter_complex",
        "[0:a]aresample=44100,volume=0.82[v];"
        f"[1:a]aresample=44100,volume={gain * 0.82:.5f}[m];"
        "[v][m]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
        "alimiter=limit=0.50:level=false:attack=5:release=80,volume=0.80[out]",
        "-map", "[out]", *codec, str(output),
    ]
    try:
        subprocess.run(
            cmd, check=True, capture_output=True, text=True, timeout=180
        )
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "No FFmpeg diagnostic output").strip()
        raise RuntimeError(f"FFmpeg mix failed (exit {exc.returncode}): {detail[-1200:]}") from exc
    except subprocess.TimeoutExpired as exc:
        detail = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        raise RuntimeError(f"FFmpeg mix timed out after 180 seconds: {detail[-800:]}") from exc
    if not output.exists() or output.stat().st_size <= 44:
        raise RuntimeError(f"FFmpeg did not create a valid mixed file: {output.name}")
    return output
