from __future__ import annotations

import math

PROGRESSIONS = {
    "C": ["C", "G", "Am", "F"], "D": ["D", "A", "Bm", "G"],
    "E": ["E", "B", "C#m", "A"], "F": ["F", "C", "Dm", "Bb"],
    "G": ["G", "D", "Em", "C"], "A": ["A", "E", "F#m", "D"],
    "B": ["B", "F#", "G#m", "E"], "Am": ["Am", "F", "C", "G"],
    "Em": ["Em", "C", "G", "D"],
}

def choose_chords(analysis: dict, requested_key: str | None = None) -> list[str]:
    if analysis.get("chords_from_lyrics"):
        return analysis["chords_from_lyrics"]
    key = requested_key or analysis.get("key") or "C"
    return PROGRESSIONS.get(key, PROGRESSIONS["C"])

def build_arrangement(analysis: dict, instrument: str, requested_key: str | None = None, style: str = "acoustic_ballad") -> dict:
    progression = choose_chords(analysis, requested_key)
    bpm = max(40.0, min(220.0, float(analysis.get("bpm") or 80)))
    duration = max(1.0, float(analysis.get("duration_seconds") or 32))
    # One chord per bar; repeat the progression for the whole vocal duration.
    bar_seconds = 240.0 / bpm
    bars_needed = max(1, math.ceil(duration / bar_seconds))
    chords = [progression[i % len(progression)] for i in range(bars_needed)]
    return {
        "instrument": instrument,
        "style": style,
        "bpm": bpm,
        "duration_seconds": duration,
        "bar_seconds": bar_seconds,
        "chords": chords,
        "humanize_ms": 18,
    }
