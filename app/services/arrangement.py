from __future__ import annotations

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
    chords = choose_chords(analysis, requested_key)
    bpm = float(analysis.get("bpm") or 80)
    duration = float(analysis.get("duration_seconds") or 32)
    bar_seconds = duration / len(chords) if duration > 0 else 60 / bpm * 4
    return {"instrument": instrument, "style": style, "bpm": bpm, "duration_seconds": duration, "bar_seconds": bar_seconds, "chords": chords, "humanize_ms": 18}
