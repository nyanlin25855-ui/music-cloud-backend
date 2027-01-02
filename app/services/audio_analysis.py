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
    values = np.asarray(chroma, dtype=np.float64)
    values = values / max(float(values.sum()), 1e-12)
    scores: list[tuple[float, str]] = []
    for root in range(12):
        rotated = np.roll(values, -root)
        for profile, suffix in ((major, ""), (minor, "m")):
            corr = float(np.corrcoef(rotated, profile)[0, 1])
            if np.isfinite(corr):
                scores.append((corr, NOTE_NAMES[root] + suffix))
    if not scores:
        return None, 0.0
    scores.sort(reverse=True)
    return scores[0][1], round(max(0.0, scores[0][0]), 3)


def _estimate_chord(
    chroma: np.ndarray,
    melody_pitch_classes: list[int] | None = None,
) -> tuple[str, float]:
    """Estimate a triad from harmonic chroma, informed by sung melody notes."""
    values = np.asarray(chroma, dtype=np.float64)
    total = float(values.sum())
    if total <= 1e-8:
        return "N", 0.0
    profile = values / total
    melody = {int(value) % 12 for value in (melody_pitch_classes or [])}
    ranked: list[tuple[float, str]] = []
    for root in range(12):
        for intervals, suffix in (((0, 4, 7), ""), ((0, 3, 7), "m")):
            tones = {(root + interval) % 12 for interval in intervals}
            in_score = sum(float(profile[pitch]) for pitch in tones) / 3.0
            out_score = sum(float(profile[pitch]) for pitch in range(12) if pitch not in tones) / 9.0
            score = in_score - 0.35 * out_score
            if melody:
                melody_fit = len(melody & tones) / len(melody)
                melody_out = len(melody - tones) / len(melody)
                score += 0.16 * (melody_fit - 0.45 * melody_out)
            ranked.append((score, NOTE_NAMES[root] + suffix))
    ranked.sort(reverse=True)
    best, chord = ranked[0]
    second = ranked[1][0]
    confidence = max(0.0, (best - second) / max(abs(best), 1e-8))
    return chord, round(float(confidence), 3)


def _tempo_from_rms(y: np.ndarray, sr: int) -> tuple[float | None, float]:
    """Estimate tempo from short-time energy novelty; report periodicity confidence."""
    frame = int(sr * 0.05)
    usable = y[: (y.size // frame) * frame]
    if usable.size < frame * 40:
        return None, 0.0
    blocks = usable.reshape(-1, frame)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    novelty = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    novelty -= novelty.mean()
    if np.std(novelty) < 1e-6:
        return None, 0.0
    fft_size = 1 << (2 * len(novelty) - 1).bit_length()
    spectrum = np.fft.rfft(novelty, n=fft_size)
    corr = np.fft.irfft(spectrum * np.conjugate(spectrum), n=fft_size)[:len(novelty)]
    lo = max(1, int(round(60.0 / (180.0 * 0.05))))
    hi = min(len(corr) - 1, int(round(60.0 / (60.0 * 0.05))))
    if hi <= lo:
        return None, 0.0
    local = corr[lo:hi + 1]
    lag = lo + int(np.argmax(local))
    peak = float(corr[lag])
    baseline = float(np.mean(local)) if local.size else 0.0
    confidence = max(0.0, min(1.0, (peak - baseline) / max(abs(peak), 1e-8)))
    bpm = 60.0 / (lag * 0.05)
    return round(float(bpm), 1), round(confidence, 3)


def analyze_audio(
    path: Path,
    lyrics: str = "",
    progress_callback: Callable[[int], None] | None = None,
) -> dict:
    result = {
        "duration_seconds": 0.0,
        "sample_rate": 22050,
        "bpm": None,
        "beat_confidence": 0.0,
        "key": None,
        "pitch_confidence": None,
        "chords_from_lyrics": chords_from_lyrics(lyrics),
        "chord_by_bar": [],
        "chord_confidence_by_bar": [],
        "chord_detected_bars": 0,
        "melody_note_by_bar": [],
        "melody_pitch_classes_by_bar": [],
        "melody_confidence_by_bar": [],
        "melody_engine": "spectral-peak-memory-light-v2",
        "engine": "numpy-log-chroma-v4+spectral-melody",
    }

    def report(value: int) -> None:
        if progress_callback:
            progress_callback(value)

    try:
        sr = 22050
        report(16)
        # Advance immediately so the UI does not appear frozen while FFmpeg decodes.
        report(17)
        decoded = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-threads", "1", "-i", str(path), "-t", "420", "-vn",
                "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=300,
            check=True,
        )
        report(18)
        y = np.frombuffer(decoded.stdout, dtype="<i2").astype(np.float32) / 32768.0
        if y.size < sr:
            raise ValueError("Audio is empty or shorter than one second.")
        duration = y.size / sr
        result["duration_seconds"] = round(duration, 2)
        report(20)

        bpm, beat_confidence = _tempo_from_rms(y, sr)
        result["bpm"] = bpm
        result["beat_confidence"] = beat_confidence
        bar_seconds = 240.0 / (bpm or 80.0)
        result["bar_seconds"] = round(bar_seconds, 4)

        # Log-compressed chroma reduces domination by loud harmonics.
        n_fft = 4096
        hop = 1024
        hann = np.hanning(n_fft).astype(np.float32)
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
        valid = (freqs >= 75.0) & (freqs <= 1500.0)
        midi = np.rint(69.0 + 12.0 * np.log2(np.maximum(freqs[valid], 1e-6) / 440.0)).astype(int)
        pitch_classes = midi % 12
        melody_mask = (freqs[valid] >= 140.0) & (freqs[valid] <= 1000.0)
        melody_midi_bins = midi[melody_mask]
        frame_count = 1 + max(0, (y.size - n_fft) // hop)
        chroma_frames = np.zeros((frame_count, 12), dtype=np.float32)
        melody_midi_frames = np.full(frame_count, np.nan, dtype=np.float32)
        for start_index in range(frame_count):
            start = start_index * hop
            frame = y[start:start + n_fft]
            if frame.size < n_fft:
                break
            spectrum = np.log1p(np.abs(np.fft.rfft(frame * hann))[valid])
            melody_spectrum = spectrum[melody_mask]
            if melody_spectrum.size:
                melody_midi_frames[start_index] = float(
                    melody_midi_bins[int(np.argmax(melody_spectrum))]
                )
            for pitch in range(12):
                chroma_frames[start_index, pitch] = float(spectrum[pitch_classes == pitch].sum())
            if start_index % 500 == 0:
                report(min(33, 20 + int(13 * start_index / max(1, frame_count))))

        # Extract a lightweight dominant vocal-register pitch estimate from
        # the FFT frames already computed above. This avoids librosa's large
        # temporary allocations on Render's 512 MiB free instance.
        note_by_bar: list[str | None] = []
        pcs_by_bar: list[list[int]] = []
        melody_confidence: list[float] = []
        analysis_bar_count = max(1, int(np.ceil(duration / bar_seconds)))
        frame_seconds = hop / sr
        for bar_index in range(analysis_bar_count):
            left_frame = int((bar_index * bar_seconds) / frame_seconds)
            right_frame = max(
                left_frame + 1,
                int(((bar_index + 1) * bar_seconds) / frame_seconds),
            )
            notes = melody_midi_frames[left_frame:min(right_frame, frame_count)]
            notes = np.rint(notes[np.isfinite(notes)]).astype(int)
            if notes.size < 3:
                note_by_bar.append(None)
                pcs_by_bar.append([])
                melody_confidence.append(0.0)
                continue
            values, counts = np.unique(notes, return_counts=True)
            order = np.argsort(counts)[::-1]
            selected = values[order[:min(5, len(order))]]
            selected_pcs = sorted({int(note % 12) for note in selected})
            note_by_bar.append(
                NOTE_NAMES[int(values[order[0]] % 12)] +
                str(int(values[order[0]] // 12 - 1))
            )
            pcs_by_bar.append(selected_pcs)
            expected = max(1.0, bar_seconds / frame_seconds)
            melody_confidence.append(
                round(float(min(1.0, notes.size / (expected * 0.25))), 3)
            )
        result["melody_note_by_bar"] = note_by_bar
        result["melody_pitch_classes_by_bar"] = pcs_by_bar
        result["melody_confidence_by_bar"] = melody_confidence

        global_chroma = chroma_frames.sum(axis=0)
        if global_chroma.sum() > 0:
            key, confidence = _estimate_key(global_chroma)
            result["key"] = key
            result["pitch_confidence"] = confidence

        frame_seconds = hop / sr
        bars = max(1, int(np.ceil(duration / bar_seconds)))
        bar_rms: list[float] = []
        for bar_index in range(bars):
            left_sample = int(bar_index * bar_seconds * sr)
            right_sample = min(y.size, int((bar_index + 1) * bar_seconds * sr))
            samples = y[left_sample:right_sample]
            bar_rms.append(
                round(float(np.sqrt(np.mean(samples.astype(np.float64) ** 2))), 6)
                if samples.size else 0.0
            )
        result["bar_rms"] = bar_rms
        chord_by_bar: list[str] = []
        confidence_by_bar: list[float] = []
        detected_bars = 0
        for bar_index in range(bars):
            left = int((bar_index * bar_seconds) / frame_seconds)
            right = max(left + 1, int(((bar_index + 1) * bar_seconds) / frame_seconds))
            segment = chroma_frames[left:min(right, frame_count)]
            if segment.size == 0:
                chord, confidence = "N", 0.0
            else:
                melody_bars = result.get("melody_pitch_classes_by_bar") or []
                melody_pcs = melody_bars[bar_index] if bar_index < len(melody_bars) else []
                chord, confidence = _estimate_chord(
                    segment.sum(axis=0), melody_pcs
                )
            chord_by_bar.append(chord)
            confidence_by_bar.append(confidence)
            if chord != "N" and confidence >= 0.10:
                detected_bars += 1

        result["chord_by_bar"] = chord_by_bar
        result["chord_confidence_by_bar"] = confidence_by_bar
        result["chord_detected_bars"] = detected_bars
        report(35)
    except subprocess.TimeoutExpired:
        result["warning"] = "Audio decoding took too long (300 seconds). Try a shorter MP3 or WAV file."
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace")[-500:] if exc.stderr else "Unknown FFmpeg error"
        result["warning"] = f"Audio decoding failed: {detail}"
    except Exception as exc:
        result["warning"] = f"Audio analysis unavailable: {type(exc).__name__}: {exc}"

    return result
