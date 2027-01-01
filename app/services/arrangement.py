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

# Do not treat low-confidence melody-derived triads as reliable chords.
CHORD_CONFIDENCE_MIN = 0.10


def choose_chords(analysis: dict, requested_key: str | None = None) -> list[str]:
    explicit = analysis.get("chords_from_lyrics") or []
    if explicit:
        return [str(chord) for chord in explicit]

    detected = analysis.get("chord_by_bar") or []
    confidence = analysis.get("chord_confidence_by_bar") or []
    key = requested_key or analysis.get("key") or "C"
    fallback = PROGRESSIONS.get(key, PROGRESSIONS["C"])

    if not detected:
        return list(fallback)

    usable: list[str | None] = []
    for index, chord in enumerate(detected):
        score = float(confidence[index]) if index < len(confidence) else 0.0
        if chord not in ("", "N", None) and score >= CHORD_CONFIDENCE_MIN:
            usable.append(str(chord))
        else:
            usable.append(None)

    # Replace uncertain bars with the key-based fallback. Smooth only weak
    # one-bar glitches; never overwrite a neighboring high-confidence chord.
    for index in range(1, len(usable) - 1):
        current = usable[index]
        if current is None:
            continue
        left = usable[index - 1]
        right = usable[index + 1]
        current_score = float(confidence[index]) if index < len(confidence) else 0.0
        left_score = float(confidence[index - 1]) if index - 1 < len(confidence) else 0.0
        right_score = float(confidence[index + 1]) if index + 1 < len(confidence) else 0.0
        if left == right and current != left and current_score < min(left_score, right_score):
            usable[index] = left

    chords = [
        chord if chord is not None else fallback[index % len(fallback)]
        for index, chord in enumerate(usable)
    ]
    return chords or list(fallback)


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
    if len(progression) >= bars_needed:
        chords = progression[:bars_needed]
    else:
        chords = [progression[i % len(progression)] for i in range(bars_needed)]

    detected_bars = int(analysis.get("chord_detected_bars") or 0)
    if analysis.get("chords_from_lyrics"):
        chord_source = "lyrics_explicit"
    elif detected_bars:
        chord_source = "vocal_chroma_estimate"
    else:
        chord_source = "key_fallback"

    return {
        "instrument": instrument,
        "style": style,
        "bpm": bpm,
        "beat_confidence": float(analysis.get("beat_confidence") or 0.0),
        "duration_seconds": duration,
        "bar_seconds": bar_seconds,
        "chords": chords,
        "chord_source": chord_source,
        "chord_detected_bars": detected_bars,
        "humanize_ms": 18,
    }
