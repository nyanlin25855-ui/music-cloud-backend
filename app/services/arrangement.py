from __future__ import annotations

import math

PROGRESSIONS = {
    "C": ["C", "G", "Am", "F"], "C#": ["C#", "G#", "A#m", "F#"],
    "D": ["D", "A", "Bm", "G"], "D#": ["D#", "A#", "Cm", "G#"],
    "E": ["E", "B", "C#m", "A"], "F": ["F", "C", "Dm", "Bb"],
    "F#": ["F#", "C#", "D#m", "B"], "G": ["G", "D", "Em", "C"],
    "G#": ["G#", "D#", "Fm", "C#"], "A": ["A", "E", "F#m", "D"],
    "A#": ["A#", "F", "Gm", "D#"], "B": ["B", "F#", "G#m", "E"],
    "Cm": ["Cm", "Ab", "Eb", "Bb"], "C#m": ["C#m", "A", "E", "B"],
    "Dm": ["Dm", "Bb", "F", "C"], "D#m": ["D#m", "B", "F#", "C#"],
    "Em": ["Em", "C", "G", "D"], "Fm": ["Fm", "Db", "Ab", "Eb"],
    "F#m": ["F#m", "D", "A", "E"], "Gm": ["Gm", "Eb", "Bb", "F"],
    "G#m": ["G#m", "E", "B", "F#"], "Am": ["Am", "F", "C", "G"],
    "A#m": ["A#m", "F#", "C#", "G#"], "Bm": ["Bm", "G", "D", "A"],
}


def choose_chords(analysis: dict, requested_key: str | None = None) -> list[str]:
    # Explicit chord symbols in the lyric field take priority.
    if analysis.get("chords_from_lyrics"):
        return analysis["chords_from_lyrics"]

    # Prefer chords estimated independently for each bar of the uploaded vocal.
    detected = analysis.get("chord_by_bar") or []
    confidence = analysis.get("chord_confidence_by_bar") or []
    usable: list[str] = []
    for index, chord in enumerate(detected):
        score = float(confidence[index]) if index < len(confidence) else 0.0
        if chord not in ("", "N", None) and score >= 0.035:
            usable.append(str(chord))
        else:
            usable.append("")

    # Fill uncertain bars from a key-based fallback, but retain confident
    # bar-level estimates so the accompaniment can change with the vocal.
    key = requested_key or analysis.get("key") or "C"
    fallback = PROGRESSIONS.get(key, PROGRESSIONS["C"])
    if usable:
        for index, chord in enumerate(usable):
            if not chord:
                usable[index] = fallback[index % len(fallback)]
        # Remove isolated one-bar chord flips caused by vocal melody notes.
        for index in range(1, len(usable) - 1):
            if usable[index - 1] == usable[index + 1] and usable[index] != usable[index - 1]:
                usable[index] = usable[index - 1]
        return usable
    return fallback


def build_arrangement(
    analysis: dict,
    instrument: str,
    requested_key: str | None = None,
    style: str = "acoustic_ballad",
) -> dict:
    progression = choose_chords(analysis, requested_key)
    bpm = max(40.0, min(220.0, float(analysis.get("bpm") or 80)))
    duration = max(1.0, float(analysis.get("duration_seconds") or 32))
    bar_seconds = float(analysis.get("bar_seconds") or (240.0 / bpm))
    bars_needed = max(1, math.ceil(duration / bar_seconds))
    # If audio analysis supplied a per-bar map, keep that map instead of
    # blindly repeating a four-chord loop across the complete song.
    if len(progression) >= bars_needed:
        chords = progression[:bars_needed]
    else:
        chords = [progression[i % len(progression)] for i in range(bars_needed)]
    return {
        "instrument": instrument,
        "style": style,
        "bpm": bpm,
        "duration_seconds": duration,
        "bar_seconds": bar_seconds,
        "chords": chords,
        "humanize_ms": 18,
        "chord_source": "vocal_bar_analysis" if analysis.get("chord_by_bar") else "key_fallback",
    }
