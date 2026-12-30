from __future__ import annotations

import math

PROGRESSIONS = {
    # Major-key pop ballad: I - V - vi - IV
    "C": ["C", "G", "Am", "F"], "C#": ["C#", "G#", "A#m", "F#"],
    "D": ["D", "A", "Bm", "G"], "D#": ["D#", "A#", "Cm", "G#"],
    "E": ["E", "B", "C#m", "A"], "F": ["F", "C", "Dm", "Bb"],
    "F#": ["F#", "C#", "D#m", "B"], "G": ["G", "D", "Em", "C"],
    "G#": ["G#", "D#", "Fm", "C#"], "A": ["A", "E", "F#m", "D"],
    "A#": ["A#", "F", "Gm", "D#"], "B": ["B", "F#", "G#m", "E"],
    # Minor-key pop ballad: i - VI - III - VII
    "Cm": ["Cm", "Ab", "Eb", "Bb"], "C#m": ["C#m", "A", "E", "B"],
    "Dm": ["Dm", "Bb", "F", "C"], "D#m": ["D#m", "B", "F#", "C#"],
    "Em": ["Em", "C", "G", "D"], "Fm": ["Fm", "Db", "Ab", "Eb"],
    "F#m": ["F#m", "D", "A", "E"], "Gm": ["Gm", "Eb", "Bb", "F"],
    "G#m": ["G#m", "E", "B", "F#"], "Am": ["Am", "F", "C", "G"],
    "A#m": ["A#m", "F#", "C#", "G#"], "Bm": ["Bm", "G", "D", "A"],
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
