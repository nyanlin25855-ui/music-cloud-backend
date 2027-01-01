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

    # Refine each bar against pitch classes extracted from the sung melody.
    # Prefer chords whose triad tones explain the actual vocal notes, while
    # retaining the chroma estimate as a modest prior rather than overriding
    # strong detected chords blindly.
    melody_bars = analysis.get("melody_pitch_classes_by_bar") or []
    roots = {
        "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
        "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
        "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
    }

    def chord_pitch_classes(symbol: str) -> set[int]:
        root_name = symbol[:2] if len(symbol) > 1 and symbol[1] in "#b" else symbol[:1]
        root = roots.get(root_name)
        if root is None:
            return set()
        suffix = symbol[len(root_name):].lower()
        intervals = (0, 3, 7) if suffix.startswith(("m", "min")) else (0, 4, 7)
        return {(root + step) % 12 for step in intervals}

    melody_used = 0
    for index, pitch_classes in enumerate(melody_bars[:len(chords)]):
        observed = {int(value) % 12 for value in pitch_classes}
        if len(observed) < 2:
            continue
        candidates = set(fallback)
        candidates.update(chord for chord in chords if chord)
        candidates.update(
            roots_name + suffix
            for roots_name in roots
            for suffix in ("", "m")
        )
        ranked = []
        for candidate in candidates:
            tones = chord_pitch_classes(candidate)
            if not tones:
                continue
            coverage = len(observed & tones) / len(observed)
            off_tone = len(observed - tones) / len(observed)
            score = coverage - 0.22 * off_tone
            if candidate == chords[index]:
                score += 0.06
            if candidate == fallback[index % len(fallback)]:
                score += 0.025
            ranked.append((score, candidate))
        if ranked:
            ranked.sort(reverse=True)
            best_score, best_chord = ranked[0]
            current_tones = chord_pitch_classes(chords[index])
            current_score = (
                len(observed & current_tones) / len(observed)
                - 0.22 * len(observed - current_tones) / len(observed)
            ) if current_tones else -1.0
            if best_score >= current_score + 0.12:
                chords[index] = best_chord
                melody_used += 1

    return chords or list(fallback)


def _section_labels(analysis: dict, bars_needed: int) -> list[str]:
    """Infer coarse musical sections from per-bar vocal dynamics."""
    energy = [float(value) for value in (analysis.get("bar_rms") or [])[:bars_needed]]
    if len(energy) < bars_needed:
        energy.extend([0.0] * (bars_needed - len(energy)))
    nonzero = [value for value in energy if value > 1e-5]
    if not nonzero:
        labels = []
        for index in range(bars_needed):
            position = index / max(1, bars_needed)
            if index == 0:
                labels.append("intro")
            elif position < 0.42:
                labels.append("verse")
            elif position < 0.53:
                labels.append("pre_chorus")
            elif position < 0.82:
                labels.append("chorus")
            elif position < 0.92:
                labels.append("bridge")
            else:
                labels.append("outro")
        return labels

    ordered = sorted(nonzero)
    median = ordered[len(ordered) // 2]
    upper = ordered[min(len(ordered) - 1, int(0.72 * (len(ordered) - 1)))]
    lower = ordered[min(len(ordered) - 1, int(0.28 * (len(ordered) - 1)))]
    labels: list[str] = []
    for index, value in enumerate(energy):
        if index == 0 and value <= upper:
            label = "intro"
        elif index >= max(1, bars_needed - 1) and value <= upper:
            label = "outro"
        elif value >= upper and value > 1e-5:
            label = "chorus"
        elif value >= median:
            label = "pre_chorus"
        elif value <= lower and bars_needed >= 12 and bars_needed * 0.55 <= index < bars_needed * 0.85:
            label = "bridge"
        else:
            label = "verse"
        labels.append(label)

    # Avoid isolated one-bar section changes caused by a single loud syllable.
    for index in range(1, len(labels) - 1):
        if labels[index - 1] == labels[index + 1] and labels[index] != labels[index - 1]:
            if energy[index] < upper:
                labels[index] = labels[index - 1]
    return labels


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

    section_by_bar = _section_labels(analysis, bars_needed)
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
        "section_by_bar": section_by_bar,
        "sections": [
            {"bar": index + 1, "name": section}
            for index, section in enumerate(section_by_bar)
        ],
        "chord_source": chord_source,
        "chord_detected_bars": detected_bars,
        "humanize_ms": 18,
    }
